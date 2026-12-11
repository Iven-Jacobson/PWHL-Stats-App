"""Turn the database into per-goalie season profiles."""
from __future__ import annotations

import datetime as dt
import sqlite3
from collections import defaultdict

from .xg import model_shots, SHOT_TYPES, HIGH_DANGER, MEDIUM_DANGER
from .skaters import SkaterContext, GAME_COLS, build_group as build_skater_group

QS_SMALL_SAMPLE = (20, 0.885)  # Vollman: <=20 shots and SV% >= .885 also counts
REALLY_BAD_START = 0.850
ZONE_IDX = {"high": 0, "medium": 3, "low": 6}  # offsets into a game's zone array
GA_KINDS = ("ev", "pp", "sh", "ps")


def _pct(n, d):
    return round(n / d, 8) if d else None


def _team_codes(logs, off_rows, teams) -> list[str]:
    """Teams in the order she played for them (falls back to the official row)."""
    codes = []
    for g in logs:
        c = teams.get((g["season_id"], g["team_id"]), "?")
        if c not in codes:
            codes.append(c)
    if not codes:
        for r in off_rows:
            c = teams.get((r["season_id"], r["team_id"]), "?")
            if c not in codes:
                codes.append(c)
    return codes


def build_dataset(con: sqlite3.Connection) -> dict:
    shots, w, diag = model_shots(con)
    seasons = [dict(r) for r in con.execute("SELECT * FROM seasons ORDER BY season_id DESC")]
    teams = {(r["season_id"], r["team_id"]): r["code"] for r in con.execute("SELECT * FROM teams")}
    players = {r["player_id"]: dict(r) for r in con.execute("SELECT * FROM players")}
    games = {r["game_id"]: dict(r) for r in con.execute("SELECT * FROM games")}

    # shots usable for location metrics: goalie-games where pxp matches the box score
    covered = {(r["game_id"], r["player_id"]) for r in con.execute(
        "SELECT game_id, player_id FROM goalie_games WHERE shots_against=pxp_shots "
        "AND goals_against=pxp_goals")}
    shots_by = defaultdict(list)
    for s in shots:
        if s["goalie_id"] and (s["game_id"], s["goalie_id"]) in covered and s["xg"] is not None:
            shots_by[(s["season_id"], s["goalie_id"])].append(s)
    xg_by_game = defaultdict(float)
    # per goalie-game shot detail, so the dashboard can rebuild any date range exactly
    shot_game = defaultdict(lambda: {"ls": 0, "lg": 0, "d": 0.0, "z": [0, 0, 0.0] * 3})
    for (sid, pid), lst in shots_by.items():
        for s in lst:
            xg_by_game[(s["game_id"], pid)] += s["xg"]
            a = shot_game[(s["game_id"], pid)]
            a["ls"] += 1
            a["lg"] += s["is_goal"]
            a["d"] += s["dist"]
            i = ZONE_IDX[s["zone"]]
            a["z"][i] += 1
            a["z"][i + 1] += s["is_goal"]
            a["z"][i + 2] += s["xg"]

    goals_by = defaultdict(lambda: {"ev": 0, "pp": 0, "sh": 0, "ps": 0})
    ga_game = defaultdict(lambda: [0, 0, 0, 0])  # ev, pp, sh, ps per goalie-game
    for g in con.execute("SELECT * FROM goals WHERE goalie_id IS NOT NULL AND empty_net=0"):
        k = (g["season_id"], g["goalie_id"])
        kind = "ps" if g["penalty_shot"] else "pp" if g["power_play"] else \
            "sh" if g["short_handed"] else "ev"
        goals_by[k][kind] += 1
        ga_game[(g["game_id"], g["goalie_id"])][GA_KINDS.index(kind)] += 1

    official = defaultdict(list)
    for r in con.execute("SELECT * FROM official_goalie_stats"):
        official[(r["season_id"], r["player_id"])].append(dict(r))
    gamelog = defaultdict(list)
    for r in con.execute("SELECT gg.* FROM goalie_games gg JOIN games g USING(game_id) "
                         "ORDER BY g.game_date, gg.game_id"):
        gamelog[(r["season_id"], r["player_id"])].append(dict(r))

    out_seasons = []
    groups = [(s["season_id"], s["name"], [s["season_id"]],
               "playoffs" if s["playoff"] else "preseason" if s["preseason"] else "regular")
              for s in seasons]
    # oldest first, so career game logs, charts and team lists run in date order
    reg = sorted(s["season_id"] for s in seasons if not s["playoff"] and not s["preseason"])
    po = sorted(s["season_id"] for s in seasons if s["playoff"])
    groups.append(("career-reg", "Career - all regular seasons", reg, "career"))
    groups.append(("career-po", "Career - all playoffs", po, "career"))

    sk_ctx = SkaterContext(con, shots)
    for key, name, sids, kind in groups:
        pids = {pid for (sid, pid) in official if sid in sids}
        if not pids:
            continue
        skaters, sk_league = build_skater_group(sk_ctx, sids, kind, teams, players)
        lg_sa = lg_sv = 0
        for (sid, pid), rows in official.items():
            if sid in sids:
                lg_sa += sum(r["shots"] for r in rows)
                lg_sv += sum(r["saves"] for r in rows)
        league_sv = lg_sv / lg_sa if lg_sa else None
        n_games = sum(1 for g in games.values() if g["season_id"] in sids and g["final"])
        team_games = defaultdict(int)
        for g in games.values():
            if g["season_id"] in sids and g["final"]:
                team_games[g["home_team_id"]] += 1
                team_games[g["away_team_id"]] += 1
        max_team_games = max(team_games.values(), default=0)

        goalies = []
        for pid in pids:
            prof = _profile(pid, sids, kind, official, gamelog, shots_by, xg_by_game,
                            goals_by, teams, games, players, league_sv, shot_game, ga_game)
            if prof:
                goalies.append(prof)
        goalies.sort(key=lambda g: -g["seconds"])
        ends = [s["end_date"] for s in seasons if s["season_id"] in sids]
        complete = kind == "career" or (bool(ends) and all(
            e and e < dt.date.today().isoformat() for e in ends))
        out_seasons.append({
            "id": str(key), "name": name, "kind": kind, "season_ids": sids, "complete": complete,
            "final_games": n_games, "max_team_games": max_team_games,
            "league": {"sv_pct": league_sv,  # unrounded: game-log GSAA must add up exactly
                       "shots": lg_sa, "saves": lg_sv,
                       "xg_shots": sum(len(shots_by[(s, p)]) for (s, p) in shots_by if s in sids),
                       "sh_pct": sk_league["sh_pct"]},
            "goalies": goalies, "skaters": skaters})

    return {"seasons": out_seasons, "model": diag, "skater_game_cols": GAME_COLS,
            "definitions": {
                "ixg": "Individual expected goals: the sum of the xG of a player's shots on goal "
                       "(empty-net shots excluded)",
                "gax": "Goals above expected = goals minus ixG on the same shots. Positive means she "
                       "finished better than an average shooter from those spots",
                "primary_points": "goals plus first assists",
                "toi": "Ice time as published by the league (not cross-checked against box scores)",
                "high_danger": f"within {HIGH_DANGER['max_dist']:.0f} ft and {HIGH_DANGER['max_angle']:.0f} deg of the net",
                "medium_danger": f"within {MEDIUM_DANGER['max_dist']:.0f} ft and {MEDIUM_DANGER['max_angle']:.0f} deg, not high danger",
                "quality_start": "a start with SV% at or above the league average, or "
                                 "SV% >= .885 when facing 20 or fewer shots (Rob Vollman)",
                "really_bad_start": "a start with SV% below .850",
                "gsaa": "Goals Saved Above Average = shots against x (1 - league SV%) minus goals against. "
                        "Uses only official totals; every shot counts the same. Empty-net goals and "
                        "shootouts are excluded",
                "gsax": "Goals Saved Above Expected = expected goals against (xGA) minus actual goals against, "
                        "on shots with tracked locations",
                "ht_quality": "HockeyTech's own 'quality' flag recorded by the league's scorers"}}


def _profile(pid, sids, kind, official, gamelog, shots_by, xg_by_game, goals_by,
             teams, games, players, league_sv, shot_game, ga_game):
    off_rows = [r for sid in sids for r in official.get((sid, pid), [])]
    if not off_rows:
        return None
    p = players.get(pid, {})
    tot = defaultdict(int)
    for r in off_rows:
        for k in ("games_played", "seconds", "shots", "saves", "goals_against", "shutouts",
                  "wins", "losses", "ot_losses", "so_losses", "so_attempts",
                  "so_goals_against", "so_saves", "empty_net_ga"):
            tot[k] += r[k] or 0
    logs = [g for sid in sids for g in gamelog.get((sid, pid), [])]
    team_codes = _team_codes(logs, off_rows, teams)
    starts = [g for g in logs if g["started"]]
    qs = rbs = 0
    log_out = []
    for g in logs:
        gm = games.get(g["game_id"], {})
        sv = g["saves"] / g["shots_against"] if g["shots_against"] else None
        is_qs = is_rbs = False
        if g["started"] and sv is not None and league_sv:
            is_qs = sv >= league_sv or (g["shots_against"] <= QS_SMALL_SAMPLE[0]
                                        and sv >= QS_SMALL_SAMPLE[1])
            is_rbs = sv < REALLY_BAD_START
            qs += is_qs
            rbs += is_rbs
        dec = "W" if g["win"] else "SOL" if g["so_loss"] else "OTL" if g["ot_loss"] else \
            "L" if g["loss"] else ""
        xga = xg_by_game.get((g["game_id"], pid))
        sg = shot_game.get((g["game_id"], pid))
        log_out.append({
            "game_id": g["game_id"], "date": gm.get("game_date"),
            "opp": teams.get((g["season_id"], g["opp_team_id"]), "?"),
            "team": teams.get((g["season_id"], g["team_id"]), "?"),
            "home": g["is_home"], "started": g["started"], "dec": dec,
            "toi": g["seconds"], "sa": g["shots_against"], "sv": g["saves"],
            "ga": g["goals_against"], "so": g["shutout"],
            "score": f"{gm.get('home_goals')}-{gm.get('away_goals')}" if g["is_home"] is not None else "",
            "xga": round(xga, 6) if xga is not None else None,
            "gsax": round(xga - g["goals_against"], 6) if xga is not None else None,
            "qs": is_qs, "rbs": is_rbs,
            "gsaa": round(g["shots_against"] * (1 - league_sv) - g["goals_against"], 6) if league_sv else None,
            # detail for date-range views: tracked shots/goals, distance sum,
            # [shots, goals, xG] for high/medium/low danger, GA by ev/pp/sh/penalty shot
            "ls": sg["ls"] if sg else 0, "lg": sg["lg"] if sg else 0,
            "dsum": round(sg["d"], 6) if sg else 0,
            "zn": [round(v, 6) if isinstance(v, float) else v for v in sg["z"]] if sg else None,
            "gas": ga_game.get((g["game_id"], pid), [0, 0, 0, 0])})

    # location-based metrics
    S = [s for sid in sids for s in shots_by.get((sid, pid), [])]
    loc_secs = sum(g["seconds"] for g in logs if (g["game_id"], pid) in
                   {(s["game_id"], pid) for s in S}) if S else 0
    xga = sum(s["xg"] for s in S)
    ga_loc = sum(s["is_goal"] for s in S)

    def split(pred):
        sub = [s for s in S if pred(s)]
        n = len(sub)
        gl = sum(s["is_goal"] for s in sub)
        xg = sum(s["xg"] for s in sub)
        return {"shots": n, "goals": gl, "sv_pct": _pct(n - gl, n),
                "xsv_pct": _pct(n - xg, n), "gsax": round(xg - gl, 8)}

    zones = {z: split(lambda s, z=z: s["zone"] == z) for z in ("high", "medium", "low")}
    types = {SHOT_TYPES[t]: split(lambda s, t=t: s["shot_type"] == t) for t in SHOT_TYPES}
    periods = {lab: split(f) for lab, f in (("1st", lambda s: s["period"] == 1),
                                             ("2nd", lambda s: s["period"] == 2),
                                             ("3rd", lambda s: s["period"] == 3),
                                             ("OT", lambda s: (s["period"] or 0) >= 4))}
    rebound = split(lambda s: s["rebound"])
    ht_quality = split(lambda s: s["quality"] in (1, 5))

    # shot map, normalised so the goalie's net is on the right
    shot_map = []
    for s in S:
        if s["x"] is None:
            continue
        x, y = s["x"], s["y"]
        if not s.get("attack_right", True):
            x, y = 600 - x, 300 - y  # rotate 180 deg so left/right stay true
        shot_map.append([x, y, s["is_goal"], round(s["xg"], 3), s["game_id"]])

    ga_kind = defaultdict(int)
    for sid in sids:
        for k, v in goals_by.get((sid, pid), {}).items():
            ga_kind[k] += v

    sa, svs, ga, secs = tot["shots"], tot["saves"], tot["goals_against"], tot["seconds"]
    return {
        "player_id": pid, "name": p.get("name") or str(pid),
        "first_name": p.get("first_name"), "last_name": p.get("last_name"),
        "image": p.get("image"), "catches": p.get("catches"), "hometown": p.get("hometown"),
        "birthdate": p.get("birthdate"),
        "team": "/".join(team_codes), "rookie": any(r["rookie"] == 1 for r in off_rows),
        # official totals (match thepwhl.com)
        "gp": tot["games_played"], "seconds": secs,
        "minutes": f"{secs // 60}:{secs % 60:02d}",
        "w": tot["wins"], "l": tot["losses"], "otl": tot["ot_losses"], "sol": tot["so_losses"],
        "so": tot["shutouts"], "sa": sa, "sv": svs, "ga": ga, "en_ga": tot["empty_net_ga"],
        "sv_pct": _pct(svs, sa), "gaa": round(ga * 3600 / secs, 8) if secs else None,
        "sa_per60": round(sa * 3600 / secs, 8) if secs else None,
        # goals an average goalie (league SV%) would allow on her shots, minus her goals against
        "gsaa": round(sa * (1 - league_sv) - ga, 8) if league_sv else None,
        "so_attempts": tot["so_attempts"], "so_ga": tot["so_goals_against"],
        "so_sv_pct": _pct(tot["so_attempts"] - tot["so_goals_against"], tot["so_attempts"]),
        # derived
        "starts": len(starts), "qs": qs, "qs_pct": _pct(qs, len(starts)), "rbs": rbs,
        "ga_by_strength": dict(ga_kind),
        "loc_shots": len(S), "loc_coverage": _pct(len(S), sa),
        "xga": round(xga, 8), "gsax": round(xga - ga_loc, 8) if S else None,
        "gsax_per60": round((xga - ga_loc) * 3600 / loc_secs, 8) if loc_secs else None,
        "xsv_pct": _pct(len(S) - xga, len(S)), "loc_sv_pct": _pct(len(S) - ga_loc, len(S)),
        "dsv_pct": round((xga - ga_loc) / len(S), 8) if S else None,
        "avg_shot_dist": round(sum(s["dist"] for s in S) / len(S), 8) if S else None,
        "zones": zones, "shot_types": types, "periods": periods,
        "rebound": rebound, "ht_quality": ht_quality,
        "shot_map": shot_map, "games": log_out,
    }

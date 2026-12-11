"""Per-skater season profiles: official totals plus derived analysis."""
from __future__ import annotations

from collections import defaultdict

D_POS = {"D", "LD", "RD"}

SUM_COLS = ("games_played", "goals", "assists", "points", "plus_minus", "pim", "shots",
            "ppg", "ppa", "shg", "sha", "gwg", "otg", "eng", "first_goals", "insurance_goals",
            "hits", "blocks", "fo_wins", "fo_attempts", "toi_seconds", "so_goals",
            "so_attempts", "minor_pen", "major_pen")


def _pct(n, d, nd=8):
    return round(n / d, nd) if d else None


def _per60(n, secs):
    return round(n * 3600 / secs, 8) if secs else None


class SkaterContext:
    """Indexes built once and shared by every season group."""

    def __init__(self, con, shots):
        self.official = defaultdict(list)
        for r in con.execute("SELECT * FROM official_skater_stats"):
            self.official[(r["season_id"], r["player_id"])].append(dict(r))
        self.logs = defaultdict(list)
        for r in con.execute("""SELECT sg.*, g.game_date, g.home_goals, g.away_goals
                                FROM skater_games sg JOIN games g USING(game_id)
                                ORDER BY g.game_date, sg.game_id"""):
            self.logs[(r["season_id"], r["player_id"])].append(dict(r))

        # play-by-play scoring credit (reconciled with official totals by validate)
        self.credit = defaultdict(lambda: defaultdict(int))   # (sid,pid) -> counters
        self.game_credit = defaultdict(lambda: defaultdict(int))  # (gid,pid) -> counters
        for g in con.execute("SELECT * FROM goals"):
            strength = "pp" if g["power_play"] else "sh" if g["short_handed"] else "ev"
            for pid, role in ((g["scorer_id"], "g"), (g["assist1_id"], "a1"),
                              (g["assist2_id"], "a2")):
                if not pid:
                    continue
                c = self.credit[(g["season_id"], pid)]
                c[role] += 1
                c[f"pts_{strength}"] += 1
                c[f"pts_p{min(g['period'] or 1, 4)}"] += 1
                if role in ("g", "a1"):
                    c["primary"] += 1
                gc = self.game_credit[(g["game_id"], pid)]
                gc[role] += 1
                gc[strength] += 1
                gc[f"p{min(g['period'] or 1, 4)}"] += 1

        # shots by shooter; only player-games where play-by-play matches the box score
        by_pg = defaultdict(list)
        for s in shots:
            if s["shooter_id"]:
                by_pg[(s["game_id"], s["shooter_id"])].append(s)
        box = {(r["game_id"], r["player_id"]): (r["shots"], r["goals"])
               for r in con.execute("SELECT game_id, player_id, shots, goals FROM skater_games")}
        self.shots_by = defaultdict(list)
        self.covered_games = set()
        for k, lst in by_pg.items():
            if box.get(k) == (len(lst), sum(s["is_goal"] for s in lst)):
                self.covered_games.add(k)
                self.shots_by[(lst[0]["season_id"], k[1])].extend(lst)
        # each team's most recent completed game, to tell whether a streak is still active
        self.team_last = {}
        for r in con.execute("""SELECT season_id, team_id, MAX(game_date) d FROM (
                                  SELECT season_id, home_team_id team_id, game_date FROM games WHERE final=1
                                  UNION ALL
                                  SELECT season_id, away_team_id, game_date FROM games WHERE final=1)
                                GROUP BY 1, 2"""):
            self.team_last[(r["season_id"], r["team_id"])] = r["d"]


def build_group(ctx: SkaterContext, sids: list[int], kind: str, teams, players) -> tuple[list, dict]:
    pids = {pid for (sid, pid) in ctx.official if sid in sids}
    out = []
    lg = defaultdict(float)
    for pid in pids:
        p = _profile(ctx, pid, sids, kind, teams, players)
        if p:
            out.append(p)
            lg["goals"] += p["g"]
            lg["shots"] += p["sog"]
            lg["ixg"] += p["ixg"] or 0
            lg["loc_goals"] += p["loc_goals"] or 0
    out.sort(key=lambda p: (-p["pts"], -p["g"], p["gp"]))
    league = {"sh_pct": _pct(lg["goals"], lg["shots"]), "goals": int(lg["goals"]),
              "shots": int(lg["shots"])}
    return out, league


def _profile(ctx: SkaterContext, pid, sids, kind, teams, players):
    rows = [r for sid in sids for r in ctx.official.get((sid, pid), [])]
    rows = [r for r in rows if r["games_played"]]
    if not rows:
        return None
    t = defaultdict(int)
    for r in rows:
        for c in SUM_COLS:
            t[c] += r[c] or 0
    # ice time: only from seasons where the league recorded it for this player
    toi_rows = [r for r in rows if r["toi_seconds"]]
    toi = sum(r["toi_seconds"] for r in toi_rows)
    toi_gp = sum(r["games_played"] for r in toi_rows)

    logs = [g for sid in sids for g in ctx.logs.get((sid, pid), [])]
    positions = defaultdict(int)
    for g in logs:
        positions["D" if g["position"] in D_POS else "F"] += 1
    official_pos = rows[-1]["position"] or ""
    pos = "D" if official_pos in D_POS else "F" if official_pos else \
        max(positions, key=positions.get, default="F")
    codes = []
    for g in logs:
        c = teams.get((g["season_id"], g["team_id"]), "?")
        if c not in codes:
            codes.append(c)

    cr = defaultdict(int)
    for sid in sids:
        for k, v in ctx.credit.get((sid, pid), {}).items():
            cr[k] += v

    S = [s for sid in sids for s in ctx.shots_by.get((sid, pid), [])]
    S_loc = [s for s in S if s["xg"] is not None and not s["empty_net"]]
    # per-game shot detail: tracked shots, goals, ixG, HD shots, HD goals, rebound goals, distance sum
    shot_game = defaultdict(lambda: [0, 0, 0.0, 0, 0, 0, 0.0])
    for s in S_loc:
        a = shot_game[s["game_id"]]
        hd = s["zone"] == "high"
        a[0] += 1
        a[1] += s["is_goal"]
        a[2] += s["xg"]
        a[3] += hd
        a[4] += hd and s["is_goal"]
        a[5] += bool(s["rebound"] and s["is_goal"])
        a[6] += s["dist"]

    # streaks and game log
    log_out, pt_streak, best_pt, g_streak, best_g = [], 0, 0, 0, 0
    multi, hats = 0, 0
    cum = 0
    prev_season = None
    for g in logs:
        if g["season_id"] != prev_season:  # streaks don't carry across seasons
            pt_streak = g_streak = 0
            prev_season = g["season_id"]
        pts = g["goals"] + g["assists"]
        cum += pts
        pt_streak = pt_streak + 1 if pts else 0
        g_streak = g_streak + 1 if g["goals"] else 0
        best_pt, best_g = max(best_pt, pt_streak), max(best_g, g_streak)
        multi += pts >= 2
        hats += g["goals"] >= 3
        gc = ctx.game_credit.get((g["game_id"], pid), {})
        sg = shot_game.get(g["game_id"], [0, 0, 0.0, 0, 0, 0, 0.0])
        log_out.append([g["game_date"], teams.get((g["season_id"], g["opp_team_id"]), "?"),
                        g["is_home"], g["goals"], g["assists"], g["plusminus"], g["pim"],
                        g["shots"], g["hits"], g["blocks"], g["fo_wins"], g["fo_attempts"],
                        gc.get("a1", 0), cum, g["game_id"],
                        teams.get((g["season_id"], g["team_id"]), "?"),
                        g["ppg"], g["shg"], g["gwg"],
                        gc.get("g", 0), gc.get("a2", 0), gc.get("ev", 0), gc.get("pp", 0),
                        gc.get("sh", 0), gc.get("p1", 0), gc.get("p2", 0), gc.get("p3", 0),
                        gc.get("p4", 0),
                        sg[0], sg[1], round(sg[2], 6), sg[3], int(sg[4]), sg[5], round(sg[6], 6),
                        g["season_id"],
                        g["shots"] if (g["game_id"], pid) in ctx.covered_games else 0])

    ixg = sum(s["xg"] for s in S_loc)
    loc_goals = sum(s["is_goal"] for s in S_loc)
    hd = [s for s in S_loc if s["zone"] == "high"]
    shot_map = []
    for s in S_loc:
        x, y = s["x"], s["y"]
        if not s.get("attack_right", True):
            x, y = 600 - x, 300 - y
        shot_map.append([x, y, s["is_goal"], round(s["xg"], 3), s["game_id"]])
    types = defaultdict(lambda: [0, 0])
    for s in S:
        lab = s["shot_type_desc"] or "Unspecified"
        lab = "Unspecified" if lab == "Default" else lab
        types[lab][0] += 1
        types[lab][1] += s["is_goal"]

    gp, g_, a_, pts = t["games_played"], t["goals"], t["assists"], t["points"]
    p = players.get(pid, {})
    return {
        "player_id": pid, "name": p.get("name") or str(pid), "last_name": p.get("last_name"),
        "image": p.get("image"), "shoots": p.get("shoots"), "hometown": p.get("hometown"),
        "pos": pos, "team": "/".join(codes) or "?",
        "rookie": any(r["rookie"] == 1 for r in rows),
        # official
        "gp": gp, "g": g_, "a": a_, "pts": pts, "pm": t["plus_minus"], "pim": t["pim"],
        "sog": t["shots"], "sh_pct": _pct(g_, t["shots"]), "ppg": t["ppg"], "ppa": t["ppa"],
        "ppp": t["ppg"] + t["ppa"], "shg": t["shg"], "shp": t["shg"] + t["sha"],
        "gwg": t["gwg"], "otg": t["otg"], "eng": t["eng"], "first_goals": t["first_goals"],
        "hits": t["hits"], "blocks": t["blocks"], "fow": t["fo_wins"], "foa": t["fo_attempts"],
        "fo_pct": _pct(t["fo_wins"], t["fo_attempts"]), "so_g": t["so_goals"],
        "so_att": t["so_attempts"], "minors": t["minor_pen"], "majors": t["major_pen"],
        # truncated to the second, as thepwhl.com displays it
        "toi": toi, "toi_gp": toi // toi_gp if toi_gp else None,
        # derived
        "pts_gp": _pct(pts, gp), "g_gp": _pct(g_, gp), "sog_gp": _pct(t["shots"], gp),
        "pts60": _per60(sum(r["points"] for r in toi_rows), toi),
        "g60": _per60(sum(r["goals"] for r in toi_rows), toi),
        "primary_pts": cr["primary"], "a1": cr["a1"], "a2": cr["a2"],
        "ev_pts": cr["pts_ev"], "pts_by_period": [cr["pts_p1"], cr["pts_p2"], cr["pts_p3"], cr["pts_p4"]],
        "multi_pt_games": multi, "hat_tricks": hats,
        "best_pt_streak": best_pt, "best_g_streak": best_g,
        # "active" only if her last game was also her team's latest completed game
        "streak_active": bool(logs) and kind != "career" and logs[-1]["game_date"] ==
        ctx.team_last.get((logs[-1]["season_id"], logs[-1]["team_id"])),
        "cur_pt_streak": pt_streak if kind != "career" else None,
        "cur_g_streak": g_streak if kind != "career" else None,
        "loc_shots": len(S_loc), "loc_coverage": _pct(len(S), t["shots"]),
        "ixg": round(ixg, 8) if S_loc else None, "loc_goals": loc_goals if S_loc else None,
        "gax": round(loc_goals - ixg, 8) if S_loc else None,
        "ixg_per_shot": _pct(ixg, len(S_loc)),
        "hd_shots": len(hd), "hd_goals": sum(s["is_goal"] for s in hd),
        "hd_share": _pct(len(hd), len(S_loc)),
        "avg_shot_dist": round(sum(s["dist"] for s in S_loc) / len(S_loc), 8) if S_loc else None,
        "rebound_goals": sum(1 for s in S_loc if s["rebound"] and s["is_goal"]),
        "shot_types": {k: {"shots": v[0], "goals": v[1]} for k, v in
                       sorted(types.items(), key=lambda kv: -kv[1][0])},
        "shot_map": shot_map,
        "games": log_out if kind != "career" else [],  # career ranges use the season groups
        "seasons_played": len({r["season_id"] for r in rows}),
    }


# columns of each game-log row (kept compact for page size)
GAME_COLS = ["date", "opp", "home", "g", "a", "pm", "pim", "sog", "hits", "blk", "fow", "foa",
             "a1", "cum_pts", "game_id",
             # detail used to rebuild any date range in the dashboard
             "team", "ppg", "shg", "gwg",
             "pxp_g", "a2", "ev_pts", "pp_pts", "sh_pts", "pts_p1", "pts_p2", "pts_p3", "pts_p4",
             "loc_shots", "loc_goals", "ixg", "hd_shots", "hd_goals", "rebound_goals", "dist_sum",
             "season_id", "cov_shots"]

"""Pull seasons, schedules, game summaries and play-by-play into SQLite."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from collections import Counter, defaultdict

from .api import Feed


def _i(v, default=None):
    if v is None or v == "":
        return default
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _f(v, default=None):
    if v is None or v == "":
        return default
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _sec(t: str | None) -> int | None:
    if not t:
        return None
    parts = str(t).split(":")
    try:
        if len(parts) == 2:
            return int(parts[0]) * 60 + int(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    except ValueError:
        return None
    return None


def _season_done(season: dict) -> bool:
    end = season.get("end_date")
    if not end:
        return False
    try:
        return dt.date.fromisoformat(end) < dt.date.today() - dt.timedelta(days=14)
    except ValueError:
        return False


def ingest(con: sqlite3.Connection, feed: Feed, season_ids: list[int] | None = None,
           log=print) -> dict:
    seasons = feed.seasons()
    event_types: Counter = Counter()
    summary = {"seasons": 0, "games": 0}

    con.execute("DELETE FROM seasons")
    for s in seasons:
        playoff = _i(s["playoff"], 0)
        career = _i(s["career"], 0)
        con.execute("INSERT INTO seasons VALUES (?,?,?,?,?,?,?,?)", (
            _i(s["season_id"]), s["season_name"], s.get("shortname"), playoff, career,
            int(not playoff and not career), s.get("start_date"), s.get("end_date")))

    conflicts = []
    # oldest first, so player bios end up with the most recent values
    for s in sorted(seasons, key=lambda s: (s.get("start_date") or "", _i(s["season_id"]))):
        sid = _i(s["season_id"])
        if season_ids and sid not in season_ids:
            continue
        done = _season_done(s)
        log(f"Season {sid}: {s['season_name']}")
        summary["seasons"] += 1

        for table in ("teams", "games", "goalie_games", "skater_games", "shots", "goals",
                      "penalties", "official_goalie_stats", "official_skater_stats",
                      "official_team_splits"):
            con.execute(f"DELETE FROM {table} WHERE season_id=?", (sid,))

        teams = feed.teams(sid, use_cache=done)
        for t in teams:
            con.execute("INSERT INTO teams VALUES (?,?,?,?,?,?)", (
                sid, _i(t["id"]), t.get("name"), t.get("code"), t.get("nickname"),
                t.get("team_logo_url") or t.get("logo")))

        # Official season totals. The feed is queried per team; see _season_rows
        # for how players who changed teams are handled.
        g_rows = {_i(t["id"]): feed.team_goalies(sid, _i(t["id"]), use_cache=done) for t in teams}
        s_rows = {_i(t["id"]): feed.team_skaters(sid, _i(t["id"]), use_cache=done) for t in teams}

        for pid, (tid, r, splits) in _season_rows(g_rows, ("games_played", "seconds_played",
                                                            "shots", "goals_against", "wins"),
                                                  conflicts, sid, "goalie").items():
            _upsert_player(con, pid, r, "G")
            con.execute("""INSERT INTO official_goalie_stats VALUES
                (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                sid, tid, pid, _i(r.get("games_played"), 0),
                _i(r.get("seconds_played"), 0), r.get("minutes_played"),
                _i(r.get("shots"), 0), _i(r.get("saves"), 0), _i(r.get("goals_against"), 0),
                _f(r.get("save_percentage")), _f(r.get("goals_against_average")),
                _i(r.get("shutouts"), 0), _i(r.get("wins"), 0), _i(r.get("losses"), 0),
                _i(r.get("ot_losses"), 0), _i(r.get("shootout_losses"), 0),
                _i(r.get("shootout_attempts"), 0), _i(r.get("shootout_goals_against"), 0),
                _i(r.get("shootout_saves"), 0), _i(r.get("empty_net_goals_against"), 0),
                _i(r.get("rookie"), 0), r.get("jersey_number")))
            for stid, sr in splits:
                con.execute("INSERT OR REPLACE INTO official_team_splits VALUES (?,?,?,?,?,?,?,?)",
                            (sid, pid, stid, "goalie", _i(sr.get("games_played"), 0), 0, 0, 0))

        for pid, (tid, r, splits) in _season_rows(s_rows, ("games_played", "goals", "assists",
                                                            "penalty_minutes", "shots"),
                                                  conflicts, sid, "skater").items():
            _upsert_player(con, pid, r, r.get("position"))
            con.execute(f"""INSERT INTO official_skater_stats VALUES ({','.join('?' * 34)})""", (
                sid, pid, tid, r.get("position"), _i(r.get("rookie"), 0), r.get("jersey_number"),
                _i(r.get("games_played"), 0), _i(r.get("goals"), 0), _i(r.get("assists"), 0),
                _i(r.get("points"), 0), _i(r.get("plus_minus"), 0), _i(r.get("penalty_minutes"), 0),
                _i(r.get("shots"), 0), _f(r.get("shooting_percentage")),
                _i(r.get("power_play_goals"), 0), _i(r.get("power_play_assists"), 0),
                _i(r.get("short_handed_goals"), 0), _i(r.get("short_handed_assists"), 0),
                _i(r.get("game_winning_goals"), 0), _i(r.get("overtime_goals"), 0),
                _i(r.get("empty_net_goals"), 0), _i(r.get("first_goals"), 0),
                _i(r.get("insurance_goals"), 0), _i(r.get("unassisted_goals"), 0),
                _i(r.get("hits"), 0), _i(r.get("shots_blocked_by_player"), 0),
                _i(r.get("faceoff_wins"), 0), _i(r.get("faceoff_attempts"), 0),
                _i(r.get("ice_time"), 0), _i(r.get("shootout_goals"), 0),
                _i(r.get("shootout_attempts"), 0), _i(r.get("shootout_winning_goals"), 0),
                _i(r.get("minor_penalties"), 0), _i(r.get("major_penalties"), 0)))
            for stid, sr in splits:
                con.execute("INSERT OR REPLACE INTO official_team_splits VALUES (?,?,?,?,?,?,?,?)",
                            (sid, pid, stid, "skater", _i(sr.get("games_played"), 0),
                             _i(sr.get("goals"), 0), _i(sr.get("assists"), 0),
                             _i(sr.get("points"), 0)))

        schedule = feed.schedule(sid, use_cache=done)
        for g in schedule:
            gid = _i(g["game_id"])
            final = g.get("final") == "1"
            con.execute("INSERT OR REPLACE INTO games VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                gid, sid, g.get("date_played"), _i(g.get("home_team")), _i(g.get("visiting_team")),
                _i(g.get("home_goal_count")), _i(g.get("visiting_goal_count")),
                _i(g.get("overtime"), 0), _i(g.get("shootout"), 0), int(final),
                g.get("game_status"), None, None))
            if not final:
                continue
            _ingest_game(con, feed, sid, gid, _i(g.get("home_team")),
                         _i(g.get("visiting_team")), event_types)
            summary["games"] += 1
        con.commit()

    if season_ids is None:
        con.execute("INSERT OR REPLACE INTO meta VALUES ('official_conflicts', ?)",
                    (json.dumps(conflicts),))
    for c in conflicts:
        log(f"  WARNING: {c}")
    con.execute("INSERT OR REPLACE INTO meta VALUES ('last_update', ?)",
                (dt.datetime.now().isoformat(timespec="seconds"),))
    con.execute("INSERT OR REPLACE INTO meta VALUES ('pxp_event_types', ?)",
                (json.dumps(dict(event_types)),))
    con.commit()
    return summary


def _season_rows(rows_by_team: dict, key_cols: tuple, conflicts: list, sid: int,
                 kind: str) -> dict:
    """Pick each player's full-season line from the per-team feed.

    For a player who appeared for more than one team, the feed returns one row
    per team: the row flagged is_total=1 holds her whole season, and every other
    row holds only her games for that team. Returns
    {player_id: (team_id_of_total_row, total_row, [(team_id, split_row), ...])}.
    """
    by_player = defaultdict(list)
    for tid, rows in rows_by_team.items():
        for r in rows:
            pid = _i(r.get("player_id"))
            if pid:  # skip "Empty Net" / "Totals" rows
                by_player[pid].append((tid, r))
    out = {}
    for pid, rows in by_player.items():
        if len(rows) == 1:
            out[pid] = (rows[0][0], rows[0][1], [])
            continue
        totals = [x for x in rows if str(x[1].get("is_total")) == "1"]
        if len(totals) == 1:
            total = totals[0]
        else:
            sigs = {tuple(x[1].get(c) for c in key_cols) for x in rows}
            if len(sigs) != 1:
                conflicts.append(f"season {sid} {kind} {pid} ({rows[0][1].get('name')}): "
                                 f"{len(rows)} team rows, no season-total flag; used the largest")
            total = max(rows, key=lambda x: _i(x[1].get("games_played"), 0))
        out[pid] = (total[0], total[1], [x for x in rows if x is not total])
    return out


def _upsert_player(con, pid: int, r: dict, position: str | None) -> None:
    con.execute("""INSERT OR REPLACE INTO players VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (
        pid, r.get("first_name"), r.get("last_name"), r.get("name"), position,
        r.get("shoots"), r.get("catches"), r.get("height"), r.get("birthdate"),
        r.get("homeplace") or r.get("hometown"), r.get("player_image")))


def _ingest_game(con, feed: Feed, sid: int, gid: int, home_id: int, away_id: int,
                 event_types: Counter) -> None:
    gs = feed.game_summary(sid, gid, final=True)
    pxp = feed.play_by_play(sid, gid, final=True)

    # --- goalie lines from the official game summary ---
    lines = defaultdict(lambda: defaultdict(int))
    for side, team, opp, is_home in (("home", home_id, away_id, 1),
                                     ("visitor", away_id, home_id, 0)):
        for st in (gs.get("goalies") or {}).get(side, []) or []:
            pid = _i(st.get("player_id"))
            if not pid:
                continue
            L = lines[pid]
            L["team_id"], L["opp_team_id"], L["is_home"] = team, opp, is_home
            if st.get("period_start") == "1st" and _sec(st.get("time_start")) == 0:
                L["started"] = 1
            L["seconds"] += _i(st.get("seconds") or st.get("secs"), 0)
            L["shots_against"] += _i(st.get("shots_against"), 0)
            L["saves"] += _i(st.get("saves"), 0)
            L["goals_against"] += _i(st.get("goals_against"), 0)
            for k_out, k_in in (("win", "win"), ("loss", "loss"), ("ot_loss", "ot_loss"),
                                ("so_loss", "shootout_loss"), ("shutout", "shutout")):
                L[k_out] = max(L[k_out], _i(st.get(k_in), 0))
            L["so_goals"] += _i(st.get("shootout_goals_against"), 0)
            L["so_saves"] += _i(st.get("shootout_saves"), 0)

    # --- skater lines from the official game summary ---
    skater_rows = []
    for key, team, opp, is_home in (("home_team_lineup", home_id, away_id, 1),
                                    ("visitor_team_lineup", away_id, home_id, 0)):
        for p in ((gs.get(key) or {}).get("players") or []):
            pid = _i(p.get("player_id"))
            if not pid:
                continue
            skater_rows.append((
                gid, sid, pid, team, opp, is_home, p.get("position_str"),
                _i(p.get("goals"), 0), _i(p.get("assists"), 0), _i(p.get("plusminus"), 0),
                _i(p.get("pim"), 0), _i(p.get("shots"), 0), _i(p.get("shots_on"), 0),
                _i(p.get("hits"), 0), _i(p.get("shots_blocked_by_player"), 0),
                _i(p.get("faceoff_wins"), 0), _i(p.get("faceoff_attempts"), 0),
                _i(p.get("power_play_goals"), 0), _i(p.get("short_handed_goals"), 0),
                _i(p.get("game_winning_goal"), 0)))
    con.executemany(f"INSERT OR REPLACE INTO skater_games VALUES ({','.join('?' * 20)})",
                    skater_rows)

    # --- play-by-play ---
    goal_events = {}
    pxp_by_goalie = defaultdict(lambda: [0, 0])
    shot_rows = []
    for e in pxp:
        ev = e.get("event")
        event_types[ev] += 1
        if ev == "goal":
            goal_events[_i(e.get("id"))] = e
        elif ev == "penalty":
            sec = _i(e.get("s"))
            pen = e.get("player_penalized_info") or {}
            con.execute("INSERT OR REPLACE INTO penalties VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                gid, sid, _i(e.get("id")), _i(e.get("period_id")), sec, _i(e.get("team_id")),
                _i(pen.get("player_id")) or _i(e.get("player_id")), _f(e.get("minutes")),
                e.get("penalty_class"), e.get("lang_penalty_description"),
                _i(e.get("bench"), 0)))
        elif ev == "shot":
            period = _i(e.get("period_id"))
            sec = _i(e.get("s"))
            if sec is None:
                sec = _sec(e.get("time"))
            goalie = _i(e.get("goalie_id"))
            is_goal = 1 if _i(e.get("quality")) in (5, 6) or e.get("game_goal_id") else 0
            shot_rows.append((
                gid, sid, _i(e.get("id")), period, sec,
                (period - 1) * 1200 + (sec or 0) if period else None,
                _i(e.get("team_id")), _i(e.get("player_id")), goalie, _i(e.get("goalie_team_id")),
                _i(e.get("x_location")), _i(e.get("y_location")),
                _i(e.get("shot_type")), e.get("shot_type_description"),
                _i(e.get("quality")), e.get("shot_quality_description"),
                is_goal, _i(e.get("game_goal_id")), 0))

    # Empty-net goals: the feed still tags the shot with the goalie who was
    # pulled. Detach those shots so no goalie is charged with them.
    en_goals = {gid_ for gid_, e in goal_events.items() if _i(e.get("empty_net"), 0)}
    for i, r in enumerate(shot_rows):
        if r[17] in en_goals:
            shot_rows[i] = r[:8] + (None, None) + r[10:18] + (1,)
    for r in shot_rows:
        if r[8]:
            pxp_by_goalie[r[8]][0] += 1
            pxp_by_goalie[r[8]][1] += r[16]
    con.executemany(f"INSERT OR REPLACE INTO shots VALUES ({','.join('?' * 19)})", shot_rows)

    goalie_for_goal = {r[17]: (r[8], r[9]) for r in shot_rows if r[17]}
    for goal_id, e in goal_events.items():
        sec = _i(e.get("s"))
        if sec is None:
            sec = _sec(e.get("time"))
        gk, gk_team = goalie_for_goal.get(goal_id, (None, None))
        con.execute(f"INSERT OR REPLACE INTO goals VALUES ({','.join('?' * 18)})", (
            gid, sid, goal_id, _i(e.get("period_id")), sec, _i(e.get("team_id")),
            _i(e.get("goal_player_id")), _i(e.get("assist1_player_id")),
            _i(e.get("assist2_player_id")), gk, gk_team,
            _i(e.get("power_play"), 0), _i(e.get("short_handed"), 0),
            _i(e.get("empty_net"), 0), _i(e.get("penalty_shot"), 0),
            _i(e.get("game_winning"), 0), _i(e.get("x_location")), _i(e.get("y_location"))))

    box_total = 0
    for pid, L in lines.items():
        box_total += L["shots_against"]
        p_shots, p_goals = pxp_by_goalie.get(pid, (0, 0))
        con.execute("""INSERT OR REPLACE INTO goalie_games VALUES
            (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
            gid, sid, pid, L["team_id"], L["opp_team_id"], L["is_home"], L["started"],
            L["seconds"], L["shots_against"], L["saves"], L["goals_against"],
            L["win"], L["loss"], L["ot_loss"], L["so_loss"], L["shutout"],
            L["so_goals"] + L["so_saves"], L["so_goals"], p_shots, p_goals))
    pxp_total = sum(1 for r in shot_rows if r[8])
    con.execute("UPDATE games SET pxp_shots=?, box_shots=? WHERE game_id=?",
                (pxp_total, box_total, gid))

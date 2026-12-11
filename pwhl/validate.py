"""Accuracy checks.

Hard errors (anything here means a number on the dashboard could be wrong):
  * Official season totals (what thepwhl.com shows) vs the sum of that
    player's official game box scores - goalies and skaters.
  * Per-team splits for players who changed teams vs their games for each team.
  * Goals/assists/power-play points from play-by-play vs official totals
    (used for primary assists and EV/PP/SH splits).
  * Final scores vs goals in play-by-play.

Coverage notes (not errors): play-by-play shot counts vs box-score shots.
Location-based metrics (xG, danger zones, shot maps) only use games where they
agree, so a difference only shrinks the sample.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

GOALIE_FIELDS = [  # (label, official column, game-log expression)
    ("GP", "games_played", "COUNT(*)"), ("seconds", "seconds", "SUM(seconds)"),
    ("SA", "shots", "SUM(shots_against)"), ("SV", "saves", "SUM(saves)"),
    ("GA", "goals_against", "SUM(goals_against)"), ("W", "wins", "SUM(win)"),
    ("SO", "shutouts", "SUM(shutout)"),
]
SKATER_FIELDS = [
    ("GP", "games_played", "COUNT(*)"), ("G", "goals", "SUM(goals)"),
    ("A", "assists", "SUM(assists)"), ("+/-", "plus_minus", "SUM(plusminus)"),
    ("PIM", "pim", "SUM(pim)"), ("SOG", "shots", "SUM(shots)"), ("hits", "hits", "SUM(hits)"),
    ("blocks", "blocks", "SUM(blocks)"), ("FOW", "fo_wins", "SUM(fo_wins)"),
    ("FOA", "fo_attempts", "SUM(fo_attempts)"), ("PPG", "ppg", "SUM(ppg)"),
    ("SHG", "shg", "SUM(shg)"), ("GWG", "gwg", "SUM(gwg)"),
]


def _compare(con, sid, official, table, fields, name_of, say, max_lines=10) -> int:
    exprs = ", ".join(f"{e} AS f{i}" for i, (_, _, e) in enumerate(fields))
    bad = 0
    for o in official:
        g = con.execute(f"SELECT {exprs} FROM {table} WHERE season_id=? AND player_id=?",
                        (sid, o["player_id"])).fetchone()
        diffs = [f"{lab} official={o[col] or 0} games={g[f'f{i}'] or 0}"
                 for i, (lab, col, _) in enumerate(fields) if (o[col] or 0) != (g[f"f{i}"] or 0)]
        if diffs:
            bad += 1
            if bad <= max_lines:
                say(f"    MISMATCH {name_of(o['player_id'])}: " + "; ".join(diffs))
    extra = con.execute(f"""SELECT DISTINCT player_id FROM {table} WHERE season_id=? AND
                            player_id NOT IN ({','.join('?' * len(official)) or 'NULL'})""",
                        (sid, *[o["player_id"] for o in official])).fetchall()
    for (pid,) in extra:
        bad += 1
        say(f"    MISSING from official table: {name_of(pid)}")
    return bad


def validate(con: sqlite3.Connection, out_path: Path, log=print) -> int:
    lines: list[str] = []
    hard = 0
    say = lines.append
    names = {r[0]: r[1] for r in con.execute("SELECT player_id, name FROM players")}
    name_of = lambda pid: f"{names.get(pid, '?')} ({pid})"

    say("PWHL data validation")
    say("=" * 60)
    meta = dict(con.execute("SELECT k, v FROM meta").fetchall())
    conflicts = json.loads(meta.get("official_conflicts") or "[]")
    for c in conflicts:
        say(f"FEED CONFLICT: {c}")
    hard += len(conflicts)

    for s in con.execute("SELECT season_id, name FROM seasons ORDER BY season_id").fetchall():
        sid = s["season_id"]
        goff = con.execute("SELECT * FROM official_goalie_stats WHERE season_id=?", (sid,)).fetchall()
        soff = con.execute("SELECT * FROM official_skater_stats WHERE season_id=?", (sid,)).fetchall()
        if not goff and not soff:
            continue
        n_games = con.execute("SELECT COUNT(*) FROM games WHERE season_id=? AND final=1",
                              (sid,)).fetchone()[0]
        say(f"\n[{sid}] {s['name']}  ({n_games} final games)")

        b = _compare(con, sid, goff, "goalie_games", GOALIE_FIELDS, name_of, say)
        say(f"  Goalies ({len(goff)}): official totals vs game logs "
            f"{'OK - all match' if not b else f'{b} problem(s)'}")
        hard += b
        b = _compare(con, sid, soff, "skater_games", SKATER_FIELDS, name_of, say)
        say(f"  Skaters ({len(soff)}): official totals vs game logs "
            f"{'OK - all match' if not b else f'{b} problem(s)'}")
        hard += b

        # players who changed teams: each team split vs games for that team
        b = 0
        splits = con.execute("SELECT * FROM official_team_splits WHERE season_id=?", (sid,)).fetchall()
        for sp in splits:
            table = "goalie_games" if sp["kind"] == "goalie" else "skater_games"
            cols = "COUNT(*), 0, 0" if sp["kind"] == "goalie" else "COUNT(*), SUM(goals), SUM(assists)"
            gp, g, a = con.execute(f"SELECT {cols} FROM {table} WHERE season_id=? AND player_id=? "
                                   "AND team_id=?", (sid, sp["player_id"], sp["team_id"])).fetchone()
            if (gp, g or 0, a or 0) != (sp["games_played"], sp["goals"], sp["assists"]):
                b += 1
                say(f"    SPLIT MISMATCH {name_of(sp['player_id'])} team {sp['team_id']}: official "
                    f"{sp['games_played']} GP {sp['goals']} G {sp['assists']} A, games {gp} GP {g} G {a} A")
        if splits:
            say(f"  Team splits for players who changed teams ({len(splits)}): "
                f"{'OK' if not b else f'{b} problem(s)'}")
        hard += b

        # play-by-play scoring vs official (used for primary assists, PP/SH splits)
        b = 0
        for o in soff:
            pid = o["player_id"]
            g, a, ppp, shp = con.execute("""SELECT
                    SUM(scorer_id=?), SUM(assist1_id=? OR assist2_id=?),
                    SUM((scorer_id=? OR assist1_id=? OR assist2_id=?) AND power_play=1),
                    SUM((scorer_id=? OR assist1_id=? OR assist2_id=?) AND short_handed=1)
                    FROM goals WHERE season_id=?""", (pid,) * 9 + (sid,)).fetchone()
            want = (o["goals"], o["assists"], o["ppg"] + o["ppa"], o["shg"] + o["sha"])
            have = (g or 0, a or 0, ppp or 0, shp or 0)
            if want != have:
                b += 1
                if b <= 10:
                    say(f"    PLAY-BY-PLAY {name_of(pid)}: official G/A/PPP/SHP {want}, "
                        f"play-by-play {have}")
        say(f"  Play-by-play goals & assists vs official: {'OK' if not b else f'{b} problem(s)'}")
        hard += b

        bad = con.execute("""SELECT g.game_id, g.home_goals + g.away_goals AS score,
                                    g.shootout, COUNT(x.goal_id) AS pxp_goals
                             FROM games g LEFT JOIN goals x USING(game_id)
                             WHERE g.season_id=? AND g.final=1 GROUP BY g.game_id
                             HAVING score != pxp_goals + (g.shootout > 0)""", (sid,)).fetchall()
        say(f"  Final scores vs play-by-play goals: "
            f"{'OK' if not bad else ', '.join(str(x['game_id']) for x in bad) + ' differ'}")
        hard += len(bad)

        # coverage (informational)
        rows = con.execute("""SELECT gg.game_id, gg.player_id, gg.shots_against, gg.pxp_shots,
                                     gg.goals_against, gg.pxp_goals FROM goalie_games gg
                              WHERE gg.season_id=? AND (gg.shots_against != gg.pxp_shots
                                    OR gg.goals_against != gg.pxp_goals)""", (sid,)).fetchall()
        tot = con.execute("SELECT SUM(shots_against), SUM(pxp_shots) FROM goalie_games "
                          "WHERE season_id=?", (sid,)).fetchone()
        say(f"  Coverage: play-by-play has {tot[1] or 0} of {tot[0] or 0} shots on goal; "
            f"{len(rows)} goalie-game(s) differ and are left out of location-based stats")
        for r in rows[:8]:
            say(f"    game {r['game_id']} {name_of(r['player_id'])}: box {r['shots_against']} SA/"
                f"{r['goals_against']} GA, play-by-play {r['pxp_shots']} SA/{r['pxp_goals']} GA")

    say("\n" + ("RESULT: all official totals reconcile." if not hard
                else f"RESULT: {hard} official-total problem(s) - see above."))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    for l in lines:
        log(l)
    return hard

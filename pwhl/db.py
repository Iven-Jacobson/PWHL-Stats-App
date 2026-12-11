"""SQLite storage. Everything here is rebuilt from the raw cache on each ingest."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = "2"

SCHEMA = """
CREATE TABLE IF NOT EXISTS seasons (
    season_id INTEGER PRIMARY KEY, name TEXT, shortname TEXT,
    playoff INTEGER, career INTEGER, preseason INTEGER,
    start_date TEXT, end_date TEXT
);
CREATE TABLE IF NOT EXISTS teams (
    season_id INTEGER, team_id INTEGER, name TEXT, code TEXT, nickname TEXT,
    logo TEXT, PRIMARY KEY (season_id, team_id)
);
CREATE TABLE IF NOT EXISTS players (
    player_id INTEGER PRIMARY KEY, first_name TEXT, last_name TEXT, name TEXT,
    position TEXT, shoots TEXT, catches TEXT, height TEXT, birthdate TEXT,
    hometown TEXT, image TEXT
);
CREATE TABLE IF NOT EXISTS games (
    game_id INTEGER PRIMARY KEY, season_id INTEGER, game_date TEXT,
    home_team_id INTEGER, away_team_id INTEGER,
    home_goals INTEGER, away_goals INTEGER,
    overtime INTEGER, shootout INTEGER, final INTEGER, status TEXT,
    pxp_shots INTEGER, box_shots INTEGER
);
-- One row per goalie per game (stints summed). Source: official game summary.
CREATE TABLE IF NOT EXISTS goalie_games (
    game_id INTEGER, season_id INTEGER, player_id INTEGER, team_id INTEGER,
    opp_team_id INTEGER, is_home INTEGER, started INTEGER,
    seconds INTEGER, shots_against INTEGER, saves INTEGER, goals_against INTEGER,
    win INTEGER, loss INTEGER, ot_loss INTEGER, so_loss INTEGER, shutout INTEGER,
    so_shots INTEGER, so_goals INTEGER,
    pxp_shots INTEGER, pxp_goals INTEGER,
    PRIMARY KEY (game_id, player_id)
);
-- One row per skater per game. Source: official game summary lineup.
CREATE TABLE IF NOT EXISTS skater_games (
    game_id INTEGER, season_id INTEGER, player_id INTEGER, team_id INTEGER,
    opp_team_id INTEGER, is_home INTEGER, position TEXT,
    goals INTEGER, assists INTEGER, plusminus INTEGER, pim INTEGER,
    shots INTEGER, shots_on INTEGER, hits INTEGER, blocks INTEGER,
    fo_wins INTEGER, fo_attempts INTEGER,
    ppg INTEGER, shg INTEGER, gwg INTEGER,
    PRIMARY KEY (game_id, player_id)
);
-- Every shot on goal from play-by-play (includes the shots that were goals).
CREATE TABLE IF NOT EXISTS shots (
    game_id INTEGER, season_id INTEGER, event_id INTEGER,
    period INTEGER, sec INTEGER, game_sec INTEGER,
    team_id INTEGER, shooter_id INTEGER, goalie_id INTEGER, goalie_team_id INTEGER,
    x INTEGER, y INTEGER, shot_type INTEGER, shot_type_desc TEXT,
    quality INTEGER, quality_desc TEXT, is_goal INTEGER, goal_id INTEGER,
    empty_net INTEGER,
    PRIMARY KEY (game_id, event_id)
);
CREATE TABLE IF NOT EXISTS goals (
    game_id INTEGER, season_id INTEGER, goal_id INTEGER, period INTEGER, sec INTEGER,
    team_id INTEGER, scorer_id INTEGER, assist1_id INTEGER, assist2_id INTEGER,
    goalie_id INTEGER, goalie_team_id INTEGER,
    power_play INTEGER, short_handed INTEGER, empty_net INTEGER, penalty_shot INTEGER,
    game_winning INTEGER, x INTEGER, y INTEGER,
    PRIMARY KEY (game_id, goal_id)
);
CREATE TABLE IF NOT EXISTS penalties (
    game_id INTEGER, season_id INTEGER, event_id INTEGER, period INTEGER, sec INTEGER,
    team_id INTEGER, player_id INTEGER, minutes REAL, penalty_class TEXT,
    description TEXT, bench INTEGER,
    PRIMARY KEY (game_id, event_id)
);
-- Season totals exactly as the league publishes them (thepwhl.com goalie stats).
-- One row per goalie per season (a multi-team goalie's full-season line).
CREATE TABLE IF NOT EXISTS official_goalie_stats (
    season_id INTEGER, team_id INTEGER, player_id INTEGER,
    games_played INTEGER, seconds INTEGER, minutes TEXT,
    shots INTEGER, saves INTEGER, goals_against INTEGER, save_pct REAL, gaa REAL,
    shutouts INTEGER, wins INTEGER, losses INTEGER, ot_losses INTEGER, so_losses INTEGER,
    so_attempts INTEGER, so_goals_against INTEGER, so_saves INTEGER,
    empty_net_ga INTEGER, rookie INTEGER, jersey TEXT,
    PRIMARY KEY (season_id, player_id)
);
-- Season totals as published for skaters. One row per skater per season.
CREATE TABLE IF NOT EXISTS official_skater_stats (
    season_id INTEGER, player_id INTEGER, team_id INTEGER, position TEXT,
    rookie INTEGER, jersey TEXT,
    games_played INTEGER, goals INTEGER, assists INTEGER, points INTEGER,
    plus_minus INTEGER, pim INTEGER, shots INTEGER, shooting_pct REAL,
    ppg INTEGER, ppa INTEGER, shg INTEGER, sha INTEGER, gwg INTEGER, otg INTEGER,
    eng INTEGER, first_goals INTEGER, insurance_goals INTEGER, unassisted_goals INTEGER,
    hits INTEGER, blocks INTEGER, fo_wins INTEGER, fo_attempts INTEGER,
    toi_seconds INTEGER, so_goals INTEGER, so_attempts INTEGER, so_winning_goals INTEGER,
    minor_pen INTEGER, major_pen INTEGER,
    PRIMARY KEY (season_id, player_id)
);
-- Per-team splits for players who played for more than one team in a season.
CREATE TABLE IF NOT EXISTS official_team_splits (
    season_id INTEGER, player_id INTEGER, team_id INTEGER, kind TEXT,
    games_played INTEGER, goals INTEGER, assists INTEGER, points INTEGER,
    PRIMARY KEY (season_id, player_id, team_id, kind)
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


def connect(path: Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    row = con.execute("SELECT v FROM meta WHERE k='schema_version'").fetchone()
    if not row or row[0] != SCHEMA_VERSION:
        # Derived data only: safe to drop and rebuild from data/raw.
        for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            con.execute(f"DROP TABLE IF EXISTS {name}")
        con.executescript(SCHEMA)
        con.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
        con.commit()
    con.executescript(SCHEMA)
    return con

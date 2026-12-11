"""Command line: python -m pwhl <command>

  update   [--season ID ...]   download new games and rebuild the database
  validate                     reconcile game-by-game data with official totals
  report                       build the dashboard (output/dashboard.html) + CSVs
  all                          update, validate, report
  seasons                      list season IDs
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "output"


def main(argv=None) -> int:
    from . import db
    from .api import Feed

    p = argparse.ArgumentParser(prog="python -m pwhl", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["update", "validate", "report", "all", "seasons"])
    p.add_argument("--season", type=int, action="append", help="limit update to season id(s)")
    a = p.parse_args(argv)

    con = db.connect(DATA / "pwhl.sqlite")
    feed = Feed(DATA / "raw")
    rc = 0

    if a.command == "seasons":
        for s in feed.seasons():
            print(f"{s['season_id']:>3}  {s['season_name']}")
        return 0

    if a.command in ("update", "all"):
        from .ingest import ingest
        res = ingest(con, feed, a.season)
        print(f"Updated {res['seasons']} season(s), {res['games']} final game(s).")

    if a.command in ("validate", "all"):
        from .validate import validate
        problems = validate(con, OUT / "validation_report.txt")
        rc = 1 if problems else 0

    if a.command in ("report", "all"):
        from .report import build
        path = build(con, OUT)
        print(f"Dashboard: {path}")

    return rc


if __name__ == "__main__":
    sys.exit(main())

# PWHL Stats (goalies + skaters)

A personal tool that pulls PWHL stats from the league's official stats feed,
checks them for accuracy, adds analysis, and builds a dashboard for making
content. Use the **Goalies / Skaters** switch at the top of the dashboard.

## Quick start

Requires Python 3.10+ only. There is nothing to install.

```powershell
cd "C:\Claude Code\pwhl-goalies"
python -m pwhl all
```

Then open `output\dashboard.html` in your browser.

`all` downloads any new games, runs the accuracy checks, and rebuilds the
dashboard. Run it after each game night, or let the nightly GitHub job
(`.github/workflows/nightly.yml`) do it. Completed games are cached, so later
runs take seconds.

| Command | What it does |
|---|---|
| `python -m pwhl update` | Download new games and rebuild the database |
| `python -m pwhl update --season 11` | Update just one season (IDs from `python -m pwhl seasons`) |
| `python -m pwhl validate` | Run the accuracy checks; writes `output\validation_report.txt` |
| `python -m pwhl report` | Rebuild the dashboard and CSVs |

## Where the data comes from

thepwhl.com gets its stats from **HockeyTech (LeagueStat)**, the league's
official stats provider. This tool reads the same feed with the public
read-only key that the league's site uses. It is not a scraped copy, and it
matches thepwhl.com exactly. The feed is undocumented, so the league could
change it.

## How accuracy is protected

1. **Official numbers stay official.** Season totals (GP, G, A, PTS, +/-, PIM,
   SOG, PPG/PPA, SHG/SHA, GWG, hits, blocks, faceoffs, TOI, and every goalie
   stat) are the league's own figures.
2. **Totals are reconciled game by game.** `validate` sums every official box
   score for every goalie and skater and compares the result with the league's
   season totals. Any difference is an error, and the dashboard shows a red
   badge.
3. **Players who changed teams are handled correctly.** The feed lists a traded
   player's *whole season* under one team and her games for the other team
   separately. The tool uses the season-total row and checks each team split
   against her games for that team.
4. **Play-by-play is checked too.** Goals, assists and power-play/shorthanded
   points from the play-by-play must match the official totals for every
   player. That data powers primary assists, even-strength points and points
   by period.
5. **Location stats only use clean games.** xG, ixG, GSAx, danger zones and
   shot maps use only the games where play-by-play shots match the box score.
   Empty-net shots are never charged to a goalie.
6. **Numbers are rounded the league's way.** The tool rounds once, half up,
   and truncates ice time to the second, so a figure like 15.9% or 17:49 shows
   exactly as it does on thepwhl.com.
7. **Raw data is kept.** Every response is saved under `data\raw\`.

Ice time (TOI) is published by the league but can't be cross-checked against
box scores. It is missing for the 2024 preseason.

## What the analysis includes

**Skaters**
- Leaderboard: official stats plus P/GP, primary points (goals + first
  assists), even-strength points, P/60, ixG (individual expected goals), GAx
  (goals above expected), FO% and longest point streak. Filter by position,
  rookies and minimum GP.
- Profile: ranks, shot map, cumulative points chart, scoring breakdown (EV/PP/SH,
  by period, first/second assists, multi-point games, hat tricks, streaks),
  shooting (ixG, high-danger shots, rebound goals, by shot type),
  physical/faceoffs, and the game log.
- Post ideas: leader lines (ties shown as shared leads), active point streaks,
  hat tricks, and the biggest single games.

**Goalies**: quality starts, GSAx, high-danger SV%, shot maps, rolling SV%,
splits and game logs.

**Date ranges**: the **Dates** control (Last 7 / 14 / 30 days, or a custom
range) rebuilds every leaderboard, profile and post idea from the games in that
range, for any season or the career views. "Last N days" ends on the season's
latest game. Choosing a whole season's dates reproduces the season numbers
exactly. Stats the league publishes only as season totals (ice time, P/60,
shootouts, OT/empty-net/first goals, shot-type and period splits) show "–" or
"season view only" in a range.

**CSV exports** in `output\csv\` (also linked from the dashboard's Data & methods tab).

### Notes on the calculated stats

- **xG model**: a logistic regression fitted on every PWHL shot on goal, using
  distance, angle, rebound and shot type. League-wide, total ixG matches
  actual goals closely. The sample is still small, so treat GSAx and GAx as
  strong indicators rather than gospel.
- **Shot coordinates** come from in-arena scorers and can be imprecise.
- **"Leads the league" lines** follow the dashboard filters. Check them before
  posting.

## Files

```
pwhl/api.py        feed client + raw cache
pwhl/ingest.py     seasons, schedules, box scores, play-by-play -> SQLite
pwhl/validate.py   accuracy checks
pwhl/xg.py         shot geometry + expected-goals model
pwhl/analysis.py   goalie profiles + dataset assembly
pwhl/skaters.py    skater profiles
pwhl/report.py     dashboard + CSVs
data/              database + raw league responses (not committed)
output/            dashboard.html, validation_report.txt, csv/
```

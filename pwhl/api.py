"""Client for the HockeyTech (LeagueStat) feed that powers thepwhl.com.

This is the same backend the official PWHL site reads its stats from. The key
below is the public, read-only key embedded in the league's own web pages.
The feed is undocumented, so we cache aggressively and keep requests polite.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE_URL = "https://lscluster.hockeytech.com/feed/index.php"
PUBLIC_KEY = "694cfeed58c932ee"
CLIENT_CODE = "pwhl"
USER_AGENT = "pwhl-goalie-stats/1.0 (personal stats tool)"

_MIN_INTERVAL = 0.25  # seconds between requests
_last_request = 0.0


class FeedError(RuntimeError):
    pass


def _get(params: dict) -> dict:
    global _last_request
    q = {"key": PUBLIC_KEY, "client_code": CLIENT_CODE, "fmt": "json", **params}
    url = f"{BASE_URL}?{urllib.parse.urlencode(q)}"
    last_err: Exception | None = None
    for attempt in range(4):
        wait = _MIN_INTERVAL - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as resp:
                text = resp.read().decode("utf-8")
            text = text.strip()
            # Some HockeyTech views wrap JSON in parentheses (JSONP style).
            if text.startswith("(") and text.endswith(")"):
                text = text[1:-1]
            return json.loads(text)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last_err = e
            time.sleep(1.5 * (attempt + 1))
    raise FeedError(f"Request failed after retries: {params} ({last_err})")


class Feed:
    """Feed access with an on-disk cache of raw responses.

    Raw JSON is kept so every derived number can be traced back to exactly
    what the league published. Data for completed games is cached forever;
    season-level views are always refetched.
    """

    def __init__(self, cache_dir: Path):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _cached(self, name: str, params: dict, use_cache: bool) -> dict:
        path = self.cache_dir / name
        if use_cache and path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        data = _get(params)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return data

    # --- season level (refreshed unless the season is long finished) ---
    def seasons(self) -> list[dict]:
        d = self._cached("seasons.json", {"feed": "modulekit", "view": "seasons"}, False)
        return d["SiteKit"]["Seasons"]

    def teams(self, season_id: int, use_cache: bool = False) -> list[dict]:
        d = self._cached(f"s{season_id}/teams.json",
                         {"feed": "modulekit", "view": "teamsbyseason", "season_id": season_id}, use_cache)
        return d["SiteKit"]["Teamsbyseason"]

    def schedule(self, season_id: int, use_cache: bool = False) -> list[dict]:
        d = self._cached(f"s{season_id}/schedule.json",
                         {"feed": "modulekit", "view": "schedule", "season_id": season_id}, use_cache)
        return d["SiteKit"]["Schedule"]

    def team_goalies(self, season_id: int, team_id: int, qualified: str = "all",
                     use_cache: bool = False) -> list[dict]:
        d = self._cached(f"s{season_id}/goalies_t{team_id}_{qualified}.json",
                         {"feed": "modulekit", "view": "statviewtype", "type": "goalies",
                          "season_id": season_id, "team_id": team_id, "league_id": 1,
                          "qualified": qualified, "limit": 500}, use_cache)
        return d["SiteKit"].get("Statviewtype", []) or []

    def team_skaters(self, season_id: int, team_id: int, use_cache: bool = False) -> list[dict]:
        d = self._cached(f"s{season_id}/skaters_t{team_id}.json",
                         {"feed": "modulekit", "view": "statviewtype", "type": "skaters",
                          "season_id": season_id, "team_id": team_id, "league_id": 1,
                          "qualified": "all", "limit": 500}, use_cache)
        return d["SiteKit"].get("Statviewtype", []) or []

    # --- game level (cached once the game is final) ---
    def game_summary(self, season_id: int, game_id: int, final: bool) -> dict:
        d = self._cached(f"s{season_id}/games/{game_id}_summary.json",
                         {"feed": "gc", "tab": "gamesummary", "game_id": game_id}, final)
        return d["GC"]["Gamesummary"]

    def play_by_play(self, season_id: int, game_id: int, final: bool) -> list[dict]:
        d = self._cached(f"s{season_id}/games/{game_id}_pxp.json",
                         {"feed": "gc", "tab": "pxpverbose", "game_id": game_id}, final)
        return d["GC"].get("Pxpverbose", []) or []

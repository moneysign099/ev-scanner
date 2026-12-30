"""Grade PrizePicks picks from ESPN's public box scores (free, no key).

A pick wins when the player's stat finishes on its side of the line. A player
who did not play, or isn't in the box score, is graded void, as PrizePicks
removes such picks from a slip. Only finished games are graded.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from .store import Store

log = logging.getLogger(__name__)

ESPN = "https://site.api.espn.com/apis/site/v2/sports"
LEAGUE = {"nba": "basketball/nba", "nfl": "football/nfl"}
EASTERN = ZoneInfo("America/New_York")      # ESPN's scoreboard dates

# market -> (box score category or None for NBA, column label(s) summed)
NBA_COLS = {
    "player_points": ["PTS"], "player_rebounds": ["REB"], "player_assists": ["AST"],
    "player_threes": ["3PT"], "player_points_rebounds_assists": ["PTS", "REB", "AST"],
}
NFL_COLS = {
    "player_pass_yds": ("passing", "YDS"), "player_rush_yds": ("rushing", "YDS"),
    "player_reception_yds": ("receiving", "YDS"), "player_receptions": ("receiving", "REC"),
}
GAME_LENGTH = timedelta(hours=3)


def norm_name(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z ]", "", s)
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", s)
    return " ".join(s.split())


def _num(v: str) -> float | None:
    """'25' -> 25, '3-7' (made-attempted) -> 3, '--' -> None."""
    if v is None:
        return None
    m = re.match(r"^-?\d+(\.\d+)?", str(v).strip())
    return float(m.group(0)) if m else None


def player_stats(summary: dict, sport: str) -> dict[str, dict[str, float] | None]:
    """{normalized name: {market: value}} from an ESPN summary; None = did not play."""
    out: dict[str, dict[str, float] | None] = {}
    for team in (summary.get("boxscore") or {}).get("players", []):
        for block in team.get("statistics", []):
            labels = block.get("labels") or []
            category = (block.get("name") or "").lower()
            for a in block.get("athletes", []):
                name = norm_name((a.get("athlete") or {}).get("displayName", ""))
                if not name:
                    continue
                stats = a.get("stats") or []
                if a.get("didNotPlay") or not stats:
                    out.setdefault(name, None)
                    continue
                row = dict(zip(labels, stats))
                vals = out.get(name) or {}
                if sport == "nba":
                    for market, cols in NBA_COLS.items():
                        nums = [_num(row.get(c)) for c in cols]
                        if all(n is not None for n in nums):
                            vals[market] = sum(nums)
                else:
                    for market, (cat, col) in NFL_COLS.items():
                        if cat == category and _num(row.get(col)) is not None:
                            vals[market] = _num(row.get(col))
                out[name] = vals
    return out


class Espn:
    def __init__(self, session: requests.Session | None = None, timeout: float = 20):
        self.session = session or requests.Session()
        self.timeout = timeout

    def _get(self, path: str, **params) -> dict:
        r = self.session.get(f"{ESPN}/{path}", params=params, timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def find_game(self, sport: str, home: str, away: str, start: datetime) -> str | None:
        """ESPN event id for a game, matched by team names on its date."""
        day = start.astimezone(EASTERN).date()
        for d in (day, day - timedelta(days=1), day + timedelta(days=1)):
            board = self._get(f"{LEAGUE[sport]}/scoreboard", dates=d.strftime("%Y%m%d"))
            for ev in board.get("events", []):
                names = {c.get("team", {}).get("displayName", "")
                         for comp in ev.get("competitions", []) for c in comp.get("competitors", [])}
                if home in names and away in names:
                    return ev.get("id")
        return None

    def summary(self, sport: str, event_id: str) -> dict:
        return self._get(f"{LEAGUE[sport]}/summary", event=event_id)


def finished(summary: dict) -> bool:
    for comp in (summary.get("header") or {}).get("competitions", []):
        if ((comp.get("status") or {}).get("type") or {}).get("completed"):
            return True
    return False


def grade(line: float, side: str, value: float | None) -> str:
    if value is None:
        return "void"
    if value == line:
        return "void"                         # push: PrizePicks drops the pick
    over = value > line
    return "won" if over == (side == "Over") else "lost"


def settle_pp(store: Store, espn: Espn | None = None, now: datetime | None = None) -> int:
    """Grade every finished PrizePicks pick. Returns how many were graded."""
    now = now or datetime.now(timezone.utc)
    espn = espn or Espn()
    rows = store.unsettled_pp(now - GAME_LENGTH)
    games: dict[str, list] = {}
    for r in rows:
        games.setdefault(r["event_id"], []).append(r)
    done = 0
    for picks in games.values():
        g = picks[0]
        if g["sport"] not in LEAGUE:
            continue
        try:
            eid = espn.find_game(g["sport"], g["home_team"], g["away_team"], g["commence_time"])
            if not eid:
                log.info("espn: no game for %s @ %s", g["away_team"], g["home_team"])
                continue
            summary = espn.summary(g["sport"], eid)
        except Exception as exc:
            log.warning("espn %s @ %s: %s", g["away_team"], g["home_team"], exc)
            continue
        if not finished(summary):
            continue
        stats = player_stats(summary, g["sport"])
        for p in picks:
            player, side = p["outcome"].rsplit(" ", 1)
            vals = stats.get(norm_name(player))
            # an NFL player who played but had no catches or carries isn't in that
            # table: that's a 0, as PrizePicks grades it
            value = None if vals is None else vals.get(p["market"], 0.0 if g["sport"] == "nfl" else None)
            result = grade(p["point"], side, value)
            store.settle_edge(p["edge_key"], result, {"won": 1.0, "lost": -1.0}.get(result, 0.0), now)
            done += 1
    store.commit()
    return done

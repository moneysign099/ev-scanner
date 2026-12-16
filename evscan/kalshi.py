"""Read-only client for Kalshi's public market data (no API key needed).

Docs: https://docs.kalshi.com/api-reference/market/get-markets
Game-winner markets come as one event per game with one binary market per
team: YES on a team's market pays $1 if that team wins.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

import requests

log = logging.getLogger(__name__)

BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"

# Short sport names -> Kalshi series tickers for single-game winner markets.
# Not every series is confirmed; `python -m evscan kalshi-series` lists the
# live sports series so this table can be corrected.
GAME_SERIES = {
    "nfl": "KXNFLGAME",
    "ncaaf": "KXNCAAFGAME",
    "nba": "KXNBAGAME",
    "ncaab": "KXNCAAMBGAME",
    "wnba": "KXWNBAGAME",
    "mlb": "KXMLBGAME",
    "nhl": "KXNHLGAME",
}


def _dollars(value) -> float | None:
    if value in (None, ""):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if 0 < v < 1 else None


def _count(value) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@dataclass(frozen=True)
class KalshiMarket:
    ticker: str
    label: str                  # team this market's YES pays on, from yes_sub_title
    yes_ask: float | None       # dollars
    yes_ask_size: float | None
    no_ask: float | None
    yes_bid: float | None
    updated: datetime | None


@dataclass(frozen=True)
class KalshiGame:
    event_ticker: str
    sport: str
    start_time: datetime | None   # best guess at game time
    markets: tuple[KalshiMarket, ...]


def parse_market(m: dict) -> KalshiMarket:
    return KalshiMarket(
        ticker=m["ticker"],
        label=(m.get("yes_sub_title") or m.get("title") or "").strip(),
        yes_ask=_dollars(m.get("yes_ask_dollars")),
        yes_ask_size=_count(m.get("yes_ask_size_fp")),
        no_ask=_dollars(m.get("no_ask_dollars")),
        yes_bid=_dollars(m.get("yes_bid_dollars")),
        updated=_time(m.get("updated_time")),
    )


def group_games(markets: list[dict], sport: str) -> list[KalshiGame]:
    """Group raw market dicts into games (by event_ticker). Keeps only events
    with exactly two team markets, which is the shape of a game-winner event."""
    by_event: dict[str, list[dict]] = {}
    for m in markets:
        by_event.setdefault(m["event_ticker"], []).append(m)
    games = []
    for event_ticker, ms in by_event.items():
        if len(ms) != 2:
            log.debug("skip %s: %d markets", event_ticker, len(ms))
            continue
        first = ms[0]
        start = _time(first.get("occurrence_datetime")) or _time(first.get("expected_expiration_time"))
        games.append(KalshiGame(event_ticker, sport, start, tuple(parse_market(m) for m in ms)))
    return games


class KalshiClient:
    def __init__(self, session: requests.Session | None = None, base_url: str = BASE_URL,
                 timeout: float = 20):
        self.session = session or requests.Session()
        self.base_url = base_url
        self.timeout = timeout
        self.last_markets: list[dict] | None = None

    def _get(self, path: str, params: dict) -> dict:
        resp = self.session.get(f"{self.base_url}{path}", params=params, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def get_markets(self, series_ticker: str, status: str = "open") -> list[dict]:
        out, cursor = [], None
        while True:
            params = {"series_ticker": series_ticker, "status": status, "limit": 1000}
            if cursor:
                params["cursor"] = cursor
            data = self._get("/markets", params)
            out.extend(data.get("markets", []))
            cursor = data.get("cursor")
            if not cursor or not data.get("markets"):
                return out

    def get_market(self, ticker: str) -> dict:
        return self._get(f"/markets/{ticker}", {}).get("market", {})

    def get_games(self, sport: str) -> list[KalshiGame]:
        series = GAME_SERIES.get(sport, sport)
        markets = self.get_markets(series)
        self.last_markets = markets
        games = group_games(markets, sport)
        log.info("kalshi %s: %d markets, %d games", series, len(markets), len(games))
        return games

    def get_rungs(self, sport: str):
        """All open ladder rungs (spreads, totals, props) for a sport."""
        from .ladders import LADDER_SERIES, parse_rungs
        cfg = LADDER_SERIES.get(sport, {})
        series = [cfg.get("spread"), cfg.get("total"), *cfg.get("props", {})]
        rungs = []
        for s in filter(None, series):
            try:
                rungs += parse_rungs(self.get_markets(s), sport, s)
            except Exception as exc:
                log.warning("kalshi %s skipped: %s", s, exc)
        return rungs

    def list_sports_series(self) -> list[dict]:
        data = self._get("/series", {"category": "Sports"})
        return data.get("series", [])

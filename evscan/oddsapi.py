"""Client for The Odds API v4 (https://the-odds-api.com/liveapi/guides/v4/).

Each /odds call costs (number of markets) x (number of regions) credits.
"""
from __future__ import annotations

import logging
from datetime import datetime

import requests

from .models import Event, Quote

log = logging.getLogger(__name__)

BASE_URL = "https://api.the-odds-api.com/v4"

# Short names used on the command line -> Odds API sport keys
SPORTS = {
    "nfl": "americanfootball_nfl",
    "ncaaf": "americanfootball_ncaaf",
    "nba": "basketball_nba",
    "ncaab": "basketball_ncaab",
    "wnba": "basketball_wnba",
    "mlb": "baseball_mlb",
    "nhl": "icehockey_nhl",
}


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def parse_events(payload: list[dict], sport: str) -> list[Event]:
    """Turn an /odds response into Events with one Quote per outcome price."""
    events = []
    for ev in payload:
        commence = parse_time(ev["commence_time"])
        quotes = []
        for bm in ev.get("bookmakers", []):
            for mk in bm.get("markets", []):
                updated = parse_time(mk.get("last_update") or bm.get("last_update"))
                for oc in mk.get("outcomes", []):
                    price = oc.get("price")
                    if not price or price <= 1:
                        continue
                    quotes.append(Quote(
                        event_id=ev["id"], sport=sport, commence_time=commence,
                        home_team=ev["home_team"], away_team=ev["away_team"],
                        book=bm["key"], market=mk["key"], outcome=oc["name"],
                        point=oc.get("point"), decimal=float(price), last_update=updated,
                        player=oc.get("description"),
                    ))
        events.append(Event(ev["id"], sport, commence, ev["home_team"], ev["away_team"], quotes))
    return events


class OddsApiClient:
    def __init__(self, api_key: str, session: requests.Session | None = None, timeout: float = 20):
        if not api_key:
            raise ValueError("ODDS_API_KEY is not set")
        self.api_key = api_key
        self.session = session or requests.Session()
        self.timeout = timeout
        self.requests_remaining: str | None = None
        self.requests_used: str | None = None
        self.last_payload: list[dict] | None = None

    def get_event_times(self, sport: str) -> list[datetime]:
        """Start times of upcoming games. The /events endpoint costs no credits."""
        sport_key = SPORTS.get(sport, sport)
        resp = self.session.get(f"{BASE_URL}/sports/{sport_key}/events",
                                params={"apiKey": self.api_key, "dateFormat": "iso"},
                                timeout=self.timeout)
        self._track(resp)
        resp.raise_for_status()
        return [parse_time(e["commence_time"]) for e in resp.json()]

    def get_event_odds(self, sport: str, event: Event, markets: list[str],
                       bookmakers: list[str]) -> list[Quote]:
        """Player props for one game. Costs one credit per market returned
        (ten named books bill as one region)."""
        sport_key = SPORTS.get(sport, sport)
        resp = self.session.get(
            f"{BASE_URL}/sports/{sport_key}/events/{event.event_id}/odds",
            params={"apiKey": self.api_key, "markets": ",".join(markets), "oddsFormat": "decimal",
                    "dateFormat": "iso", "bookmakers": ",".join(bookmakers)},
            timeout=self.timeout)
        self._track(resp)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        payload = resp.json()
        payload.setdefault("home_team", event.home_team)
        payload.setdefault("away_team", event.away_team)
        payload.setdefault("commence_time", event.commence_time.isoformat())
        return parse_events([payload], sport)[0].quotes

    def _track(self, resp):
        self.requests_remaining = resp.headers.get("x-requests-remaining", self.requests_remaining)
        self.requests_used = resp.headers.get("x-requests-used", self.requests_used)
        if resp.status_code == 401:
            raise RuntimeError("The Odds API rejected the key (401). Check ODDS_API_KEY.")
        if resp.status_code == 429:
            raise RuntimeError("The Odds API quota or rate limit hit (429).")

    def get_odds(self, sport: str, regions=("us", "eu"), markets=("h2h", "spreads", "totals"),
                 bookmakers: list[str] | None = None) -> list[Event]:
        sport_key = SPORTS.get(sport, sport)
        params = {
            "apiKey": self.api_key,
            "markets": ",".join(markets),
            "oddsFormat": "decimal",
            "dateFormat": "iso",
        }
        # bookmakers overrides regions and is billed per 10 books instead of per region
        if bookmakers:
            params["bookmakers"] = ",".join(bookmakers)
        else:
            params["regions"] = ",".join(regions)
        resp = self.session.get(f"{BASE_URL}/sports/{sport_key}/odds", params=params,
                                timeout=self.timeout)
        self._track(resp)
        resp.raise_for_status()
        log.info("odds api %s: %d events, %s credits left", sport_key, len(resp.json()),
                 self.requests_remaining)
        self.last_payload = resp.json()
        return parse_events(self.last_payload, sport)

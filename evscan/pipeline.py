"""One full Kalshi scan: fetch, match, price every Kalshi contract, find edges.

Credits are only spent on The Odds API: 3 per sport for game lines, and one per
prop market per game for player props (only for the games chosen).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .kalshi import KalshiClient, KalshiGame
from .ladders import PROP_PRIORITY, Rung, price_rungs
from .match import attach_kalshi, match_games
from .models import Edge, Event
from .oddsapi import OddsApiClient
from .scan import DEFAULT_FETCH, FairLine, ScanConfig, find_edges, find_ladder_edges

log = logging.getLogger(__name__)

CREDITS_PER_SPORT = 3

# Sports the app scans (Andrew, 2026-12-25: NBA and NFL only). Others still work
# from the command line with --sports.
SCAN_SPORTS = ("nba", "nfl")

# "Today" for a whole-day scan is Andrew's calendar day.
DAY_TZ = ZoneInfo("America/Los_Angeles")


def end_of_day(now: datetime, days_ahead: int = 0) -> datetime:
    """Midnight at the end of today (or a later day) in DAY_TZ."""
    day = now.astimezone(DAY_TZ).date() + timedelta(days=days_ahead + 1)
    return datetime.combine(day, time(0), DAY_TZ)


@dataclass
class ScanRequest:
    sports: list[str] = field(default_factory=lambda: list(SCAN_SPORTS))
    horizon: timedelta = timedelta(hours=36)   # only games starting within this
    props_games: int = 0                       # how many upcoming games get props
    props_markets: int = 1                     # prop markets per game, by PROP_PRIORITY


@dataclass
class ScanResult:
    events: list[Event]
    edges: list[Edge]
    fair: list[FairLine]
    kalshi_games: int
    matched: int
    rungs: int
    priced: int
    props_games: list[str]
    best: list[Edge]          # strongest bets below min_edge, best first (not alerted)
    credits_used: int
    credits_left: int | None
    sports: list[str]


def games_in_window(odds: OddsApiClient, req: ScanRequest, now: datetime) -> dict[str, int]:
    """Games per sport starting inside the horizon. Uses the free /events endpoint."""
    return {sport: sum(now < t <= now + req.horizon for t in odds.get_event_times(sport))
            for sport in req.sports}


def active_sports(odds: OddsApiClient, req: ScanRequest, now: datetime) -> list[str]:
    """Sports with a game inside the horizon. Uses the free /events endpoint."""
    return [s for s, n in games_in_window(odds, req, now).items() if n]


def estimate_cost(n_sports: int, req: ScanRequest, n_games: int | None = None) -> int:
    """Credits a scan needs: game lines per sport plus props per game. With the
    number of games known, props are only counted for games that exist."""
    props_games = req.props_games if n_games is None else min(req.props_games, n_games)
    return CREDITS_PER_SPORT * n_sports + props_games * req.props_markets


def _suffix_map(games: list[KalshiGame], events: list[Event]) -> dict[str, Event]:
    by_id = {e.event_id: e for e in events}
    out = {}
    for event_id, (game, _) in match_games(games, events).items():
        out[game.event_ticker.split("-", 1)[1]] = by_id[event_id]
    return out


def run_scan(odds: OddsApiClient, kalshi: KalshiClient, cfg: ScanConfig, req: ScanRequest,
             now: datetime | None = None, sports: list[str] | None = None) -> ScanResult:
    now = now or datetime.now(timezone.utc)
    sports = sports if sports is not None else active_sports(odds, req, now)
    before = int(odds.requests_used) if odds.requests_used else None
    events: list[Event] = []
    games: list[KalshiGame] = []
    rungs: list[Rung] = []
    for sport in sports:
        events += [e for e in odds.get_odds(sport, bookmakers=DEFAULT_FETCH)
                   if now < e.commence_time <= now + req.horizon]
        games += kalshi.get_games(sport)
        rungs += kalshi.get_rungs(sport)

    matched = attach_kalshi(events, games)
    suffix_to_event = _suffix_map(games, events)

    # Player props: the soonest games that Kalshi lists props for.
    props_for: list[str] = []
    if req.props_games > 0:
        markets_by_suffix: dict[str, set[str]] = {}
        for r in rungs:
            if r.kind == "prop" and r.suffix in suffix_to_event:
                markets_by_suffix.setdefault(r.suffix, set()).add(r.odds_market)
        upcoming = sorted(markets_by_suffix, key=lambda s: suffix_to_event[s].commence_time)
        for suffix in upcoming[:req.props_games]:
            ev = suffix_to_event[suffix]
            wanted = [m for m in PROP_PRIORITY if m in markets_by_suffix[suffix]][:req.props_markets]
            if not wanted:
                continue
            try:
                ev.quotes.extend(odds.get_event_odds(ev.sport, ev, wanted, DEFAULT_FETCH))
                props_for.append(f"{ev.away_team} @ {ev.home_team}")
            except Exception as exc:
                log.warning("props for %s skipped: %s", suffix, exc)

    fair: list[FairLine] = []
    edges = find_edges(events, cfg, now=now, fair_out=fair)          # Kalshi game winners
    priced = price_rungs(rungs, suffix_to_event, cfg.devig, allow_consensus=cfg.allow_consensus,
                         now=now, max_quote_age=cfg.max_quote_age)
    edges += find_ladder_edges(priced, cfg, now=now, fair_out=fair)  # spreads, totals, props
    edges.sort(key=lambda e: e.ev, reverse=True)
    best = best_of_rest(events, priced, cfg, edges, now)

    after = int(odds.requests_used) if odds.requests_used else None
    used = after - before if (after is not None and before is not None) else estimate_cost(
        len(sports), ScanRequest(props_games=len(props_for), props_markets=req.props_markets))
    left = int(odds.requests_remaining) if odds.requests_remaining else None
    return ScanResult(events, edges, fair, len(games), matched, len(rungs), len(priced),
                      props_for, best, used, left, sports)


def best_of_rest(events: list[Event], priced, cfg: ScanConfig, edges: list[Edge],
                 now: datetime) -> list[Edge]:
    """The best-priced Kalshi bets that missed min_edge, one side per contract,
    so the app can still show the model's strongest picks when nothing clears
    the bar. EV can be negative."""
    if cfg.best_of_rest <= 0:
        return []
    loose = replace(cfg, min_edge=-1.0)
    found = find_edges(events, loose, now=now) + find_ladder_edges(priced, loose, now=now)
    taken = {e.quote.kalshi_ticker for e in edges}
    best: dict[str, Edge] = {}
    for e in sorted(found, key=lambda e: e.ev, reverse=True):
        t = e.quote.kalshi_ticker
        if e.ev < cfg.min_edge and t and t not in taken and t not in best:
            best[t] = e
    return list(best.values())[:cfg.best_of_rest]

"""One polling cycle: decide whether to spend credits, scan, store, settle CLV.

Meant to be run on a schedule (GitHub Actions cron, a cron job, or `--loop`).
Each cycle is cheap to skip, so the schedule can be frequent; the budget check
decides how often credits are actually spent.
"""
from __future__ import annotations

import calendar
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .kalshi import KalshiClient
from .match import attach_kalshi
from .models import Edge
from .oddsapi import OddsApiClient
from .scan import DEFAULT_FETCH, FairLine, ScanConfig, find_edges
from .store import Store, edge_key

log = logging.getLogger(__name__)

CREDITS_PER_SPORT = 3          # 3 markets, 10 named books = 1 region


@dataclass
class PollConfig:
    sports: list[str] = field(default_factory=lambda: ["nba", "nfl", "nhl"])
    horizon: timedelta = timedelta(hours=36)   # only scan sports with games starting this soon
    min_interval: timedelta = timedelta(minutes=5)
    reserve_credits: int = 20                  # never spend below this
    use_kalshi: bool = True
    send_push: bool = True


@dataclass
class PollResult:
    status: str                 # ok or skipped
    note: str = ""
    edges: list[Edge] = field(default_factory=list)
    new_edges: list[Edge] = field(default_factory=list)


def seconds_left_in_month(now: datetime) -> float:
    last_day = calendar.monthrange(now.year, now.month)[1]
    end = datetime(now.year, now.month, last_day, 23, 59, 59, tzinfo=timezone.utc)
    return max((end - now).total_seconds(), 3600)


def budget_interval(credits_left: int, cost: int, now: datetime, cfg: PollConfig) -> timedelta:
    """Spacing between paid scans that spreads the remaining credits over the
    rest of the month. The Odds API resets on the billing date, which this
    approximates with the calendar month."""
    usable = credits_left - cfg.reserve_credits
    if usable < cost:
        return timedelta.max
    runs_left = usable // cost
    return max(cfg.min_interval, timedelta(seconds=seconds_left_in_month(now) / runs_left))


def poll_once(store: Store, odds: OddsApiClient, kalshi: KalshiClient | None,
              scan_cfg: ScanConfig, cfg: PollConfig, now: datetime | None = None) -> PollResult:
    now = now or datetime.now(timezone.utc)

    # 1. Which sports have games soon? Free call.
    active = []
    for sport in cfg.sports:
        times = odds.get_event_times(sport)
        if any(now < t <= now + cfg.horizon for t in times):
            active.append(sport)
    if not active:
        return _skip(store, now, cfg, "no games inside the horizon")
    cost = CREDITS_PER_SPORT * len(active)

    # 2. Budget: is it time for another paid scan?
    last = store.last_fetch()
    if last:
        last_at, credits_left = last
        if credits_left is not None:
            wait = budget_interval(credits_left, cost, now, cfg)
            if wait == timedelta.max:
                return _skip(store, now, cfg, f"credit reserve reached ({credits_left} left)")
            if now - last_at < wait:
                return _skip(store, now, cfg, f"budget: next scan after {last_at + wait:%H:%M} UTC")

    # 3. Scan
    run_id = store.start_run(now, active)
    events, games = [], []
    for sport in active:
        events += odds.get_odds(sport, bookmakers=DEFAULT_FETCH)
    if kalshi and cfg.use_kalshi:
        for sport in active:
            try:
                games += kalshi.get_games(sport)
            except Exception as exc:
                log.warning("kalshi %s skipped: %s", sport, exc)
    matched = attach_kalshi(events, games) if games else 0
    fair: list[FairLine] = []
    edges = find_edges(events, scan_cfg, now=now, fair_out=fair)

    # 4. Store: which edges are new since the last run (for alerts)?
    prev_live = {e.edge_key for e in store.live_edges()}
    store.upsert_edges(run_id, edges, now)
    new = [e for e in edges if edge_key(e) not in prev_live]
    if new and cfg.send_push:
        tokens = store.push_tokens()
        if tokens:
            from .notify import send_alerts
            sent, dead = send_alerts(new, tokens)
            for t in dead:
                store.drop_push_token(t)
            log.info("push: %d sent, %d dead tokens removed", sent, len(dead))
    tracked = store.edge_event_ids(now)
    store.save_fair_lines(fair, {e.event_id: e for e in events}, now, only_events=tracked)
    settled = store.settle_closing_lines(now)

    credits_left = int(odds.requests_remaining) if odds.requests_remaining else None
    store.finish_run(run_id, "ok", datetime.now(timezone.utc),
                     note=f"{settled} closing lines settled", credits_used=cost,
                     credits_left=credits_left, events=len(events), kalshi_matched=matched,
                     edges=len(edges))
    return PollResult("ok", f"{len(edges)} edges ({len(new)} new), {credits_left} credits left",
                      edges, new)


def _skip(store: Store, now: datetime, cfg: PollConfig, why: str) -> PollResult:
    # settling closing lines needs no API calls, so do it on skipped cycles too
    store.settle_closing_lines(now)
    log.info("skip: %s", why)
    return PollResult("skipped", why)

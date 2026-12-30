"""Run scans and store their results.

Scans happen on demand: the app inserts a row into `scan_requests`, the
database asks GitHub Actions to run `evscan run-requests`, and that command
scans, stores edges and marks the request done. `poll_once` is the same scan
for a manual or scheduled run, with a budget check.
"""
from __future__ import annotations

import calendar
import logging
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone

from .kalshi import KalshiClient
from .models import Edge
from .oddsapi import OddsApiClient
from .pipeline import (SCAN_SPORTS, ScanRequest, end_of_day, estimate_cost, games_in_window,
                       run_scan)
from .scan import ScanConfig
from .store import Store, edge_key

log = logging.getLogger(__name__)


@dataclass
class PollConfig:
    sports: list[str] = field(default_factory=lambda: list(SCAN_SPORTS))
    horizon: timedelta = timedelta(hours=36)   # only games starting this soon
    min_interval: timedelta = timedelta(minutes=5)
    reserve_credits: int = 20                  # never spend below this
    props_games: int = 0                       # player props for the next N games
    props_markets: int = 1                     # prop markets per game
    whole_day: bool = False                    # every game left today (or tomorrow if none)
    send_push: bool = True


@dataclass
class PollResult:
    status: str                 # ok or skipped
    note: str = ""
    edges: list[Edge] = field(default_factory=list)
    new_edges: list[Edge] = field(default_factory=list)
    credits_used: int | None = None
    credits_left: int | None = None


def seconds_left_in_month(now: datetime) -> float:
    last_day = calendar.monthrange(now.year, now.month)[1]
    end = datetime(now.year, now.month, last_day, 23, 59, 59, tzinfo=timezone.utc)
    return max((end - now).total_seconds(), 3600)


def budget_interval(credits_left: int, cost: int, now: datetime, cfg: PollConfig) -> timedelta:
    """Spacing between scheduled scans that spreads the remaining credits over
    the rest of the month (the calendar month approximates the billing cycle)."""
    usable = credits_left - cfg.reserve_credits
    if usable < cost:
        return timedelta.max
    runs_left = usable // cost
    return max(cfg.min_interval, timedelta(seconds=seconds_left_in_month(now) / runs_left))


def _request(cfg: PollConfig) -> ScanRequest:
    return ScanRequest(sports=cfg.sports, horizon=cfg.horizon, props_games=cfg.props_games,
                       props_markets=cfg.props_markets)


def poll_once(store: Store, odds: OddsApiClient, kalshi: KalshiClient, scan_cfg: ScanConfig,
              cfg: PollConfig, now: datetime | None = None, force: bool = False) -> PollResult:
    """One scan, unless the budget says to wait (force skips that wait, never the reserve)."""
    now = now or datetime.now(timezone.utc)
    req = _request(cfg)
    if cfg.whole_day:
        req = replace(req, horizon=end_of_day(now) - now)
    counts = games_in_window(odds, req, now)               # free call
    if cfg.whole_day and not any(counts.values()):         # today is over: do tomorrow
        req = replace(req, horizon=end_of_day(now, 1) - now)
        counts = games_in_window(odds, req, now)
    if cfg.whole_day:
        store.save_slate(counts, now)                      # for the app's cost preview
    sports = [s for s, n in counts.items() if n]
    if not sports:
        return _skip(store, now, "no games left today or tomorrow" if cfg.whole_day
                     else "no games inside the horizon")
    cost = estimate_cost(len(sports), req, sum(counts.values()))
    left = int(odds.requests_remaining) if odds.requests_remaining else None
    if left is not None and left - cost < cfg.reserve_credits:
        return _skip(store, now, f"credit reserve reached ({left} left, this scan needs ~{cost})")
    last = store.last_fetch()
    if not force and last and last[1] is not None:
        wait = budget_interval(last[1], cost, now, cfg)
        if wait == timedelta.max:
            return _skip(store, now, f"credit reserve reached ({last[1]} left)")
        if now - last[0] < wait:
            return _skip(store, now, f"budget: next scan after {last[0] + wait:%H:%M} UTC")

    run_id = store.start_run(now, sports)
    try:
        res = run_scan(odds, kalshi, scan_cfg, req, now=now, sports=sports)
    except Exception as exc:
        store.finish_run(run_id, "error", datetime.now(timezone.utc), note=str(exc)[:300])
        raise

    prev_live = {e.edge_key for e in store.live_edges()}
    store.upsert_edges(run_id, res.edges, now)
    store.upsert_edges(run_id, res.best, now, tier="best")   # shown, never alerted
    new = [e for e in res.edges if edge_key(e) not in prev_live]
    if new and cfg.send_push:
        tokens = store.push_tokens()
        if tokens:
            from .notify import send_alerts
            sent, dead = send_alerts(new, tokens)
            for t in dead:
                store.drop_push_token(t)
            log.info("push: %d sent, %d dead tokens removed", sent, len(dead))
    tracked = store.edge_event_ids(now)
    store.save_fair_lines(res.fair, {e.event_id: e for e in res.events}, now, only_events=tracked)
    settled = store.settle_closing_lines(now)
    props = f", props for {len(res.props_games)} games" if res.props_games else ""
    store.finish_run(run_id, "ok", datetime.now(timezone.utc),
                     note=f"{res.priced} Kalshi contracts priced{props}; "
                          f"{settled} closing lines settled",
                     credits_used=res.credits_used, credits_left=res.credits_left,
                     events=len(res.events), kalshi_matched=res.matched, edges=len(res.edges))
    return PollResult("ok", f"{len(res.edges)} edges ({len(new)} new) from {len(res.events)} games"
                      f"{props}; {res.credits_used} credits used, {res.credits_left} left",
                      res.edges, new, res.credits_used, res.credits_left)


def run_requests(store: Store, odds: OddsApiClient, kalshi: KalshiClient, scan_cfg: ScanConfig,
                 base: PollConfig, now: datetime | None = None, rounds: int = 3) -> list[PollResult]:
    """Answer the app's pending scan requests. All requests pending at once get
    one scan, with the newest request's settings. Requests that arrive during
    a scan are picked up by the next round."""
    results = []
    for _ in range(rounds):
        pending = store.pending_requests()
        if not pending:
            break
        newest, ids = pending[-1], [r["id"] for r in pending]
        start = now or datetime.now(timezone.utc)
        store.mark_requests(ids, "running", started_at=start)
        # the app only scans SCAN_SPORTS, whatever an older app version asks for
        sports = [s for s in newest["sports"] if s in SCAN_SPORTS] or base.sports
        cfg = PollConfig(sports=sports, horizon=base.horizon,
                         reserve_credits=base.reserve_credits, props_games=newest["props_games"],
                         props_markets=newest["props_markets"], whole_day=bool(newest["day_scan"]),
                         send_push=base.send_push)
        try:
            if newest.get("mode") == "prizepicks":
                res = pp_poll(store, odds, sports, newest.get("markets") or [], base.reserve_credits,
                              now=start)
            else:
                res = poll_once(store, odds, kalshi, scan_cfg, cfg, now=start, force=True)
        except Exception as exc:
            store.mark_requests(ids, "error", finished_at=datetime.now(timezone.utc),
                                note=f"Scan failed: {exc}"[:300])
            raise
        store.mark_requests(ids, "done" if res.status == "ok" else "skipped",
                            finished_at=datetime.now(timezone.utc), note=res.note,
                            credits_used=res.credits_used or 0,
                            credits_left=res.credits_left if res.credits_left is not None
                            else _left(odds),
                            edges=len(res.edges))
        results.append(res)
    return results


def pp_poll(store: Store, odds: OddsApiClient, sports: list[str], markets: list[str],
            reserve_credits: int = 20, now: datetime | None = None) -> PollResult:
    """One PrizePicks props scan of every game left today (tomorrow's once
    today's have started). Costs 1 credit per prop market per game."""
    from .prizepicks import DEFAULT_MARKETS, PP_MARKETS, estimate_pp_cost, run_pp_scan
    now = now or datetime.now(timezone.utc)
    alt = "alt_lines" in markets             # the app's switch for goblins and demons
    by_sport = {s: [m for m in markets if m in PP_MARKETS.get(s, [])] or DEFAULT_MARKETS.get(s, [])
                for s in sports}
    req = ScanRequest(sports=sports, horizon=end_of_day(now) - now)
    counts = games_in_window(odds, req, now)                       # free call
    if not any(counts.values()):
        req = replace(req, horizon=end_of_day(now, 1) - now)
        counts = games_in_window(odds, req, now)
    store.save_slate(counts, now)
    active = [s for s, n in counts.items() if n]
    if not active:
        return _skip(store, now, "no NBA or NFL games left today or tomorrow")
    cost = estimate_pp_cost(counts, by_sport, alt)
    left = _left(odds)
    if left is not None and left - cost < reserve_credits:
        return _skip(store, now, f"credit reserve reached ({left} left, this scan needs ~{cost})")
    run_id = store.start_run(now, active)
    try:
        res = run_pp_scan(odds, active, now + req.horizon, by_sport, now=now, alt=alt)
    except Exception as exc:
        store.finish_run(run_id, "error", datetime.now(timezone.utc), note=str(exc)[:300])
        raise
    store.upsert_edges(run_id, res.edges, now)
    for kind in ("goblin", "demon"):             # payout differs: kept apart from the ranking
        store.upsert_edges(run_id, [e for k, e in res.alts if k == kind], now, tier=kind)
    strong = [e for e in res.edges if e.ev >= 0.01]
    store.finish_run(run_id, "ok", datetime.now(timezone.utc),
                     note=f"PrizePicks: {res.lines} lines in {res.games} games, {res.priced} priced, "
                          f"{len(res.alts)} goblins/demons",
                     credits_used=res.credits_used, credits_left=res.credits_left,
                     events=res.games, kalshi_matched=0, edges=len(strong))
    return PollResult("ok", f"{len(strong)} PrizePicks props with 1%+ edge ({res.priced} priced of "
                      f"{res.lines} lines, {res.games} games); {res.credits_used} credits used, "
                      f"{res.credits_left} left", strong, [], res.credits_used, res.credits_left)


def _left(odds: OddsApiClient) -> int | None:
    return int(odds.requests_remaining) if odds.requests_remaining else None


def _skip(store: Store, now: datetime, why: str) -> PollResult:
    # settling closing lines needs no API calls, so do it on skipped runs too
    store.settle_closing_lines(now)
    log.info("skip: %s", why)
    return PollResult("skipped", why)


def count_slate(store: Store, odds: OddsApiClient, now: datetime | None = None) -> dict[str, int]:
    """Count today's games (tomorrow's once today's have started) so the app can
    show what a whole-day scan costs before it runs. Free: /events only."""
    now = now or datetime.now(timezone.utc)
    req = ScanRequest(sports=list(SCAN_SPORTS), horizon=end_of_day(now) - now)
    counts = games_in_window(odds, req, now)
    if not any(counts.values()):
        counts = games_in_window(odds, replace(req, horizon=end_of_day(now, 1) - now), now)
    store.save_slate(counts, now)
    return counts

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from evscan.kalshi import group_games
from evscan.oddsapi import parse_events
from evscan.poller import PollConfig, budget_interval, poll_once
from evscan.scan import ScanConfig
from evscan.store import Store

LIVE = Path(__file__).parent / "fixtures" / "live_20261216"
SNAP = datetime(2026, 12, 16, 13, 10, tzinfo=timezone.utc)   # when the fixture was taken
SPORTS = ["nba", "nfl", "nhl"]


class FakeOdds:
    """Replays the live fixture and counts credits like The Odds API."""
    def __init__(self, credits=400):
        self.credits = credits
        self.requests_remaining = None
        self.calls = 0

    def get_event_times(self, sport):
        return [parse_events([e], sport)[0].commence_time
                for e in json.loads((LIVE / f"odds_{sport}.json").read_text())]

    def get_odds(self, sport, bookmakers=None, **_):
        self.calls += 1
        self.credits -= 3
        self.requests_remaining = str(self.credits)
        return parse_events(json.loads((LIVE / f"odds_{sport}.json").read_text()), sport)


class FakeKalshi:
    def get_games(self, sport):
        return group_games(json.loads((LIVE / f"kalshi_{sport}.json").read_text())["markets"], sport)


@pytest.fixture(params=["sqlite", "postgres"])
def store(request, tmp_path):
    if request.param == "sqlite":
        s = Store(str(tmp_path / "t.db"))
    else:
        url = os.environ.get("EVSCAN_TEST_PG")
        if not url:
            pytest.skip("set EVSCAN_TEST_PG to a Postgres URL to run")
        s = Store(url)
        for t in ("runs", "edges", "fair_snapshots", "push_tokens"):
            s.execute(f"drop table if exists {t}")
        s.commit()
    s.init_schema()
    yield s
    s.close()


def scan_cfg():
    return ScanConfig(min_edge=0.01, target_books=None)   # loose, so the fixture yields edges


def test_poll_stores_edges_then_respects_budget(store):
    odds = FakeOdds(credits=400)
    cfg = PollConfig(sports=SPORTS, horizon=timedelta(days=14))
    first = poll_once(store, odds, FakeKalshi(), scan_cfg(), cfg, now=SNAP)
    assert first.status == "ok" and first.edges
    assert len(first.new_edges) == len(first.edges)
    live = store.live_edges()
    assert len(live) == len(first.edges)
    assert live[0].ev == pytest.approx(max(e.ev for e in first.edges))

    # 391 credits over ~15 days at 9 a scan: hours apart, so 5 minutes later is skipped
    again = poll_once(store, odds, FakeKalshi(), scan_cfg(), cfg, now=SNAP + timedelta(minutes=5))
    assert again.status == "skipped" and "budget" in again.note
    assert odds.calls == 3


def test_repeat_poll_marks_nothing_new(store):
    odds = FakeOdds(credits=100_000)
    cfg = PollConfig(sports=SPORTS, horizon=timedelta(days=14))
    poll_once(store, odds, FakeKalshi(), scan_cfg(), cfg, now=SNAP)
    second = poll_once(store, odds, FakeKalshi(), scan_cfg(), cfg, now=SNAP + timedelta(minutes=6))
    assert second.status == "ok" and second.edges and second.new_edges == []


def test_closing_lines_settle_after_start(store):
    odds = FakeOdds(credits=100_000)
    res = poll_once(store, odds, FakeKalshi(), scan_cfg(), PollConfig(sports=SPORTS, horizon=timedelta(days=14)), now=SNAP)
    first_start = min(e.quote.commence_time for e in res.edges)
    assert store.settle_closing_lines(first_start + timedelta(minutes=1)) > 0
    s = store.clv_summary()
    assert s["settled"] > 0
    # with only one snapshot the closing fair line equals the fair line at the flag,
    # so CLV equals the EV that was flagged
    row = store.execute("select ev, clv from edges where clv is not null").fetchone()
    assert row[1] == pytest.approx(row[0], abs=1e-9)


def test_skip_when_no_games_soon(store):
    odds = FakeOdds()
    res = poll_once(store, odds, FakeKalshi(), scan_cfg(),
                    PollConfig(sports=SPORTS, horizon=timedelta(minutes=1)), now=SNAP)
    assert res.status == "skipped" and odds.calls == 0


def test_budget_interval():
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    cfg = PollConfig(reserve_credits=20)
    # 480 usable credits, 9 a scan = 53 scans over ~31 days: about every 14 hours
    assert timedelta(hours=13) < budget_interval(500, 9, now, cfg) < timedelta(hours=15)
    # paid plan: floor at the minimum interval
    assert budget_interval(5_000_000, 9, now, cfg) == cfg.min_interval
    assert budget_interval(25, 9, now, cfg) == timedelta.max

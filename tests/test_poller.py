import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from evscan.kalshi import group_games
from evscan.oddsapi import parse_events
from evscan.ladders import parse_rungs
from evscan.match import match_games
from evscan.poller import PollConfig, budget_interval, poll_once, run_requests
from evscan.scan import ScanConfig
from evscan.store import Store

LIVE = Path(__file__).parent / "fixtures" / "live_20261216"
SNAP = datetime(2026, 12, 16, 13, 10, tzinfo=timezone.utc)   # when the fixture was taken
SPORTS = ["nba", "nfl", "nhl"]


class FakeOdds:
    """Replays the live fixture and counts credits like The Odds API."""
    def __init__(self, credits=400):
        self.credits = credits
        self.used = 0
        self.requests_remaining = None
        self.requests_used = None
        self.calls = 0
        self.prop_calls = []

    def _spend(self, n):
        self.credits -= n
        self.used += n
        self.requests_remaining, self.requests_used = str(self.credits), str(self.used)

    def get_event_times(self, sport):
        self.requests_remaining, self.requests_used = str(self.credits), str(self.used)
        return [parse_events([e], sport)[0].commence_time
                for e in json.loads((LIVE / f"odds_{sport}.json").read_text())]

    def get_odds(self, sport, bookmakers=None, **_):
        self.calls += 1
        self._spend(3)
        return parse_events(json.loads((LIVE / f"odds_{sport}.json").read_text()), sport)

    def get_event_odds(self, sport, event, markets, bookmakers=None):
        self.prop_calls.append((event.event_id, tuple(markets)))
        self._spend(len(markets))
        return []


def kalshi_games(sport):
    return group_games(json.loads((LIVE / f"kalshi_{sport}.json").read_text())["markets"], sport)


class FakeKalshi:
    """Replays the fixture's Kalshi games and adds an over and a points prop for
    the first matched NBA game (the prop gives the scan a reason to buy props)."""
    def get_games(self, sport):
        return kalshi_games(sport)

    def get_rungs(self, sport):
        if sport != "nba":
            return []
        events = parse_events(json.loads((LIVE / "odds_nba.json").read_text()), "nba")
        event_id, (game, _) = next(iter(match_games(kalshi_games("nba"), events).items()))
        suffix = game.event_ticker.split("-", 1)[1]
        ev = next(e for e in events if e.event_id == event_id)
        line = next(q.point for q in ev.quotes if q.market == "totals" and q.book == "pinnacle")

        def m(series, strike, sub):
            return {"ticker": f"{series}-{suffix}-{strike}", "event_ticker": f"{series}-{suffix}",
                    "floor_strike": strike, "strike_type": "greater", "yes_sub_title": sub,
                    "yes_ask_dollars": "0.50", "no_ask_dollars": "0.52"}
        # an over 1 point above Pinnacle's total, cheap enough to be an edge
        return (parse_rungs([{**m("KXNBATOTAL", line + 1, f"Over {line + 1} points"),
                              "yes_ask_dollars": "0.42", "no_ask_dollars": "0.60"}],
                            "nba", "KXNBATOTAL")
                + parse_rungs([m("KXNBAPTS", 24.5, "Some Player: 25+")], "nba", "KXNBAPTS"))


@pytest.fixture(params=["sqlite", "postgres"])
def store(request, tmp_path):
    if request.param == "sqlite":
        s = Store(str(tmp_path / "t.db"))
    else:
        url = os.environ.get("EVSCAN_TEST_PG")
        if not url:
            pytest.skip("set EVSCAN_TEST_PG to a Postgres URL to run")
        s = Store(url)
        for t in ("runs", "edges", "fair_snapshots", "push_tokens", "scan_requests", "bets"):
            s.execute(f"drop table if exists {t} cascade")
        s.commit()
    s.init_schema()
    if s.is_pg:   # no Vault or GitHub here; the anon test turns the trigger back on
        s.execute("alter table scan_requests disable trigger scan_requests_dispatch")
        s.commit()
    yield s
    s.close()


def scan_cfg():
    # loose, so the fixture yields edges
    return ScanConfig(min_edge=0.01, target_books=None, allow_consensus=True)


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


def test_app_request_runs_one_scan_and_records_credits(store):
    odds = FakeOdds(credits=400)
    base = PollConfig(sports=SPORTS, horizon=timedelta(days=14))
    assert run_requests(store, odds, FakeKalshi(), scan_cfg(), base, now=SNAP) == []
    assert odds.calls == 0                       # nothing asked for, nothing spent

    first = store.add_request(["nba"], props_games=1, props_markets=1)
    second = store.add_request(["nba", "nhl", "nfl"], props_games=1, props_markets=2)
    [res] = run_requests(store, odds, FakeKalshi(), scan_cfg(), base, now=SNAP)
    assert res.status == "ok"
    # both requests answered by one scan with the newest settings: NHL is dropped (the app
    # scans NBA and NFL only), then props for 1 game; only points is listed on Kalshi
    # for it, so 1 market is bought, not 2
    assert odds.calls == 2 and len(odds.prop_calls) == 1 and odds.prop_calls[0][1][0] == "player_points"
    for rid in (first, second):
        r = store.request(rid)
        assert r["status"] == "done" and r["credits_used"] == 7 and r["credits_left"] == 393
    assert run_requests(store, odds, FakeKalshi(), scan_cfg(), base, now=SNAP) == []


def test_request_skipped_at_credit_reserve(store):
    odds = FakeOdds(credits=22)
    rid = store.add_request(["nba", "nfl", "nhl"])
    [res] = run_requests(store, odds, FakeKalshi(), scan_cfg(),
                         PollConfig(sports=SPORTS, horizon=timedelta(days=14)), now=SNAP)
    assert res.status == "skipped" and odds.calls == 0
    r = store.request(rid)
    assert r["status"] == "skipped" and "reserve" in r["note"] and r["credits_left"] == 22


def test_live_edges_are_kept_per_sport(store):
    odds = FakeOdds(credits=100_000)
    base = PollConfig(sports=SPORTS, horizon=timedelta(days=14))
    poll_once(store, odds, FakeKalshi(), scan_cfg(), base, now=SNAP, force=True)
    before = {e.sport for e in store.live_edges()}
    assert len(before) > 1
    poll_once(store, odds, FakeKalshi(), scan_cfg(),
              PollConfig(sports=["nhl"], horizon=timedelta(days=14)), now=SNAP, force=True)
    # an NHL-only scan leaves the other sports' edges live
    assert {e.sport for e in store.live_edges()} == before


def test_budget_interval():
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    cfg = PollConfig(reserve_credits=20)
    # 480 usable credits, 9 a scan = 53 scans over ~31 days: about every 14 hours
    assert timedelta(hours=13) < budget_interval(500, 9, now, cfg) < timedelta(hours=15)
    # paid plan: floor at the minimum interval
    assert budget_interval(5_000_000, 9, now, cfg) == cfg.min_interval
    assert budget_interval(25, 9, now, cfg) == timedelta.max


def test_supabase_anon_role_can_read_but_not_write(store):
    if not store.is_pg:
        pytest.skip("Postgres only")
    has_anon = store.execute("select 1 from pg_roles where rolname = 'anon'").fetchone()
    if not has_anon:
        pytest.skip("no anon role (create one to mimic Supabase)")
    store.init_schema()   # rerun so the grants apply now that anon exists
    poll_once(store, FakeOdds(100_000), FakeKalshi(), scan_cfg(),
              PollConfig(sports=SPORTS, horizon=timedelta(days=14)), now=SNAP)
    store.execute("set role anon")
    try:
        import psycopg
        assert store.execute("select count(*) from edges").fetchone()[0] > 0
        store.execute("select * from clv_summary").fetchone()
        store.execute("insert into push_tokens (token, created_at) values ('ExponentPushToken[x]', now())")
        # the app can ask for a scan; with no Vault token the trigger marks it, never fails
        store.execute("insert into scan_requests (sports, props_games) values ('nba', 2)")
        row = store.execute("select status, note from scan_requests").fetchone()
        assert row[0] == "error" and "not set up" in row[1]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            store.execute("savepoint s; insert into scan_requests (sports, props_games) values ('nba', 50)")
        store.execute("rollback to savepoint s")
        import psycopg
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            store.execute("delete from edges")
    finally:
        store.conn.rollback()
        store.execute("reset role")


def test_alerts_respect_min_ev_and_drop_dead_tokens():
    from evscan.notify import send_alerts

    class Resp:
        def __init__(self, n):
            self.n = n
        def raise_for_status(self):
            pass
        def json(self):
            return {"data": [{"status": "ok"}] * (self.n - 1)
                    + [{"status": "error", "details": {"error": "DeviceNotRegistered"}}]}

    class Session:
        def __init__(self):
            self.sent = []
        def post(self, url, json, timeout):
            self.sent += json
            return Resp(len(json))

    odds = FakeOdds(100_000)
    events = []
    for sport in SPORTS:
        events += odds.get_odds(sport)
    from evscan.scan import find_edges
    edges = find_edges(events, scan_cfg(), now=SNAP)
    s = Session()
    sent, dead = send_alerts(edges, [("tok-low", 0.0), ("tok-high", 0.99)], session=s)
    assert {m["to"] for m in s.sent} == {"tok-low"}
    assert len(s.sent) == len(edges) and sent == len(edges) - 1 and dead == ["tok-low"]
    assert s.sent[0]["title"].startswith("+")


class FakeMarkets:
    def __init__(self, results):
        self.results = results

    def get_market(self, ticker):
        return self.results.get(ticker, {"status": "active", "result": ""})


def test_bets_settle_from_kalshi_with_fee_and_clv(store):
    from evscan.bets import bet_pnl, settle_bets
    odds = FakeOdds(100_000)
    res = poll_once(store, odds, FakeKalshi(), scan_cfg(),
                    PollConfig(sports=SPORTS, horizon=timedelta(days=14)), now=SNAP, force=True)
    e = next(x for x in res.edges if x.quote.book == "kalshi")
    q = e.quote
    common = dict(sport=q.sport, commence_time=q.commence_time, home_team=q.home_team,
                  away_team=q.away_team, market=q.market, outcome=q.outcome, point=q.point,
                  event_id=q.event_id, fair_prob=e.fair_prob, ev=e.ev, fair_source=e.fair_source)
    won = store.add_bet(kalshi_ticker=q.kalshi_ticker, kalshi_side=q.kalshi_side, price=0.40,
                        contracts=10, fee=0.17, **common)
    lost = store.add_bet(kalshi_ticker="OTHER", kalshi_side="yes", price=0.40, contracts=10,
                         fee=0.17, **common)
    later = store.add_bet(kalshi_ticker="LATER", kalshi_side="yes", price=0.40, contracts=10,
                          fee=0.17, **{**common, "commence_time": q.commence_time + timedelta(days=30)})
    after = q.commence_time + timedelta(hours=3)
    kal = FakeMarkets({q.kalshi_ticker: {"status": "finalized", "result": q.kalshi_side},
                       "OTHER": {"status": "finalized", "result": "no"}})
    assert settle_bets(store, kal, now=after) == 2
    b = store.bet(won)
    assert b["result"] == "won" and b["pnl"] == pytest.approx(10 * 0.6 - 0.17)
    # one snapshot before start, so the closing fair line is the fair line at the scan
    assert b["closing_fair_prob"] == pytest.approx(e.fair_prob)
    assert store.bet(lost)["result"] == "lost" and store.bet(lost)["pnl"] == pytest.approx(-4.17)
    assert store.bet(later)["result"] == "pending"
    assert bet_pnl("no", "void", 0.5, 10, 0.2) == 0


def test_every_flagged_bet_gets_a_result(store):
    from evscan.bets import settle_edges
    odds = FakeOdds(100_000)
    res = poll_once(store, odds, FakeKalshi(), scan_cfg(),
                    PollConfig(sports=SPORTS, horizon=timedelta(days=14)), now=SNAP, force=True)
    kal = [e for e in res.edges if e.quote.book == "kalshi"]
    first = min(e.quote.commence_time for e in kal)
    started = [e for e in kal if e.quote.commence_time <= first]
    win = started[0].quote
    markets = {e.quote.kalshi_ticker: {"status": "finalized", "result": "no" if e.quote.kalshi_side == "yes" else "yes"}
               for e in started}
    markets[win.kalshi_ticker] = {"status": "finalized", "result": win.kalshi_side}
    n = settle_edges(store, FakeMarkets(markets), now=first + timedelta(minutes=1))
    assert n == len(started)
    rows = dict(store.execute("select edge_key, units from edges where result is not null").fetchall())
    from evscan.store import edge_key
    assert rows[edge_key(started[0])] == pytest.approx(win.decimal - 1, abs=1e-4)
    assert all(v == -1.0 for k, v in rows.items() if k != edge_key(started[0]) and
               markets[next(e.quote.kalshi_ticker for e in started if edge_key(e) == k)]["result"] != win.kalshi_side)
    # games not started yet stay open, and a second run settles nothing new
    assert settle_edges(store, FakeMarkets(markets), now=first + timedelta(minutes=2)) == 0


def test_best_of_rest_is_stored_apart_and_never_alerted(store):
    odds = FakeOdds(100_000)
    strict = ScanConfig(min_edge=0.5, target_books=None, allow_consensus=True, best_of_rest=5)
    res = poll_once(store, odds, FakeKalshi(), strict,
                    PollConfig(sports=SPORTS, horizon=timedelta(days=14), send_push=False),
                    now=SNAP, force=True)
    assert res.edges == [] and res.new_edges == []          # nothing clears a 50% bar
    rows = store.execute("select tier, ev, kalshi_ticker from edges order by ev desc").fetchall()
    assert 0 < len(rows) <= 5 and all(r[0] == "best" for r in rows)
    assert len({r[2] for r in rows}) == len(rows)           # one side per contract
    # a later scan where the same bet clears the bar promotes it, and it stays an edge
    loose = ScanConfig(min_edge=-1.0, target_books=None, allow_consensus=True, best_of_rest=0)
    poll_once(store, odds, FakeKalshi(), loose, PollConfig(sports=SPORTS, horizon=timedelta(days=14),
              send_push=False), now=SNAP + timedelta(minutes=1), force=True)
    poll_once(store, odds, FakeKalshi(), strict, PollConfig(sports=SPORTS, horizon=timedelta(days=14),
              send_push=False), now=SNAP + timedelta(minutes=2), force=True)
    tiers = dict(store.execute("select kalshi_ticker, tier from edges where kalshi_ticker = ?",
                               (rows[0][2],)).fetchall())
    assert tiers[rows[0][2]] == "edge"


def test_whole_day_scan_covers_today_pacific_and_props_for_every_game(store):
    from evscan.pipeline import end_of_day
    from evscan.poller import count_slate
    odds = FakeOdds(100_000)
    end = end_of_day(SNAP)
    assert end.isoformat() == "2026-12-17T00:00:00-08:00"            # midnight Pacific
    times = {s: [t for t in odds.get_event_times(s) if SNAP < t <= end] for s in SPORTS}
    cfg = PollConfig(sports=SPORTS, whole_day=True, props_games=30, send_push=False)
    res = poll_once(store, odds, FakeKalshi(), ScanConfig(target_books=None, allow_consensus=True),
                    cfg, now=SNAP, force=True)
    assert res.status == "ok"
    assert res.note.count("games") and sum(map(len, times.values())) > 0
    slate = dict(store.execute("select sport, games from slate").fetchall())
    assert slate == {s: len(v) for s, v in times.items()}
    # count_slate rolls to tomorrow once today's games have all started
    late = max(t for v in times.values() for t in v) + timedelta(minutes=1)
    counts = count_slate(store, odds, late)
    assert any(counts.values())


def test_day_scan_request_round_trips(store):
    rid = store.add_request(["nba"], 30, 1, day_scan=True)
    assert store.pending_requests()[0]["day_scan"] == 1 and rid


def test_scalar_settlement_pays_the_settlement_value():
    from evscan.bets import bet_pnl, yes_value
    m = {"status": "finalized", "result": "scalar", "settlement_value_dollars": "0.2300"}
    assert yes_value(m) == pytest.approx(0.23)
    assert yes_value({"status": "active", "result": ""}) is None
    # 10 YES at 40c with 17c fee get 23c each; 10 NO at 60c get 77c each
    assert bet_pnl("yes", 0.23, 0.40, 10, 0.17) == pytest.approx(2.3 - 4.0 - 0.17)
    assert bet_pnl("no", 0.23, 0.60, 10, 0.17) == pytest.approx(7.7 - 6.0 - 0.17)
    assert bet_pnl("yes", 1.0, 0.40, 10, 0.17) == bet_pnl("yes", "yes", 0.40, 10, 0.17)


def test_flagged_prop_settled_as_scalar_is_graded(store):
    from evscan.bets import settle_edges
    res = poll_once(store, FakeOdds(100_000), FakeKalshi(), scan_cfg(),
                    PollConfig(sports=SPORTS, horizon=timedelta(days=14), send_push=False),
                    now=SNAP, force=True)
    keys = store.unsettled_edges(SNAP + timedelta(days=30))
    assert keys and res.status == "ok"
    key, ticker, side, decimal = keys[0]
    kal = FakeMarkets({ticker: {"status": "finalized", "result": "scalar",
                                "settlement_value_dollars": "0.2300"}})
    assert settle_edges(store, kal, SNAP + timedelta(days=30)) >= 1
    result, units = store.execute("select result, units from edges where edge_key = ?", (key,)).fetchone()
    paid = 0.23 if side == "yes" else 0.77
    assert units == pytest.approx(paid * decimal - 1, abs=1e-4)
    assert result == ("won" if units > 0 else "lost")

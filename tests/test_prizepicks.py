from datetime import datetime, timedelta, timezone

import pytest

from evscan.boxscores import grade, norm_name, player_stats, settle_pp
from evscan.models import Event, Quote
from evscan.poller import pp_poll, run_requests, PollConfig
from evscan.prizepicks import BREAK_EVEN, price_event
from evscan.store import Store

NOW = datetime(2026, 12, 30, 18, 0, tzinfo=timezone.utc)       # 10 AM Pacific
TIP = NOW + timedelta(hours=6)
EV = Event("g1", "nba", TIP, "Detroit Pistons", "New Orleans Pelicans")


def q(book, player, side, line, dec, market="player_points"):
    return Quote(event_id="g1", sport="nba", commence_time=TIP, home_team=EV.home_team,
                 away_team=EV.away_team, book=book, market=market, outcome=side, point=line,
                 decimal=dec, player=player)


def quotes():
    return [
        # Zion: Pinnacle has the same line, leaning Over
        q("prizepicks", "Zion Williamson", "Over", 21.5, 1.73), q("prizepicks", "Zion Williamson", "Under", 21.5, 1.73),
        q("pinnacle", "Zion Williamson", "Over", 21.5, 1.70), q("pinnacle", "Zion Williamson", "Under", 21.5, 2.25),
        q("fanduel", "Zion Williamson", "Over", 21.5, 1.95), q("fanduel", "Zion Williamson", "Under", 21.5, 1.85),
        # Cade: no Pinnacle; two US books one point off, leaning Under
        q("prizepicks", "Cade Cunningham", "Over", 26.5, 1.73),
        q("fanduel", "Cade Cunningham", "Over", 25.5, 2.10), q("fanduel", "Cade Cunningham", "Under", 25.5, 1.74),
        q("draftkings", "Cade Cunningham", "Over", 25.5, 2.05), q("draftkings", "Cade Cunningham", "Under", 25.5, 1.77),
        # Only one book and 3 points off: not priced
        q("prizepicks", "Jalen Duren", "Over", 12.5, 1.73),
        q("fanduel", "Jalen Duren", "Over", 9.5, 1.9), q("fanduel", "Jalen Duren", "Under", 9.5, 1.9),
    ]


def test_price_event_uses_pinnacle_then_books_and_skips_far_lines():
    picks, lines = price_event(quotes(), "nba")
    assert lines == 3
    by = {p.quote.player: p for p in picks}
    zion = by["Zion Williamson"]
    assert zion.fair_source == "pinnacle" and zion.quote.outcome == "Zion Williamson Over"
    assert zion.fair_prob == pytest.approx(0.57, abs=0.02)
    assert zion.ev == pytest.approx(zion.fair_prob - BREAK_EVEN, abs=1e-4)
    cade = by["Cade Cunningham"]
    assert cade.fair_source == "2 books" and cade.quote.outcome == "Cade Cunningham Under"
    assert cade.fair_prob > 0.55                  # one point higher than books already lean Under
    assert "Jalen Duren" not in by


class FakeOdds:
    def __init__(self):
        import requests  # noqa: F401  (pp code reads .session for /events)
        self.api_key, self.timeout = "k", 5
        self.requests_remaining, self.requests_used = "200", "300"
        self.session = self
        self.event_calls = []

    # /events via session.get
    def get(self, url, params=None, timeout=None):
        class R:
            status_code = 200
            headers = {"x-requests-remaining": "200", "x-requests-used": "300"}

            def __init__(s, payload):
                s.payload = payload

            def json(s):
                return s.payload

            def raise_for_status(s):
                pass
        events = [{"id": "g1", "commence_time": TIP.isoformat(), "home_team": EV.home_team,
                   "away_team": EV.away_team}] if "basketball" in url else []
        return R(events)

    def _track(self, resp):
        pass

    def get_event_times(self, sport):
        return [TIP] if sport == "nba" else []

    def get_event_odds(self, sport, event, markets, bookmakers):
        self.event_calls.append((event.event_id, tuple(markets)))
        self.requests_used = str(int(self.requests_used) + len(markets))
        self.requests_remaining = str(int(self.requests_remaining) - len(markets))
        return quotes()


@pytest.fixture
def store(tmp_path):
    s = Store(str(tmp_path / "t.db"))
    s.init_schema()
    return s


def test_prizepicks_request_scans_todays_games_and_stores_every_priced_pick(store):
    store.add_request(["nba", "nfl"], mode="prizepicks", markets=["player_points"])
    odds = FakeOdds()
    [res] = run_requests(store, odds, None, None, PollConfig(send_push=False), now=NOW)
    assert res.status == "ok" and odds.event_calls == [("g1", ("player_points",))]
    rows = store.execute("select book, outcome, ev from edges order by ev desc").fetchall()
    assert {r[0] for r in rows} == {"prizepicks"} and len(rows) == 2
    req = store.execute("select status, credits_used from scan_requests").fetchone()
    assert req == ("done", 1)
    assert [e.quote.player for e in res.edges] == [r[1].rsplit(" ", 1)[0] for r in rows if r[2] >= 0.01]


def summary(done=True):
    return {
        "header": {"competitions": [{"status": {"type": {"completed": done}}}]},
        "boxscore": {"players": [{"team": {"displayName": "New Orleans Pelicans"}, "statistics": [{
            "labels": ["MIN", "PTS", "3PT", "REB", "AST"],
            "athletes": [
                {"athlete": {"displayName": "Zion Williamson"}, "stats": ["34", "24", "0-1", "9", "4"]},
                {"athlete": {"displayName": "Trey Murphy III"}, "didNotPlay": True, "stats": []},
            ]}]}]},
    }


def test_box_score_parsing_and_grading():
    s = player_stats(summary(), "nba")
    assert s["zion williamson"]["player_points"] == 24
    assert s["zion williamson"]["player_threes"] == 0
    assert s["zion williamson"]["player_points_rebounds_assists"] == 37
    assert s[norm_name("Trey Murphy III")] is None
    assert grade(21.5, "Over", 24) == "won" and grade(21.5, "Under", 24) == "lost"
    assert grade(21.5, "Over", None) == "void"


class FakeEspn:
    def __init__(self, done):
        self.done = done

    def find_game(self, sport, home, away, start):
        return "401"

    def summary(self, sport, eid):
        return summary(self.done)


def test_settle_pp_grades_only_finished_games(store):
    pp_poll(store, FakeOdds(), ["nba"], ["player_points"], now=NOW)
    later = TIP + timedelta(hours=4)
    assert settle_pp(store, FakeEspn(False), later) == 0
    assert settle_pp(store, FakeEspn(True), later) == 2
    res = dict(store.execute("select outcome, result from edges").fetchall())
    assert res["Zion Williamson Over"] == "won"
    assert res["Cade Cunningham Under"] == "void"         # not in the box score


def alt_quotes():
    A = "player_points_alternate"
    return [
        # standard line 13.5 on PrizePicks; books' main lines at 13.5
        q("prizepicks", "Duncan Robinson", "Over", 13.5, 1.73), q("prizepicks", "Duncan Robinson", "Under", 13.5, 1.73),
        q("fanduel", "Duncan Robinson", "Over", 13.5, 1.87), q("fanduel", "Duncan Robinson", "Under", 13.5, 1.87),
        q("draftkings", "Duncan Robinson", "Over", 13.5, 1.87), q("draftkings", "Duncan Robinson", "Under", 13.5, 1.87),
        # PrizePicks goblin 9.5 and demons 15.5, 28.5 (More only)
        q("prizepicks", "Duncan Robinson", "Over", 9.5, 1.73, A), q("prizepicks", "Duncan Robinson", "Over", 15.5, 2.0, A),
        q("prizepicks", "Duncan Robinson", "Over", 28.5, 2.0, A),
        # book alt ladders (Over only)
        q("fanduel", "Duncan Robinson", "Over", 9.5, 1.18, A), q("fanduel", "Duncan Robinson", "Over", 19.5, 3.6, A),
        q("draftkings", "Duncan Robinson", "Over", 9.5, 1.21, A), q("draftkings", "Duncan Robinson", "Over", 17.5, 2.67, A),
    ]


def test_goblins_and_demons_priced_from_book_alt_ladders():
    from evscan.prizepicks import price_event, price_event_alts
    picks, _ = price_event(alt_quotes(), "nba")
    assert all(p.quote.point == 13.5 for p in picks)          # alt lines never enter the ranking
    alts = {(k, e.quote.point): e for k, e in price_event_alts(alt_quotes(), "nba")}
    assert set(alts) == {("goblin", 9.5), ("demon", 15.5)}     # 28.5: no book line near it
    gob, dem = alts[("goblin", 9.5)], alts[("demon", 15.5)]
    assert gob.quote.outcome == "Duncan Robinson Over" and gob.ev == 0.0
    assert 0.75 < gob.fair_prob < 0.85                         # 1/1.18 and 1/1.21 less the 7% margin
    assert 0.3 < dem.fair_prob < 0.5 and dem.fair_source == "2 books"


class FakeKalshiCandles:
    """Kalshi ladder for Zion: 20+ and 25+ points, priced at scan and at tip."""
    def __init__(self, scan_at, tip):
        self.scan_at, self.tip = scan_at, tip

    def _get(self, path, params):
        if path == "/markets":
            close = (self.tip + timedelta(hours=3)).isoformat().replace("+00:00", "Z")
            return {"markets": [
                {"ticker": f"PTS-ZION-{k}", "event_ticker": "KXNBAPTS-G1", "floor_strike": k - 0.5,
                 "strike_type": "greater", "yes_sub_title": f"Zion Williamson: {k}+ points", "close_time": close}
                for k in (20, 25)]}
        strike = 20 if path.endswith("PTS-ZION-20/candlesticks") else 25
        def candle(at, mid):
            return {"end_period_ts": int(at.timestamp()),
                    "yes_bid": {"close_dollars": f"{mid - 0.01:.2f}"}, "yes_ask": {"close_dollars": f"{mid + 0.01:.2f}"}}
        # 21.5 sits between 19.5 and 24.5; the market moves toward Over by tip
        at_scan = {20: 0.62, 25: 0.38}[strike]
        at_tip = {20: 0.68, 25: 0.44}[strike]
        return {"candlesticks": [candle(self.scan_at + timedelta(minutes=30), at_scan),
                                 candle(self.tip - timedelta(minutes=20), at_tip)]}


def test_closing_line_check_from_kalshi(store):
    from evscan.pp_clv import settle_pp_closing
    pp_poll(store, FakeOdds(), ["nba"], ["player_points"], now=NOW)
    kal = FakeKalshiCandles(NOW, TIP)
    assert settle_pp_closing(store, kal, TIP + timedelta(hours=1)) == 1   # Cade isn't on Kalshi
    close, move = store.execute("select closing_fair_prob, clv from edges where outcome = 'Zion Williamson Over'"
                                ).fetchone()
    assert move > 0.04 and 0.5 < close < 0.7

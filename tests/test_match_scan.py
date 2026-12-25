import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from evscan.cli import DATA, load_saved, main
from evscan.kalshi import KalshiGame, KalshiMarket, group_games, parse_market
from evscan.match import attach_kalshi, label_score, match_games
from evscan.models import Event, Quote
from evscan.scan import US_BOOKS, ScanConfig, find_edges, group_key

US_TARGETS = set(US_BOOKS) | {"kalshi"}

LIVE = Path(__file__).parent / "fixtures" / "live_20261216"
NOW = datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc)


def test_label_score_separates_la_teams():
    assert label_score("Los Angeles L", "Los Angeles Lakers") == 1
    assert label_score("Los Angeles L", "Los Angeles Clippers") < 1
    assert label_score("Los Angeles C", "Los Angeles Clippers") == 1
    assert label_score("New York G", "New York Jets") < 1
    assert label_score("Montreal", "Montréal Canadiens") == 1
    assert label_score("Ohio St.", "Ohio State Buckeyes") == 1


def _game(sport, ticker, labels, start):
    markets = tuple(KalshiMarket(f"{ticker}-{i}", lab, 0.5, 10, 0.5, 0.49, None)
                    for i, lab in enumerate(labels))
    return KalshiGame(ticker, sport, start, markets)


def test_match_uses_time_to_pick_the_right_game():
    t = datetime(2026, 12, 20, 1, 0, tzinfo=timezone.utc)
    early = Event("e1", "nba", t, "Boston Celtics", "Los Angeles Lakers")
    late = Event("e2", "nba", t + timedelta(days=2), "Boston Celtics", "Los Angeles Lakers")
    g = _game("nba", "G", ["Boston", "Los Angeles L"], t + timedelta(days=2, hours=3))
    out = match_games([g], [early, late])
    assert list(out) == ["e2"]


def test_no_match_across_sports_or_wrong_teams():
    t = datetime(2026, 12, 20, 1, 0, tzinfo=timezone.utc)
    ev = Event("e1", "nba", t, "Boston Celtics", "Los Angeles Lakers")
    assert match_games([_game("nhl", "G", ["Boston", "Los Angeles"], t)], [ev]) == {}
    assert match_games([_game("nba", "G", ["Boston", "Los Angeles C"], t)], [ev]) == {}


def test_parse_market_reads_dollar_fields():
    m = parse_market({"ticker": "T", "yes_sub_title": "Denver", "yes_ask_dollars": "0.5500",
                      "no_ask_dollars": "0.4600", "yes_ask_size_fp": "20.00"})
    assert (m.label, m.yes_ask, m.no_ask, m.yes_ask_size) == ("Denver", 0.55, 0.46, 20.0)
    empty = parse_market({"ticker": "T", "yes_sub_title": "X", "yes_ask_dollars": "0.0000"})
    assert empty.yes_ask is None


def test_group_key_pairs_spread_sides():
    t = NOW + timedelta(hours=3)
    home = Quote("e", "nba", t, "H", "A", "b", "spreads", "H", -4.5, 1.9)
    away = Quote("e", "nba", t, "H", "A", "b", "spreads", "A", 4.5, 1.9)
    other = Quote("e", "nba", t, "H", "A", "b", "spreads", "A", 5.5, 1.9)
    assert group_key(home) == group_key(away) != group_key(other)


def test_demo_scan_finds_planted_edges():
    events, games = load_saved(DATA, ["nba"], prefix="demo_")
    assert attach_kalshi(events, games) == 2
    # Kalshi is the only place bets are placed by default
    assert {e.quote.book for e in find_edges(events, ScanConfig(), now=NOW)} == {"kalshi"}
    edges = find_edges(events, ScanConfig(target_books=US_TARGETS), now=NOW)
    picks = {(e.quote.book, e.quote.outcome, e.quote.market) for e in edges}
    assert ("kalshi", "Los Angeles Clippers", "h2h") in picks
    assert ("fanduel", "Los Angeles Lakers", "h2h") in picks
    assert ("draftkings", "Over", "totals") in picks
    # one row per Kalshi bet even though YES on one team equals NO on the other
    kalshi = [e for e in edges if e.quote.book == "kalshi"]
    assert len({e.quote.outcome for e in kalshi}) == len(kalshi)
    # offshore/EU books are not targets by default
    assert all(e.quote.book in US_TARGETS for e in edges)
    for e in edges:
        assert 0.02 <= e.ev <= 0.20
        assert 0 < e.stake <= 20


def test_consensus_fallback_when_no_pinnacle():
    events, _ = load_saved(DATA, ["nba"], prefix="demo_")
    edges = find_edges(events, ScanConfig(target_books=None, allow_consensus=True), now=NOW)
    cons = [e for e in edges if e.fair_source.startswith("consensus")]
    assert cons and cons[0].quote.book == "betmgm"
    no_cons = find_edges(events, ScanConfig(target_books=None), now=NOW)   # the default
    assert not any(e.fair_source.startswith("consensus") for e in no_cons)


def test_stale_quotes_and_started_games_are_skipped():
    events, _ = load_saved(DATA, ["nba"], prefix="demo_")
    assert find_edges(events, ScanConfig(), now=NOW + timedelta(hours=1)) == []
    assert find_edges(events, ScanConfig(), now=NOW + timedelta(days=1)) == []


@pytest.mark.skipif(not LIVE.exists(), reason="live fixture missing")
def test_live_snapshot_matches_every_game_to_kalshi():
    events, games = load_saved(LIVE, ["nba", "nfl", "nhl"])
    assert len(events) > 30
    assert attach_kalshi(events, games) == len(events)
    for e in events:
        for q in e.quotes:
            if q.book == "kalshi":
                assert q.outcome in (e.home_team, e.away_team)


def test_cli_demo_runs(capsys):
    assert main(["--demo", "--sports", "nba", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out and {"ev", "book", "pick", "stake"} <= set(out[0])

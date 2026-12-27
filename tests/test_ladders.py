from datetime import datetime, timedelta, timezone

import pytest

from evscan.ladders import parse_rungs, player_key, price_rungs
from evscan.model import MARGIN_SD, count_over, margin_over, max_gap, normal_over, total_over
from evscan.models import Event, Quote
from evscan.odds import american_to_decimal
from evscan.scan import ScanConfig, find_ladder_edges

NOW = datetime(2026, 12, 16, 20, tzinfo=timezone.utc)
START = NOW + timedelta(hours=4)
SUFFIX = "26DEC16MIAMEM"


# ------------------------------------------------------------------ model
@pytest.mark.parametrize("p", [0.3, 0.5, 0.62])
def test_exact_line_returns_book_probability(p):
    assert normal_over(220.5, p, 220.5, 18) == pytest.approx(p, abs=1e-9)
    assert count_over(24.5, p, 24.5, 2.1) == pytest.approx(p, abs=1e-6)
    assert total_over("nhl", 6.5, p, 6.5) == pytest.approx(p, abs=1e-6)


def test_further_strikes_are_less_likely():
    ps = [count_over(24.5, 0.5, k + 0.5, 2.1) for k in range(20, 30)]
    assert all(a > b for a, b in zip(ps, ps[1:]))
    assert margin_over("nba", 5.5, 0.5, 8.5) < 0.5 < margin_over("nba", 5.5, 0.5, 2.5)
    # an even NBA line 3 points off moves the price roughly 9-10 points
    assert 0.38 < margin_over("nba", 5.5, 0.5, 8.5) < 0.42


def test_nfl_spreads_respect_key_numbers():
    # the book's own line comes back unchanged
    assert margin_over("nfl", 2.5, 0.55, 2.5) == pytest.approx(0.55, abs=1e-6)
    # 3 is the most common NFL margin: Kalshi drops about 7c from -2.5 to -3.5
    across_3 = 0.5 - margin_over("nfl", 2.5, 0.5, 3.5)
    across_5 = margin_over("nfl", 4.5, 0.5, 4.5) - margin_over("nfl", 4.5, 0.5, 5.5)
    assert 0.06 < across_3 < 0.09 and across_5 < 0.03
    assert normal_over(2.5, 0.5, 3.5, MARGIN_SD["nfl"]) > 0.46     # what a smooth curve says
    # a line of exactly 3 refunds pushes, so both neighbours sit about half of P(3) away
    up, down = margin_over("nfl", 3.0, 0.5, 2.5), margin_over("nfl", 3.0, 0.5, 3.5)
    assert up + down == pytest.approx(1, abs=0.01) and 0.06 < up - down < 0.09
    # underdog side is the mirror image
    assert margin_over("nfl", -3.5, 0.5, -2.5) == pytest.approx(0.5 - across_3, abs=0.01)


def test_max_gap_limits():
    # about 1 point from the book's line, 5% for yardage props
    assert max_gap("spread", "nba") == 1.0 and max_gap("total", "nfl") == 1.0
    assert max_gap("prop", "nba", "points", 24.5) == 1.0
    assert max_gap("prop", "nfl", "pass_yds", 250.5) == pytest.approx(12.525)


# ------------------------------------------------------------------ fixtures
def q(book, market, outcome, point, american, player=None):
    return Quote(event_id="ev1", sport="nba", commence_time=START, home_team="Memphis Grizzlies",
                 away_team="Miami Heat", book=book, market=market, outcome=outcome, point=point,
                 decimal=american_to_decimal(american), last_update=NOW, player=player)


def event():
    quotes = [
        q("pinnacle", "spreads", "Memphis Grizzlies", -3.5, -110),
        q("pinnacle", "spreads", "Miami Heat", 3.5, -110),
        q("pinnacle", "totals", "Over", 225.5, -105),
        q("pinnacle", "totals", "Under", 225.5, -115),
        q("draftkings", "player_points", "Over", 24.5, -115, "Ja Morant"),
        q("draftkings", "player_points", "Under", 24.5, -105, "Ja Morant"),
        q("fanduel", "player_points", "Over", 24.5, -110, "Ja Morant"),
        q("fanduel", "player_points", "Under", 24.5, -110, "Ja Morant"),
    ]
    return Event("ev1", "nba", START, "Memphis Grizzlies", "Miami Heat", quotes)


def market(series, strike, sub, yes, no, n):
    return {"ticker": f"{series}-{SUFFIX}-{n}", "event_ticker": f"{series}-{SUFFIX}",
            "floor_strike": strike, "strike_type": "greater", "yes_sub_title": sub,
            "yes_ask_dollars": f"{yes:.2f}", "no_ask_dollars": f"{no:.2f}", "yes_ask_size_fp": "120"}


def rungs():
    return (parse_rungs([market("KXNBASPREAD", 3.5, "Memphis wins by over 3.5 points", 0.50, 0.52, 1),
                         market("KXNBASPREAD", 6.5, "Memphis wins by over 6.5 points", 0.30, 0.72, 2),
                         market("KXNBASPREAD", 20.5, "Memphis wins by over 20.5 points", 0.03, 0.98, 3)],
                        "nba", "KXNBASPREAD")
            + parse_rungs([market("KXNBATOTAL", 225.5, "Over 225.5 points", 0.45, 0.57, 4)],
                          "nba", "KXNBATOTAL")
            + parse_rungs([market("KXNBAPTS", 24.5, "Ja Morant: 25+", 0.44, 0.58, 5),
                           market("KXNBAPTS", 29.5, "Ja Morant: 30+", 0.20, 0.82, 6),
                           market("KXNBAPTS", 24.5, "Desmond Bane: 25+", 0.30, 0.72, 7)],
                          "nba", "KXNBAPTS"))


# ------------------------------------------------------------------ ladders
def test_parse_rungs():
    rs = rungs()
    assert {r.kind for r in rs} == {"spread", "total", "prop"}
    assert all(r.suffix == SUFFIX for r in rs)
    spread = rs[0]
    assert spread.label == "Memphis" and spread.strike == 3.5 and spread.yes_ask == 0.50
    prop = rs[4]
    assert prop.label == "Ja Morant" and prop.odds_market == "player_points" and prop.yes_size == 120
    assert player_key("Jaren Jackson Jr.") == player_key("Jaren Jackson")


def test_pinnacle_only_by_default():
    priced = price_rungs(rungs(), {SUFFIX: event()})
    # Ja Morant only has DraftKings and FanDuel lines, so no price without Pinnacle
    assert not any("Ja Morant" in pq.quote.outcome for pq in priced)
    assert all(pq.source == "pinnacle" for pq in priced)


def test_stale_book_lines_are_not_used():
    price = lambda now: price_rungs(rungs(), {SUFFIX: event()}, allow_consensus=True, now=now,
                                    max_quote_age=timedelta(minutes=10))
    kinds = lambda priced: {pq.quote.market for pq in priced}
    assert kinds(price(NOW + timedelta(minutes=9))) == {"spreads", "totals", "player_points"}
    assert price(NOW + timedelta(minutes=11)) == []


def test_price_rungs_names_picks_and_skips_unpriceable():
    priced = price_rungs(rungs(), {SUFFIX: event()}, allow_consensus=True)
    picks = {pq.quote.outcome: pq for pq in priced}
    # exact lines use the book's devigged probability
    assert picks["Memphis Grizzlies -3.5"].exact and picks["Memphis Grizzlies -3.5"].source == "pinnacle"
    assert picks["Memphis Grizzlies -3.5"].fair_prob == pytest.approx(0.5, abs=1e-9)
    assert "Miami Heat +3.5" in picks and "Under 225.5" in picks
    assert picks["Ja Morant 25+ points"].source == "consensus(2)"
    # 30+ is 5 points from the book's 24.5, 6.5 is 3 from -3.5: too far to price
    assert "Ja Morant 30+ points" not in picks
    assert not any("6.5" in o or "20.5" in o for o in picks)
    assert not any("Desmond Bane" in o for o in picks)
    assert all(pq.quote.book == "kalshi" and pq.quote.kalshi_ticker for pq in priced)


def test_ladder_edges_include_kalshi_fee():
    priced = price_rungs(rungs(), {SUFFIX: event()}, allow_consensus=True)
    edges = find_ladder_edges(priced, ScanConfig(min_edge=0.0), now=NOW)
    by = {e.quote.outcome: e for e in edges}
    # 50c on a fair 50% is negative after the fee, so it is not an edge
    assert "Memphis Grizzlies -3.5" not in by
    # 45c YES on an over the book makes about 51% is
    over = by["Over 225.5"]
    assert 0.03 < over.ev < 0.06 and over.fair_source == "pinnacle"
    # rungs away from the book line are labelled as model-based
    assert all(e.fair_source.endswith("+model") for e in edges if "30+" in e.quote.outcome)
    assert all(e.stake <= 20 for e in edges)

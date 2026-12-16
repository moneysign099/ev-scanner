import pytest

from evscan.odds import (american_to_decimal, decimal_to_american, devig_multiplicative,
                         devig_power, ev_per_dollar, kalshi_ev_per_contract, kalshi_fee,
                         kelly_fraction, overround)


@pytest.mark.parametrize("american,decimal", [(150, 2.5), (-200, 1.5), (100, 2.0), (-110, 1.909091)])
def test_american_decimal_roundtrip(american, decimal):
    assert american_to_decimal(american) == pytest.approx(decimal, abs=1e-6)
    assert decimal_to_american(american_to_decimal(american)) == american


def test_invalid_american():
    with pytest.raises(ValueError):
        american_to_decimal(50)


def test_overround_standard_vig():
    assert overround([1.909091, 1.909091]) == pytest.approx(0.0476, abs=1e-4)


@pytest.mark.parametrize("devig", [devig_multiplicative, devig_power])
def test_devig_sums_to_one_and_keeps_order(devig):
    probs = devig([1.40, 3.10])
    assert sum(probs) == pytest.approx(1)
    assert probs[0] > probs[1]


def test_devig_even_market_is_fifty_fifty():
    assert devig_multiplicative([1.91, 1.91]) == pytest.approx([0.5, 0.5])
    assert devig_power([1.91, 1.91]) == pytest.approx([0.5, 0.5])


def test_power_devig_gives_longshot_less_than_multiplicative():
    mult = devig_multiplicative([1.15, 6.50])
    power = devig_power([1.15, 6.50])
    assert power[1] < mult[1]


def test_ev_per_dollar():
    assert ev_per_dollar(0.5, 2.10) == pytest.approx(0.05)
    assert ev_per_dollar(0.5, 1.90) == pytest.approx(-0.05)


def test_kalshi_fee_matches_published_examples():
    # 0.07 * 100 * 0.5 * 0.5 = $1.75
    assert kalshi_fee(0.50, 100) == pytest.approx(1.75)
    # one contract at 50c: 1.75c rounds up to 2c
    assert kalshi_fee(0.50, 1) == pytest.approx(0.02)
    # cheap contracts pay less
    assert kalshi_fee(0.05, 100) == pytest.approx(0.34)


def test_kalshi_ev_includes_fee():
    # fair 55%, buy at 50c: 5c edge minus 1.75c fee
    assert kalshi_ev_per_contract(0.55, 0.50, 100) == pytest.approx(0.0325)


def test_kelly():
    assert kelly_fraction(0.5, 2.10) == pytest.approx(0.05 / 1.10)
    assert kelly_fraction(0.4, 2.0) == 0.0

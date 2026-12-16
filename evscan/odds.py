"""Odds math: conversions, devigging, expected value, Kalshi fees and Kelly sizing.

All probabilities are floats in [0, 1]. Prices are decimal odds (total payout
per $1 staked, stake included) unless the name says otherwise.
"""
from __future__ import annotations

import math
from typing import Sequence


def american_to_decimal(american: float) -> float:
    if american == 0 or -100 < american < 100:
        raise ValueError(f"invalid American odds: {american}")
    return 1 + (american / 100 if american > 0 else 100 / -american)


def decimal_to_american(decimal: float) -> int:
    if decimal <= 1:
        raise ValueError(f"invalid decimal odds: {decimal}")
    if decimal >= 2:
        return round((decimal - 1) * 100)
    return round(-100 / (decimal - 1))


def implied_prob(decimal: float) -> float:
    return 1 / decimal


def prob_to_decimal(p: float) -> float:
    return 1 / p


def overround(decimals: Sequence[float]) -> float:
    """Bookmaker margin: sum of implied probabilities minus 1."""
    return sum(1 / d for d in decimals) - 1


def devig_multiplicative(decimals: Sequence[float]) -> list[float]:
    """Scale implied probabilities so they sum to 1."""
    raw = [1 / d for d in decimals]
    total = sum(raw)
    return [r / total for r in raw]


def devig_power(decimals: Sequence[float], tol: float = 1e-10) -> list[float]:
    """Find k so that sum(p_i ** k) == 1. Shades longshots more than favorites,
    which matches the favorite-longshot bias better than multiplicative."""
    raw = [1 / d for d in decimals]
    if abs(sum(raw) - 1) < tol:
        return raw
    lo, hi = 0.5, 3.0
    for _ in range(200):
        k = (lo + hi) / 2
        s = sum(r ** k for r in raw)
        if abs(s - 1) < tol:
            break
        # raw values are < 1, so a larger k shrinks the sum
        if s > 1:
            lo = k
        else:
            hi = k
    probs = [r ** k for r in raw]
    total = sum(probs)
    return [p / total for p in probs]


DEVIG_METHODS = {"multiplicative": devig_multiplicative, "power": devig_power}


def ev_per_dollar(fair_prob: float, decimal: float) -> float:
    """Expected profit per $1 staked at the given decimal odds."""
    return fair_prob * (decimal - 1) - (1 - fair_prob)


def kalshi_fee(price: float, contracts: int = 1, rate: float = 0.07) -> float:
    """Kalshi taker fee in dollars for an order, rounded up to the cent.

    price is the contract price in dollars (0.01 to 0.99). Kalshi's default
    taker formula is ceil(rate * C * P * (1 - P)) to the next cent.
    """
    raw = rate * contracts * price * (1 - price)
    return math.ceil(round(raw * 100, 9)) / 100


def kalshi_ev_per_contract(fair_prob: float, price: float, contracts: int = 1,
                           rate: float = 0.07) -> float:
    """Expected profit per contract (pays $1) when buying at price, after fees."""
    fee_each = kalshi_fee(price, contracts, rate) / contracts
    return fair_prob - price - fee_each


def kalshi_effective_decimal(price: float, contracts: int = 1, rate: float = 0.07) -> float:
    """Decimal odds equivalent of buying at price, fee included."""
    cost = price + kalshi_fee(price, contracts, rate) / contracts
    return 1 / cost


def kelly_fraction(fair_prob: float, decimal: float) -> float:
    """Full-Kelly fraction of bankroll; 0 when the bet has no edge."""
    b = decimal - 1
    if b <= 0:
        return 0.0
    f = (b * fair_prob - (1 - fair_prob)) / b
    return max(0.0, f)

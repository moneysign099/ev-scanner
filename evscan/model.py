"""Turn one sportsbook line into a fair price for any Kalshi ladder rung.

Kalshi lists ladders ("Over 239.5", "wins by over 8.5", "Jalen Brunson 25+
points") while books quote one main line. Each function here fits a simple
distribution to the book's devigged line, then reads off the probability at
Kalshi's strike. When the strike equals the book's line the answer is exactly
the book's devigged probability; the further away, the more it relies on the
model, so callers limit how far they extrapolate.
"""
from __future__ import annotations

import math
from statistics import NormalDist

_N = NormalDist()

# Standard deviation of final margin / total by sport (points or goals).
MARGIN_SD = {"nba": 12.5, "ncaab": 11.0, "nfl": 13.5, "ncaaf": 15.5}
TOTAL_SD = {"nba": 18.0, "ncaab": 15.0, "nfl": 13.0, "ncaaf": 16.0}

# Variance / mean for player stats (1 = Poisson). Rough league-wide values.
STAT_DISPERSION = {
    "points": 2.1, "rebounds": 1.3, "assists": 1.25, "threes": 1.05, "pra": 2.4,
    "pass_yds": 18.0, "rush_yds": 15.0, "rec_yds": 16.0, "receptions": 1.1,
    "pass_tds": 1.0, "goals": 1.0, "hockey_points": 1.05, "hockey_assists": 1.0,
    "saves": 1.4,
}


def normal_over(line: float, p_over: float, strike: float, sd: float) -> float:
    """P(X > strike) for X ~ Normal fitted so that P(X > line) = p_over."""
    p_over = min(max(p_over, 1e-4), 1 - 1e-4)
    mean = line + sd * _N.inv_cdf(p_over)
    return 1 - _N.cdf((strike - mean) / sd)


def poisson_cdf(k: int, lam: float) -> float:
    if k < 0:
        return 0.0
    term = total = math.exp(-lam)
    for i in range(1, k + 1):
        term *= lam / i
        total += term
    return min(total, 1.0)


def negbin_cdf(k: int, mean: float, dispersion: float) -> float:
    """P(X <= k) for a negative binomial with the given mean and variance/mean
    ratio; falls back to Poisson when dispersion <= 1."""
    if k < 0:
        return 0.0
    if dispersion <= 1.0001:
        return poisson_cdf(k, mean)
    p = 1 / dispersion                      # success probability
    r = mean * p / (1 - p)                  # number of successes
    # pmf(0) = p^r; pmf(i) = pmf(i-1) * (i - 1 + r) / i * (1 - p)
    term = total = p ** r
    for i in range(1, k + 1):
        term *= (i - 1 + r) / i * (1 - p)
        total += term
    return min(total, 1.0)


def count_over(line: float, p_over: float, strike: float, dispersion: float) -> float:
    """P(X > strike) for a count stat fitted so that P(X > line) = p_over.
    line and strike are half-points (24.5 means 25 or more)."""
    p_over = min(max(p_over, 1e-4), 1 - 1e-4)
    k_line = math.floor(line)

    def over(mean: float) -> float:
        return 1 - negbin_cdf(k_line, mean, dispersion)

    lo, hi = 1e-3, max(4 * line + 10, 10.0)
    for _ in range(100):
        mid = (lo + hi) / 2
        if over(mid) < p_over:
            lo = mid
        else:
            hi = mid
    mean = (lo + hi) / 2
    return 1 - negbin_cdf(math.floor(strike), mean, dispersion)


def total_over(sport: str, line: float, p_over: float, strike: float) -> float | None:
    if sport in TOTAL_SD:
        return normal_over(line, p_over, strike, TOTAL_SD[sport])
    if sport == "nhl":
        return count_over(line, p_over, strike, 1.0)   # goals are close to Poisson
    return None


def margin_over(sport: str, line: float, p_cover: float, strike: float) -> float | None:
    """P(team wins by more than strike) given P(team covers -line) = p_cover."""
    if sport in MARGIN_SD:
        return normal_over(line, p_cover, strike, MARGIN_SD[sport])
    return None


def max_gap(kind: str, sport: str, stat: str | None = None, line: float = 0.0) -> float:
    """How far from the book's line a Kalshi strike may be before the model is
    not trusted: about a third of an SD for game lines (4 points on an NBA
    spread), a quarter of the line (at least 1.5) for props. Wider gaps lean on
    the assumed spread of outcomes, which is where model error grows."""
    if kind == "total":
        return 0.35 * TOTAL_SD.get(sport, 3.0)
    if kind == "spread":
        return 0.35 * MARGIN_SD.get(sport, 3.0)
    return max(1.5, 0.25 * line)

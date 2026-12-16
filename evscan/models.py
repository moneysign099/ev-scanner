from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Quote:
    """One price for one outcome at one venue."""
    event_id: str
    sport: str
    commence_time: datetime
    home_team: str
    away_team: str
    book: str               # e.g. "pinnacle", "draftkings", "kalshi"
    market: str             # "h2h", "spreads", "totals"
    outcome: str            # team name, or "Over"/"Under"
    point: float | None     # spread or total line; None for h2h
    decimal: float          # decimal odds, fees included for Kalshi
    last_update: datetime | None = None
    # Kalshi-only details
    kalshi_ticker: str | None = None
    kalshi_side: str | None = None       # "yes" or "no"
    kalshi_price: float | None = None    # dollars per contract, before fee
    kalshi_size: float | None = None     # contracts available at that price
    player: str | None = None            # player props: whose stat this is


@dataclass(frozen=True)
class Event:
    event_id: str
    sport: str
    commence_time: datetime
    home_team: str
    away_team: str
    quotes: list[Quote] = field(default_factory=list, hash=False, compare=False)


@dataclass(frozen=True)
class Edge:
    quote: Quote
    fair_prob: float
    fair_source: str        # "pinnacle" or "consensus(n)"
    ev: float               # expected profit per $1 staked
    kelly: float            # full-Kelly fraction
    stake: float            # suggested stake in dollars (fractional Kelly)
    consensus_ev: float | None = None   # EV against the average of all books, a stale-line check

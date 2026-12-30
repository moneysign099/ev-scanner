"""Find +EV quotes by comparing every price to a devigged fair line."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .models import Edge, Event, Quote
from .odds import DEVIG_METHODS, ev_per_dollar, kelly_fraction

# Licensed US sportsbooks (Odds API keys) plus Kalshi: the default bet targets.
US_BOOKS = {"draftkings", "fanduel", "betmgm", "williamhill_us", "betrivers", "espnbet",
            "fanatics", "hardrockbet", "ballybet", "betparx", "fliff", "circasports", "kalshi"}

# What the default scan asks The Odds API for: Pinnacle plus the nine biggest US
# books. Ten books bill as one region, so a call costs 3 credits (3 markets).
DEFAULT_FETCH = ["pinnacle", "draftkings", "fanduel", "betmgm", "williamhill_us", "betrivers",
                 "fanatics", "espnbet", "hardrockbet", "ballybet"]

# Books that are never bet targets: the sharp reference and exchanges whose
# quoted prices leave out commission.
NOT_TARGETS = {"pinnacle", "betfair_ex_eu", "betfair_ex_uk", "betfair_ex_au", "matchbook",
               "smarkets", "betfair_sb_uk"}


@dataclass
class ScanConfig:
    sharp_book: str = "pinnacle"
    devig: str = "power"            # multiplicative overrates longshots
    min_edge: float = 0.01          # 1% EV per $1 (model 2.0; was 2%)
    max_edge: float = 0.20          # above this it is almost always stale or bad data
    max_quote_age: timedelta = timedelta(minutes=10)
    consensus_min_books: int = 3    # fallback fair line when the sharp book is missing
    # Pinnacle only by default: averaged US-book prices lost badly in the first
    # 45 graded bets (7-15, -9.4 units vs 12-11, +1.9 for Pinnacle).
    allow_consensus: bool = False
    target_books: set[str] | None = field(default_factory=lambda: {"kalshi"})  # None = all
    bankroll: float = 1000.0
    kelly_multiplier: float = 0.25
    max_stake_fraction: float = 0.02
    markets: set[str] = field(default_factory=lambda: {"h2h", "spreads", "totals"})
    # Also keep this many of the best-priced bets below min_edge ("best of the
    # rest"), so a scan always shows something; they are stored apart from edges.
    best_of_rest: int = 25


def group_key(q: Quote) -> tuple:
    """Quotes that price the same proposition share a key: the two sides of a
    spread share the home team's line; both sides of a total share the total."""
    if q.book == "kalshi" and q.market != "h2h":
        return (q.market, q.point)      # a Kalshi ladder rung is its own proposition
    if q.market == "spreads" and q.point is not None:
        home_line = q.point if q.outcome == q.home_team else -q.point
        return (q.market, round(home_line, 2))
    if q.market == "totals":
        return (q.market, q.point)
    return (q.market, None)


def _full_set(quotes: list[Quote], outcomes: set[str]) -> dict[str, Quote] | None:
    by_outcome = {q.outcome: q for q in quotes}
    return by_outcome if set(by_outcome) == outcomes else None


def fair_line(quotes: list[Quote], cfg: ScanConfig) -> tuple[dict[str, float], str, datetime | None] | None:
    """Fair probability per outcome for one proposition."""
    devig = DEVIG_METHODS[cfg.devig]
    outcomes = {q.outcome for q in quotes}
    if len(outcomes) != 2:
        return None
    by_book: dict[str, list[Quote]] = defaultdict(list)
    for q in quotes:
        by_book[q.book].append(q)

    sharp = _full_set(by_book.get(cfg.sharp_book, []), outcomes)
    if sharp:
        names = sorted(sharp)
        probs = devig([sharp[n].decimal for n in names])
        updated = min((sharp[n].last_update for n in names if sharp[n].last_update), default=None)
        return dict(zip(names, probs)), cfg.sharp_book, updated

    if not cfg.allow_consensus:
        return None
    cons = consensus_line(by_book, outcomes, cfg)
    return (cons[0], f"consensus({cons[1]})", None) if cons else None


def consensus_line(by_book: dict[str, list[Quote]], outcomes: set[str],
                   cfg: ScanConfig) -> tuple[dict[str, float], int] | None:
    """Average devigged probability across books with both sides posted."""
    devig = DEVIG_METHODS[cfg.devig]
    sums, n = defaultdict(float), 0
    for book, qs in by_book.items():
        if book == "kalshi" or book in NOT_TARGETS:
            continue
        full = _full_set(qs, outcomes)
        if not full:
            continue
        names = sorted(full)
        for name, p in zip(names, devig([full[x].decimal for x in names])):
            sums[name] += p
        n += 1
    if n < cfg.consensus_min_books:
        return None
    return {k: v / n for k, v in sums.items()}, n


def is_target(book: str, cfg: ScanConfig) -> bool:
    if book in NOT_TARGETS or book == cfg.sharp_book:
        return False
    return cfg.target_books is None or book in cfg.target_books


@dataclass(frozen=True)
class FairLine:
    event_id: str
    market: str
    point_key: float | None   # home spread line or total; None for moneyline
    outcome: str
    fair_prob: float
    source: str


def find_edges(events: list[Event], cfg: ScanConfig, now: datetime | None = None,
               fair_out: list[FairLine] | None = None) -> list[Edge]:
    """Return +EV quotes, best first. If fair_out is given, every fair line
    computed is appended to it (used to record closing lines)."""
    now = now or datetime.now(timezone.utc)
    edges = []
    for ev in events:
        if ev.commence_time <= now:      # pregame only; in-play feeds lag too much
            continue
        groups: dict[tuple, list[Quote]] = defaultdict(list)
        for q in ev.quotes:
            if q.market in cfg.markets:
                groups[group_key(q)].append(q)
        for gkey, qs in groups.items():
            fair = fair_line(qs, cfg)
            if not fair:
                continue
            probs, source, sharp_updated = fair
            if sharp_updated and now - sharp_updated > cfg.max_quote_age:
                continue
            if fair_out is not None:
                fair_out.extend(FairLine(ev.event_id, gkey[0], gkey[1], o, p, source)
                                for o, p in probs.items())
            by_book: dict[str, list[Quote]] = defaultdict(list)
            for q in qs:
                by_book[q.book].append(q)
            cons = consensus_line(by_book, set(probs), cfg)
            best: dict[tuple, Edge] = {}
            for q in qs:
                if not is_target(q.book, cfg) or q.outcome not in probs:
                    continue
                if q.last_update and now - q.last_update > cfg.max_quote_age:
                    continue
                p = probs[q.outcome]
                ev_ = ev_per_dollar(p, q.decimal)
                if not (cfg.min_edge <= ev_ <= cfg.max_edge):
                    continue
                k = kelly_fraction(p, q.decimal)
                stake = cfg.bankroll * min(k * cfg.kelly_multiplier, cfg.max_stake_fraction)
                cons_ev = ev_per_dollar(cons[0][q.outcome], q.decimal) if cons else None
                edge = Edge(q, p, source, ev_, k, round(stake, 2), cons_ev)
                # Kalshi YES on one team and NO on the other are the same bet: keep the better
                key = (q.book, q.outcome)
                if key not in best or edge.ev > best[key].ev:
                    best[key] = edge
            edges.extend(best.values())
    edges.sort(key=lambda e: e.ev, reverse=True)
    return edges


def find_ladder_edges(priced, cfg: ScanConfig, now: datetime | None = None,
                      fair_out: list[FairLine] | None = None) -> list[Edge]:
    """Edges among priced Kalshi ladder quotes (spreads, totals, props)."""
    now = now or datetime.now(timezone.utc)
    edges = []
    for pq in priced:
        q = pq.quote
        if q.commence_time <= now:
            continue
        if fair_out is not None:
            fair_out.append(FairLine(q.event_id, q.market, q.point, q.outcome, pq.fair_prob,
                                     pq.source))
        ev_ = ev_per_dollar(pq.fair_prob, q.decimal)
        if not (cfg.min_edge <= ev_ <= cfg.max_edge):
            continue
        k = kelly_fraction(pq.fair_prob, q.decimal)
        stake = cfg.bankroll * min(k * cfg.kelly_multiplier, cfg.max_stake_fraction)
        source = pq.source if pq.exact else f"{pq.source}+model"
        edges.append(Edge(q, pq.fair_prob, source, ev_, k, round(stake, 2), None))
    edges.sort(key=lambda e: e.ev, reverse=True)
    return edges

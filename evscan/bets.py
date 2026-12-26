"""Settle logged bets from Kalshi's public market results.

Uses no Odds API credits: Kalshi's market data is free. A bet is settled
once its market is finalized; profit includes the taker fee paid. Closing-line
value compares the price paid with the last fair line captured before the
game started (only as good as the last scan before start).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from .kalshi import KalshiClient
from .odds import kalshi_effective_decimal
from .store import Store

log = logging.getLogger(__name__)


def bet_pnl(side: str, result, price: float, contracts: int, fee: float) -> float:
    """Profit in dollars. result is yes, no, void, or the dollars a YES contract
    paid when Kalshi settled the market at a value (see yes_value)."""
    if result == "void":
        return 0.0
    paid = side_value(result, side)
    return round(contracts * paid - contracts * price - fee, 2)


def yes_value(m: dict):
    """What one YES contract paid on a settled market: 1.0 or 0.0, the
    settlement value for a "scalar" result (a player prop where the player was
    ruled out pays a set amount, e.g. $0.23), "void", or None if not settled."""
    if m.get("status") not in ("finalized", "settled"):
        return None
    r = m.get("result")
    if r in ("yes", "no"):
        return 1.0 if r == "yes" else 0.0
    if r == "void":
        return "void"
    if r == "scalar":
        try:
            return min(max(float(m.get("settlement_value_dollars")), 0.0), 1.0)
        except (TypeError, ValueError):
            return None
    return None


def side_value(result, side: str) -> float:
    """What one contract on `side` paid. result is yes/no or a YES value."""
    v = 1.0 if result == "yes" else 0.0 if result == "no" else float(result)
    return v if side == "yes" else 1.0 - v


def _results(kalshi: KalshiClient, tickers) -> dict:
    """yes_value for each ticker that has settled."""
    out = {}
    for t in set(tickers):
        try:
            m = kalshi.get_market(t)
        except Exception as exc:
            log.warning("kalshi %s: %s", t, exc)
            continue
        v = yes_value(m)
        if v is not None:
            out[t] = v
    return out


def settle_edges(store: Store, kalshi: KalshiClient, now: datetime | None = None) -> int:
    """Record how every flagged bet turned out, placed or not, as profit on a
    flat 1-unit stake at the price it was flagged at (fee included)."""
    now = now or datetime.now(timezone.utc)
    rows = store.unsettled_edges(now)
    results = _results(kalshi, [r[1] for r in rows])
    done = 0
    for key, ticker, side, decimal in rows:
        res = results.get(ticker)
        if res is None:
            continue
        if res == "void":
            store.settle_edge(key, "void", 0.0, now)
        else:
            # a 1-unit stake buys decimal units of payout per $1 a contract pays
            units = round(side_value(res, side) * decimal - 1, 4)
            store.settle_edge(key, "won" if units > 0 else "lost", units, now)
        done += 1
    store.commit()
    return done


def settle_bets(store: Store, kalshi: KalshiClient, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    done = 0
    for b in store.open_bets(now):
        updates = {}
        if b["closing_fair_prob"] is None:
            fair = store.closing_fair(b["event_id"], b["market"], b["point"], b["outcome"],
                                      b["commence_time"])
            if fair is not None:
                dec = kalshi_effective_decimal(b["price"], max(b["contracts"], 1))
                updates.update(closing_fair_prob=fair, clv=fair * dec - 1)
        try:
            m = kalshi.get_market(b["kalshi_ticker"])
        except Exception as exc:
            log.warning("bet %s: %s", b["id"], exc)
            m = None
        result = yes_value(m or {})
        if result is not None:
            pnl = bet_pnl(b["kalshi_side"], result, b["price"], b["contracts"], b["fee"])
            updates.update(result="void" if result == "void" else "won" if pnl > 0 else "lost",
                           pnl=pnl, settled_at=now)
            done += 1
        if updates:
            store.update_bet(b["id"], **updates)
    return done

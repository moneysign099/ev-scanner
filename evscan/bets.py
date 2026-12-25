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


def bet_pnl(side: str, result: str, price: float, contracts: int, fee: float) -> float:
    """Profit in dollars. result is Kalshi's market result: yes, no or void."""
    if result == "void":
        return 0.0
    won = result == side
    return round(contracts * (1 - price) - fee if won else -(contracts * price) - fee, 2)


def _results(kalshi: KalshiClient, tickers) -> dict[str, str]:
    """Kalshi result (yes, no, void) for each ticker that has settled."""
    out = {}
    for t in set(tickers):
        try:
            m = kalshi.get_market(t)
        except Exception as exc:
            log.warning("kalshi %s: %s", t, exc)
            continue
        if m.get("status") in ("finalized", "settled") and m.get("result") in ("yes", "no", "void"):
            out[t] = m["result"]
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
            won = res == side
            store.settle_edge(key, "won" if won else "lost", round(decimal - 1 if won else -1.0, 4), now)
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
        status, result = (m or {}).get("status"), (m or {}).get("result")
        if status in ("finalized", "settled") and result in ("yes", "no", "void"):
            won = result == b["kalshi_side"]
            updates.update(result="void" if result == "void" else "won" if won else "lost",
                           pnl=bet_pnl(b["kalshi_side"], result, b["price"], b["contracts"], b["fee"]),
                           settled_at=now)
            done += 1
        if updates:
            store.update_bet(b["id"], **updates)
    return done

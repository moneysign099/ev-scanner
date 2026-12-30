"""Closing-line check for PrizePicks picks, from Kalshi's player prop markets (free).

Did the market move toward a pick between the scan and tip-off? Kalshi lists
ladders for the same players ("Luka Doncic: 30+ points"). For each pick we read
Kalshi's mid price at the scan and just before tip, at PrizePicks' line
(exact, or interpolated in log-odds between Kalshi's neighbouring strikes),
and record the change in the pick's implied chance. A pick "beat the close"
when that change is positive. Measuring both ends on Kalshi cancels any gap
between Kalshi and the books the scan priced from.

Stored on the pick: closing_fair_prob = Kalshi's chance for the pick's side
just before tip; clv = that minus Kalshi's chance at the scan (points of chance).
"""
from __future__ import annotations

import logging
import math
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from .boxscores import norm_name
from .kalshi import KalshiClient
from .ladders import LADDER_SERIES
from .store import Store

log = logging.getLogger(__name__)

SERIES_FOR = {(sport, odds_market): series
              for sport, cfg in LADDER_SERIES.items()
              for series, (_, odds_market, _) in cfg.get("props", {}).items()}
MAX_INTERP = 6.0           # widest gap between Kalshi strikes we interpolate across
STALE = timedelta(hours=3)  # a quote older than this isn't the "close"
GIVE_UP = timedelta(hours=12)


def _mid(candle: dict) -> float | None:
    try:
        bid = float(candle["yes_bid"]["close_dollars"])
        ask = float(candle["yes_ask"]["close_dollars"])
    except (KeyError, TypeError, ValueError):
        return None
    if ask <= 0 or ask - bid > 0.10:          # no real two-sided quote
        return None
    return (bid + ask) / 2


def price_at(candles: list[dict], when: datetime) -> float | None:
    """Kalshi mid from the last hourly candle ending at or before `when`."""
    ts = when.timestamp()
    best = None
    for c in candles:
        end = c.get("end_period_ts", 0)
        if end <= ts and ts - end <= STALE.total_seconds() and (m := _mid(c)) is not None:
            if best is None or end > best[0]:
                best = (end, m)
    return best[1] if best else None


def _logit(p: float) -> float:
    p = min(max(p, 0.005), 0.995)
    return math.log(p / (1 - p))


def at_line(ladder: dict[float, float], line: float) -> float | None:
    """Chance of Over at `line` from {strike: P(Over strike)}."""
    if line in ladder:
        return ladder[line]
    lo = max((s for s in ladder if s < line), default=None)
    hi = min((s for s in ladder if s > line), default=None)
    if lo is None or hi is None or hi - lo > MAX_INTERP:
        return None
    w = (line - lo) / (hi - lo)
    return 1 / (1 + math.exp(-((1 - w) * _logit(ladder[lo]) + w * _logit(ladder[hi]))))


def _get(kalshi: KalshiClient, path: str, params: dict, tries: int = 5) -> dict:
    """Kalshi GET with a pause between calls and backoff on rate limits (429)."""
    for i in range(tries):
        time.sleep(0.5)
        try:
            return kalshi._get(path, params)
        except Exception as exc:
            if "429" not in str(exc) or i == tries - 1:
                raise
            time.sleep(2 ** (i + 1))
    return {}


def _candles(kalshi: KalshiClient, series: str, ticker: str, start: datetime, end: datetime):
    data = _get(kalshi, f"/series/{series}/markets/{ticker}/candlesticks",
                       {"start_ts": int(start.timestamp()), "end_ts": int(end.timestamp()),
                        "period_interval": 60})
    return data.get("candlesticks", [])


def settle_pp_closing(store: Store, kalshi: KalshiClient, now: datetime | None = None) -> int:
    """Record the closing-line move for PrizePicks picks whose game has started."""
    now = now or datetime.now(timezone.utc)
    picks = store.unclosed_pp(now, now - GIVE_UP)
    groups = defaultdict(list)
    for p in picks:
        if (series := SERIES_FOR.get((p["sport"], p["market"]))):
            groups[series].append(p)
    done = 0
    for series, rows in groups.items():
        tips = [r["commence_time"] for r in rows]
        try:
            markets = _get(kalshi, "/markets", {
                "series_ticker": series, "limit": 1000,
                "min_close_ts": int(min(tips).timestamp()),
                "max_close_ts": int((max(tips) + timedelta(hours=8)).timestamp())}).get("markets", [])
        except Exception as exc:
            log.warning("kalshi %s: %s", series, exc)
            continue
        # (player, game day) -> {strike: ticker}
        ladders: dict[tuple[str, str], dict[float, str]] = defaultdict(dict)
        closes: dict[str, datetime] = {}
        for m in markets:
            try:
                closes[m["event_ticker"]] = datetime.fromisoformat(m["close_time"].replace("Z", "+00:00"))
            except (KeyError, ValueError, AttributeError):
                pass
            if m.get("strike_type") not in ("greater", None) or m.get("floor_strike") is None:
                continue
            player = norm_name((m.get("yes_sub_title") or "").split(":")[0])
            ladders[(player, m["event_ticker"])][float(m["floor_strike"])] = m["ticker"]
        for r in rows:
            player, side = r["outcome"].rsplit(" ", 1)
            tip = r["commence_time"]
            found = [(ev, lad) for (pl, ev), lad in ladders.items()
                     if pl == norm_name(player) and ev in closes
                     and tip <= closes[ev] <= tip + timedelta(hours=8)]
            if len(found) != 1:
                continue                     # not on Kalshi, or ambiguous
            lad = found[0][1]
            near = sorted(lad, key=lambda s: abs(s - r["point"]))[:2]
            scan_at = r["first_seen_at"]
            at_scan, at_close = {}, {}
            for strike in near:
                try:
                    cs = _candles(kalshi, series, lad[strike], scan_at - timedelta(hours=2), tip)
                except Exception as exc:
                    log.warning("candles %s: %s", lad[strike], exc)
                    continue
                if (a := price_at(cs, scan_at + timedelta(hours=1))) is not None:
                    at_scan[strike] = a
                if (c := price_at(cs, tip)) is not None:
                    at_close[strike] = c
            p0, p1 = at_line(at_scan, r["point"]), at_line(at_close, r["point"])
            if p0 is None or p1 is None:
                continue
            if side == "Under":
                p0, p1 = 1 - p0, 1 - p1
            store.set_pp_close(r["edge_key"], round(p1, 4), round(p1 - p0, 4), now)
            done += 1
    store.commit()
    return done

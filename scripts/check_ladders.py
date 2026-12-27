"""Check the model's assumed spread of outcomes against Kalshi's closing prices.

For every settled game it takes the ladder rung nearest 50c as "the book's
line", prices the neighbouring rungs with evscan.model, and compares them with
Kalshi's own closing prices and with what happened. Free (no Odds API calls),
but Kalshi's rate limit makes a full series take a few minutes.

    python scripts/check_ladders.py KXNFLSPREAD KXNBAPTS --tips 40
"""
from __future__ import annotations

import argparse
import math
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta

import requests

from evscan.kalshi import BASE_URL
from evscan.ladders import LADDER_SERIES
from evscan.model import STAT_DISPERSION, count_over, margin_over, max_gap, total_over

START_LAG = timedelta(hours=3)      # occurrence_datetime is the scheduled start + 3h


def get(session, path, **params):
    while True:
        r = session.get(BASE_URL + path, params=params, timeout=40)
        if r.status_code == 429:
            time.sleep(float(r.headers.get("x-ratelimit-reset", 2)) + 0.05)
            continue
        r.raise_for_status()
        return r.json()


def settled(session, series):
    cursor = None
    while True:
        page = get(session, "/markets", series_ticker=series, status="settled", limit=1000,
                   **({"cursor": cursor} if cursor else {}))
        yield from page["markets"]
        cursor = page.get("cursor")
        if not cursor or not page["markets"]:
            return


def closing_ladders(session, series, tips):
    """{(event, who): [(strike, closing middle, 1 if YES won)]} for the latest games."""
    by_tip = defaultdict(dict)
    for m in settled(session, series):
        if not m.get("occurrence_datetime") or m["result"] not in ("yes", "no"):
            continue
        tip = datetime.fromisoformat(m["occurrence_datetime"].replace("Z", "+00:00")) - START_LAG
        if datetime.fromisoformat(m["open_time"].replace("Z", "+00:00")) < tip:
            by_tip[int(tip.timestamp())][m["ticker"]] = m
    out = defaultdict(list)
    for ts in sorted(by_tip, reverse=True)[:tips]:
        markets = by_tip[ts]
        tickers = list(markets)
        for i in range(0, len(tickers), 100):
            page = get(session, "/markets/candlesticks", market_tickers=",".join(tickers[i:i + 100]),
                       start_ts=ts - 3600, end_ts=ts, period_interval=60)
            for x in page.get("markets", []):
                done = [c for c in x["candlesticks"] if c["end_period_ts"] <= ts]
                if not done:
                    continue
                bid = float(done[-1]["yes_bid"]["close_dollars"] or 0)
                ask = float(done[-1]["yes_ask"]["close_dollars"] or 0)
                if not 0.02 < bid <= ask < 0.98 or ask - bid > 0.05:
                    continue
                m = markets[x["market_ticker"]]
                sub = m["yes_sub_title"]
                who = re.split(r"\s+wins by|:", sub)[0] if re.search(r"wins by|:", sub) else ""
                out[(m["event_ticker"], who)].append(
                    (m["floor_strike"], (bid + ask) / 2, m["result"] == "yes"))
    return out


def pricer(series):
    for sport, cfg in LADDER_SERIES.items():
        if series == cfg.get("spread"):
            return lambda *a: margin_over(sport, *a), lambda line: max_gap("spread", sport)
        if series == cfg.get("total"):
            return lambda *a: total_over(sport, *a), lambda line: max_gap("total", sport)
        if series in cfg["props"]:
            stat = cfg["props"][series][0]
            return (lambda *a: count_over(*a, STAT_DISPERSION[stat]),
                    lambda line: max_gap("prop", sport, stat, line))
    raise SystemExit(f"unknown series {series}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("series", nargs="+")
    ap.add_argument("--tips", type=int, default=40, help="how many start times back to read")
    args = ap.parse_args()
    session = requests.Session()
    for series in args.series:
        price, gap = pricer(series)
        ladders = closing_ladders(session, series, args.tips)
        for label, limit in (("priced live (inside max_gap)", gap), ("three times further", lambda x: 3 * gap(x))):
            err, loss = [], []
            for rungs in ladders.values():
                line, p, _ = min(rungs, key=lambda r: abs(r[1] - 0.5))
                for strike, mid, won in rungs:
                    if strike == line or abs(strike - line) > limit(line):
                        continue
                    q = min(max(price(line, p, strike), 0.005), 0.995)
                    err.append(q - mid)
                    loss.append(-math.log(q if won else 1 - q))
            if err:
                rmse = math.sqrt(sum(e * e for e in err) / len(err))
                far = sum(abs(e) >= 0.03 for e in err) / len(err)
                print(f"{series} {label}: {len(err)} rungs, typical miss {rmse * 100:.1f}c, "
                      f"3c or more off {far:.0%}, log loss {sum(loss) / len(loss):.4f}")


if __name__ == "__main__":
    main()

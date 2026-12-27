"""Kalshi ladder markets: spreads, totals and player props.

Every Kalshi ladder market is a binary contract on "X > strike". This module
reads them, ties them to the sportsbook game they belong to, prices each rung
from the books' lines (via evscan.model), and returns Kalshi quotes with fair
probabilities attached.
"""
from __future__ import annotations

import logging
import math
import re
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from .match import label_score, tokens
from .model import (STAT_DISPERSION, count_over, margin_over, max_gap, total_over)
from .models import Event, Quote
from .odds import DEVIG_METHODS, kalshi_effective_decimal

log = logging.getLogger(__name__)

# sport -> kind -> series; props map series -> (stat, Odds API market key, unit word)
LADDER_SERIES = {
    "nba": {
        "spread": "KXNBASPREAD", "total": "KXNBATOTAL",
        "props": {
            "KXNBAPTS": ("points", "player_points", "points"),
            "KXNBAREB": ("rebounds", "player_rebounds", "rebounds"),
            "KXNBAAST": ("assists", "player_assists", "assists"),
            "KXNBA3PT": ("threes", "player_threes", "threes"),
            "KXNBAPRA": ("pra", "player_points_rebounds_assists", "pts+reb+ast"),
        },
    },
    "nfl": {
        "spread": "KXNFLSPREAD", "total": "KXNFLTOTAL",
        "props": {
            "KXNFLPASSYDS": ("pass_yds", "player_pass_yds", "passing yds"),
            "KXNFLRSHYDS": ("rush_yds", "player_rush_yds", "rushing yds"),
            "KXNFLRECYDS": ("rec_yds", "player_reception_yds", "receiving yds"),
            "KXNFLREC": ("receptions", "player_receptions", "receptions"),
            "KXNFLPASSTDS": ("pass_tds", "player_pass_tds", "passing TDs"),
        },
    },
    "nhl": {
        "total": "KXNHLTOTAL",
        "props": {
            "KXNHLGOAL": ("goals", "player_goals", "goals"),
            "KXNHLPTS": ("hockey_points", "player_points", "points"),
            "KXNHLAST": ("hockey_assists", "player_assists", "assists"),
            "KXNHLSAVE": ("saves", "player_total_saves", "saves"),
        },
    },
}

# Props are priced in this order when credits are short (points first).
PROP_PRIORITY = ["player_points", "player_pass_yds", "player_rebounds", "player_assists",
                 "player_reception_yds", "player_rush_yds", "player_threes",
                 "player_points_rebounds_assists", "player_receptions", "player_goals",
                 "player_total_saves", "player_pass_tds"]


@dataclass(frozen=True)
class Rung:
    ticker: str
    suffix: str            # game part of the event ticker, shared across series
    sport: str
    kind: str              # spread, total, prop
    strike: float          # YES pays if the stat is above this
    label: str             # team (spread) or player (prop); "" for totals
    stat: str | None       # model stat for props
    odds_market: str | None  # Odds API market key for props
    unit: str
    yes_ask: float | None
    no_ask: float | None
    yes_size: float | None


def _dollars(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if 0 < f < 1 else None


def parse_rungs(markets: list[dict], sport: str, series: str) -> list[Rung]:
    cfg = LADDER_SERIES[sport]
    if series == cfg.get("spread"):
        kind, stat, odds_market, unit = "spread", None, None, "points"
    elif series == cfg.get("total"):
        kind, stat, odds_market, unit = "total", None, None, "goals" if sport == "nhl" else "points"
    else:
        kind = "prop"
        stat, odds_market, unit = cfg["props"][series]
    out = []
    for m in markets:
        strike = m.get("floor_strike")
        if strike is None or m.get("strike_type") not in ("greater", None):
            continue
        sub = (m.get("yes_sub_title") or "").strip()
        if kind == "prop":
            label = sub.split(":")[0].strip()
        elif kind == "spread":
            label = re.split(r"\s+wins by", sub)[0].strip()
        else:
            label = ""
        size = m.get("yes_ask_size_fp")
        out.append(Rung(m["ticker"], m["event_ticker"].split("-", 1)[1], sport, kind,
                        float(strike), label, stat, odds_market, unit,
                        _dollars(m.get("yes_ask_dollars")), _dollars(m.get("no_ask_dollars")),
                        float(size) if size not in (None, "") else None))
    return out


def player_key(name: str) -> str:
    drop = {"jr", "sr", "ii", "iii", "iv"}
    return " ".join(t for t in tokens(name) if t not in drop)


# ---------------------------------------------------------------- fair lines
def _pairs(quotes: list[Quote], cfg_devig: str):
    """Yield (book, line, p_over) for each book quoting both sides at one line."""
    devig = DEVIG_METHODS[cfg_devig]
    by = defaultdict(dict)
    for q in quotes:
        by[(q.book, q.point)][q.outcome] = q
    for (book, point), sides in by.items():
        if point is None or len(sides) != 2:
            continue
        names = sorted(sides)
        probs = dict(zip(names, devig([sides[n].decimal for n in names])))
        yield book, point, probs


def _blend(estimates: list[tuple[str, float]], sharp: str,
           allow_consensus: bool = False) -> tuple[float, str] | None:
    if not estimates:
        return None
    sharp_vals = [p for b, p in estimates if b == sharp]
    if sharp_vals:
        return sum(sharp_vals) / len(sharp_vals), sharp
    if not allow_consensus:
        return None
    books = {b for b, _ in estimates}
    if len(books) < 2:
        return None
    return sum(p for _, p in estimates) / len(estimates), f"consensus({len(books)})"


def fair_for_rung(rung: Rung, event: Event, team: str | None, devig: str = "power",
                  sharp: str = "pinnacle",
                  allow_consensus: bool = False) -> tuple[float, str, bool] | None:
    """(probability YES wins, source, exact) or None when it can't be priced
    safely. exact is True when a book quotes Kalshi's strike itself."""
    ests: list[tuple[str, float]] = []
    exact = False
    if rung.kind == "total":
        qs = [q for q in event.quotes if q.market == "totals" and q.book != "kalshi"]
        for book, line, probs in _pairs(qs, devig):
            if "Over" not in probs or abs(rung.strike - line) > max_gap("total", rung.sport):
                continue
            p = total_over(rung.sport, line, probs["Over"], rung.strike)
            if p is not None:
                ests.append((book, p))
                exact |= line == rung.strike
    elif rung.kind == "spread" and team:
        qs = [q for q in event.quotes if q.market == "spreads" and q.book != "kalshi"]
        by_book = defaultdict(list)
        for q in qs:
            by_book[q.book].append(q)
        devig_fn = DEVIG_METHODS[devig]
        for book, bq in by_book.items():
            mine = [q for q in bq if q.outcome == team]
            other = [q for q in bq if q.outcome != team]
            for q in mine:
                opp = next((o for o in other if o.point == -q.point), None)
                if opp is None:
                    continue
                p_cover = devig_fn([q.decimal, opp.decimal])[0]
                line = -q.point          # team covers -> wins by more than -point
                if abs(rung.strike - line) > max_gap("spread", rung.sport):
                    continue
                p = margin_over(rung.sport, line, p_cover, rung.strike)
                if p is not None:
                    ests.append((book, p))
                    exact |= line == rung.strike
    elif rung.kind == "prop":
        want = player_key(rung.label)
        qs = [q for q in event.quotes if q.market == rung.odds_market and q.player
              and player_key(q.player) == want]
        disp = STAT_DISPERSION[rung.stat]
        for book, line, probs in _pairs(qs, devig):
            if "Over" not in probs:
                continue
            if abs(rung.strike - line) > max_gap("prop", rung.sport, rung.stat, line):
                continue
            ests.append((book, count_over(line, probs["Over"], rung.strike, disp)))
            exact |= line == rung.strike
    blended = _blend(ests, sharp, allow_consensus)
    if not blended:
        return None
    p, source = blended
    if not 0.03 <= p <= 0.97:
        return None
    return p, source, exact


# ------------------------------------------------------------- Kalshi quotes
def _picks(rung: Rung, event: Event, team: str | None) -> tuple[str, str]:
    n = math.floor(rung.strike) + 1
    if rung.kind == "total":
        return f"Over {rung.strike:g}", f"Under {rung.strike:g}"
    if rung.kind == "spread":
        other = event.away_team if team == event.home_team else event.home_team
        return f"{team} -{rung.strike:g}", f"{other} +{rung.strike:g}"
    return f"{rung.label} {n}+ {rung.unit}", f"{rung.label} under {n} {rung.unit}"


def market_name(rung: Rung) -> str:
    return {"spread": "spreads", "total": "totals"}.get(rung.kind, rung.odds_market or "prop")


@dataclass(frozen=True)
class PricedQuote:
    quote: Quote
    fair_prob: float
    source: str
    exact: bool


def price_rungs(rungs: list[Rung], events_by_suffix: dict[str, Event], devig: str = "power",
                fee_contracts: int = 100, allow_consensus: bool = False,
                now: datetime | None = None,
                max_quote_age: timedelta | None = None) -> list[PricedQuote]:
    """Price every rung that has a book line close enough. With now and
    max_quote_age, book quotes older than that are ignored."""
    if now and max_quote_age:
        events_by_suffix = {
            s: replace(ev, quotes=[q for q in ev.quotes
                                   if not q.last_update or now - q.last_update <= max_quote_age])
            for s, ev in events_by_suffix.items()}
    out = []
    for r in rungs:
        ev = events_by_suffix.get(r.suffix)
        if ev is None:
            continue
        team = None
        if r.kind == "spread":
            scores = {t: label_score(r.label, t) for t in (ev.home_team, ev.away_team)}
            team = max(scores, key=scores.get)
            if scores[team] < 1:
                continue
        fair = fair_for_rung(r, ev, team, devig, allow_consensus=allow_consensus)
        if not fair:
            continue
        p_yes, source, exact = fair
        yes_pick, no_pick = _picks(r, ev, team)
        for side, price, pick, p, size in (("yes", r.yes_ask, yes_pick, p_yes, r.yes_size),
                                           ("no", r.no_ask, no_pick, 1 - p_yes, None)):
            if price is None:
                continue
            q = Quote(event_id=ev.event_id, sport=ev.sport, commence_time=ev.commence_time,
                      home_team=ev.home_team, away_team=ev.away_team, book="kalshi",
                      market=market_name(r), outcome=pick, point=r.strike,
                      decimal=kalshi_effective_decimal(price, fee_contracts),
                      kalshi_ticker=r.ticker, kalshi_side=side, kalshi_price=price,
                      kalshi_size=size, player=r.label if r.kind == "prop" else None)
            out.append(PricedQuote(q, p, source, exact))
    return out

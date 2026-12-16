"""Match Kalshi game markets to sportsbook events and turn them into Quotes."""
from __future__ import annotations

import logging
import re
import unicodedata
from datetime import timedelta

from .kalshi import KalshiGame
from .models import Event, Quote
from .odds import kalshi_effective_decimal

log = logging.getLogger(__name__)

MAX_TIME_GAP = timedelta(hours=18)


def tokens(name: str) -> list[str]:
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    name = name.replace("&", " and ").replace(".", " ")
    return [t for t in re.split(r"[^a-z0-9]+", name) if t]


def label_score(label: str, team: str) -> float:
    """Share of the label's words found in the team name. A short word counts
    when it starts a team word, so Kalshi's 'Los Angeles L' fits 'Los Angeles
    Lakers' fully but 'Los Angeles Clippers' only 2 of 3."""
    lt, free = tokens(label), tokens(team)
    if not lt:
        return 0.0
    hits, pending = 0, []
    # exact words first, so 'los' in 'Los Angeles L' uses up 'los' before 'l' looks
    for w in lt:
        if w in free:
            free.remove(w)
            hits += 1
        else:
            pending.append(w)
    for w in pending:
        t = next((t for t in free if t.startswith(w)), None)
        if t is not None:
            free.remove(t)
            hits += 1
    return hits / len(lt)


def game_fit(game: KalshiGame, event: Event) -> tuple[float, dict[str, str]] | None:
    """Return (score, {market ticker: team}) if both Kalshi labels map to the two
    event teams, else None."""
    if len(game.markets) != 2:
        return None
    a, b = game.markets
    teams = (event.home_team, event.away_team)
    best = None
    for ta, tb in (teams, teams[::-1]):
        sa, sb = label_score(a.label, ta), label_score(b.label, tb)
        if sa < 1 or sb < 1:
            continue
        # prefer the assignment where each label fits its own team better than the other
        margin = (sa - label_score(a.label, tb)) + (sb - label_score(b.label, ta))
        cand = (2 + margin, {a.ticker: ta, b.ticker: tb})
        if best is None or cand[0] > best[0]:
            best = cand
    return best


def match_games(games: list[KalshiGame], events: list[Event]) -> dict[str, tuple[KalshiGame, dict[str, str]]]:
    """Map event_id -> (KalshiGame, {ticker: team}). Each side is used once."""
    candidates = []
    for g in games:
        for e in events:
            if g.sport != e.sport:
                continue
            if g.start_time and abs(g.start_time - e.commence_time) > MAX_TIME_GAP:
                continue
            fit = game_fit(g, e)
            if fit:
                gap = abs(g.start_time - e.commence_time) if g.start_time else MAX_TIME_GAP
                candidates.append((-fit[0], gap, g, e, fit[1]))
    candidates.sort(key=lambda c: (c[0], c[1]))
    used_games, out = set(), {}
    for _, _, g, e, mapping in candidates:
        if g.event_ticker in used_games or e.event_id in out:
            continue
        used_games.add(g.event_ticker)
        out[e.event_id] = (g, mapping)
    unmatched = [g.event_ticker for g in games if g.event_ticker not in used_games]
    if unmatched:
        log.info("%d Kalshi games unmatched: %s", len(unmatched), ", ".join(unmatched[:10]))
    return out


def kalshi_quotes(event: Event, game: KalshiGame, mapping: dict[str, str],
                  fee_contracts: int = 100) -> list[Quote]:
    """Moneyline quotes for buying YES or NO on each team market, fee included."""
    quotes = []
    for m in game.markets:
        team = mapping[m.ticker]
        other = event.away_team if team == event.home_team else event.home_team
        for side, price, outcome, size in (("yes", m.yes_ask, team, m.yes_ask_size),
                                           ("no", m.no_ask, other, None)):
            if price is None:
                continue
            quotes.append(Quote(
                event_id=event.event_id, sport=event.sport, commence_time=event.commence_time,
                home_team=event.home_team, away_team=event.away_team, book="kalshi",
                market="h2h", outcome=outcome, point=None,
                decimal=kalshi_effective_decimal(price, fee_contracts),
                last_update=None,  # updated_time is metadata, not the last trade; asks are live at fetch
                kalshi_ticker=m.ticker, kalshi_side=side, kalshi_price=price, kalshi_size=size,
            ))
    return quotes


def attach_kalshi(events: list[Event], games: list[KalshiGame], fee_contracts: int = 100) -> int:
    """Add Kalshi quotes into each matched event's quote list. Returns games matched."""
    matches = match_games(games, events)
    for e in events:
        if e.event_id in matches:
            g, mapping = matches[e.event_id]
            e.quotes.extend(kalshi_quotes(e, g, mapping, fee_contracts))
    return len(matches)

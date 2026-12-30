"""PrizePicks props: find picks whose fair chance beats a Flex slip's break-even.

PrizePicks pays a fixed multiple per slip, so a pick has no price of its own.
What matters is the chance each pick hits. That chance comes from sharp books
that price the same player and stat: Pinnacle when it has the prop, otherwise
the vig-free average of the big US books (at least two of them). When a book's
line differs from PrizePicks' by a little (about a point, or 5% of a yardage
line), the chance is moved to PrizePicks' line with the stat's spread model.

Every pick a scan prices is stored with its fair chance (book "prizepicks").
"Edge" is that chance minus the slip's break-even per pick: about 54.2% for a
5- or 6-pick Flex at 10x/2x/0.4x and 25x/2x/0.4x. The app applies the 1% bar
and the slip type, so changing either needs no new scan.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .model import STAT_DISPERSION, count_over, max_gap
from .models import Edge, Event, Quote
from .odds import devig_power
from .oddsapi import BASE_URL, SPORTS, OddsApiClient, parse_time

log = logging.getLogger(__name__)

# Prop markets the scanner can buy, per sport, and the stat each one measures.
PP_MARKETS = {
    "nba": ["player_points", "player_rebounds", "player_assists", "player_threes",
            "player_points_rebounds_assists"],
    "nfl": ["player_pass_yds", "player_rush_yds", "player_reception_yds", "player_receptions"],
}
DEFAULT_MARKETS = {
    "nba": ["player_points", "player_rebounds", "player_assists"],
    "nfl": ["player_pass_yds", "player_reception_yds", "player_receptions"],
}
STAT = {
    "player_points": "points", "player_rebounds": "rebounds", "player_assists": "assists",
    "player_threes": "threes", "player_points_rebounds_assists": "pra",
    "player_pass_yds": "pass_yds", "player_rush_yds": "rush_yds",
    "player_reception_yds": "rec_yds", "player_receptions": "receptions",
}

# Ten named books bill as one region, so this list costs 1 credit per market per game.
BOOKS = ["prizepicks", "pinnacle", "fanduel", "draftkings", "betmgm", "williamhill_us",
         "espnbet", "betrivers", "betonlineag", "bovada"]
SHARP = "pinnacle"
MIN_BOOKS = 2                 # without Pinnacle, need this many books to agree on a price
BREAK_EVEN = 0.5425           # 5-pick Flex 10x/2x/0.4x (6-pick Flex: 0.5421)
STORE_FLOOR = 0.50            # keep every pick at least this likely; the app filters


@dataclass
class PPResult:
    edges: list[Edge]
    games: int
    lines: int                 # PrizePicks lines seen
    priced: int                # of those, priced by sharp books
    credits_used: int | None
    credits_left: int | None
    props_for: list[str] = field(default_factory=list)


def get_events(odds: OddsApiClient, sport: str) -> list[Event]:
    """Upcoming games with ids and teams. The /events endpoint is free."""
    resp = odds.session.get(f"{BASE_URL}/sports/{SPORTS.get(sport, sport)}/events",
                            params={"apiKey": odds.api_key, "dateFormat": "iso"},
                            timeout=odds.timeout)
    odds._track(resp)
    resp.raise_for_status()
    return [Event(e["id"], sport, parse_time(e["commence_time"]), e["home_team"], e["away_team"])
            for e in resp.json()]


def _p_over(quotes: list[Quote]) -> dict[float, float]:
    """Vig-free chance of Over at each line one book offers for one player-stat."""
    by_line: dict[float, dict[str, float]] = defaultdict(dict)
    for q in quotes:
        if q.point is not None and q.outcome in ("Over", "Under"):
            by_line[q.point][q.outcome] = q.decimal
    out = {}
    for line, sides in by_line.items():
        if "Over" in sides and "Under" in sides:
            out[line] = devig_power([sides["Over"], sides["Under"]])[0]
    return out


def _at_line(book_lines: dict[float, float], line: float, stat: str, sport: str) -> float | None:
    """A book's chance of Over at PrizePicks' line, from its nearest line."""
    if not book_lines:
        return None
    near = min(book_lines, key=lambda x: (abs(x - line), x))
    if near == line:
        return book_lines[near]
    if abs(near - line) > max_gap("prop", sport, stat, line):
        return None
    return count_over(near, book_lines[near], line, STAT_DISPERSION.get(stat, 1.5))


def fair_over(by_book: dict[str, list[Quote]], line: float, stat: str, sport: str
              ) -> tuple[float, str] | None:
    """Fair chance of Over at `line`: Pinnacle if it prices it, else the average
    of at least MIN_BOOKS other books."""
    if SHARP in by_book:
        p = _at_line(_p_over(by_book[SHARP]), line, stat, sport)
        if p is not None:
            return p, SHARP
    ps = [p for book, qs in by_book.items() if book not in (SHARP, "prizepicks", "underdog")
          if (p := _at_line(_p_over(qs), line, stat, sport)) is not None]
    if len(ps) >= MIN_BOOKS:
        return sum(ps) / len(ps), f"{len(ps)} books"
    return None


def price_event(quotes: list[Quote], sport: str, break_even: float = BREAK_EVEN
                ) -> tuple[list[Edge], int]:
    """Every PrizePicks line in one game's quotes, priced; returns (picks, lines seen)."""
    grouped: dict[tuple[str, str], dict[str, list[Quote]]] = defaultdict(lambda: defaultdict(list))
    for q in quotes:
        if q.player:
            grouped[(q.player, q.market)][q.book].append(q)
    picks, lines = [], 0
    for (player, market), by_book in grouped.items():
        stat = STAT.get(market)
        pp_lines = {q.point for q in by_book.get("prizepicks", []) if q.point is not None}
        for line in sorted(pp_lines):
            lines += 1
            if stat is None or float(line).is_integer():     # whole lines can push; skip
                continue
            fair = fair_over(by_book, line, stat, sport)
            if fair is None:
                continue
            p_over, source = fair
            side, p = ("Over", p_over) if p_over >= 0.5 else ("Under", 1 - p_over)
            if p < STORE_FLOOR:
                continue
            q0 = by_book["prizepicks"][0]
            quote = Quote(event_id=q0.event_id, sport=sport, commence_time=q0.commence_time,
                          home_team=q0.home_team, away_team=q0.away_team, book="prizepicks",
                          market=market, outcome=f"{player} {side}", point=line,
                          decimal=round(1 / break_even, 4), last_update=q0.last_update,
                          player=player)
            picks.append(Edge(quote, round(p, 4), source, round(p - break_even, 4), 0.0, 0.0))
    return picks, lines


def run_pp_scan(odds: OddsApiClient, sports: list[str], until: datetime,
                markets: dict[str, list[str]] | None = None, now: datetime | None = None
                ) -> PPResult:
    """Price PrizePicks props for every game starting before `until`."""
    now = now or datetime.now(timezone.utc)
    markets = markets or DEFAULT_MARKETS
    before = int(odds.requests_used) if odds.requests_used else None
    edges, games, lines, props_for = [], 0, 0, []
    for sport in sports:
        wanted = [m for m in markets.get(sport, []) if m in PP_MARKETS.get(sport, [])]
        if not wanted:
            continue
        for ev in get_events(odds, sport):
            if not (now < ev.commence_time <= until):
                continue
            games += 1
            try:
                quotes = odds.get_event_odds(sport, ev, wanted, BOOKS)
            except Exception as exc:          # one bad game shouldn't sink the scan
                log.warning("props %s: %s", ev.event_id, exc)
                continue
            picks, n = price_event(quotes, sport)
            edges += picks
            lines += n
            props_for.append(f"{ev.away_team} @ {ev.home_team}")
    edges.sort(key=lambda e: e.ev, reverse=True)
    used = (int(odds.requests_used) - before) if before is not None and odds.requests_used else None
    left = int(odds.requests_remaining) if odds.requests_remaining else None
    return PPResult(edges, games, lines, len(edges), used, left, props_for)


def estimate_pp_cost(counts: dict[str, int], markets: dict[str, list[str]]) -> int:
    return sum(n * len(markets.get(s, [])) for s, n in counts.items())


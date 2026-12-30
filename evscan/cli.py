"""Command line: python -m evscan [scan|kalshi-series] ..."""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .kalshi import KalshiClient, group_games
from .match import attach_kalshi
from .models import Edge
from .odds import decimal_to_american, prob_to_decimal
from .oddsapi import SPORTS, OddsApiClient, parse_events
from .scan import US_BOOKS, ScanConfig, find_edges

DATA = Path(__file__).parent / "data"


def load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def fmt_american(decimal: float) -> str:
    a = decimal_to_american(decimal)
    return f"+{a}" if a > 0 else str(a)


def describe(e: Edge) -> tuple[str, str]:
    q = e.quote
    game = f"{q.away_team} @ {q.home_team}"
    if q.market == "h2h":
        pick = f"{q.outcome} ML"
    elif q.market == "spreads":
        pick = f"{q.outcome} {q.point:+g}"
    else:
        pick = f"{q.outcome} {q.point:g}"
    if q.book == "kalshi" and q.market != "h2h":
        pick = q.outcome
    if q.book == "kalshi":
        size = f", {q.kalshi_size:g} avail" if q.kalshi_size is not None else ""
        pick += f" [{q.kalshi_side.upper()} {q.kalshi_ticker} @ {q.kalshi_price * 100:.0f}c{size}]"
    return game, pick


def print_table(edges: list[Edge], tz: ZoneInfo) -> None:
    if not edges:
        print("No +EV bets found with the current filters.")
        return
    rows = [("EV", "vs avg", "Book", "Starts", "Game", "Pick", "Odds", "Fair", "Stake", "Fair from")]
    for e in edges:
        game, pick = describe(e)
        start = e.quote.commence_time.astimezone(tz).strftime("%a %-I:%M%p")
        vs_avg = f"{e.consensus_ev * 100:+.1f}%" if e.consensus_ev is not None else ""
        rows.append((f"{e.ev * 100:.1f}%", vs_avg, e.quote.book, start, game, pick,
                     fmt_american(e.quote.decimal), fmt_american(prob_to_decimal(e.fair_prob)),
                     f"${e.stake:,.2f}", e.fair_source))
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    for i, r in enumerate(rows):
        print("  ".join(c.ljust(w) for c, w in zip(r, widths)))
        if i == 0:
            print("  ".join("-" * w for w in widths))


def edge_dict(e: Edge, found_at: datetime) -> dict:
    q = e.quote
    game, pick = describe(e)
    return {
        "found_at": found_at.isoformat(), "event_id": q.event_id, "sport": q.sport,
        "commence_time": q.commence_time.isoformat(), "game": game, "book": q.book,
        "market": q.market, "outcome": q.outcome, "point": q.point, "pick": pick,
        "decimal": round(q.decimal, 4), "american": fmt_american(q.decimal),
        "fair_prob": round(e.fair_prob, 4), "fair_source": e.fair_source,
        "ev": round(e.ev, 4),
        "consensus_ev": None if e.consensus_ev is None else round(e.consensus_ev, 4), "kelly": round(e.kelly, 4), "stake": e.stake,
        "kalshi_ticker": q.kalshi_ticker, "kalshi_side": q.kalshi_side,
        "kalshi_price": q.kalshi_price,
    }


def append_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    new = not path.exists()
    with path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        if new:
            w.writeheader()
        w.writerows(rows)


def load_saved(folder: Path, sports: list[str], prefix: str = ""):
    """Load saved API responses (bundled demo data or a --save-raw folder)."""
    events, games = [], []
    for sport in sports:
        odds_file = folder / f"{prefix}odds_{sport}.json"
        kalshi_file = folder / f"{prefix}kalshi_{sport}.json"
        if odds_file.exists():
            events += parse_events(json.loads(odds_file.read_text()), sport)
        if kalshi_file.exists():
            games += group_games(json.loads(kalshi_file.read_text())["markets"], sport)
    return events, games


def cmd_scan(args) -> int:
    sports = [s.strip() for s in args.sports.split(",") if s.strip()]
    cfg = ScanConfig(
        devig=args.devig, min_edge=args.min_edge / 100, bankroll=args.bankroll,
        kelly_multiplier=args.kelly, max_quote_age=timedelta(minutes=args.max_age),
        allow_consensus=args.consensus,
        target_books=(None if args.books == "all" else set(US_BOOKS) if args.books == "us"
                      else set(args.books.split(","))),
        markets=set(args.markets.split(",")),
    )
    now = None
    if args.demo or args.replay:
        events, games = load_saved(Path(args.replay) if args.replay else DATA, sports,
                                   prefix="" if args.replay else "demo_")
        if args.demo:
            now = datetime.fromisoformat("2026-12-16T20:00:00+00:00")  # matches sample data
        elif args.max_age == 10:
            cfg.max_quote_age = timedelta(days=3650)  # saved data is old by definition
    else:
        from .pipeline import ScanRequest, run_scan
        load_dotenv()
        odds = OddsApiClient(os.environ.get("ODDS_API_KEY", ""))
        req = ScanRequest(sports=sports, horizon=timedelta(hours=args.horizon),
                          props_games=args.props, props_markets=args.prop_markets)
        res = run_scan(odds, KalshiClient(), cfg, req)
        print(f"{len(res.events)} games in {','.join(res.sports) or 'no sports'}, "
              f"{res.matched} matched to Kalshi, {res.priced} Kalshi contracts priced, "
              f"props for {len(res.props_games)} games. "
              f"{res.credits_used} credits used, {res.credits_left} left", file=sys.stderr)
        return output(args, res.edges, None)
    matched = attach_kalshi(events, games, args.kalshi_contracts) if games else 0
    print(f"{len(events)} games, {matched} matched to Kalshi", file=sys.stderr)
    return output(args, find_edges(events, cfg, now=now), now)


def output(args, edges, now) -> int:
    found_at = now or datetime.now(timezone.utc)
    if args.json:
        print(json.dumps([edge_dict(e, found_at) for e in edges], indent=2))
    else:
        print_table(edges, ZoneInfo(args.tz))
    if args.log_csv:
        append_csv(Path(args.log_csv), [edge_dict(e, found_at) for e in edges])
    return 0


def open_store(args):
    from .store import Store
    url = args.db or os.environ.get("DATABASE_URL") or "evscan.db"
    store = Store(url)
    store.init_schema()
    return store


def _poll_setup(args):
    from .poller import PollConfig
    load_dotenv()
    store = open_store(args)
    odds = OddsApiClient(os.environ.get("ODDS_API_KEY", ""))
    scan_cfg = ScanConfig(min_edge=args.min_edge / 100, bankroll=args.bankroll)
    cfg = PollConfig(sports=[s.strip() for s in args.sports.split(",") if s.strip()],
                     horizon=timedelta(hours=args.horizon),
                     min_interval=timedelta(minutes=getattr(args, "min_interval", 5)),
                     reserve_credits=args.reserve, props_games=getattr(args, "props", 0),
                     props_markets=getattr(args, "prop_markets", 1))
    return store, odds, scan_cfg, cfg


def _print_result(res, tz) -> None:
    print(f"{datetime.now(ZoneInfo(tz)):%a %H:%M} {res.status}: {res.note}")
    for e in res.new_edges:
        game, pick = describe(e)
        print(f"  NEW {e.ev * 100:.1f}%  {game}  {pick}  {fmt_american(e.quote.decimal)}  "
              f"stake ${e.stake:,.2f}")


def cmd_poll(args) -> int:
    import time
    from .poller import poll_once
    store, odds, scan_cfg, cfg = _poll_setup(args)
    while True:
        try:
            _print_result(poll_once(store, odds, KalshiClient(), scan_cfg, cfg, force=args.force),
                          args.tz)
        except Exception as exc:
            if not args.loop:
                raise
            print(f"poll failed: {exc}", file=sys.stderr)
        if not args.loop:
            return 0
        time.sleep(args.every * 60)


def cmd_run_requests(args) -> int:
    from .poller import run_requests
    store, odds, scan_cfg, cfg = _poll_setup(args)
    results = run_requests(store, odds, KalshiClient(), scan_cfg, cfg)
    if not results:
        print("No pending scan requests.")
    from .bets import settle_bets, settle_edges
    k = KalshiClient()
    print(f"{settle_bets(store, k)} bets and {settle_edges(store, k)} flagged bets settled")
    _settle_pp(store)
    for res in results:
        _print_result(res, args.tz)
    return 0


def _settle_pp(store, now=None) -> None:
    """Grade PrizePicks picks from ESPN box scores (free). Never fails the job."""
    from .boxscores import settle_pp
    from .pp_clv import settle_pp_closing
    try:
        print(f"{settle_pp(store, now=now)} PrizePicks picks graded")
    except Exception as exc:
        print(f"PrizePicks grading skipped: {exc}")
    try:
        print(f"{settle_pp_closing(store, KalshiClient(), now)} PrizePicks closing lines checked")
    except Exception as exc:
        print(f"PrizePicks closing check skipped: {exc}")


def cmd_settle(args) -> int:
    """Settle logged bets from Kalshi results. Free: no Odds API calls."""
    from .bets import settle_bets
    store = open_store(args)
    now = datetime.now(timezone.utc)
    from .bets import settle_edges
    k = KalshiClient()
    print(f"{store.settle_closing_lines(now)} closing lines, {settle_bets(store, k, now)} bets and "
          f"{settle_edges(store, k, now)} flagged bets settled")
    _settle_pp(store, now)
    key = os.environ.get("ODDS_API_KEY", "")
    if key:                     # free /events call: today's game count for the app
        from .poller import count_slate
        print(f"games today: {count_slate(store, OddsApiClient(key), now)}")
    return 0


def cmd_request(args) -> int:
    """Queue a scan request, as the app does (useful for testing)."""
    store = open_store(args)
    rid = store.add_request([s.strip() for s in args.sports.split(",") if s.strip()],
                            args.props, args.prop_markets)
    print(f"Scan request {rid} queued: {store.request(rid)}")
    return 0


def cmd_report(args) -> int:
    store = open_store(args)
    tz = ZoneInfo(args.tz)
    live = store.live_edges()
    if not live:
        print("No live edges in the latest run.")
    for e in live:
        pick = e.outcome if e.point is None else f"{e.outcome} {e.point:+g}" if e.market == "spreads" else f"{e.outcome} {e.point:g}"
        print(f"{e.ev * 100:5.1f}%  {e.book:12} {e.commence_time.astimezone(tz):%a %-I:%M%p}  "
              f"{e.away_team} @ {e.home_team}  {pick}  {fmt_american(e.decimal_odds)}  "
              f"${e.stake:,.2f}")
    s = store.clv_summary()
    if s["settled"]:
        print(f"\nCLV: {s['settled']} edges settled, average {s['avg_clv'] * 100:+.2f}%, "
              f"{s['beat_close']} beat the closing line")
    return 0


def cmd_kalshi_series(args) -> int:
    for s in KalshiClient().list_sports_series():
        print(f"{s.get('ticker', ''):24} {s.get('title', '')}")
    return 0


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-v", "--verbose", action="store_true")
    p = argparse.ArgumentParser(prog="evscan", description="Find +EV sports bets.")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("scan", parents=[common], help="scan for +EV bets (default)")
    s.add_argument("--sports", default="nba,nfl",
                   help=f"comma list of {','.join(SPORTS)} (default nba,nfl)")
    s.add_argument("--markets", default="h2h,spreads,totals")
    s.add_argument("--regions", default="us,us2,eu",
                   help="Odds API regions, used with --books all (eu carries Pinnacle)")
    s.add_argument("--books", default="kalshi",
                   help="where you bet: 'kalshi' (default), 'us' (US books + Kalshi), 'all' "
                        "(only with --demo/--replay)")
    s.add_argument("--props", type=int, default=0, metavar="N",
                   help="price player props for the next N games (1 credit per market per game)")
    s.add_argument("--prop-markets", type=int, default=1, metavar="M",
                   help="prop markets per game, points first (default 1)")
    s.add_argument("--horizon", type=float, default=36, help="hours ahead to scan")
    s.add_argument("--min-edge", type=float, default=1.0, help="minimum EV in percent (default 1)")
    s.add_argument("--devig", choices=["multiplicative", "power"], default="power")
    s.add_argument("--bankroll", type=float, default=1000.0)
    s.add_argument("--kelly", type=float, default=0.25, help="Kelly multiplier (default 0.25)")
    s.add_argument("--max-age", type=float, default=10, help="ignore quotes older than N minutes")
    s.add_argument("--kalshi-contracts", type=int, default=100,
                   help="order size used to compute Kalshi's per-contract fee")
    s.add_argument("--no-kalshi", action="store_true")
    s.add_argument("--consensus", action="store_true",
                   help="when Pinnacle has no line, use the average of other books (off by default)")
    s.add_argument("--tz", default="America/Los_Angeles")
    s.add_argument("--json", action="store_true")
    s.add_argument("--log-csv", help="append every edge found to this CSV")
    s.add_argument("--demo", action="store_true", help="use bundled sample data, no network")
    s.add_argument("--replay", metavar="DIR", help="scan saved responses instead of calling APIs")
    s.set_defaults(func=cmd_scan)

    def poll_args(sp, scan_opts=True):
        sp.add_argument("--db", help="database URL or SQLite path (default $DATABASE_URL or evscan.db)")
        sp.add_argument("--sports", default="nba,nfl")
        if scan_opts:
            sp.add_argument("--min-edge", type=float, default=1.0)  # v2.0: 1% bar, more picks
            sp.add_argument("--bankroll", type=float, default=1000.0)
            sp.add_argument("--horizon", type=float, default=36, help="hours ahead to look for games")
            sp.add_argument("--reserve", type=int, default=20, help="credits never to spend")
        sp.add_argument("--props", type=int, default=0, metavar="N",
                        help="player props for the next N games")
        sp.add_argument("--prop-markets", type=int, default=1, metavar="M")
        sp.add_argument("--tz", default="America/Los_Angeles")

    po = sub.add_parser("poll", parents=[common], help="one budget-aware scan into the database")
    poll_args(po)
    po.add_argument("--min-interval", type=float, default=5, help="minutes between paid scans")
    po.add_argument("--force", action="store_true", help="scan now, ignoring the budget spacing")
    po.add_argument("--loop", action="store_true", help="keep polling")
    po.add_argument("--every", type=float, default=5, help="minutes between cycles with --loop")
    po.set_defaults(func=cmd_poll)

    rr = sub.add_parser("run-requests", parents=[common],
                        help="answer scan requests made from the app (what GitHub Actions runs)")
    poll_args(rr)
    rr.set_defaults(func=cmd_run_requests)

    st = sub.add_parser("settle", parents=[common], help="settle logged bets from Kalshi (free)")
    st.add_argument("--db")
    st.set_defaults(func=cmd_settle)

    rq = sub.add_parser("request", parents=[common], help="queue a scan request, as the app does")
    poll_args(rq, scan_opts=False)
    rq.set_defaults(func=cmd_request)

    r = sub.add_parser("report", parents=[common], help="show live edges and CLV from the database")
    r.add_argument("--db")
    r.add_argument("--tz", default="America/Los_Angeles")
    r.set_defaults(func=cmd_report)

    k = sub.add_parser("kalshi-series", parents=[common], help="list Kalshi sports series tickers")
    k.set_defaults(func=cmd_kalshi_series)

    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in ("scan", "poll", "run-requests", "request", "settle", "report", "kalshi-series",
                                     "-h", "--help"):
        argv = ["scan", *argv]
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    return args.func(args)

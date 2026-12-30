"""Storage for runs, edges and fair-line snapshots.

DATABASE_URL picks the backend: a postgres:// URL (Supabase or any Postgres)
or a file path / sqlite:///path for SQLite. The SQL below sticks to what both
understand; placeholders are written as ? and converted for Postgres.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .models import Edge
from .scan import FairLine, group_key

SCHEMA = """
create table if not exists runs (
    id {serial} primary key,
    started_at {ts} not null,
    finished_at {ts},
    sports text not null,
    status text not null,            -- ok, skipped, error
    note text,
    credits_used integer,
    credits_left integer,
    events integer,
    kalshi_matched integer,
    edges integer
);

create table if not exists edges (
    edge_key text primary key,       -- event|book|market|outcome|point
    event_id text not null,
    sport text not null,
    commence_time {ts} not null,
    home_team text not null,
    away_team text not null,
    book text not null,
    market text not null,
    outcome text not null,
    point {real},
    point_key {real},
    first_seen_at {ts} not null,
    last_seen_at {ts} not null,
    last_run_id integer not null,
    decimal_odds {real} not null,
    fair_prob {real} not null,
    fair_source text not null,
    ev {real} not null,
    best_ev {real} not null,
    consensus_ev {real},
    kelly {real} not null,
    stake {real} not null,
    kalshi_ticker text,
    kalshi_side text,
    kalshi_price {real},
    kalshi_size {real},
    closing_fair_prob {real},
    closing_captured_at {ts},
    clv {real}                       -- EV of the price at the closing fair line
);
create index if not exists edges_last_run on edges (last_run_id);
create index if not exists edges_commence on edges (commence_time);

create table if not exists fair_snapshots (
    event_id text not null,
    market text not null,
    point_key text not null,         -- '' for moneyline
    outcome text not null,
    captured_at {ts} not null,
    commence_time {ts} not null,
    fair_prob {real} not null,
    source text not null,
    primary key (event_id, market, point_key, outcome, captured_at)
);

-- Scans asked for from the app. A database trigger asks GitHub Actions to run
-- `evscan run-requests`, which answers every pending request with one scan.
create table if not exists scan_requests (
    id {serial} primary key,
    requested_at {ts} not null default {now},
    status text not null default 'pending',   -- pending, running, done, skipped, error
    sports text not null default 'nba,nfl',
    props_games integer not null default 0,
    props_markets integer not null default 1,
    started_at {ts},
    finished_at {ts},
    note text,
    credits_used integer,
    credits_left integer,
    edges integer
);

-- Games left in the day a whole-day scan would cover, for the app's cost preview.
create table if not exists slate (
    sport text primary key,
    games integer not null,
    counted_at {ts} not null
);

-- Bets Andrew actually placed, logged from the app, settled from Kalshi.
create table if not exists bets (
    id {serial} primary key,
    created_at {ts} not null default {now},
    edge_key text,
    event_id text,
    sport text not null,
    commence_time {ts} not null,
    home_team text not null,
    away_team text not null,
    market text not null,
    outcome text not null,
    point {real},
    kalshi_ticker text not null,
    kalshi_side text not null,          -- yes or no
    price {real} not null,              -- dollars paid per contract, before fee
    contracts integer not null,
    fee {real} not null default 0,      -- taker fee paid, dollars
    fair_prob {real} not null,          -- fair chance it wins, when logged
    ev {real} not null,                 -- EV per dollar at the price paid
    fair_source text,
    closing_fair_prob {real},
    clv {real},                         -- EV of the price paid at the closing fair line
    result text not null default 'pending',   -- pending, won, lost, void
    pnl {real},
    settled_at {ts}
);
create index if not exists bets_result on bets (result);

create table if not exists push_tokens (
    token text primary key,
    created_at {ts} not null,
    min_ev {real} not null default 0.03
);
"""

# Postgres only: read-only views for the mobile app and row-level security so
# Supabase's public "anon" key can read edges and register push tokens, nothing more.
APP_SQL = """
-- An edge is live if the latest scan that covered its sport still found it.
create or replace view live_edges with (security_invoker = true) as
    select e.* from edges e
    where e.last_run_id = (select max(r.id) from runs r where r.status = 'ok'
                             and (',' || r.sports || ',') like ('%,' || e.sport || ',%'))
      and e.commence_time > now();

create or replace view clv_summary with (security_invoker = true) as
    select count(*) as settled, avg(clv) as avg_clv,
           sum(case when clv > 0 then 1 else 0 end) as beat_close
    from edges where clv is not null;

create or replace view last_run with (security_invoker = true) as
    select id, started_at, finished_at, sports, credits_left, events, kalshi_matched, edges
    from runs where status = 'ok' order by id desc limit 1;

alter table runs enable row level security;
alter table edges enable row level security;
alter table fair_snapshots enable row level security;
alter table push_tokens enable row level security;
alter table scan_requests enable row level security;
alter table bets enable row level security;
alter table slate enable row level security;

-- On a new scan request, call GitHub's workflow_dispatch for poll.yml. The
-- token lives in Supabase Vault under the name github_dispatch_token. Errors
-- are written to the request's note instead of failing the insert.
create or replace function dispatch_scan() returns trigger
language plpgsql security definer set search_path = public as $fn$
declare tok text;
begin
  begin
    execute 'select decrypted_secret from vault.decrypted_secrets where name = $1'
      into tok using 'github_dispatch_token';
  exception when others then tok := null;
  end;
  if tok is null then
    update scan_requests set status = 'error',
           note = 'Scan button not set up yet: github_dispatch_token is missing from Vault'
     where id = new.id;
    return new;
  end if;
  execute 'select net.http_post(url := $1, body := $2, headers := $3)'
    using 'https://api.github.com/repos/moneysign099/ev-scanner/actions/workflows/poll.yml/dispatches',
          jsonb_build_object('ref', 'main'),
          jsonb_build_object('Authorization', 'Bearer ' || tok,
                             'Accept', 'application/vnd.github+json',
                             'X-GitHub-Api-Version', '2022-11-28',
                             'User-Agent', 'evscan', 'Content-Type', 'application/json');
  return new;
exception when others then
  update scan_requests set status = 'error', note = 'Could not start the scan: ' || sqlerrm
   where id = new.id;
  return new;
end $fn$;

drop trigger if exists scan_requests_dispatch on scan_requests;
create trigger scan_requests_dispatch after insert on scan_requests
    for each row execute function dispatch_scan();

do $$ begin
  if exists (select 1 from pg_available_extensions where name = 'pg_net') then
    create extension if not exists pg_net;
  end if;
end $$;

do $$ begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    drop policy if exists anon_read on runs;
    create policy anon_read on runs for select to anon using (true);
    drop policy if exists anon_read on edges;
    create policy anon_read on edges for select to anon using (true);
    drop policy if exists anon_register on push_tokens;
    create policy anon_register on push_tokens for insert to anon with check (true);
    drop policy if exists anon_update on push_tokens;
    create policy anon_update on push_tokens for update to anon using (true) with check (true);
    drop policy if exists anon_read on slate;
    create policy anon_read on slate for select to anon using (true);
    drop policy if exists anon_read on scan_requests;
    create policy anon_read on scan_requests for select to anon using (true);
    -- the app may only ask for a modest scan; the poller still keeps a credit reserve
    drop policy if exists anon_request on scan_requests;
    create policy anon_request on scan_requests for insert to anon with check (
        status = 'pending' and props_games between 0 and 30 and props_markets between 1 and 3
        and sports ~ '^[a-z]+(,[a-z]+)*$' and mode in ('kalshi', 'prizepicks')
        and (markets is null or markets ~ '^[a-z_]+(,[a-z_]+)*$'));
    -- the bet log belongs to the app's one user, who logs, edits and deletes bets
    drop policy if exists anon_all on bets;
    create policy anon_all on bets for all to anon using (true) with check (true);
    grant select, insert, update, delete on bets to anon;
    grant select on live_edges, clv_summary, last_run to anon;
    grant select on runs, edges to anon;
    grant select, insert on scan_requests to anon;
    grant insert, update on push_tokens to anon;
  end if;
end $$;
"""

PG_TYPES = {"serial": "bigint generated always as identity", "ts": "timestamptz",
            "real": "double precision", "now": "now()"}
SQLITE_TYPES = {"serial": "integer", "ts": "text", "real": "real",
                "now": "(strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now'))"}


def edge_key(e: Edge) -> str:
    q = e.quote
    return "|".join([q.event_id, q.book, q.market, q.outcome, "" if q.point is None else f"{q.point:g}"])


def _pk(point_key) -> str:
    return "" if point_key is None else f"{point_key:g}"


@dataclass
class LiveEdge:
    edge_key: str
    sport: str
    commence_time: datetime
    home_team: str
    away_team: str
    book: str
    market: str
    outcome: str
    point: float | None
    decimal_odds: float
    fair_prob: float
    ev: float
    stake: float
    first_seen_at: datetime
    kalshi_ticker: str | None


class Store:
    def __init__(self, url: str):
        self.is_pg = url.startswith(("postgres://", "postgresql://"))
        if self.is_pg:
            import psycopg  # only needed for Postgres
            self.conn = psycopg.connect(url, autocommit=False)
        else:
            path = url.removeprefix("sqlite:///")
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(path)

    # -- plumbing ---------------------------------------------------------
    def _sql(self, sql: str) -> str:
        return sql.replace("?", "%s") if self.is_pg else sql

    def _v(self, value):
        """SQLite stores times as ISO text; Postgres takes datetimes."""
        if isinstance(value, datetime) and not self.is_pg:
            return value.astimezone(timezone.utc).isoformat()
        return value

    def _t(self, value) -> datetime | None:
        if value is None or isinstance(value, datetime):
            return value
        return datetime.fromisoformat(value)

    def execute(self, sql: str, params=()):
        cur = self.conn.cursor()
        cur.execute(self._sql(sql), [self._v(p) for p in params])
        return cur

    def commit(self):
        self.conn.commit()

    def close(self):
        self.conn.close()

    # Columns added after a table was first created: (table, column, type key).
    MIGRATIONS = [
        ("edges", "result", "text"),          # won, lost, void: how a flagged bet turned out
        ("edges", "units", "{real}"),         # profit of a flat 1-unit stake at the flagged price
        ("edges", "settled_at", "{ts}"),
        ("edges", "tier", "text"),            # null/edge: cleared the EV bar; best: best of the rest
        ("scan_requests", "day_scan", "integer not null default 0"),  # 1: every game left today
        ("scan_requests", "mode", "text not null default 'kalshi'"),  # kalshi or prizepicks
        ("scan_requests", "markets", "text"),  # prizepicks: prop markets, comma separated
    ]

    def init_schema(self):
        types = PG_TYPES if self.is_pg else SQLITE_TYPES
        ddl = SCHEMA.format(**types)
        if self.is_pg:
            self.conn.execute(ddl)
        else:
            self.conn.executescript(ddl)
        for table, col, typ in self.MIGRATIONS:
            typ = typ.format(**types)
            if self.is_pg:
                self.conn.execute(f"alter table {table} add column if not exists {col} {typ}")
            elif col not in {r[1] for r in self.conn.execute(f"pragma table_info({table})")}:
                self.conn.execute(f"alter table {table} add column {col} {typ}")
        if self.is_pg:
            self.conn.execute(APP_SQL)
        self.commit()

    # -- runs -------------------------------------------------------------
    def start_run(self, started_at: datetime, sports: list[str]) -> int:
        cur = self.execute("insert into runs (started_at, sports, status) values (?, ?, 'running')"
                           + (" returning id" if self.is_pg else ""), (started_at, ",".join(sports)))
        run_id = cur.fetchone()[0] if self.is_pg else cur.lastrowid
        self.commit()
        return run_id

    def finish_run(self, run_id: int, status: str, finished_at: datetime, note: str | None = None,
                   credits_used=None, credits_left=None, events=None, kalshi_matched=None,
                   edges=None):
        self.execute("""update runs set status = ?, finished_at = ?, note = ?, credits_used = ?,
                        credits_left = ?, events = ?, kalshi_matched = ?, edges = ? where id = ?""",
                     (status, finished_at, note, credits_used, credits_left, events,
                      kalshi_matched, edges, run_id))
        self.commit()

    def last_fetch(self) -> tuple[datetime, int | None] | None:
        """Time and credits_left of the last run that spent Odds API credits."""
        row = self.execute("""select started_at, credits_left from runs
                              where status = 'ok' order by id desc limit 1""").fetchone()
        return (self._t(row[0]), row[1]) if row else None

    def latest_ok_run(self) -> int | None:
        row = self.execute("select max(id) from runs where status = 'ok'").fetchone()
        return row[0] if row else None

    # -- scan requests from the app ---------------------------------------
    def add_request(self, sports: list[str], props_games: int = 0, props_markets: int = 1,
                    day_scan: bool = False, mode: str = "kalshi", markets: list[str] | None = None
                    ) -> int:
        cur = self.execute("insert into scan_requests (sports, props_games, props_markets, day_scan, "
                           "mode, markets) values (?, ?, ?, ?, ?, ?)"
                           + (" returning id" if self.is_pg else ""),
                           (",".join(sports), props_games, props_markets, int(day_scan), mode,
                            ",".join(markets) if markets else None))
        rid = cur.fetchone()[0] if self.is_pg else cur.lastrowid
        self.commit()
        return rid

    def pending_requests(self) -> list[dict]:
        rows = self.execute("""select id, sports, props_games, props_markets, day_scan, mode, markets
                               from scan_requests where status = 'pending' order by id""").fetchall()
        return [{"id": r[0], "sports": [s for s in (r[1] or "").split(",") if s],
                 "props_games": r[2], "props_markets": r[3], "day_scan": r[4],
                 "mode": r[5] or "kalshi", "markets": [m for m in (r[6] or "").split(",") if m]}
                for r in rows]

    def save_slate(self, counts: dict[str, int], now: datetime):
        for sport, n in counts.items():
            self.execute("""insert into slate (sport, games, counted_at) values (?, ?, ?)
                            on conflict (sport) do update set games = excluded.games,
                                counted_at = excluded.counted_at""", (sport, n, now))
        self.commit()

    def mark_requests(self, ids: list[int], status: str, **fields):
        cols = ["status = ?"] + [f"{k} = ?" for k in fields]
        for rid in ids:
            self.execute(f"update scan_requests set {', '.join(cols)} where id = ?",
                         (status, *fields.values(), rid))
        self.commit()

    def request(self, rid: int) -> dict | None:
        row = self.execute("""select status, note, credits_used, credits_left, edges
                              from scan_requests where id = ?""", (rid,)).fetchone()
        return dict(zip(("status", "note", "credits_used", "credits_left", "edges"), row)) if row else None

    # -- bets -------------------------------------------------------------
    def add_bet(self, **cols) -> int:
        keys = list(cols)
        cur = self.execute(f"insert into bets ({', '.join(keys)}) values ({', '.join('?' * len(keys))})"
                           + (" returning id" if self.is_pg else ""), list(cols.values()))
        bid = cur.fetchone()[0] if self.is_pg else cur.lastrowid
        self.commit()
        return bid

    def open_bets(self, now: datetime) -> list[dict]:
        """Pending bets whose game has started (they may have settled on Kalshi)."""
        cols = ("id", "kalshi_ticker", "kalshi_side", "price", "contracts", "fee", "event_id",
                "market", "outcome", "point", "commence_time", "closing_fair_prob")
        rows = self.execute(f"select {', '.join(cols)} from bets where result = 'pending' "
                            "and commence_time <= ?", (now,)).fetchall()
        return [dict(zip(cols, r)) for r in rows]

    def closing_fair(self, event_id, market, point, outcome, commence) -> float | None:
        row = self.execute("""select fair_prob from fair_snapshots
                              where event_id = ? and market = ? and point_key = ? and outcome = ?
                                and captured_at <= ?
                              order by captured_at desc limit 1""",
                           (event_id, market, "" if point is None or market == "h2h" else f"{point:g}",
                            outcome, self._t(commence))).fetchone()
        return row[0] if row else None

    def update_bet(self, bet_id: int, **cols):
        sets = ", ".join(f"{k} = ?" for k in cols)
        self.execute(f"update bets set {sets} where id = ?", (*cols.values(), bet_id))
        self.commit()

    def bet(self, bet_id: int) -> dict | None:
        cur = self.execute("select * from bets where id = ?", (bet_id,))
        row = cur.fetchone()
        return dict(zip([d[0] for d in cur.description], row)) if row else None

    def unsettled_edges(self, now: datetime) -> list[tuple[str, str, str, float]]:
        """(edge_key, kalshi_ticker, side, decimal_odds) of flagged Kalshi bets whose game started."""
        return self.execute("""select edge_key, kalshi_ticker, kalshi_side, decimal_odds from edges
                               where book = 'kalshi' and result is null and kalshi_ticker is not null
                                 and commence_time <= ?""", (now,)).fetchall()

    def unsettled_pp(self, started_before: datetime) -> list[dict]:
        """PrizePicks picks with no result whose game started before the given time."""
        rows = self.execute("""select edge_key, event_id, sport, commence_time, home_team, away_team,
                                      market, outcome, point from edges
                               where book = 'prizepicks' and result is null
                                 and commence_time <= ?""", (started_before,)).fetchall()
        keys = ["edge_key", "event_id", "sport", "commence_time", "home_team", "away_team",
                "market", "outcome", "point"]
        out = []
        for r in rows:
            d = dict(zip(keys, r))
            if isinstance(d["commence_time"], str):
                d["commence_time"] = datetime.fromisoformat(d["commence_time"])
            out.append(d)
        return out

    def unclosed_pp(self, started_before: datetime, started_after: datetime) -> list[dict]:
        """Standard PrizePicks picks at or above break-even with no closing check yet."""
        rows = self.execute("""select edge_key, sport, market, outcome, point, commence_time, first_seen_at
                               from edges where book = 'prizepicks' and closing_fair_prob is null
                                 and coalesce(tier, 'edge') = 'edge' and ev >= 0
                                 and commence_time <= ? and commence_time > ?""",
                            (started_before, started_after)).fetchall()
        keys = ["edge_key", "sport", "market", "outcome", "point", "commence_time", "first_seen_at"]
        out = []
        for r in rows:
            d = dict(zip(keys, r))
            for k in ("commence_time", "first_seen_at"):
                if isinstance(d[k], str):
                    d[k] = datetime.fromisoformat(d[k])
            out.append(d)
        return out

    def set_pp_close(self, key: str, closing: float, move: float, at: datetime):
        self.execute("""update edges set closing_fair_prob = ?, clv = ?, closing_captured_at = ?
                        where edge_key = ?""", (closing, move, at, key))

    def settle_edge(self, key: str, result: str, units: float, at: datetime):
        self.execute("update edges set result = ?, units = ?, settled_at = ? where edge_key = ?",
                     (result, units, at, key))

    # -- edges ------------------------------------------------------------
    def upsert_edges(self, run_id: int, edges: list[Edge], seen_at: datetime, tier: str = "edge"):
        for e in edges:
            q = e.quote
            self.execute("""
                insert into edges (edge_key, event_id, sport, commence_time, home_team, away_team,
                    book, market, outcome, point, point_key, first_seen_at, last_seen_at,
                    last_run_id, decimal_odds, fair_prob, fair_source, ev, best_ev, consensus_ev,
                    kelly, stake, kalshi_ticker, kalshi_side, kalshi_price, kalshi_size, tier)
                values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                on conflict (edge_key) do update set
                    last_seen_at = excluded.last_seen_at, last_run_id = excluded.last_run_id,
                    decimal_odds = excluded.decimal_odds, fair_prob = excluded.fair_prob,
                    fair_source = excluded.fair_source, ev = excluded.ev,
                    best_ev = case when excluded.ev > edges.best_ev then excluded.ev
                                   else edges.best_ev end,
                    consensus_ev = excluded.consensus_ev, kelly = excluded.kelly,
                    stake = excluded.stake, kalshi_ticker = excluded.kalshi_ticker,
                    kalshi_side = excluded.kalshi_side, kalshi_price = excluded.kalshi_price,
                    kalshi_size = excluded.kalshi_size,
                    -- once a bet clears the bar it stays an edge for grading
                    tier = case when coalesce(edges.tier, 'edge') = 'edge' then 'edge' else excluded.tier end
            """, (edge_key(e), q.event_id, q.sport, q.commence_time, q.home_team, q.away_team,
                  q.book, q.market, q.outcome, q.point, group_key(q)[1], seen_at, seen_at, run_id,
                  q.decimal, e.fair_prob, e.fair_source, e.ev, e.ev, e.consensus_ev, e.kelly,
                  e.stake, q.kalshi_ticker, q.kalshi_side, q.kalshi_price, q.kalshi_size, tier))
        self.commit()

    def live_edges(self) -> list[LiveEdge]:
        """Edges still found by the latest scan that covered their sport."""
        latest: dict[str, int] = {}
        for rid, sports in self.execute("select id, sports from runs where status = 'ok'").fetchall():
            for sp in (sports or "").split(","):
                latest[sp] = max(latest.get(sp, 0), rid)
        if not latest:
            return []
        rows = self.execute("""select edge_key, sport, commence_time, home_team, away_team, book,
                                      market, outcome, point, decimal_odds, fair_prob, ev, stake,
                                      first_seen_at, kalshi_ticker, last_run_id
                               from edges where coalesce(tier, 'edge') = 'edge'
                               order by ev desc""")
        out = []
        for r in rows.fetchall():
            r = list(r)
            if latest.get(r[1]) != r.pop():
                continue
            r[2], r[13] = self._t(r[2]), self._t(r[13])
            out.append(LiveEdge(*r))
        return out

    # -- closing lines ----------------------------------------------------
    def save_fair_lines(self, lines: list[FairLine], events_by_id: dict, captured_at: datetime,
                        only_events: set[str] | None = None):
        """Snapshot fair lines; restricted to events that have had an edge, to stay small."""
        for fl in lines:
            if only_events is not None and fl.event_id not in only_events:
                continue
            self.execute("""insert into fair_snapshots (event_id, market, point_key, outcome,
                                captured_at, commence_time, fair_prob, source)
                            values (?, ?, ?, ?, ?, ?, ?, ?) on conflict do nothing""",
                         (fl.event_id, fl.market, _pk(fl.point_key), fl.outcome, captured_at,
                          events_by_id[fl.event_id].commence_time, fl.fair_prob, fl.source))
        self.commit()

    def edge_event_ids(self, since: datetime) -> set[str]:
        rows = self.execute("select distinct event_id from edges where commence_time > ?", (since,))
        return {r[0] for r in rows.fetchall()}

    def settle_closing_lines(self, now: datetime) -> int:
        """For edges whose game has started, record the last fair line taken
        before start and the CLV of the price that was flagged."""
        rows = self.execute("""select edge_key, event_id, market, point_key, outcome, commence_time,
                                      decimal_odds
                               from edges where closing_fair_prob is null and commence_time <= ?
                                 and book <> 'prizepicks'""",
                            (now,)).fetchall()
        done = 0
        for key, event_id, market, point_key, outcome, commence, decimal_odds in rows:
            snap = self.execute("""select fair_prob, captured_at from fair_snapshots
                                   where event_id = ? and market = ? and point_key = ? and outcome = ?
                                     and captured_at <= ?
                                   order by captured_at desc limit 1""",
                                (event_id, market, _pk(point_key), outcome, self._t(commence))).fetchone()
            if not snap:
                continue
            fair, captured = snap
            self.execute("""update edges set closing_fair_prob = ?, closing_captured_at = ?, clv = ?
                            where edge_key = ?""",
                         (fair, self._t(captured), fair * decimal_odds - 1, key))
            done += 1
        self.commit()
        return done

    def push_tokens(self) -> list[tuple[str, float]]:
        return [(t, m) for t, m in self.execute("select token, min_ev from push_tokens").fetchall()]

    def drop_push_token(self, token: str):
        self.execute("delete from push_tokens where token = ?", (token,))
        self.commit()

    def clv_summary(self) -> dict:
        row = self.execute("""select count(*), avg(clv), sum(case when clv > 0 then 1 else 0 end)
                              from edges where clv is not null""").fetchone()
        n, avg, pos = row
        return {"settled": n or 0, "avg_clv": avg, "beat_close": pos or 0}

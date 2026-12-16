# ev-scanner

Finds +EV sports bets by comparing US sportsbook and Kalshi prices to a fair
line made from Pinnacle's odds with the vig removed.

Three parts:

- `evscan` (this folder): the scanner, a command-line tool.
- `evscan poll`: the backend that runs the scanner on a schedule into
  Postgres/Supabase and sends push alerts (below).
- `app/`: the Expo mobile app that shows the bets ([app/README.md](app/README.md)).

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
echo "ODDS_API_KEY=your-key" > .env      # free key at https://the-odds-api.com
```

`.env` is gitignored. Kalshi market data needs no key.

## Use

```bash
python -m evscan --demo --sports nba          # sample data, no network or key
python -m evscan                               # live NBA, NFL, NHL
python -m evscan --sports nba --min-edge 3 --bankroll 2000
python -m evscan --books draftkings,fanduel,kalshi
python -m evscan --json                        # machine-readable output
python -m evscan --log-csv edges.csv           # append every edge found
python -m evscan --save-raw snap/ ; python -m evscan --replay snap/   # rerun without credits
python -m evscan kalshi-series                 # list Kalshi sports series tickers
```

Sports: `nfl ncaaf nba ncaab wnba mlb nhl`.

Output columns:

| Column | Meaning |
| --- | --- |
| EV | Expected profit per $1 staked against the fair line |
| vs avg | EV against the average of all books. A big gap from EV means the Pinnacle line may be stale |
| Odds / Fair | The price on offer and the fair price, American odds |
| Stake | Quarter Kelly on `--bankroll`, capped at 2% of bankroll |
| Fair from | `pinnacle`, or `consensus(n)` when Pinnacle has no line and n books were averaged |

Kalshi rows show the contract to buy (`YES`/`NO`, ticker, ask price, contracts
available). Their odds already include Kalshi's taker fee
(0.07 x P x (1 - P) per contract, rounded up per order; `--kalshi-contracts`
sets the order size used for the rounding).

## Backend poller

`evscan poll` runs one scan and writes it to a database; `evscan report` shows
the live edges and closing-line value (CLV) so far.

```bash
python -m evscan poll                       # SQLite file evscan.db
python -m evscan poll --loop --every 5      # keep running
DATABASE_URL=postgresql://... python -m evscan poll   # Postgres / Supabase
python -m evscan report
```

Each cycle:

1. Asks The Odds API which sports have games in the next 36 hours (free call).
2. Checks the credit budget. Remaining credits are spread over the rest of the
   month, so on the free plan (500) a paid scan happens about every 8 to 14
   hours; on the $30 plan (20,000) about every 20 minutes; on the $119 plan, every
   5 minutes (`--min-interval`). Skipped cycles cost nothing.
3. Scans, then upserts edges keyed by game, book, market, side and line, so an
   edge seen in many runs is one row with `first_seen_at`, `last_seen_at` and
   `best_ev`. New edges are printed (and will drive push alerts).
4. Saves fair-line snapshots for games that have had an edge, and once a game
   starts records the last fair line before it as the closing line, with
   `clv = closing fair prob x odds taken - 1`. Positive average CLV is the
   best early sign the edges are real.

Tables: `runs`, `edges`, `fair_snapshots`, `push_tokens` (created
automatically). On Postgres it also creates the views the app reads
(`live_edges`, `clv_summary`, `last_run`) and row-level security so Supabase's
public anon key can only read bets and register push tokens.

New edges at or above each phone's chosen EV are pushed through Expo's push
service; tokens Expo reports as unregistered are removed.

### Running it on a schedule

`.github/workflows/poll.yml` runs `evscan poll` every 30 minutes on GitHub
Actions. That uses about 1,440 of the 2,000 free Actions minutes a private repo
gets each month, and matches the free and $30 Odds API plans. For 5-minute
polling on a bigger plan, run `evscan poll --loop` on a small server instead.
It needs two repository secrets:

- `ODDS_API_KEY`
- `DATABASE_URL`: a Postgres URL. With Supabase use the **session pooler**
  connection string (port 5432 on `pooler.supabase.com`); the direct
  connection is IPv6-only and GitHub runners can't reach it.

Without both secrets the workflow exits quietly.

## How it works

1. **Fetch.** The Odds API `/odds` for each sport: Pinnacle plus nine US books,
   moneyline, spread and total. Ten named books bill as one region, so each
   sport costs 3 credits and the default three sports cost 9 credits a run
   (`--books all` pulls whole regions `us,us2,eu` for 9 credits per sport).
   Kalshi game-winner markets come from `KX<SPORT>GAME` series, free.
2. **Match.** Kalshi labels like `Los Angeles L` are matched to sportsbook team
   names by words and game time (`evscan/match.py`).
3. **Fair line.** Pinnacle's two sides are devigged with the power method
   (default; `--devig multiplicative` is the simpler option, but it overrates
   longshots). With no Pinnacle line, the average of 3+ books is used unless
   `--no-consensus`.
4. **Edges.** Every target-book price is scored: EV = p x (odds - 1) - (1 - p).
   Quotes older than 10 minutes, games already started, and EV above 20%
   (almost always bad data) are skipped.

Default targets are licensed US books (DraftKings, FanDuel, BetMGM, Caesars,
BetRivers, ESPN BET, Fanatics, Hard Rock, Bally) and Kalshi.
`--books all` adds offshore and European books.

## Known limits

- The Odds API's Pinnacle prices can lag Pinnacle itself. Edges that vanish
  when you open the book are usually this. A direct Pinnacle feed fixes it.
- Kalshi spreads and totals (`KXNBASPREAD`, `KXNBATOTAL` and so on) are not
  scanned yet; only game winners.
- Kalshi order book depth is often thin: check the contracts available.

## Tests

```bash
pytest
```

`tests/fixtures/live_20261216` is a real snapshot (Dec 16, 2026) used to test
team matching against live data.

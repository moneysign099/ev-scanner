# ev-scanner

Finds +EV bets on Kalshi: game winners, spreads, totals and player props. Each
Kalshi contract is priced from Pinnacle's line with the vig removed (the
average of other books is available with `--consensus`, off by default after it
lost in early results), and the sportsbooks are only a reference for the fair
price. Kalshi's taker fee is included in every EV.

Kalshi lists ladders ("Over 226.5", "wins by over 8.5", "Ja Morant: 25+") while
books quote one main line, so `evscan/model.py` fits a distribution to the
book's line (normal for NBA margins and NBA/NFL totals, a curve with extra
weight on 3, 7 and other common margins for NFL spreads, Poisson for NHL goals,
negative binomial for player stats) and reads off Kalshi's strike. A strike
that a book quotes exactly uses the book's price as is; others are marked
`+model`, and strikes more than about 1 point from the book's line (5% for
yardage props) are skipped.

Three parts:

- `evscan` (this folder): the scanner, a command-line tool.
- `evscan run-requests`: the backend that scans when you tap **Scan now** in the
  app, stores results in Postgres/Supabase and sends push alerts (below).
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

### Bet tracking

Tap **Log this bet** on a bet after placing it on Kalshi; the app stores the
price and contracts in the `bets` table. `.github/workflows/settle.yml` runs
`evscan settle` every 4 hours: it reads each started bet's Kalshi market
(free, no Odds API credits), records won/lost/void and profit after the taker
fee, and its closing-line value against the last fair line captured before
the game. **My bets** shows profit, ROI, record and CLV by bet type and sport.

### Scanning on request (Scan now in the app)

Nothing scans on a schedule, so no credits are spent until you ask. The flow:

1. The app inserts a row into `scan_requests` (sports, and how many games get
   player props). The insert policy caps props at 5 games.
2. A trigger on that table calls GitHub's `workflow_dispatch` API for
   `.github/workflows/poll.yml` through Supabase's `pg_net`, using a GitHub
   token stored in Supabase Vault as `github_dispatch_token`.
3. The workflow runs `evscan run-requests`, which answers all pending requests
   with one scan and writes the credits used and left back to the request. It
   never spends below a 20-credit reserve.

A scan costs 3 credits per sport with games in the next 36 hours, plus 1 per
game with player points. `python -m evscan request --sports nba` queues a
request from the command line, and `evscan poll --force` scans directly.

One-time setup:

1. Create a fine-grained GitHub token for this repository only, with
   **Actions: Read and write**.
2. In Supabase's SQL editor run
   `select vault.create_secret('<the token>', 'github_dispatch_token');`
3. Run the poll workflow once by hand (Actions tab) so it creates the
   `scan_requests` table and trigger; with no pending request it spends nothing.

The workflow needs two repository secrets:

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

## Checking the model

`python scripts/check_ladders.py KXNFLSPREAD KXNBAPTS` compares the model with
Kalshi's own closing prices on settled games, for free. Run it before changing
the spreads of outcomes in `evscan/model.py`.

A minutes-and-injuries projection for NBA points was backtested on 160 games
(Nov 14 to Dec 26 2026) and left out: it predicted results worse than Kalshi's
closing prices (log loss 0.534 against 0.522) and added nothing to them.

## Tests

```bash
pytest
```

`tests/fixtures/live_20261216` is a real snapshot (Dec 16, 2026) used to test
team matching against live data.

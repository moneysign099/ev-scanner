# Running the backend

## Command line

```bash
pip install -e ".[dev,postgres]"
echo "ODDS_API_KEY=your-key" > .env      # free key at https://the-odds-api.com
```

`.env` is gitignored. Kalshi market data needs no key.

The commands below run the Kalshi scanner (version 1). PrizePicks scans start
from the app and are answered by `evscan run-requests`.

```bash
python -m evscan                               # live NBA and NFL game lines
python -m evscan --props 3                     # plus player props for the next 3 games
python -m evscan --sports nba --min-edge 3 --bankroll 2000
python -m evscan --consensus                   # average other books when Pinnacle has no line
python -m evscan --json                        # machine-readable output
python -m evscan --log-csv edges.csv           # append every edge found
python -m evscan kalshi-series                 # list Kalshi sports series tickers
```

A PrizePicks scan costs 1 Odds API credit per prop type per game, or 2 with
goblins and demons on. A Kalshi scan
costs 3 credits per sport with games, plus 1 per game for each prop market. Kalshi rows show the contract to buy (`YES` or `NO`, ticker,
ask price, contracts available); their odds include the taker fee.

| Column | Meaning |
| --- | --- |
| EV | Expected profit per $1 staked against the fair line |
| vs avg | EV against the average of all books. A big gap from EV can mean Pinnacle's line is stale |
| Odds / Fair | The price on offer and the fair price, American odds |
| Stake | Quarter Kelly on `--bankroll`, capped at 2% of bankroll |
| Fair from | Where the fair price came from. `+model` means it was estimated from a nearby line |

## Database commands

These use `DATABASE_URL` (Postgres), or a local SQLite file `evscan.db`.
Tables, views and access rules are created on the first run.

| Command | What it does |
| --- | --- |
| `evscan run-requests` | Answers pending scan requests from the app with one scan |
| `evscan settle` | Grades PrizePicks picks from ESPN box scores, checks their closing-line move on Kalshi, and grades Kalshi picks and logged bets from Kalshi's results. Free |
| `evscan poll` | Runs one scan, spacing paid scans across the month (`--force` skips the wait) |
| `evscan request` | Queues a scan request, as the app does |
| `evscan report` | Shows live edges and closing-line value |

Run them as `python -m evscan <command>`. Scans never spend below a reserve of
20 credits.

## Scan now

1. The app inserts a row into `scan_requests`.
2. A Postgres trigger calls GitHub's `workflow_dispatch` API through Supabase's
   `pg_net`, using a token kept in Supabase Vault.
3. [poll.yml](../.github/workflows/poll.yml) runs `evscan run-requests`, which
   writes the picks, credits used and credits left back to the database.

[settle.yml](../.github/workflows/settle.yml) runs `evscan settle` hourly.

## One-time setup

1. Add two GitHub Actions secrets: `ODDS_API_KEY`, and `DATABASE_URL` as a
   Postgres URL. With Supabase, use the **session pooler** string, because the
   direct connection is IPv6-only and GitHub's runners can't reach it.
2. Create a fine-grained GitHub token for this repository only, with
   **Actions: Read and write**.
3. In Supabase's SQL editor, run
   `select vault.create_secret('<the token>', 'github_dispatch_token');`
4. Run the poll workflow once from the Actions tab. It creates the tables and
   the trigger, and spends nothing when no request is pending.

A fork also needs its own repository name in `dispatch_scan()` in
[store.py](../evscan/store.py).

## Checking the model

`python scripts/check_ladders.py KXNFLSPREAD KXNBAPTS` compares the model with
Kalshi's closing prices on settled games, for free. Run it before changing the
distributions in `evscan/model.py`.

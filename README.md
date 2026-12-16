# ev-scanner

Finds +EV sports bets by comparing US sportsbook and Kalshi prices to a fair
line made from Pinnacle's odds with the vig removed.

Phase 1 of the +EV betting app: a command-line scanner. A backend service and
the Expo mobile app come next and will reuse this code.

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

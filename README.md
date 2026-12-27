# EV Scanner

A mobile app that looks for mispriced NBA and NFL contracts on
[Kalshi](https://kalshi.com), a regulated prediction market. It estimates each
contract's fair probability from Pinnacle's sportsbook odds, compares that with
Kalshi's price after fees, and ranks every contract by expected value (EV).

[![tests](https://github.com/moneysign099/ev-scanner/actions/workflows/test.yml/badge.svg)](https://github.com/moneysign099/ev-scanner/actions/workflows/test.yml)

| Ranked feed | Bet details |
| --- | --- |
| <img src="docs/images/feed.png" width="300" alt="Feed of contracts ranked by EV, with a scan button showing its credit cost"> | <img src="docs/images/bet-details.png" width="300" alt="Bet details: which side to buy, the price, and a form to log the bet"> |

*Screens show the app's bundled sample data.*

**Stack:** Python, PostgreSQL (Supabase), GitHub Actions, TypeScript, React
Native (Expo). It runs on free tiers.

## What it does

- Prices game winners, spreads, totals and player props (NBA points, NFL
  passing yards) for every game left in the day.
- Shows the side to buy, the price, the EV after Kalshi's fee and a suggested
  stake (quarter Kelly, capped at 2% of bankroll).
- Scans only when asked, and shows the cost in odds-API credits first.
- Grades every pick it flags from Kalshi's official results, whether or not a
  bet was placed, so the model has a full track record.
- Logs placed bets and settles them automatically.

## How it works

```mermaid
flowchart LR
  App[Expo app] -->|scan request| DB[(Postgres)]
  DB -->|trigger| GA[GitHub Actions]
  GA --> Py[Python scanner]
  Odds[The Odds API] --> Py
  Kalshi[Kalshi API] --> Py
  Py -->|ranked picks, results| DB
  DB --> App
```

1. **Request.** Tapping **Scan now** adds a database row. A trigger starts the
   Python job, which skips the scan if it would leave fewer than 20 credits.
2. **Match.** Kalshi and the sportsbooks name teams differently ("Los Angeles
   L" and "Los Angeles Lakers"), so games are paired by name words and start
   time ([match.py](evscan/match.py)).
3. **Remove the margin.** A book's two prices imply probabilities that add up to
   more than 100%. The power method scales them back to a fair probability
   ([odds.py](evscan/odds.py)).
4. **Move to Kalshi's strike.** Pinnacle quotes one main line, while Kalshi
   lists many strikes. A distribution fitted to Pinnacle's line gives the chance
   at nearby strikes: normal for NBA spreads and all totals, a normal weighted
   toward common margins such as 3 and 7 for NFL spreads, and negative binomial
   for player stats ([model.py](evscan/model.py)). Strikes more than about 1
   point away (5% for yardage props) are skipped.
5. **Rank.** `EV = fair probability / (price + fee) - 1`, where the fee is
   `0.07 x price x (1 - price)`. Stale quotes and EV above 20%, which is almost
   always bad data, are dropped ([scan.py](evscan/scan.py)).
6. **Grade.** An hourly job settles picks from Kalshi's results
   ([bets.py](evscan/bets.py)).

## Results so far

**It is not proven to make money.** The first 45 graded picks (December 16 to
20, 2026) went 19-26, a loss of 7.4 units at 1 unit each. That sample is too
small to settle the question either way: confirming a 3% edge from results alone
would take roughly 8,700 bets. The pricing rules changed on December 25 and 26,
so later picks are judged separately.

What the testing changed:

- **NFL spreads:** compared with Kalshi's closing prices, a smooth curve was off
  by 3 cents or more on 20% of 66 held-out contracts. Weighting the common
  margins brought that to 0%. It removes false edges, but doesn't show the
  remaining ones are profitable.
- **NBA points projection, not shipped:** a model built on minutes and injuries
  was backtested on 7,257 contracts from 160 games. It predicted results worse
  than Kalshi's closing prices (log loss 0.534 against 0.522), so it was left out.

## Try it

The scanner's demo needs Python 3.10+ and no API key:

```bash
git clone https://github.com/moneysign099/ev-scanner && cd ev-scanner
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m evscan --demo --sports nba
pytest
```

The app also runs on sample data until it is connected to a database:

```bash
cd app && npm install && npx expo start
```

Live scans, the database and deployment are covered in
[docs/backend.md](docs/backend.md) and [app/README.md](app/README.md).

## Tests

Every pull request runs the Python tests against SQLite and a real Postgres
server, plus a type check and lint of the app. Team matching is tested on a
snapshot of real odds and Kalshi markets from December 16, 2026.

## Known limits

- Everything rests on Pinnacle's fair price being closer to the truth than
  Kalshi's by more than the fee. Only more results can confirm that.
- Pinnacle's prices arrive through The Odds API and can lag.
- Every game in a sport uses the same spread of outcomes.
- Closing-line value (whether a pick beat the final price) only means something
  when a second scan runs close to game time.
- It is a single-user app with no login yet.

## How it was built

Built with Claude Code: I set the goals and made the product and modeling
decisions, and the AI wrote most of the code.

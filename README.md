# EV Scanner

A mobile app that finds NBA and NFL player props on
[PrizePicks](https://www.prizepicks.com) that look more likely to hit than their
payout requires. It estimates each pick's fair chance from sportsbook odds,
compares that with the slip's break-even, and ranks every prop by edge.

[![tests](https://github.com/moneysign099/ev-scanner/actions/workflows/test.yml/badge.svg)](https://github.com/moneysign099/ev-scanner/actions/workflows/test.yml)

| Ranked picks | Slip and prop settings |
| --- | --- |
| <img src="docs/images/feed.png" width="300" alt="Picks ranked by edge, with a scan button showing its credit cost"> | <img src="docs/images/settings.png" width="300" alt="Settings: slip type with its break-even, and which prop types to scan"> |

*Screens show the app's bundled sample data, not real lines.*

**Stack:** Python, PostgreSQL (Supabase), GitHub Actions, TypeScript, React
Native (Expo). It runs on free tiers.

## What it does

- Prices player props (such as NBA points and rebounds, and NFL passing yards
  and receptions) for every game left in the day.
- Builds a 5- or 6-pick Flex slip only when every pick clears the bar on its own,
  with one pick per player and at most two per NFL game. It suggests an entry of
  0.1% to 0.3% of bankroll, then lists every other prop above the chosen edge.
- Lists PrizePicks' alternate lines (goblins and demons) separately by chance to
  hit, because the odds feed doesn't include their payouts.
- Scans only when asked, and shows the cost in odds-API credits first.
- Grades every pick it stores from public box scores, whether or not it was
  played, so the model has a full track record.
- Checks whether the market moved toward each pick by game time, using Kalshi's
  player markets. That shows whether picks are any good sooner than wins and
  losses do.

## How it works

```mermaid
flowchart LR
  App[Expo app] -->|scan request| DB[(Postgres)]
  DB -->|trigger| GA[GitHub Actions]
  GA --> Py[Python scanner]
  Odds[The Odds API] --> Py
  ESPN[ESPN box scores] --> Py
  Kalshi[Kalshi closing prices] --> Py
  Py -->|ranked picks, results| DB
  DB --> App
```

1. **Request.** Tapping **Scan props** adds a database row. A trigger starts the
   Python job, which skips the scan if it would leave fewer than 20 credits.
2. **Remove the margin.** A book's two prices imply probabilities that add up to
   more than 100%. The power method scales them back to a fair probability
   ([odds.py](evscan/odds.py)).
3. **Find the fair chance.** Pinnacle's price is used when it has the prop,
   otherwise the average of at least two other books
   ([prizepicks.py](evscan/prizepicks.py)).
4. **Move to PrizePicks' line.** When a book's line differs a little, a negative
   binomial distribution fitted to it gives the chance at PrizePicks' line
   ([model.py](evscan/model.py)). Lines more than about 1 point away (5% for
   yardage) are skipped.
5. **Rank.** `edge = fair chance - break-even`. A 5-pick Flex paying 10x, 2x and
   0.4x needs each pick to hit about 54.25% of the time, if the picks are
   independent. When a slip holds picks that tend to split, its expected return is
   lowered to account for it ([correlation.ts](app/src/lib/correlation.ts)).
6. **Grade.** A scheduled job settles picks from ESPN's box scores. Players who
   didn't play are void ([boxscores.py](evscan/boxscores.py)). It also records the
   closing-line move ([pp_clv.py](evscan/pp_clv.py)).

## Results so far

**It is not proven to make money.** The PrizePicks version launched on December
30, 2026 and doesn't have a meaningful record yet.

Version 1 priced contracts on Kalshi, a prediction market, the same way. Its
first 45 graded picks (December 16 to 20, 2026) went 19-26, a loss of 7.4 units
at 1 unit each. That sample is too small to settle the question either way:
confirming a 3% edge from results alone would take roughly 8,700 bets. That
version is kept on the
[`release/v1.0`](https://github.com/moneysign099/ev-scanner/tree/release/v1.0)
branch, and its scanner still runs from the command line.

What the testing changed:

- **Spread of player stats:** checked against Kalshi's closing prices, NBA points
  and NFL passing yards varied more than the model assumed, so both were widened.
  The other prop types haven't been checked this way.
- **Picks in the same game:** in box scores from 491 NBA and 240 NFL games, picks
  on different NBA players were close to independent. NFL quarterbacks and their
  receivers tended to hit together, which is why NFL picks are limited per game.
- **NBA points projection, not shipped:** a model built on minutes and injuries
  was backtested on 7,257 contracts from 160 games. It predicted results worse
  than Kalshi's closing prices (log loss 0.534 against 0.522), so it was left out.

## Try it

The demo runs the Kalshi scanner on sample data. It needs Python 3.10+ and no
API key:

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
server, plus a type check and lint of the app.

## Known limits

- Everything rests on the sportsbooks' fair chance being right about lines that
  PrizePicks sets. Only more results can confirm that.
- The odds feed doesn't say which team a player is on, so same-game picks are
  assumed to be linked in whichever way is worse for the slip.
- The closing-line check is new and hasn't graded real picks yet.
- Payouts can differ by lineup and state, which changes the break-even.
- Sportsbook prices arrive through The Odds API and can lag.
- Each stat uses one fixed spread of outcomes for every player.
- It is a single-user app with no login yet.

## How it was built

Built with Claude Code: I set the goals and made the product and modeling
decisions, and the AI wrote most of the code.

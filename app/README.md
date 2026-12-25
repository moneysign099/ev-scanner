# EV Scanner app

Expo (React Native) app for iOS and Android that shows the +EV bets the
backend poller finds, with push alerts for new ones.

Screens:

- **+EV Bets**: live bets sorted by EV, filters by sport, minimum EV and book,
  refreshes every minute and on pull-down (reading saved results only).
- **Scan now** asks the backend for a fresh scan and shows the credits left
  and what the scan can cost. It is the only thing that spends Odds API credits.
- **Bet details**: odds vs fair odds, where the fair line came from, EV against
  the average of all books (a warning shows when they disagree), quarter-Kelly
  stake, and the exact Kalshi contract to buy.
- **Alerts & stats**: turn push alerts on with a minimum EV, closing-line value
  so far, and the last scan.

Without Supabase settings the app runs on bundled sample data.

## Run it on your phone

```bash
cd app
npm install
cp .env.example .env        # then fill in the two values from Supabase
npx expo start              # scan the QR code with Expo Go
```

The two values are in Supabase under Project Settings → API: the project URL
and the `anon` public key. The anon key can only read bets and register a push
token; the backend sets up those access rules itself on its first run.

## Push alerts

Push needs a development or store build, not Expo Go:

```bash
npx eas-cli@latest login
npx eas-cli@latest init                       # links the app to an EAS project id
npx eas-cli@latest build --profile development --platform ios   # or android
```

iOS builds need an Apple Developer account ($99/year); Android push needs a
Firebase project for FCM. When alerts are on, the phone's token is saved in
`push_tokens` and the poller sends a notification for each new bet at or above
the chosen EV.

## Checks

```bash
npx tsc --noEmit
npx eslint .
```

## Using it without your computer (EAS Update)

The app's JavaScript is published to Expo's servers with EAS Update (free plan),
so Expo Go loads it with no dev server running. Expo Go must be signed in as
the `moneysign` Expo account. Open:

`exp://u.expo.dev/10cb7885-21c5-455c-bfa2-e470525fc7b4?channel-name=production&runtime-version=exposdk:58.0.0`

The Supabase URL and key come from the EAS "production" environment variables
(not `.env`). To publish a new version, from `app/`:

```bash
npx eas-cli@latest update --branch production --environment production --message "what changed"
```

`runtimeVersion` uses the `sdkVersion` policy because Expo Go only loads
updates built for its SDK; after an SDK upgrade, publish again and use the new
runtime-version in the link.

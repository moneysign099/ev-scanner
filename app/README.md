# EV Scanner app

Expo (React Native) app for iOS and Android that shows the picks the backend
finds. Built with Expo Router and TypeScript.

Screens:

- **+EV Bets**: one list ranked by EV, with the top 3 starred and filters in a
  dropdown. Picks below the EV bar are labeled. **Scan now** shows its credit
  cost first and is the only thing that spends Odds API credits.
- **Bet details**: the side and price to buy, odds against fair odds, where the
  fair price came from, a suggested stake, and a form to log the bet.
- **My bets**: profit, return and closing-line value on logged bets. The
  **Model record** tab grades every flagged pick, placed or not.
- **Settings**: minimum EV for player props, push alerts, and the last scan.

Without Supabase settings the app runs on bundled sample data.

## Run it on your phone

```bash
cd app
npm install
cp .env.example .env        # then fill in the two values from Supabase
npx expo start              # scan the QR code with Expo Go
```

The two values are in Supabase under Project Settings → API: the project URL
and the `anon` public key. The backend sets up the database access rules on its
first run. The app is built for a single user and has no login yet.

## Push alerts

Push needs a development or store build, not Expo Go. It hasn't been tested end
to end on a device yet:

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

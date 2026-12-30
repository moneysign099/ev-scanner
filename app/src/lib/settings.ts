import AsyncStorage from '@react-native-async-storage/async-storage';

import { DEFAULT_PP_MARKETS, type SlipKey } from '@/lib/prizepicks';

export type Settings = {
  minEv: number; // fraction, e.g. 0.02
  books: string[] | null; // null = all
  alerts: boolean;
  alertMinEv?: number; // threshold for push alerts
  scanSports: string[]; // what "Scan now" asks for
  props: boolean; // player props for every game in the scan (1 credit per game)
  propMinEv: number; // player props need at least this EV to show
  version?: number; // settings format; 2 = model 2.0 (1% bar)
  slip: SlipKey; // PrizePicks slip the edge is measured against
  ppMarkets: string[]; // PrizePicks prop types to scan (1 credit per game each)
  altLines: boolean; // also price goblins and demons (doubles the prop cost)
  bankroll: number | null; // dollars set aside for PrizePicks, for entry sizes
};

const KEY = 'ev-scanner/settings';
// The sports the app scans and shows (NBA and NFL only; past NHL results stay in My bets).
export const ALL_SPORTS = ['nba', 'nfl'];
export const DEFAULT_SETTINGS: Settings = {
  minEv: 0.01,
  books: null,
  alerts: false,
  scanSports: ALL_SPORTS,
  props: true,
  propMinEv: 0.01,
  version: 2,
  slip: 'flex5',
  ppMarkets: DEFAULT_PP_MARKETS,
  altLines: true,
  bankroll: null,
};

export async function loadSettings(): Promise<Settings> {
  const raw = await AsyncStorage.getItem(KEY);
  if (!raw) return DEFAULT_SETTINGS;
  const saved = JSON.parse(raw);
  // Model 2.0 (Dec 30) moved every bar to 1%: older saved bars are reset once.
  if ((saved.version ?? 1) < 2) {
    delete saved.minEv;
    delete saved.propMinEv;
    saved.version = 2;
  }
  const s: Settings = { ...DEFAULT_SETTINGS, ...saved };
  const sports = s.scanSports.filter((x) => ALL_SPORTS.includes(x));
  return { ...s, scanSports: sports.length ? sports : ALL_SPORTS };
}

export async function saveSettings(s: Settings): Promise<void> {
  await AsyncStorage.setItem(KEY, JSON.stringify(s));
}

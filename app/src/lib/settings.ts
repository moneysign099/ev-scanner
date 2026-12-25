import AsyncStorage from '@react-native-async-storage/async-storage';

export type Settings = {
  minEv: number; // fraction, e.g. 0.02
  books: string[] | null; // null = all
  alerts: boolean;
  alertMinEv?: number; // threshold for push alerts
  scanSports: string[]; // what "Scan now" asks for
  props: boolean; // player props for every game in the scan (1 credit per game)
  propMinEv: number; // player props need at least this EV to show
};

const KEY = 'ev-scanner/settings';
// The sports the app scans and shows (NBA and NFL only; past NHL results stay in My bets).
export const ALL_SPORTS = ['nba', 'nfl'];
export const DEFAULT_SETTINGS: Settings = {
  minEv: 0.02,
  books: null,
  alerts: false,
  scanSports: ALL_SPORTS,
  props: true,
  propMinEv: 0.05,
};

export async function loadSettings(): Promise<Settings> {
  const raw = await AsyncStorage.getItem(KEY);
  if (!raw) return DEFAULT_SETTINGS;
  const s: Settings = { ...DEFAULT_SETTINGS, ...JSON.parse(raw) };
  const sports = s.scanSports.filter((x) => ALL_SPORTS.includes(x));
  return { ...s, scanSports: sports.length ? sports : ALL_SPORTS };
}

export async function saveSettings(s: Settings): Promise<void> {
  await AsyncStorage.setItem(KEY, JSON.stringify(s));
}

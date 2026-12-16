import AsyncStorage from '@react-native-async-storage/async-storage';

export type Settings = {
  minEv: number; // fraction, e.g. 0.02
  books: string[] | null; // null = all
  alerts: boolean;
  alertMinEv?: number; // threshold for push alerts
  scanSports: string[]; // what "Scan now" asks for
  propsGames: number; // player props for the next N games (1 credit each)
  propMinEv: number; // player props need at least this EV to show
};

const KEY = 'ev-scanner/settings';
export const ALL_SPORTS = ['nba', 'nfl', 'nhl'];
export const DEFAULT_SETTINGS: Settings = {
  minEv: 0.02,
  books: null,
  alerts: false,
  scanSports: ALL_SPORTS,
  propsGames: 0,
  propMinEv: 0.05,
};

export async function loadSettings(): Promise<Settings> {
  const raw = await AsyncStorage.getItem(KEY);
  return raw ? { ...DEFAULT_SETTINGS, ...JSON.parse(raw) } : DEFAULT_SETTINGS;
}

export async function saveSettings(s: Settings): Promise<void> {
  await AsyncStorage.setItem(KEY, JSON.stringify(s));
}

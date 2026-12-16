import AsyncStorage from '@react-native-async-storage/async-storage';

export type Settings = {
  minEv: number; // fraction, e.g. 0.02
  books: string[] | null; // null = all
  alerts: boolean;
  alertMinEv?: number; // threshold for push alerts
};

const KEY = 'ev-scanner/settings';
export const DEFAULT_SETTINGS: Settings = { minEv: 0.02, books: null, alerts: false };

export async function loadSettings(): Promise<Settings> {
  const raw = await AsyncStorage.getItem(KEY);
  return raw ? { ...DEFAULT_SETTINGS, ...JSON.parse(raw) } : DEFAULT_SETTINGS;
}

export async function saveSettings(s: Settings): Promise<void> {
  await AsyncStorage.setItem(KEY, JSON.stringify(s));
}

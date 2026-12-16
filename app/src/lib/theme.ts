import { useColorScheme } from 'react-native';

const light = {
  bg: '#f4f5f7',
  card: '#ffffff',
  text: '#14171a',
  muted: '#5f6b76',
  border: '#dde1e6',
  good: '#1f7a4d',
  goodBg: '#e3f3ea',
  warn: '#9a6500',
  warnBg: '#fff3d6',
  accent: '#2457c5',
  chip: '#e8ebef',
  yes: '#1f7a4d',
  yesBg: '#e3f3ea',
  no: '#b3261e',
  noBg: '#fde7e4',
};

const dark: typeof light = {
  bg: '#0e1114',
  card: '#181c20',
  text: '#eef1f4',
  muted: '#98a3ad',
  border: '#2a3036',
  good: '#4cc38a',
  goodBg: '#173527',
  warn: '#f0b44c',
  warnBg: '#3a2c10',
  accent: '#7aa2ff',
  chip: '#232931',
  yes: '#4cc38a',
  yesBg: '#173527',
  no: '#ff8a80',
  noBg: '#3d1a18',
};

export type Theme = typeof light;

export function useTheme(): Theme {
  return useColorScheme() === 'dark' ? dark : light;
}

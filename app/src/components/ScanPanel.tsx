import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';

import { fetchScanRequest, fetchScanState, requestScan } from '@/lib/api';
import { ago, scanCost } from '@/lib/format';
import { ALL_SPORTS, type Settings } from '@/lib/settings';
import { useTheme } from '@/lib/theme';
import type { ScanRequestRow } from '@/lib/types';

const POLL_MS = 4000;
const GIVE_UP_MS = 10 * 60_000; // GitHub usually starts the scan within a minute
const MAX_PROPS_GAMES = 5;

type Props = {
  settings: Settings;
  onChange: (s: Settings) => void;
  onScanned: () => void;
};

// "Scan now": the only thing in the app that spends odds API credits.
export function ScanPanel({ settings, onChange, onScanned }: Props) {
  const t = useTheme();
  const [creditsLeft, setCreditsLeft] = useState<number | null>(null);
  const [req, setReq] = useState<ScanRequestRow | null>(null);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const busy = req?.status === 'pending' || req?.status === 'running';
  const cost = scanCost(settings.scanSports.length, settings.propsGames);
  const tooFew = creditsLeft !== null && creditsLeft - cost < 20;

  const follow = useCallback(
    (r: ScanRequestRow) => {
      if (timer.current) clearTimeout(timer.current);
      const tick = async () => {
        try {
          const next = await fetchScanRequest(r.id);
          if (!next) return;
          setReq(next);
          if (next.status === 'pending' || next.status === 'running') {
            if (Date.now() - new Date(next.requested_at).getTime() > GIVE_UP_MS) {
              setError('The scan has not started after 10 minutes. Check the poll workflow on GitHub.');
              return;
            }
            timer.current = setTimeout(tick, POLL_MS);
          } else {
            if (next.credits_left != null) setCreditsLeft(next.credits_left);
            if (next.status === 'done') onScanned();
          }
        } catch (e) {
          setError(e instanceof Error ? e.message : String(e));
        }
      };
      timer.current = setTimeout(tick, POLL_MS);
    },
    [onScanned],
  );

  // Show the balance, and pick up a scan that was already running.
  useEffect(() => {
    fetchScanState()
      .then(({ latest, creditsLeft: left }) => {
        setCreditsLeft(left);
        if (latest) {
          setReq(latest);
          if (latest.status === 'pending' || latest.status === 'running') follow(latest);
        }
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [follow]);

  const scan = async () => {
    setError(null);
    try {
      const r = await requestScan(settings.scanSports, settings.propsGames);
      setReq(r);
      if (r.status === 'error') return;
      follow(r);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const toggleSport = (s: string) => {
    const on = settings.scanSports.includes(s);
    const next = on ? settings.scanSports.filter((x) => x !== s) : [...settings.scanSports, s];
    if (next.length) onChange({ ...settings, scanSports: ALL_SPORTS.filter((x) => next.includes(x)) });
  };
  const setProps = (n: number) =>
    onChange({ ...settings, propsGames: Math.max(0, Math.min(MAX_PROPS_GAMES, n)) });

  return (
    <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
      <View style={styles.row}>
        <Text style={[styles.title, { color: t.text }]}>Scan Kalshi</Text>
        <Text style={{ color: t.muted }}>
          {creditsLeft !== null ? `${creditsLeft} credits left` : 'credits unknown'}
        </Text>
      </View>

      <View style={styles.row}>
        <View style={styles.chips}>
          {ALL_SPORTS.map((s) => {
            const on = settings.scanSports.includes(s);
            return (
              <Pressable
                key={s}
                onPress={() => toggleSport(s)}
                disabled={busy}
                accessibilityRole="button"
                accessibilityState={{ selected: on }}
                style={[styles.chip, { backgroundColor: on ? t.accent : t.chip }]}
              >
                <Text style={{ color: on ? '#fff' : t.text, fontWeight: '600', fontSize: 13 }}>
                  {s.toUpperCase()}
                </Text>
              </Pressable>
            );
          })}
        </View>
      </View>

      <View style={styles.row}>
        <Text style={{ color: t.text, flex: 1 }}>
          Player points for the next{' '}
          <Text style={{ fontWeight: '700' }}>{settings.propsGames}</Text>{' '}
          {settings.propsGames === 1 ? 'game' : 'games'}
        </Text>
        <Stepper label="−" onPress={() => setProps(settings.propsGames - 1)} disabled={busy || settings.propsGames === 0} />
        <Stepper label="+" onPress={() => setProps(settings.propsGames + 1)} disabled={busy || settings.propsGames === MAX_PROPS_GAMES} />
      </View>

      <Pressable
        onPress={scan}
        disabled={busy || tooFew}
        accessibilityRole="button"
        style={({ pressed }) => [
          styles.button,
          { backgroundColor: busy || tooFew ? t.chip : t.accent, opacity: pressed ? 0.8 : 1 },
        ]}
      >
        {busy ? <ActivityIndicator color={t.text} /> : null}
        <Text style={{ color: busy || tooFew ? t.muted : '#fff', fontWeight: '700', fontSize: 16 }}>
          {busy
            ? req?.status === 'running'
              ? 'Scanning…'
              : 'Starting scan…'
            : `Scan now · up to ${cost} credits`}
        </Text>
      </Pressable>

      <Text style={{ color: t.muted, fontSize: 12 }}>
        {tooFew
          ? 'Not enough credits left this month (20 are kept in reserve).'
          : 'Sports with no games in the next 36 hours cost nothing. Nothing is spent until you tap.'}
      </Text>
      {req && !busy ? <ResultLine req={req} /> : null}
      {error ? <Text style={{ color: t.warn, fontSize: 13 }}>{error}</Text> : null}
    </View>
  );
}

function ResultLine({ req }: { req: ScanRequestRow }) {
  const t = useTheme();
  const when = ago(req.finished_at ?? req.requested_at);
  if (req.status === 'done') {
    return (
      <Text style={{ color: t.muted, fontSize: 13 }}>
        Last scan {when}: {req.edges ?? 0} bets found, {req.credits_used ?? 0} credits used.
      </Text>
    );
  }
  return (
    <Text style={{ color: t.warn, fontSize: 13 }}>
      {req.status === 'skipped' ? 'Scan skipped' : 'Scan failed'} {when}: {req.note ?? 'no details'}
    </Text>
  );
}

function Stepper({ label, onPress, disabled }: { label: string; onPress: () => void; disabled: boolean }) {
  const t = useTheme();
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label === '+' ? 'More games' : 'Fewer games'}
      style={[styles.stepper, { backgroundColor: t.chip, opacity: disabled ? 0.4 : 1 }]}
    >
      <Text style={{ color: t.text, fontSize: 18, fontWeight: '700' }}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  box: { borderRadius: 12, borderWidth: StyleSheet.hairlineWidth, padding: 14, gap: 10 },
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  title: { fontSize: 17, fontWeight: '700' },
  chips: { flexDirection: 'row', gap: 8 },
  chip: { paddingHorizontal: 14, paddingVertical: 7, borderRadius: 16 },
  stepper: { width: 36, height: 36, borderRadius: 18, alignItems: 'center', justifyContent: 'center' },
  button: {
    flexDirection: 'row',
    gap: 8,
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: 12,
    borderRadius: 10,
  },
});

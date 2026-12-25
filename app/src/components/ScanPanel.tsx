import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';

import { fetchScanRequest, fetchScanState, fetchSlate, requestScan } from '@/lib/api';
import { ago, scanCost } from '@/lib/format';
import { ALL_SPORTS, type Settings } from '@/lib/settings';
import { useTheme } from '@/lib/theme';
import type { ScanRequestRow } from '@/lib/types';

const POLL_MS = 4000;
const GIVE_UP_MS = 10 * 60_000; // GitHub usually starts the scan within a minute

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

  const [slate, setSlate] = useState<Record<string, number> | null>(null);

  const busy = req?.status === 'pending' || req?.status === 'running';
  // what a whole-day scan costs: game lines per sport with games, plus props per game
  const known = slate !== null && settings.scanSports.every((s) => s in slate);
  const games = known ? settings.scanSports.reduce((n, s) => n + (slate[s] ?? 0), 0) : null;
  const withGames = known ? settings.scanSports.filter((s) => (slate[s] ?? 0) > 0).length : settings.scanSports.length;
  const cost = scanCost(withGames, settings.props ? (games ?? 0) : 0);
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
            fetchSlate().then(({ games: g, countedAt }) => setSlate(countedAt ? g : null)).catch(() => {});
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
    fetchSlate()
      .then(({ games: g, countedAt }) => setSlate(countedAt ? g : null))
      .catch(() => setSlate(null));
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
      const r = await requestScan(settings.scanSports, settings.props);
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

      <Text style={{ color: t.text }}>
        Scans every game left today
        {games !== null ? ` (${games} ${games === 1 ? 'game' : 'games'})` : ''}, or tomorrow&apos;s once
        today&apos;s have started.
      </Text>

      <Pressable
        onPress={() => onChange({ ...settings, props: !settings.props })}
        disabled={busy}
        accessibilityRole="switch"
        accessibilityState={{ checked: settings.props }}
        style={styles.row}
      >
        <View style={{ flex: 1 }}>
          <Text style={{ color: t.text }}>Player props for every game</Text>
          <Text style={{ color: t.muted, fontSize: 12 }}>
            NBA: points. NFL: passing yards. 1 credit per game.
          </Text>
        </View>
        <View style={[styles.toggle, { backgroundColor: settings.props ? t.accent : t.chip }]}>
          <View style={[styles.knob, { alignSelf: settings.props ? 'flex-end' : 'flex-start' }]} />
        </View>
      </Pressable>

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
            : known
              ? `Scan now · about ${cost} credits`
              : `Scan now · ${3 * settings.scanSports.length} credits${settings.props ? ' + 1 per game' : ''}`}
        </Text>
      </Pressable>

      <Text style={{ color: t.muted, fontSize: 12 }}>
        {tooFew
          ? 'Not enough credits left this month (20 are kept in reserve).'
          : 'A sport with no games costs nothing. Nothing is spent until you tap.'}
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

const styles = StyleSheet.create({
  box: { borderRadius: 12, borderWidth: StyleSheet.hairlineWidth, padding: 14, gap: 10 },
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  title: { fontSize: 17, fontWeight: '700' },
  chips: { flexDirection: 'row', gap: 8 },
  chip: { paddingHorizontal: 14, paddingVertical: 7, borderRadius: 16 },
  toggle: { width: 46, height: 28, borderRadius: 14, padding: 3, justifyContent: 'center' },
  knob: { width: 22, height: 22, borderRadius: 11, backgroundColor: '#fff' },
  button: {
    flexDirection: 'row',
    gap: 8,
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: 12,
    borderRadius: 10,
  },
});

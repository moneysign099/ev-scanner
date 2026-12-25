import { Link, Stack, useFocusEffect } from 'expo-router';
import { useCallback, useMemo, useState } from 'react';
import { FlatList, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';

import { EdgeCard } from '@/components/EdgeCard';
import { ScanPanel } from '@/components/ScanPanel';
import { fetchLiveEdges, isDemo } from '@/lib/api';
import { ago, isProp } from '@/lib/format';
import { ALL_SPORTS, DEFAULT_SETTINGS, loadSettings, saveSettings, type Settings } from '@/lib/settings';
import { useTheme } from '@/lib/theme';
import type { EdgeRow } from '@/lib/types';

const MIN_EV_STEPS = [0.01, 0.02, 0.03, 0.05];
const REFRESH_MS = 60_000; // reads saved results only; never spends odds credits
const KINDS = [
  { key: 'all', label: 'All bets' },
  { key: 'h2h', label: 'Winners' },
  { key: 'spreads', label: 'Spreads' },
  { key: 'totals', label: 'Totals' },
  { key: 'props', label: 'Player props' },
] as const;
type Kind = (typeof KINDS)[number]['key'];

function matchesKind(market: string, kind: Kind): boolean {
  if (kind === 'all') return true;
  if (kind === 'props') return isProp(market);
  return market === kind;
}

export default function EdgesScreen() {
  const t = useTheme();
  const [edges, setEdges] = useState<EdgeRow[]>([]);
  const [settings, setSettings] = useState<Settings>(DEFAULT_SETTINGS);
  const [sport, setSport] = useState<string | null>(null);
  const [kind, setKind] = useState<Kind>('all');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      setEdges((await fetchLiveEdges()).filter((e) => ALL_SPORTS.includes(e.sport)));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  // Reload when the screen is shown, then every minute while it stays open.
  useFocusEffect(
    useCallback(() => {
      loadSettings().then(setSettings);
      load();
      const id = setInterval(load, REFRESH_MS);
      return () => clearInterval(id);
    }, [load]),
  );

  const update = (s: Settings) => {
    setSettings(s);
    saveSettings(s);
  };

  const sports = useMemo(() => [...new Set(edges.map((e) => e.sport))].sort(), [edges]);
  const shown = edges.filter(
    (e) =>
      e.book === 'kalshi' &&
      // player props are the least certain prices, so they need a bigger edge
      e.ev >= (isProp(e.market) ? Math.max(settings.minEv, settings.propMinEv) : settings.minEv) &&
      (!sport || e.sport === sport) &&
      matchesKind(e.market, kind),
  );
  const lastSeen = edges.reduce<string | null>(
    (m, e) => (m === null || e.last_seen_at > m ? e.last_seen_at : m),
    null,
  );

  return (
    <>
      <Stack.Screen
        options={{
          headerLeft: () => (
            <Link href="/bets" style={{ color: t.accent, fontSize: 16 }}>
              My bets
            </Link>
          ),
          headerRight: () => (
            <Link href="/settings" style={{ color: t.accent, fontSize: 16 }}>
              Settings
            </Link>
          ),
        }}
      />
      <FlatList
        data={shown}
        keyExtractor={(e) => e.edge_key}
        renderItem={({ item }) => <EdgeCard edge={item} />}
        ItemSeparatorComponent={() => <View style={styles.sep} />}
        contentContainerStyle={styles.list}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={load} />}
        ListHeaderComponent={
          <View style={styles.header}>
            {isDemo ? (
              <Text style={[styles.banner, { backgroundColor: t.warnBg, color: t.warn }]}>
                Sample data. Add your Supabase URL and key to see live bets.
              </Text>
            ) : null}
            {error ? (
              <Text style={[styles.banner, { backgroundColor: t.warnBg, color: t.warn }]}>{error}</Text>
            ) : null}
            <ScanPanel settings={settings} onChange={update} onScanned={load} />
            <Text style={{ color: t.muted }}>
              {shown.length} of {edges.length} bets · props need {Math.round(settings.propMinEv * 100)}%+
              {lastSeen ? ` · scanned ${ago(lastSeen)}` : ''}
            </Text>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips}>
              <Chip label="All sports" on={!sport} onPress={() => setSport(null)} />
              {sports.map((s) => (
                <Chip key={s} label={s.toUpperCase()} on={sport === s} onPress={() => setSport(s)} />
              ))}
              <View style={[styles.divider, { backgroundColor: t.border }]} />
              {MIN_EV_STEPS.map((v) => (
                <Chip
                  key={v}
                  label={`${v * 100}%+`}
                  on={settings.minEv === v}
                  onPress={() => update({ ...settings, minEv: v })}
                />
              ))}
            </ScrollView>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips}>
              {KINDS.map((k) => (
                <Chip key={k.key} label={k.label} on={kind === k.key} onPress={() => setKind(k.key)} />
              ))}
            </ScrollView>
          </View>
        }
        ListEmptyComponent={
          loading ? undefined : (
            <Text style={[styles.empty, { color: t.muted }]}>
              No Kalshi bets above {settings.minEv * 100}% from the last scan. Tap Scan now for fresh prices.
            </Text>
          )
        }
      />
    </>
  );
}

function Chip({ label, on, onPress }: { label: string; on: boolean; onPress: () => void }) {
  const t = useTheme();
  return (
    <Pressable
      onPress={onPress}
      style={[styles.chip, { backgroundColor: on ? t.accent : t.chip }]}
      accessibilityRole="button"
      accessibilityState={{ selected: on }}
    >
      <Text style={{ color: on ? '#fff' : t.text, fontSize: 13, fontWeight: '600' }}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  list: { padding: 12 },
  sep: { height: 10 },
  header: { gap: 10, marginBottom: 12 },
  banner: { padding: 10, borderRadius: 8, fontSize: 13, overflow: 'hidden' },
  chips: { gap: 8, alignItems: 'center' },
  chip: { paddingHorizontal: 12, paddingVertical: 7, borderRadius: 16 },
  divider: { width: 1, height: 20, marginHorizontal: 4 },
  empty: { textAlign: 'center', marginTop: 40 },
});

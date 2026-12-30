import { Link, Stack, useFocusEffect } from 'expo-router';
import { useCallback, useMemo, useState } from 'react';
import { FlatList, Pressable, RefreshControl, StyleSheet, Text, View } from 'react-native';

import { AltCard } from '@/components/AltCard';
import { PPCard } from '@/components/PPCard';
import { ScanPanel } from '@/components/ScanPanel';
import { fetchLiveEdges, isDemo } from '@/lib/api';
import { ago, money, pct } from '@/lib/format';
import { PP_MARKETS, SLIPS, bestSlip, isAlt, isPP, ppEdge, slipValue, stakeShare } from '@/lib/prizepicks';
import { ALL_SPORTS, DEFAULT_SETTINGS, loadSettings, saveSettings, type Settings } from '@/lib/settings';
import { useTheme } from '@/lib/theme';
import type { EdgeRow } from '@/lib/types';

const MIN_EDGE_STEPS = [0.01, 0.02, 0.03];
const ALT_SHOWN = 8;
const REFRESH_MS = 60_000; // reads saved results only; never spends odds credits

export default function PicksScreen() {
  const t = useTheme();
  const [edges, setEdges] = useState<EdgeRow[]>([]);
  const [settings, setSettings] = useState<Settings>(DEFAULT_SETTINGS);
  const [sport, setSport] = useState<string | null>(null);
  const [stat, setStat] = useState<string | null>(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [altAll, setAltAll] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      setEdges((await fetchLiveEdges()).filter((e) => ALL_SPORTS.includes(e.sport) && isPP(e)));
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

  const slip = settings.slip;
  const minEdge = settings.minEv;
  const sports = useMemo(() => [...new Set(edges.map((e) => e.sport))].sort(), [edges]);
  const stats = useMemo(
    () => Object.values(PP_MARKETS).flat().filter((m) => edges.some((e) => e.market === m.key)),
    [edges],
  );
  // every prop with at least the minimum edge, strongest first
  const inView = (e: EdgeRow) => (!sport || e.sport === sport) && (!stat || e.market === stat);
  const alts = edges.filter((e) => isAlt(e) && inView(e)).sort((a, b) => b.fair_prob - a.fair_prob);
  const goblins = alts.filter((e) => e.tier === 'goblin');
  const demons = alts.filter((e) => e.tier === 'demon');
  const strong = edges
    .filter((e) => !isAlt(e) && ppEdge(e, slip) >= minEdge && (!sport || e.sport === sport) && (!stat || e.market === stat))
    .sort((a, b) => b.fair_prob - a.fair_prob);
  const picked = bestSlip(strong, slip, minEdge);
  const full = picked.length === SLIPS[slip].picks;
  // no slip unless every leg clears the bar: never pad it with weaker picks
  const best = full ? picked : [];
  const value = full ? slipValue(best, slip) : null;
  const share = value ? stakeShare(value.ev, value.sd) : 0;
  const bestKeys = new Set(best.map((e) => e.edge_key));
  const rest = strong.filter((e) => !bestKeys.has(e.edge_key));
  // when few clear the bar, still show the closest standard props, marked as below it
  const closest = edges
    .filter((e) => !isAlt(e) && ppEdge(e, slip) < minEdge && inView(e))
    .sort((a, b) => b.fair_prob - a.fair_prob)
    .slice(0, 5);
  const active = (sport ? 1 : 0) + (stat ? 1 : 0) + (minEdge !== DEFAULT_SETTINGS.minEv ? 1 : 0);
  const lastSeen = edges.reduce<string | null>((m, e) => (m === null || e.last_seen_at > m ? e.last_seen_at : m), null);

  return (
    <>
      <Stack.Screen
        options={{
          headerLeft: () => (
            <Link href="/bets" style={{ color: t.accent, fontSize: 16 }}>
              Results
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
        data={rest}
        keyExtractor={(e) => e.edge_key}
        renderItem={({ item, index }) => <PPCard edge={item} slip={slip} rank={best.length + index + 1} />}
        ItemSeparatorComponent={() => <View style={styles.sep} />}
        contentContainerStyle={styles.list}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={load} />}
        ListHeaderComponent={
          <View style={styles.header}>
            {isDemo ? (
              <Text style={[styles.banner, { backgroundColor: t.warnBg, color: t.warn }]}>
                Sample data. Add your Supabase URL and key to see live picks.
              </Text>
            ) : null}
            {error ? (
              <Text style={[styles.banner, { backgroundColor: t.warnBg, color: t.warn }]}>{error}</Text>
            ) : null}
            <ScanPanel settings={settings} onChange={update} onScanned={load} />

            <View style={styles.filterRow}>
              <View style={{ flex: 1 }}>
                <Text style={[styles.count, { color: t.text }]}>
                  {strong.length} {strong.length === 1 ? 'prop' : 'props'} with {Math.round(minEdge * 100)}%+ edge
                </Text>
                <Text style={{ color: t.muted, fontSize: 12 }}>
                  vs {SLIPS[slip].label} break-even {(SLIPS[slip].breakEven * 100).toFixed(1)}%
                  {lastSeen ? ` · scanned ${ago(lastSeen)}` : ''}
                </Text>
              </View>
              <Pressable
                onPress={() => setFiltersOpen((o) => !o)}
                accessibilityRole="button"
                accessibilityState={{ expanded: filtersOpen }}
                style={[styles.filterButton, { backgroundColor: active ? t.accent : t.chip }]}
              >
                <Text style={{ color: active ? '#fff' : t.text, fontWeight: '700' }}>
                  Filters{active ? ` (${active})` : ''} {filtersOpen ? '▲' : '▼'}
                </Text>
              </Pressable>
            </View>

            {filtersOpen ? (
              <View style={[styles.filterBox, { backgroundColor: t.card, borderColor: t.border }]}>
                <Text style={[styles.filterLabel, { color: t.muted }]}>SPORT</Text>
                <View style={styles.wrap}>
                  <Chip label="All" on={!sport} onPress={() => setSport(null)} />
                  {sports.map((s) => (
                    <Chip key={s} label={s.toUpperCase()} on={sport === s} onPress={() => setSport(s)} />
                  ))}
                </View>
                <Text style={[styles.filterLabel, { color: t.muted }]}>STAT</Text>
                <View style={styles.wrap}>
                  <Chip label="All" on={!stat} onPress={() => setStat(null)} />
                  {stats.map((m) => (
                    <Chip key={m.key} label={m.label} on={stat === m.key} onPress={() => setStat(m.key)} />
                  ))}
                </View>
                <Text style={[styles.filterLabel, { color: t.muted }]}>MINIMUM EDGE</Text>
                <View style={styles.wrap}>
                  {MIN_EDGE_STEPS.map((v) => (
                    <Chip
                      key={v}
                      label={`${Math.round(v * 100)}%+`}
                      on={minEdge === v}
                      onPress={() => update({ ...settings, minEv: v })}
                    />
                  ))}
                </View>
              </View>
            ) : null}

            {best.length && value ? (
              <View style={styles.best}>
                <Text style={[styles.sectionTitle, { color: t.warn }]}>
                  ★ BEST {SLIPS[slip].label.toUpperCase()}
                </Text>
                <View style={[styles.slipBox, { backgroundColor: t.card, borderColor: t.warn }]}>
                  <Text style={{ color: t.text, fontWeight: '700' }}>
                    Expected return {pct(value.ev, 1, true)} per entry · all {best.length} hit {pct(value.allHit, 1)}
                  </Text>
                  <Text style={{ color: t.text }}>
                    Suggested entry:{' '}
                    <Text style={{ fontWeight: '800' }}>
                      {settings.bankroll ? money(Math.max(1, settings.bankroll * share)) : pct(share, 1)}
                    </Text>
                    {settings.bankroll ? ` (${pct(share, 1)} of your ${money(settings.bankroll)} bankroll)` : ' of your bankroll'}
                  </Text>
                  <Text style={{ color: t.muted, fontSize: 12 }}>
                    Every leg clears the bar on its own, one per player{value.linked ? `; ${value.linked} pair${value.linked === 1 ? '' : 's'} here tend to split, which is counted` : ''}.
                    Assumes standard payouts. The edge is unproven until picks beat the closing line, so keep entries small.
                  </Text>
                </View>
                {best.map((e, i) => (
                  <PPCard key={e.edge_key} edge={e} slip={slip} rank={i + 1} star />
                ))}
              </View>
            ) : strong.length || closest.length ? (
              <View style={[styles.slipBox, { backgroundColor: t.card, borderColor: t.border }]}>
                <Text style={{ color: t.text, fontWeight: '700' }}>No {SLIPS[slip].label} worth playing right now</Text>
                <Text style={{ color: t.muted, fontSize: 13 }}>
                  Only {picked.length} {picked.length === 1 ? 'prop clears' : 'props clear'} the bar (one per player, at
                  most 2 per NFL game). Lines often move closer to tip-off, so scan again later.
                </Text>
              </View>
            ) : null}
            {rest.length ? (
              <Text style={[styles.sectionTitle, { color: t.muted }]}>
                EVERY OTHER PROP WITH {Math.round(minEdge * 100)}%+ EDGE · {rest.length}
              </Text>
            ) : null}
          </View>
        }
        ListFooterComponent={
          alts.length || (!best.length && closest.length) ? (
            <View style={styles.alts}>
              {!best.length && closest.length ? (
                <>
                  <Text style={[styles.sectionTitle, { color: t.muted }]}>CLOSEST TO THE BAR · NOT +EV</Text>
                  {closest.map((e) => (
                    <PPCard key={e.edge_key} edge={e} slip={slip} below />
                  ))}
                </>
              ) : null}
              {alts.length ? (
              <Text style={[styles.sectionTitle, { color: t.muted }]}>GOBLINS &amp; DEMONS · {alts.length}</Text>
              ) : null}
              <Text style={{ color: t.muted, fontSize: 12 }}>
                PrizePicks&apos; alt lines, More only. They pay differently from standard picks and our data
                doesn&apos;t include their payouts, so they&apos;re listed by chance to hit, not ranked by edge. Check
                the payout in PrizePicks before adding one.
              </Text>
              {[...goblins.slice(0, altAll ? undefined : ALT_SHOWN), ...demons.slice(0, altAll ? undefined : ALT_SHOWN / 2)].map(
                (e) => (
                  <AltCard key={e.edge_key} edge={e} />
                ),
              )}
              {goblins.length > ALT_SHOWN || demons.length > ALT_SHOWN / 2 ? (
                <Pressable onPress={() => setAltAll((a) => !a)} accessibilityRole="button">
                  <Text style={{ color: t.accent, fontWeight: '600' }}>
                    {altAll ? 'Show fewer' : `Show all ${goblins.length} goblins and ${demons.length} demons`}
                  </Text>
                </Pressable>
              ) : null}
            </View>
          ) : undefined
        }
        ListEmptyComponent={
          loading || edges.length ? undefined : (
            <Text style={[styles.empty, { color: t.muted }]}>
              {edges.length
                ? `No props clear a ${Math.round(minEdge * 100)}% edge with these filters.`
                : 'No PrizePicks props scanned yet. Tap Scan props to price today’s NBA and NFL props.'}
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
  count: { fontSize: 18, fontWeight: '800' },
  list: { padding: 12 },
  sep: { height: 10 },
  header: { gap: 10, marginBottom: 10 },
  banner: { padding: 10, borderRadius: 8, fontSize: 13, overflow: 'hidden' },
  filterRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  filterButton: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 16 },
  filterBox: { borderRadius: 12, borderWidth: StyleSheet.hairlineWidth, padding: 12, gap: 8 },
  filterLabel: { fontSize: 12, fontWeight: '700', letterSpacing: 0.8 },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { paddingHorizontal: 12, paddingVertical: 7, borderRadius: 16 },
  best: { gap: 10 },
  slipBox: { borderRadius: 14, borderWidth: 1, padding: 14, gap: 6 },
  alts: { gap: 10, marginTop: 18 },
  sectionTitle: { fontSize: 12, fontWeight: '800', letterSpacing: 0.6, marginTop: 6 },
  empty: { textAlign: 'center', marginTop: 40 },
});

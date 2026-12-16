import { useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, View } from 'react-native';

import { fetchEdge } from '@/lib/api';
import { ago, fairSource, marketName, money, pct, pick, startTime, toAmerican } from '@/lib/format';
import { useTheme } from '@/lib/theme';
import type { EdgeRow } from '@/lib/types';

export default function EdgeScreen() {
  const { key } = useLocalSearchParams<{ key: string }>();
  const t = useTheme();
  const [edge, setEdge] = useState<EdgeRow | null | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchEdge(key)
      .then(setEdge)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, [key]);

  if (error) return <Text style={[styles.pad, { color: t.warn }]}>{error}</Text>;
  if (edge === undefined) return <ActivityIndicator style={styles.pad} />;
  if (edge === null) return <Text style={[styles.pad, { color: t.muted }]}>This bet is gone.</Text>;

  // If the average of all books disagrees strongly, the sharp line may be stale.
  const suspect = edge.consensus_ev !== null && edge.consensus_ev < 0;

  const rows: [string, string][] = [
    ['Market', marketName(edge.market)],
    ['Kalshi odds (after fee)', toAmerican(edge.decimal_odds)],
    ['Fair odds', `${toAmerican(1 / edge.fair_prob)} (${pct(edge.fair_prob)})`],
    ['Fair line from', fairSource(edge.fair_source)],
    ['Expected value', `${pct(edge.ev, 2, true)} per $1`],
    ...(edge.consensus_ev !== null ? [['EV vs all books', pct(edge.consensus_ev, 2, true)] as [string, string]] : []),
    ['Best EV seen', pct(edge.best_ev, 2, true)],
    ['Suggested stake', `${money(edge.stake)} (quarter Kelly)`],
    ['Starts', startTime(edge.commence_time)],
    ['First seen', ago(edge.first_seen_at)],
    ['Last confirmed', ago(edge.last_seen_at)],
  ];

  return (
    <ScrollView contentContainerStyle={styles.pad}>
      <Text style={[styles.title, { color: t.text }]}>{pick(edge)}</Text>
      <Text style={{ color: t.muted, marginBottom: 16 }}>
        {edge.away_team} @ {edge.home_team} · {edge.sport.toUpperCase()}
      </Text>

      {suspect ? (
        <Text style={[styles.note, { backgroundColor: t.warnBg, color: t.warn }]}>
          Most books price this lower than Pinnacle does. Pinnacle&apos;s line may be stale, so check
          it before betting.
        </Text>
      ) : null}

      {edge.kalshi_ticker && edge.kalshi_price !== null ? (
        <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
          <Text style={[styles.boxTitle, { color: t.text }]}>On Kalshi</Text>
          <Text style={{ color: t.text }}>
            Buy {edge.kalshi_side?.toUpperCase()} on {edge.kalshi_ticker} at{' '}
            {Math.round(edge.kalshi_price * 100)}¢ or less.
          </Text>
          <Text style={{ color: t.muted, marginTop: 4 }}>
            {edge.kalshi_size !== null ? `${edge.kalshi_size} contracts were offered at that price. ` : ''}
            Odds shown include Kalshi&apos;s taker fee. A resting limit order avoids the fee.
          </Text>
        </View>
      ) : null}

      {edge.fair_source.endsWith('+model') ? (
        <Text style={[styles.note, { backgroundColor: t.warnBg, color: t.warn }]}>
          No book quotes Kalshi&apos;s exact line here, so the fair price is estimated from the
          nearest book line. Treat it as less certain than an exact match.
        </Text>
      ) : null}

      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        {rows.map(([k, v]) => (
          <View key={k} style={styles.kv}>
            <Text style={{ color: t.muted }}>{k}</Text>
            <Text style={{ color: t.text, fontWeight: '600' }}>{v}</Text>
          </View>
        ))}
      </View>
      <Text style={{ color: t.muted, fontSize: 12, marginTop: 12 }}>
        Prices move fast. Confirm the odds in the book before you bet.
      </Text>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  pad: { padding: 16 },
  title: { fontSize: 22, fontWeight: '700' },
  note: { padding: 10, borderRadius: 8, marginBottom: 12, overflow: 'hidden' },
  box: { borderRadius: 12, borderWidth: StyleSheet.hairlineWidth, padding: 14, gap: 10, marginBottom: 12 },
  boxTitle: { fontSize: 16, fontWeight: '700' },
  kv: { flexDirection: 'row', justifyContent: 'space-between', gap: 12 },
});

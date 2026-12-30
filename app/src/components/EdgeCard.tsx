import { router } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { BuyTag } from '@/components/BuyTag';
import { kalshiQuestion, marketName, pct, pick, startTime } from '@/lib/format';
import { useTheme } from '@/lib/theme';
import type { EdgeRow } from '@/lib/types';

// One pick: the Kalshi order, the question it answers, and when.
export function EdgeCard({ edge, below = false, rank }: { edge: EdgeRow; below?: boolean; rank?: number }) {
  const t = useTheme();
  const top = rank !== undefined && rank <= 3;
  const evColor = !below ? t.good : edge.ev < 0 ? t.no : t.muted;
  const kalshi = edge.kalshi_ticker && edge.kalshi_price !== null;
  return (
    <Pressable
      onPress={() => router.push({ pathname: '/edge/[key]', params: { key: edge.edge_key } })}
      accessibilityRole="button"
      style={({ pressed }) => [
        styles.card,
        { backgroundColor: t.card, borderColor: t.border, opacity: pressed ? 0.7 : 1 },
      ]}
    >
      <View style={styles.top}>
        {rank !== undefined ? (
          <Text style={[styles.rank, { color: top ? t.warn : t.muted }]}>
            {top ? '★' : ''}#{rank}
          </Text>
        ) : null}
        {kalshi ? <BuyTag side={edge.kalshi_side} price={edge.kalshi_price} /> : null}
        <View style={styles.spacer} />
        <View style={styles.ev}>
          <Text style={[styles.evNum, { color: evColor }]}>{pct(edge.ev, 1, true)}</Text>
          <Text style={[styles.evLabel, { color: evColor }]}>
            {!below ? 'EV' : edge.ev < 0 ? 'NEG EV' : 'BELOW BAR'}
          </Text>
        </View>
      </View>
      <Text style={[styles.question, { color: t.text }]} numberOfLines={2}>
        {kalshi ? kalshiQuestion(edge) : pick(edge)}
      </Text>
      <Text style={[styles.meta, { color: t.muted }]} numberOfLines={1}>
        {edge.sport.toUpperCase()} · {marketName(edge.market)} · {startTime(edge.commence_time)}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: 14, borderWidth: StyleSheet.hairlineWidth, padding: 14, gap: 6 },
  top: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  rank: { fontSize: 13, fontWeight: '800', minWidth: 26 },
  spacer: { flex: 1 },
  ev: { alignItems: 'flex-end' },
  evNum: { fontSize: 17, fontWeight: '800', fontVariant: ['tabular-nums'] },
  evLabel: { fontSize: 10, fontWeight: '700', letterSpacing: 0.4 },
  question: { fontSize: 16, fontWeight: '600', lineHeight: 21 },
  meta: { fontSize: 13 },
});

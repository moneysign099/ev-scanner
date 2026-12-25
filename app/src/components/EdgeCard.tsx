import { router } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { kalshiQuestion, marketName, money, pct, pick, startTime, toAmerican } from '@/lib/format';
import { useTheme } from '@/lib/theme';
import type { EdgeRow } from '@/lib/types';

export function EdgeCard({ edge, below = false, rank }: { edge: EdgeRow; below?: boolean; rank?: number }) {
  const top = rank !== undefined && rank <= 3;
  const t = useTheme();
  const badgeBg = !below ? t.goodBg : edge.ev < 0 ? t.noBg : t.chip;
  const badgeFg = !below ? t.good : edge.ev < 0 ? t.no : t.muted;
  const fairDecimal = 1 / edge.fair_prob;
  return (
    <Pressable
        onPress={() => router.push({ pathname: '/edge/[key]', params: { key: edge.edge_key } })}
        accessibilityRole="button"
        style={({ pressed }) => [
          styles.card,
          {
            backgroundColor: t.card,
            borderColor: top ? t.warn : t.border,
            borderWidth: top ? 1.5 : StyleSheet.hairlineWidth,
            opacity: pressed ? 0.7 : 1,
          },
        ]}
      >
        <View style={styles.row}>
          <View style={[styles.evBadge, { backgroundColor: badgeBg }]}>
            {rank !== undefined ? (
              <Text style={{ color: top ? t.warn : t.muted, fontSize: 11, fontWeight: '800' }}>
                {top ? `★ #${rank} EV` : `#${rank}`}
              </Text>
            ) : null}
            <Text style={[styles.ev, { color: badgeFg }]}>{pct(edge.ev, 1, true)}</Text>
            {below ? (
              <Text style={{ color: badgeFg, fontSize: 10, fontWeight: '700' }}>
                {edge.ev < 0 ? 'NEG EV' : 'BELOW BAR'}
              </Text>
            ) : null}
          </View>
          <View style={styles.main}>
            <Text style={[styles.pick, { color: t.text }]} numberOfLines={2}>
              {pick(edge)}
            </Text>
            <Text style={[styles.sub, { color: t.muted }]} numberOfLines={1}>
              {edge.away_team} @ {edge.home_team}
            </Text>
          </View>
          <View style={styles.right}>
            <Text style={[styles.odds, { color: t.text }]}>{toAmerican(edge.decimal_odds)}</Text>
            <Text style={[styles.sub, { color: t.muted }]}>fair {toAmerican(fairDecimal)}</Text>
          </View>
        </View>
        <View style={[styles.row, styles.footer, { borderTopColor: t.border }]}>
          <Text style={[styles.meta, { color: t.text }]}>{marketName(edge.market)}</Text>
          <Text style={[styles.meta, { color: t.muted }]}>
            {edge.sport.toUpperCase()} · {startTime(edge.commence_time)}
          </Text>
          <Text style={[styles.meta, { color: t.text }]}>Stake {money(edge.stake)}</Text>
        </View>
        {edge.kalshi_ticker && edge.kalshi_price !== null ? (
          <Text style={[styles.kalshi, { color: t.muted }]} numberOfLines={2}>
            <Text style={{ color: edge.kalshi_side === 'no' ? t.no : t.yes, fontWeight: '800' }}>
              BUY {edge.kalshi_side?.toUpperCase()} {Math.round(edge.kalshi_price * 100)}¢
            </Text>
            {'  '}
            {kalshiQuestion(edge)}
          </Text>
        ) : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: 12, borderWidth: StyleSheet.hairlineWidth, padding: 14, gap: 10 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  evBadge: { borderRadius: 8, paddingHorizontal: 8, paddingVertical: 6, minWidth: 64, alignItems: 'center' },
  ev: { fontSize: 16, fontWeight: '700', fontVariant: ['tabular-nums'] },
  main: { flex: 1, gap: 2 },
  pick: { fontSize: 16, fontWeight: '600' },
  sub: { fontSize: 13 },
  right: { alignItems: 'flex-end', gap: 2 },
  odds: { fontSize: 17, fontWeight: '700', fontVariant: ['tabular-nums'] },
  footer: {
    justifyContent: 'space-between',
    borderTopWidth: StyleSheet.hairlineWidth,
    paddingTop: 8,
  },
  meta: { fontSize: 13 },
  kalshi: { fontSize: 14 },
});

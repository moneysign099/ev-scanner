import { StyleSheet, Text, View } from 'react-native';

import { MoreLess } from '@/components/MoreLess';
import { pct, startTime } from '@/lib/format';
import { ppEdge, ppPick, shortTeam, type SlipKey } from '@/lib/prizepicks';
import { useTheme } from '@/lib/theme';
import type { EdgeRow } from '@/lib/types';

// One PrizePicks pick: More/Less, the player and line, its chance and edge.
export function PPCard({
  edge,
  slip,
  rank,
  star,
  below,
}: {
  edge: EdgeRow;
  slip: SlipKey;
  rank?: number;
  star?: boolean;
  below?: boolean;
}) {
  const t = useTheme();
  const p = ppPick(edge);
  const e = ppEdge(edge, slip);
  const source = edge.fair_source === 'pinnacle' ? 'Pinnacle' : edge.fair_source;
  return (
    <View style={[styles.card, { backgroundColor: t.card, borderColor: star ? t.warn : t.border }]}>
      <View style={styles.top}>
        {rank !== undefined ? (
          <Text style={[styles.rank, { color: star ? t.warn : t.muted }]}>
            {star ? '★' : ''}#{rank}
          </Text>
        ) : null}
        <MoreLess more={p.more} />
        <View style={{ flex: 1 }} />
        <View style={styles.right}>
          <Text style={[styles.edge, { color: e >= 0 && !below ? t.good : t.muted }]}>{pct(e, 1, true)}</Text>
          <Text style={[styles.small, { color: e >= 0 && !below ? t.good : t.muted }]}>
            {below ? 'BELOW BAR' : 'EDGE'}
          </Text>
        </View>
      </View>
      <Text style={[styles.player, { color: t.text }]} numberOfLines={1}>
        {p.player}
      </Text>
      <Text style={{ color: t.text, fontSize: 15 }}>
        {p.more ? 'More' : 'Less'} than {p.line} {p.unit}
      </Text>
      <Text style={[styles.meta, { color: t.muted }]} numberOfLines={1}>
        {edge.sport.toUpperCase()} · {shortTeam(edge.away_team)} @ {shortTeam(edge.home_team)} ·{' '}
        {startTime(edge.commence_time)} · {pct(edge.fair_prob, 1)} to hit ({source})
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: 14, borderWidth: StyleSheet.hairlineWidth, padding: 14, gap: 4 },
  top: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 2 },
  rank: { fontSize: 13, fontWeight: '800', minWidth: 26 },
  right: { alignItems: 'flex-end' },
  edge: { fontSize: 17, fontWeight: '800', fontVariant: ['tabular-nums'] },
  small: { fontSize: 10, fontWeight: '700', letterSpacing: 0.4 },
  player: { fontSize: 17, fontWeight: '700' },
  meta: { fontSize: 12, marginTop: 2 },
});

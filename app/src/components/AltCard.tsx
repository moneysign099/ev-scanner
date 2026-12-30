import { StyleSheet, Text, View } from 'react-native';

import { pct, startTime } from '@/lib/format';
import { ppPick, shortTeam } from '@/lib/prizepicks';
import { useTheme } from '@/lib/theme';
import type { EdgeRow } from '@/lib/types';

// A PrizePicks goblin or demon: More only, shown with its chance to hit.
export function AltCard({ edge }: { edge: EdgeRow }) {
  const t = useTheme();
  const p = ppPick(edge);
  const goblin = edge.tier === 'goblin';
  const color = goblin ? t.yes : '#b06cff';
  return (
    <View style={[styles.card, { backgroundColor: t.card, borderColor: t.border }]}>
      <View style={styles.top}>
        <View style={[styles.tag, { backgroundColor: goblin ? t.yesBg : '#2c1f3d' }]}>
          <Text style={[styles.tagText, { color }]}>{goblin ? 'GOBLIN' : 'DEMON'} · MORE</Text>
        </View>
        <View style={{ flex: 1 }} />
        <Text style={[styles.chance, { color: t.text }]}>{pct(edge.fair_prob, 0)}</Text>
        <Text style={{ color: t.muted, fontSize: 11 }}> to hit</Text>
      </View>
      <Text style={[styles.player, { color: t.text }]} numberOfLines={1}>
        {p.player}
      </Text>
      <Text style={{ color: t.text, fontSize: 15 }}>
        More than {p.line} {p.unit}
      </Text>
      <Text style={{ color: t.muted, fontSize: 12 }} numberOfLines={1}>
        {edge.sport.toUpperCase()} · {shortTeam(edge.away_team)} @ {shortTeam(edge.home_team)} ·{' '}
        {startTime(edge.commence_time)} · {edge.fair_source === 'pinnacle' ? 'Pinnacle' : edge.fair_source}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: 14, borderWidth: StyleSheet.hairlineWidth, padding: 14, gap: 4 },
  top: { flexDirection: 'row', alignItems: 'baseline', gap: 8, marginBottom: 2 },
  tag: { borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3, alignSelf: 'center' },
  tagText: { fontWeight: '800', fontSize: 12, letterSpacing: 0.3 },
  chance: { fontSize: 18, fontWeight: '800', fontVariant: ['tabular-nums'] },
  player: { fontSize: 17, fontWeight: '700' },
});

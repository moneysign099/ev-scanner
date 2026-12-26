import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { pct, pick, startTime } from '@/lib/format';
import { useTheme } from '@/lib/theme';
import type { EdgeRow } from '@/lib/types';

const SHOWN = 8;

// Picks from recent scans that are in the log but not graded yet.
export function PendingPicks({ rows }: { rows: EdgeRow[] }) {
  const t = useTheme();
  const [all, setAll] = useState(false);
  const [now] = useState(() => Date.now()); // render time; the screen reloads on focus
  if (!rows.length) return null;
  const started = rows.filter((e) => new Date(e.commence_time).getTime() <= now).length;
  const edges = rows.filter((e) => e.tier !== 'best').length;
  return (
    <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
      <Text style={[styles.title, { color: t.text }]}>Waiting on results ({rows.length})</Text>
      <Text style={{ color: t.muted, fontSize: 12 }}>
        {edges} cleared your bar, {rows.length - edges} were below it. {started} have started. Each is graded
        about an hour after Kalshi settles it, then moves into the record below.
      </Text>
      {(all ? rows : rows.slice(0, SHOWN)).map((e) => {
        const live = new Date(e.commence_time).getTime() <= now;
        return (
          <View key={e.edge_key} style={styles.row}>
            <Text style={{ color: t.text, flex: 1 }} numberOfLines={1}>
              {pick(e)}
            </Text>
            <Text style={{ color: e.tier === 'best' ? t.muted : t.good, width: 56, textAlign: 'right' }}>
              {pct(e.ev, 1, true)}
            </Text>
            <Text style={{ color: t.muted, width: 104, textAlign: 'right', fontSize: 12 }}>
              {live ? 'awaiting result' : startTime(e.commence_time)}
            </Text>
          </View>
        );
      })}
      {rows.length > SHOWN ? (
        <Pressable onPress={() => setAll((a) => !a)} accessibilityRole="button">
          <Text style={{ color: t.accent, fontWeight: '600' }}>{all ? 'Show fewer' : `Show all ${rows.length}`}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderRadius: 12, borderWidth: StyleSheet.hairlineWidth, padding: 14, gap: 8 },
  title: { fontSize: 15, fontWeight: '700' },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
});

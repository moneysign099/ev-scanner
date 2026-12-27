import { StyleSheet, Text, View } from 'react-native';

import { betType, pct, pick, startTime } from '@/lib/format';
import { useTheme } from '@/lib/theme';
import type { EdgeRow } from '@/lib/types';

type Group = { key: string; n: number; won: number; units: number; ev: number };

function groupBy(rows: EdgeRow[], keyOf: (e: EdgeRow) => string, order?: string[]): Group[] {
  const m = new Map<string, Group>();
  for (const e of rows) {
    if (e.result !== 'won' && e.result !== 'lost') continue;
    const key = keyOf(e);
    const g = m.get(key) ?? { key, n: 0, won: 0, units: 0, ev: 0 };
    g.n += 1;
    g.won += e.result === 'won' ? 1 : 0;
    g.units += e.units ?? 0;
    g.ev += e.ev;
    m.set(key, g);
  }
  const out = [...m.values()];
  return order ? out.sort((a, b) => order.indexOf(a.key) - order.indexOf(b.key)) : out.sort((a, b) => b.n - a.n);
}

const EV_BUCKETS = ['EV 2-5%', 'EV 5-10%', 'EV 10%+'];
const evBucket = (e: EdgeRow) => (e.ev >= 0.1 ? EV_BUCKETS[2] : e.ev >= 0.05 ? EV_BUCKETS[1] : EV_BUCKETS[0]);
const lineSource = (e: EdgeRow) => (e.fair_source.endsWith('+model') ? 'Estimated line' : 'Exact book line');

// How every bet the scanner flagged turned out, placed or not, at 1 unit each.
export function ModelRecord({ rows: allRows }: { rows: EdgeRow[] }) {
  const t = useTheme();
  // picks below the EV bar are graded on their own, so they don't blur the real edges
  const rows = allRows.filter((e) => e.tier !== 'best');
  const [rest] = groupBy(allRows.filter((e) => e.tier === 'best'), () => 'Below-the-bar picks');
  const [all] = groupBy(rows, () => 'All');
  if (!all) {
    return (
      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        <Text style={{ color: t.muted }}>
          No flagged bets have finished yet. After each scan, every bet the app flagged is graded once its
          game ends, whether you placed it or not.
        </Text>
      </View>
    );
  }
  const sections: [string, Group[]][] = [
    ['By bet type', groupBy(rows, (e) => betType(e.market))],
    ['By line', groupBy(rows, lineSource, ['Exact book line', 'Estimated line'])],
    ['By EV when flagged', groupBy(rows, evBucket, EV_BUCKETS)],
    ['By sport', groupBy(rows, (e) => e.sport.toUpperCase())],
  ];
  return (
    <>
      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        <View style={styles.statsRow}>
          <Stat label="Units" value={`${all.units >= 0 ? '+' : ''}${all.units.toFixed(2)}`} color={all.units < 0 ? t.no : t.good} />
          <Stat label="ROI" value={pct(all.units / all.n, 1, true)} />
          <Stat label="Record" value={`${all.won}-${all.n - all.won}`} />
        </View>
        <View style={styles.statsRow}>
          <Stat label="Avg EV flagged" value={pct(all.ev / all.n, 1, true)} />
          <Stat label="Graded bets" value={String(all.n)} />
          <Stat label="" value="" />
        </View>
        <Text style={{ color: t.muted, fontSize: 12 }}>
          Every flagged bet, staked 1 unit at the price it was flagged at, fee included. Luck swamps the edge
          here for a long time: confirming a 3% edge from results alone takes roughly 8,700 bets. Beating the
          closing price shows it much sooner.
        </Text>
      </View>
      {sections.map(([title, groups]) =>
        groups.length > 1 || title === 'By bet type' ? (
          <View key={title} style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
            <Text style={[styles.sub, { color: t.text }]}>{title}</Text>
            {groups.map((g) => (
              <View key={g.key} style={styles.groupRow}>
                <Text style={{ color: t.text, flex: 1, fontWeight: '600' }}>{g.key}</Text>
                <Text style={{ color: t.muted, width: 60 }}>{g.won}-{g.n - g.won}</Text>
                <Text style={{ color: g.units < 0 ? t.no : t.good, width: 64, textAlign: 'right', fontWeight: '600' }}>
                  {g.units >= 0 ? '+' : ''}
                  {g.units.toFixed(1)}u
                </Text>
                <Text style={{ color: t.muted, width: 64, textAlign: 'right' }}>{pct(g.units / g.n, 0, true)}</Text>
              </View>
            ))}
          </View>
        ) : null,
      )}
      {rest ? (
        <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
          <Text style={[styles.sub, { color: t.text }]}>Below-the-bar picks (graded separately)</Text>
          <View style={styles.groupRow}>
            <Text style={{ color: t.text, flex: 1, fontWeight: '600' }}>{rest.n} picks</Text>
            <Text style={{ color: t.muted, width: 60 }}>{rest.won}-{rest.n - rest.won}</Text>
            <Text style={{ color: rest.units < 0 ? t.no : t.good, width: 64, textAlign: 'right', fontWeight: '600' }}>
              {rest.units >= 0 ? '+' : ''}
              {rest.units.toFixed(1)}u
            </Text>
            <Text style={{ color: t.muted, width: 64, textAlign: 'right' }}>{pct(rest.units / rest.n, 0, true)}</Text>
          </View>
          <Text style={{ color: t.muted, fontSize: 12 }}>
            Average EV when shown {pct(rest.ev / rest.n, 1, true)}. These are expected to lose slightly over time.
          </Text>
        </View>
      ) : null}
      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        <Text style={[styles.sub, { color: t.text }]}>Latest results</Text>
        {rows.slice(0, 25).map((e) => (
          <View key={e.edge_key} style={styles.groupRow}>
            <View style={{ flex: 1 }}>
              <Text style={{ color: t.text }} numberOfLines={1}>
                {pick(e)}
              </Text>
              <Text style={{ color: t.muted, fontSize: 12 }} numberOfLines={1}>
                {e.kalshi_side?.toUpperCase()} {e.kalshi_price !== null ? `${Math.round(e.kalshi_price * 100)}¢` : ''} · EV{' '}
                {pct(e.ev, 1, true)} · {e.sport.toUpperCase()} {startTime(e.commence_time)}
              </Text>
            </View>
            <Text
              style={{
                color: e.result === 'won' ? t.good : e.result === 'lost' ? t.no : t.muted,
                fontWeight: '700',
                width: 70,
                textAlign: 'right',
              }}
            >
              {e.result === 'void' ? 'Void' : `${(e.units ?? 0) >= 0 ? '+' : ''}${(e.units ?? 0).toFixed(2)}u`}
            </Text>
          </View>
        ))}
      </View>
    </>
  );
}

function Stat({ label, value, color }: { label: string; value: string; color?: string }) {
  const t = useTheme();
  return (
    <View style={styles.stat}>
      <Text style={{ color: t.muted, fontSize: 12 }}>{label}</Text>
      <Text style={{ color: color ?? t.text, fontSize: 20, fontWeight: '700' }}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderRadius: 12, borderWidth: StyleSheet.hairlineWidth, padding: 14, gap: 10 },
  sub: { fontSize: 15, fontWeight: '700' },
  statsRow: { flexDirection: 'row' },
  stat: { flex: 1, gap: 2 },
  groupRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
});

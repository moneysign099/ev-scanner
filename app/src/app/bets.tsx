import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';

import { BuyTag } from '@/components/BuyTag';
import { MoreLess } from '@/components/MoreLess';
import { deleteBet, fetchBets, fetchModelRecord, fetchPendingPicks, setBetResult } from '@/lib/api';
import { kalshiQuestion, pct, shortDate, signedMoney } from '@/lib/format';
import { isAlt, isPP, ppPick } from '@/lib/prizepicks';
import { useTheme } from '@/lib/theme';
import type { BetResult, BetRow, EdgeRow } from '@/lib/types';

// One logged line: the exact bet as scanned (or placed) and how it ended.
type Item = {
  key: string;
  side: string | null;
  price: number | null;
  contracts?: number;
  question: string;
  meta: string;
  outcome: 'won' | 'lost' | 'pending' | 'void';
  amount?: string; // profit, for your own bets
  bet?: BetRow;
  more?: boolean; // PrizePicks: More or Less
};

const SHOWN = 15;
// Model 2.0 (1% bar, new layout) went live here; earlier picks are version 1.0.
const V2_START = '2026-12-30T03:00:00Z';

function fromPick(e: EdgeRow): Item {
  if (isPP(e)) {
    const p = ppPick(e);
    return {
      key: e.edge_key,
      side: null,
      price: null,
      more: p.more,
      question: `${p.player} ${p.more ? 'more' : 'less'} than ${p.line} ${p.unit}`,
      meta: isAlt(e)
        ? `PrizePicks ${e.tier} · ${e.sport.toUpperCase()} · ${shortDate(e.commence_time)} · scanned at ${pct(e.fair_prob, 0)} to hit`
        : `PrizePicks · ${e.sport.toUpperCase()} · ${shortDate(e.commence_time)} · scanned at ${pct(e.fair_prob, 1)} to hit (${pct(e.ev, 1, true)} edge)${
            e.clv != null ? ` · close ${e.clv >= 0 ? 'moved toward' : 'moved against'} it ${pct(Math.abs(e.clv), 1)}` : ''
          }`,
      outcome: (e.result as Item['outcome']) ?? 'pending',
    };
  }
  return {
    key: e.edge_key,
    side: e.kalshi_side,
    price: e.kalshi_price,
    question: kalshiQuestion(e),
    meta: `${e.sport.toUpperCase()} · ${shortDate(e.commence_time)} · scanned at ${pct(e.ev, 1, true)} EV${
      e.tier === 'best' ? ' (below bar)' : ''
    }`,
    outcome: (e.result as Item['outcome']) ?? 'pending',
  };
}

function fromBet(b: BetRow): Item {
  const asEdge = { ...b, book: 'kalshi', kalshi_price: b.price } as unknown as EdgeRow;
  return {
    key: String(b.id),
    side: b.kalshi_side,
    price: b.price,
    contracts: b.contracts,
    question: kalshiQuestion(asEdge),
    meta: `${b.sport.toUpperCase()} · ${shortDate(b.commence_time)} · scanned at ${pct(b.ev, 1, true)} EV`,
    outcome: b.result,
    amount: b.pnl !== null && b.result !== 'pending' ? signedMoney(b.pnl) : undefined,
    bet: b,
  };
}

export default function LogScreen() {
  const t = useTheme();
  const [tab, setTab] = useState<'picks' | 'mine'>('picks');
  const [allPicks, setAllPicks] = useState(false);
  const [allTime, setAllTime] = useState(false);
  const [graded, setGraded] = useState<EdgeRow[]>([]);
  const [waiting, setWaiting] = useState<EdgeRow[]>([]);
  const [bets, setBets] = useState<BetRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [r, p, b] = await Promise.all([fetchModelRecord(), fetchPendingPicks(), fetchBets()]);
      setGraded(r);
      setWaiting(p);
      setBets(b);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      load();
    }, [load]),
  );

  // Scanned picks: by default only those that cleared the EV bar.
  const keep = (e: EdgeRow) =>
    (isPP(e) ? (allPicks && !isAlt(e)) || (!isAlt(e) && e.ev >= 0.01) : !!e.kalshi_ticker && (allPicks || e.tier !== 'best')) &&
    (allTime || e.first_seen_at >= V2_START);
  const items =
    tab === 'picks'
      ? [...waiting.filter(keep), ...graded.filter(keep)].map(fromPick)
      : bets.filter((b) => allTime || b.created_at >= V2_START).map(fromBet);
  const won = items.filter((i) => i.outcome === 'won');
  const lost = items.filter((i) => i.outcome === 'lost');
  const open = items.filter((i) => i.outcome === 'pending');
  const decided = won.length + lost.length;
  // closing-line check (PrizePicks picks): did the market move toward the pick by tip-off?
  const closed = tab === 'picks' ? [...waiting, ...graded].filter((e) => keep(e) && isPP(e) && e.clv != null) : [];
  const beat = closed.filter((e) => (e.clv ?? 0) > 0).length;
  const avgMove = closed.length ? closed.reduce((s, e) => s + (e.clv ?? 0), 0) / closed.length : 0;

  return (
    <ScrollView
      contentContainerStyle={styles.pad}
      refreshControl={<RefreshControl refreshing={loading} onRefresh={load} />}
    >
      {error ? <Text style={[styles.note, { backgroundColor: t.warnBg, color: t.warn }]}>{error}</Text> : null}

      <View style={[styles.tabs, { backgroundColor: t.chip }]}>
        {(
          [
            ['picks', 'Scanned picks'],
            ['mine', 'My bets'],
          ] as const
        ).map(([k, label]) => (
          <Pressable
            key={k}
            onPress={() => setTab(k)}
            accessibilityRole="tab"
            accessibilityState={{ selected: tab === k }}
            style={[styles.tab, tab === k && { backgroundColor: t.card }]}
          >
            <Text style={{ color: tab === k ? t.text : t.muted, fontWeight: '700' }}>{label}</Text>
          </Pressable>
        ))}
      </View>

      <View style={[styles.hero, { backgroundColor: t.card, borderColor: t.border }]}>
        <Text style={[styles.rate, { color: t.text }]}>{decided ? pct(won.length / decided, 0) : '–'}</Text>
        <Text style={{ color: t.muted, fontWeight: '600' }}>win rate</Text>
        <Text style={{ color: t.muted, marginTop: 6 }}>
          <Text style={{ color: t.yes, fontWeight: '700' }}>{won.length} won</Text>
          {'  ·  '}
          <Text style={{ color: t.no, fontWeight: '700' }}>{lost.length} lost</Text>
          {open.length ? `  ·  ${open.length} waiting` : ''}
        </Text>
        {closed.length ? (
          <Text style={{ color: t.muted, marginTop: 6, textAlign: 'center' }}>
            Beat the closing line on{' '}
            <Text style={{ color: beat * 2 > closed.length ? t.yes : t.text, fontWeight: '700' }}>
              {beat} of {closed.length}
            </Text>{' '}
            · average move {avgMove >= 0 ? '+' : ''}
            {(avgMove * 100).toFixed(1)} pts
          </Text>
        ) : null}
        <View style={styles.scopes}>
          <ScopeChip label="Model 2.0" on={!allTime} onPress={() => setAllTime(false)} />
          <ScopeChip label="All time" on={allTime} onPress={() => setAllTime(true)} />
          {tab === 'picks' ? (
            <ScopeChip label="+ under 1%" on={allPicks} onPress={() => setAllPicks((a) => !a)} />
          ) : null}
        </View>
      </View>

      {!items.length && !loading ? (
        <Text style={{ color: t.muted, textAlign: 'center', marginTop: 12 }}>
          {tab === 'picks'
            ? 'Nothing scanned yet. Every pick from a scan lands here and is graded after its game.'
            : 'No bets yet. Open a pick and tap "Log this bet" after you place it on Kalshi.'}
        </Text>
      ) : null}

      <Section title="Waiting on results" items={open} onChanged={load} />
      <Section title="Won" items={won} onChanged={load} />
      <Section title="Lost" items={lost} onChanged={load} />

      {decided ? (
        <Text style={{ color: t.muted, fontSize: 12, textAlign: 'center' }}>
          Luck swamps the edge here for a long time: confirming a 3% edge from results alone takes roughly 8,700
          bets. Beating the closing price shows it much sooner.
        </Text>
      ) : null}
    </ScrollView>
  );
}

function ScopeChip({ label, on, onPress }: { label: string; on: boolean; onPress: () => void }) {
  const t = useTheme();
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected: on }}
      style={[styles.chip, { backgroundColor: on ? t.accent : t.chip }]}
    >
      <Text style={{ color: on ? '#fff' : t.text, fontWeight: '600', fontSize: 12 }}>{label}</Text>
    </Pressable>
  );
}

function Section({ title, items, onChanged }: { title: string; items: Item[]; onChanged: () => void }) {
  const t = useTheme();
  const [all, setAll] = useState(false);
  if (!items.length) return null;
  return (
    <View style={styles.section}>
      <Text style={[styles.h, { color: t.muted }]}>
        {title.toUpperCase()} · {items.length}
      </Text>
      <View style={[styles.list, { backgroundColor: t.card, borderColor: t.border }]}>
        {(all ? items : items.slice(0, SHOWN)).map((i, n) => (
          <Row key={i.key} item={i} first={n === 0} onChanged={onChanged} />
        ))}
      </View>
      {items.length > SHOWN ? (
        <Pressable onPress={() => setAll((a) => !a)} accessibilityRole="button">
          <Text style={{ color: t.accent, fontWeight: '600' }}>{all ? 'Show fewer' : `Show all ${items.length}`}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

function Row({ item, first, onChanged }: { item: Item; first: boolean; onChanged: () => void }) {
  const t = useTheme();
  const [open, setOpen] = useState(false);
  const color = item.outcome === 'won' ? t.yes : item.outcome === 'lost' ? t.no : t.muted;
  const mark = async (r: BetResult) => {
    if (item.bet) await setBetResult(item.bet, r);
    setOpen(false);
    onChanged();
  };
  const remove = async () => {
    if (item.bet) await deleteBet(item.bet.id);
    setOpen(false);
    onChanged();
  };
  return (
    <Pressable
      onPress={item.bet ? () => setOpen((o) => !o) : undefined}
      disabled={!item.bet}
      style={[styles.row, !first && { borderTopColor: t.border, borderTopWidth: StyleSheet.hairlineWidth }]}
    >
      <View style={styles.rowTop}>
        {item.more !== undefined ? (
          <MoreLess more={item.more} />
        ) : (
          <BuyTag side={item.side} price={item.price} contracts={item.contracts} />
        )}
        <View style={{ flex: 1 }} />
        {item.amount ? <Text style={{ color, fontWeight: '700' }}>{item.amount}</Text> : null}
        <View style={[styles.dot, { backgroundColor: color }]} />
      </View>
      <Text style={{ color: t.text, fontSize: 15, fontWeight: '600' }}>{item.question}</Text>
      <Text style={{ color: t.muted, fontSize: 12 }}>{item.meta}</Text>
      {open ? (
        <View style={styles.actions}>
          {(['won', 'lost', 'void', 'pending'] as BetResult[]).map((r) => (
            <Pressable key={r} onPress={() => mark(r)} style={[styles.action, { backgroundColor: t.chip }]}>
              <Text style={{ color: t.text, fontWeight: '600' }}>{r[0].toUpperCase() + r.slice(1)}</Text>
            </Pressable>
          ))}
          <Pressable onPress={remove} style={[styles.action, { backgroundColor: t.noBg }]}>
            <Text style={{ color: t.no, fontWeight: '600' }}>Delete</Text>
          </Pressable>
        </View>
      ) : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  pad: { padding: 16, gap: 14 },
  note: { padding: 10, borderRadius: 8, overflow: 'hidden' },
  tabs: { flexDirection: 'row', borderRadius: 10, padding: 3 },
  tab: { flex: 1, alignItems: 'center', paddingVertical: 8, borderRadius: 8 },
  hero: { borderRadius: 14, borderWidth: StyleSheet.hairlineWidth, padding: 18, alignItems: 'center' },
  rate: { fontSize: 44, fontWeight: '800', fontVariant: ['tabular-nums'] },
  scopes: { flexDirection: 'row', gap: 6, marginTop: 12 },
  chip: { borderRadius: 14, paddingHorizontal: 10, paddingVertical: 5 },
  section: { gap: 8 },
  h: { fontSize: 12, fontWeight: '700', letterSpacing: 0.6 },
  list: { borderRadius: 14, borderWidth: StyleSheet.hairlineWidth, overflow: 'hidden' },
  row: { padding: 12, gap: 5 },
  rowTop: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  dot: { width: 8, height: 8, borderRadius: 4 },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 4 },
  action: { borderRadius: 8, paddingHorizontal: 12, paddingVertical: 8 },
});

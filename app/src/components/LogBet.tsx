import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { fetchBetsForEdge, logBet } from '@/lib/api';
import { evAtPrice, kalshiFee, money, pct } from '@/lib/format';
import { useTheme } from '@/lib/theme';
import type { BetRow, EdgeRow } from '@/lib/types';

// "I took this bet": records the price you actually paid so results and
// closing-line value can be tracked.
export function LogBet({ edge }: { edge: EdgeRow }) {
  const t = useTheme();
  const ask = edge.kalshi_price ?? 0.5;
  const [cents, setCents] = useState(String(Math.round(ask * 100)));
  const [contracts, setContracts] = useState(String(Math.max(1, Math.round(edge.stake / ask))));
  const [logged, setLogged] = useState<BetRow[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchBetsForEdge(edge.edge_key).then(setLogged).catch(() => {});
  }, [edge.edge_key]);

  if (!edge.kalshi_ticker || !edge.kalshi_side) return null;

  const price = Number(cents) / 100;
  const n = Math.floor(Number(contracts));
  const valid = price > 0 && price < 1 && n >= 1;
  const fee = valid ? kalshiFee(price, n) : 0;
  const ev = valid ? evAtPrice(edge.fair_prob, price, n) : 0;

  const save = async () => {
    if (!valid) return;
    setBusy(true);
    setError(null);
    try {
      const row = await logBet({
        edge_key: edge.edge_key,
        event_id: edge.event_id,
        sport: edge.sport,
        commence_time: edge.commence_time,
        home_team: edge.home_team,
        away_team: edge.away_team,
        market: edge.market,
        outcome: edge.outcome,
        point: edge.point,
        kalshi_ticker: edge.kalshi_ticker!,
        kalshi_side: edge.kalshi_side!,
        price,
        contracts: n,
        fee,
        fair_prob: edge.fair_prob,
        ev,
        fair_source: edge.fair_source,
      });
      setLogged((l) => [row, ...l]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
      <Text style={[styles.title, { color: t.text }]}>I took this bet</Text>
      {logged.length ? (
        <Text style={{ color: t.good, fontWeight: '600' }}>
          Logged {logged.map((b) => `${b.contracts} at ${Math.round(b.price * 100)}¢`).join(', ')}.{' '}
          <Text style={{ color: t.accent }} onPress={() => router.push('/bets')}>
            See my bets
          </Text>
        </Text>
      ) : null}
      <View style={styles.row}>
        <Field label="Price paid (¢)" value={cents} onChange={setCents} />
        <Field label="Contracts" value={contracts} onChange={setContracts} />
      </View>
      {valid ? (
        <Text style={{ color: t.muted }}>
          Cost {money(price * n + fee)} incl. {money(fee)} fee · pays {money(n)} if it wins · EV at
          this price {pct(ev, 1, true)}
        </Text>
      ) : (
        <Text style={{ color: t.warn }}>Enter a price from 1 to 99¢ and at least 1 contract.</Text>
      )}
      <Pressable
        onPress={save}
        disabled={!valid || busy}
        accessibilityRole="button"
        style={({ pressed }) => [
          styles.button,
          { backgroundColor: valid ? t.accent : t.chip, opacity: pressed || busy ? 0.7 : 1 },
        ]}
      >
        <Text style={{ color: valid ? '#fff' : t.muted, fontWeight: '700', fontSize: 16 }}>
          {logged.length ? 'Log another fill' : 'Log this bet'}
        </Text>
      </Pressable>
      {error ? <Text style={{ color: t.warn }}>{error}</Text> : null}
    </View>
  );
}

function Field({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  const t = useTheme();
  return (
    <View style={styles.field}>
      <Text style={{ color: t.muted, fontSize: 13 }}>{label}</Text>
      <TextInput
        value={value}
        onChangeText={(v) => onChange(v.replace(/[^0-9]/g, ''))}
        keyboardType="number-pad"
        style={[styles.input, { color: t.text, borderColor: t.border, backgroundColor: t.bg }]}
        accessibilityLabel={label}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderRadius: 12, borderWidth: StyleSheet.hairlineWidth, padding: 14, gap: 10, marginBottom: 12 },
  title: { fontSize: 16, fontWeight: '700' },
  row: { flexDirection: 'row', gap: 12 },
  field: { flex: 1, gap: 4 },
  input: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 8, fontSize: 18, fontWeight: '600' },
  button: { alignItems: 'center', paddingVertical: 12, borderRadius: 10 },
});

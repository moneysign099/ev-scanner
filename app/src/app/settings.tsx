import { useEffect, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';

import { fetchStats } from '@/lib/api';
import { ago } from '@/lib/format';
import { PP_MARKETS, SLIPS, type SlipKey } from '@/lib/prizepicks';
import { DEFAULT_SETTINGS, loadSettings, saveSettings, type Settings } from '@/lib/settings';
import { useTheme } from '@/lib/theme';
import type { LastRun } from '@/lib/types';


export default function SettingsScreen() {
  const t = useTheme();
  const [settings, setSettings] = useState<Settings>(DEFAULT_SETTINGS);
  const [lastRun, setLastRun] = useState<LastRun | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    loadSettings().then(setSettings);
    fetchStats()
      .then((s) => {
        setLastRun(s.lastRun);
      })
      .catch((e) => setMessage(String(e)));
  }, []);

  const save = (next: Settings) => {
    setSettings(next);
    saveSettings(next);
  };

  return (
    <ScrollView contentContainerStyle={styles.pad}>
      <Text style={[styles.h, { color: t.text }]}>PrizePicks slip</Text>
      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        <Text style={{ color: t.muted }}>
          Edge is each pick&apos;s chance minus what this slip needs per pick to break even. Check the payouts in
          your PrizePicks app; they can differ.
        </Text>
        {(Object.keys(SLIPS) as SlipKey[]).map((k) => {
          const on = settings.slip === k;
          return (
            <Pressable
              key={k}
              onPress={() => save({ ...settings, slip: k })}
              accessibilityRole="radio"
              accessibilityState={{ checked: on }}
              style={[styles.option, { borderColor: on ? t.accent : t.border }]}
            >
              <Text style={{ color: t.text, fontWeight: '700' }}>{SLIPS[k].label}</Text>
              <Text style={{ color: t.muted, fontSize: 13 }}>
                Pays {SLIPS[k].pays} · break-even {(SLIPS[k].breakEven * 100).toFixed(1)}% per pick
              </Text>
            </Pressable>
          );
        })}
      </View>

      <Text style={[styles.h, { color: t.text }]}>Bankroll</Text>
      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        <Text style={{ color: t.muted }}>
          Money set aside for PrizePicks. Suggested entries are 0.1–0.3% of it per slip, so one bad run can&apos;t
          wipe it out.
        </Text>
        <TextInput
          value={settings.bankroll ? String(settings.bankroll) : ''}
          onChangeText={(v) => {
            const n = Number(v.replace(/[^0-9.]/g, ''));
            save({ ...settings, bankroll: n > 0 ? n : null });
          }}
          placeholder="e.g. 1000"
          placeholderTextColor={t.muted}
          keyboardType="decimal-pad"
          style={[styles.input, { color: t.text, borderColor: t.border }]}
        />
      </View>

      <Text style={[styles.h, { color: t.text }]}>Props to scan</Text>
      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        <Text style={{ color: t.muted }}>Each type costs 1 credit per game. More types, more picks.</Text>
        <Pressable
          onPress={() => save({ ...settings, altLines: !settings.altLines })}
          accessibilityRole="switch"
          accessibilityState={{ checked: settings.altLines }}
          style={[styles.option, { borderColor: settings.altLines ? t.accent : t.border }]}
        >
          <Text style={{ color: t.text, fontWeight: '700' }}>
            Goblins &amp; demons {settings.altLines ? '· on' : '· off'}
          </Text>
          <Text style={{ color: t.muted, fontSize: 13 }}>
            PrizePicks&apos; alt lines. Doubles the cost: 1 more credit per type per game.
          </Text>
        </Pressable>
        {Object.entries(PP_MARKETS).map(([sport, markets]) => (
          <View key={sport} style={{ gap: 6 }}>
            <Text style={{ color: t.text, fontWeight: '700' }}>{sport.toUpperCase()}</Text>
            <View style={styles.wrap}>
              {markets.map((m) => {
                const on = settings.ppMarkets.includes(m.key);
                return (
                  <Pressable
                    key={m.key}
                    onPress={() =>
                      save({
                        ...settings,
                        ppMarkets: on
                          ? settings.ppMarkets.filter((x) => x !== m.key)
                          : [...settings.ppMarkets, m.key],
                      })
                    }
                    accessibilityRole="button"
                    accessibilityState={{ selected: on }}
                    style={[styles.step, { backgroundColor: on ? t.accent : t.chip }]}
                  >
                    <Text style={{ color: on ? '#fff' : t.text, fontWeight: '600' }}>{m.label}</Text>
                  </Pressable>
                );
              })}
            </View>
          </View>
        ))}
      </View>

      {/* Push alerts are hidden until PrizePicks scans send them (needs a development build). */}
      {message ? <Text style={{ color: t.warn }}>{message}</Text> : null}
      <Text style={[styles.h, { color: t.text }]}>Last scan</Text>
      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        <Row label="When" value={lastRun ? ago(lastRun.started_at) : '-'} />
        <Row label="Sports" value={lastRun?.sports.toUpperCase().replaceAll(',', ', ') ?? '-'} />
        <Row label="Games" value={lastRun?.events != null ? String(lastRun.events) : '-'} />
        <Row label="Odds API credits left" value={lastRun?.credits_left != null ? String(lastRun.credits_left) : '-'} />
      </View>
    </ScrollView>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  const t = useTheme();
  return (
    <View style={styles.kv}>
      <Text style={{ color: t.muted }}>{label}</Text>
      <Text style={{ color: t.text, fontWeight: '600' }}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  pad: { padding: 16, gap: 8 },
  h: { fontSize: 13, fontWeight: '700', textTransform: 'uppercase', marginTop: 8 },
  box: { borderRadius: 12, borderWidth: StyleSheet.hairlineWidth, padding: 14, gap: 10 },
  kv: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 12 },
  steps: { flexDirection: 'row', gap: 8 },
  step: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 16 },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  input: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 10, fontSize: 16 },
  option: { borderWidth: 1.5, borderRadius: 10, padding: 10, gap: 2 },
});

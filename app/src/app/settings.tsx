import { useCallback, useEffect, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Switch, Text, View } from 'react-native';

import { fetchStats, isDemo, savePushToken } from '@/lib/api';
import { ago } from '@/lib/format';
import { registerForPush } from '@/lib/push';
import { PP_MARKETS, SLIPS, type SlipKey } from '@/lib/prizepicks';
import { DEFAULT_SETTINGS, loadSettings, saveSettings, type Settings } from '@/lib/settings';
import { useTheme } from '@/lib/theme';
import type { LastRun } from '@/lib/types';

const ALERT_STEPS = [0.01, 0.02, 0.03, 0.05];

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

  const applyAlerts = useCallback(
    async (next: Settings) => {
      setSettings(next);
      await saveSettings(next);
      if (!next.alerts) {
        setMessage('Alerts are off on this phone.');
        return;
      }
      try {
        const token = await registerForPush();
        await savePushToken(token, next.alertMinEv ?? next.minEv);
        setMessage(isDemo ? 'Alerts need live data to be connected.' : 'Alerts are on.');
      } catch (e) {
        const reverted = { ...next, alerts: false };
        setSettings(reverted);
        await saveSettings(reverted);
        setMessage(e instanceof Error ? e.message : String(e));
      }
    },
    [],
  );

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

      <Text style={[styles.h, { color: t.text }]}>Props to scan</Text>
      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        <Text style={{ color: t.muted }}>Each type costs 1 credit per game. More types, more picks.</Text>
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

      <Text style={[styles.h, { color: t.text }]}>Push alerts</Text>
      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        <View style={styles.kv}>
          <Text style={{ color: t.text, fontSize: 16 }}>Alert me about new picks</Text>
          <Switch value={settings.alerts} onValueChange={(v) => applyAlerts({ ...settings, alerts: v })} />
        </View>
        <Text style={{ color: t.muted }}>Only picks with at least this much edge:</Text>
        <View style={styles.steps}>
          {ALERT_STEPS.map((v) => {
            const on = (settings.alertMinEv ?? settings.minEv) === v;
            return (
              <Pressable
                key={v}
                onPress={() => applyAlerts({ ...settings, alertMinEv: v })}
                style={[styles.step, { backgroundColor: on ? t.accent : t.chip }]}
              >
                <Text style={{ color: on ? '#fff' : t.text, fontWeight: '600' }}>{v * 100}%+</Text>
              </Pressable>
            );
          })}
        </View>
        {message ? <Text style={{ color: t.muted }}>{message}</Text> : null}
      </View>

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
  option: { borderWidth: 1.5, borderRadius: 10, padding: 10, gap: 2 },
});

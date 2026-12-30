import { useCallback, useEffect, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Switch, Text, View } from 'react-native';

import { fetchStats, isDemo, savePushToken } from '@/lib/api';
import { ago, pct } from '@/lib/format';
import { registerForPush } from '@/lib/push';
import { DEFAULT_SETTINGS, loadSettings, saveSettings, type Settings } from '@/lib/settings';
import { useTheme } from '@/lib/theme';
import type { ClvSummary, LastRun } from '@/lib/types';

const ALERT_STEPS = [0.01, 0.02, 0.03, 0.05];
const PROP_STEPS = [0.01, 0.02, 0.03, 0.05];

export default function SettingsScreen() {
  const t = useTheme();
  const [settings, setSettings] = useState<Settings>(DEFAULT_SETTINGS);
  const [clv, setClv] = useState<ClvSummary | null>(null);
  const [lastRun, setLastRun] = useState<LastRun | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    loadSettings().then(setSettings);
    fetchStats()
      .then((s) => {
        setClv(s.clv);
        setLastRun(s.lastRun);
      })
      .catch((e) => setMessage(String(e)));
  }, []);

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
      <Text style={[styles.h, { color: t.text }]}>Player props</Text>
      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        <Text style={{ color: t.muted }}>
          Props are priced less precisely than game lines, so only show them at this EV or more:
        </Text>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          {PROP_STEPS.map((v) => {
            const on = settings.propMinEv === v;
            return (
              <Pressable
                key={v}
                onPress={() => {
                  const next = { ...settings, propMinEv: v };
                  setSettings(next);
                  saveSettings(next);
                }}
                accessibilityRole="button"
                accessibilityState={{ selected: on }}
                style={{ paddingHorizontal: 14, paddingVertical: 8, borderRadius: 16, backgroundColor: on ? t.accent : t.chip }}
              >
                <Text style={{ color: on ? '#fff' : t.text, fontWeight: '600' }}>{Math.round(v * 100)}%+</Text>
              </Pressable>
            );
          })}
        </View>
      </View>

      <Text style={[styles.h, { color: t.text }]}>Push alerts</Text>
      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        <View style={styles.kv}>
          <Text style={{ color: t.text, fontSize: 16 }}>Alert me about new bets</Text>
          <Switch value={settings.alerts} onValueChange={(v) => applyAlerts({ ...settings, alerts: v })} />
        </View>
        <Text style={{ color: t.muted }}>Only bets with at least this much EV:</Text>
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

      <Text style={[styles.h, { color: t.text }]}>Is it working?</Text>
      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        <Text style={{ color: t.muted }}>
          Closing-line value (CLV) compares each flagged price with the fair line just before the
          game starts. A positive average means the bets really were ahead of the market.
        </Text>
        <Row label="Bets settled" value={clv ? String(clv.settled) : '-'} />
        <Row label="Average CLV" value={pct(clv?.avg_clv ?? null, 2, true)} />
        <Row
          label="Beat the closing line"
          value={clv && clv.settled ? `${clv.beat_close} of ${clv.settled}` : '-'}
        />
      </View>

      <Text style={[styles.h, { color: t.text }]}>Last scan</Text>
      <View style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}>
        <Row label="When" value={lastRun ? ago(lastRun.started_at) : '-'} />
        <Row label="Sports" value={lastRun?.sports.toUpperCase().replaceAll(',', ', ') ?? '-'} />
        <Row label="Games" value={lastRun?.events != null ? String(lastRun.events) : '-'} />
        <Row label="Matched on Kalshi" value={lastRun?.kalshi_matched != null ? String(lastRun.kalshi_matched) : '-'} />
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
});

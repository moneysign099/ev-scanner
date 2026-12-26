import { useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import {
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";

import { ModelRecord } from "@/components/ModelRecord";
import { PendingPicks } from "@/components/PendingPicks";
import {
  deleteBet,
  fetchBets,
  fetchModelRecord,
  fetchPendingPicks,
  setBetResult,
} from "@/lib/api";
import {
  betType,
  money,
  pct,
  pick,
  signedMoney,
  startTime,
} from "@/lib/format";
import { useTheme } from "@/lib/theme";
import type { BetResult, BetRow, EdgeRow } from "@/lib/types";

type Group = {
  key: string;
  n: number;
  won: number;
  staked: number;
  pnl: number;
  clvSum: number;
  clvN: number;
};

function summarize(bets: BetRow[], keyOf: (b: BetRow) => string): Group[] {
  const groups = new Map<string, Group>();
  for (const b of bets) {
    if (b.result === "pending" || b.result === "void") continue;
    const key = keyOf(b);
    const g = groups.get(key) ?? {
      key,
      n: 0,
      won: 0,
      staked: 0,
      pnl: 0,
      clvSum: 0,
      clvN: 0,
    };
    g.n += 1;
    g.won += b.result === "won" ? 1 : 0;
    g.staked += b.price * b.contracts + b.fee;
    g.pnl += b.pnl ?? 0;
    if (b.clv !== null) {
      g.clvSum += b.clv;
      g.clvN += 1;
    }
    groups.set(key, g);
  }
  return [...groups.values()].sort((a, b) => b.n - a.n);
}

function asEdge(b: BetRow): EdgeRow {
  // pick() only needs these fields
  return {
    ...b,
    book: "kalshi",
    kalshi_price: b.price,
    kalshi_size: null,
  } as unknown as EdgeRow;
}

export default function BetsScreen() {
  const t = useTheme();
  const [bets, setBets] = useState<BetRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [tab, setTab] = useState<"mine" | "model">("mine");
  const [record, setRecord] = useState<EdgeRow[]>([]);
  const [pendingPicks, setPendingPicks] = useState<EdgeRow[]>([]);

  const load = useCallback(async () => {
    try {
      const [b, r, p] = await Promise.all([fetchBets(), fetchModelRecord(), fetchPendingPicks()]);
      setBets(b);
      setRecord(r);
      setPendingPicks(p);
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

  const all = summarize(bets, () => "All")[0];
  const byType = summarize(bets, (b) => betType(b.market));
  const bySport = summarize(bets, (b) => b.sport.toUpperCase());
  const pending = bets.filter((b) => b.result === "pending");
  const atRisk = pending.reduce((s, b) => s + b.price * b.contracts + b.fee, 0);

  const mark = async (b: BetRow, r: BetResult) => {
    await setBetResult(b, r);
    setOpen(null);
    load();
  };
  const remove = async (b: BetRow) => {
    await deleteBet(b.id);
    setOpen(null);
    load();
  };

  return (
    <ScrollView
      contentContainerStyle={styles.pad}
      refreshControl={<RefreshControl refreshing={loading} onRefresh={load} />}
    >
      {error ? (
        <Text
          style={[styles.note, { backgroundColor: t.warnBg, color: t.warn }]}
        >
          {error}
        </Text>
      ) : null}

      <View style={[styles.tabs, { backgroundColor: t.chip }]}>
        {(
          [
            ["mine", "My bets"],
            ["model", "Model record"],
          ] as const
        ).map(([k, label]) => (
          <Pressable
            key={k}
            onPress={() => setTab(k)}
            accessibilityRole="tab"
            accessibilityState={{ selected: tab === k }}
            style={[styles.tab, tab === k && { backgroundColor: t.card }]}
          >
            <Text
              style={{ color: tab === k ? t.text : t.muted, fontWeight: "700" }}
            >
              {label}
            </Text>
          </Pressable>
        ))}
      </View>

      {tab === "model" ? <PendingPicks rows={pendingPicks} /> : null}
      {tab === "model" ? <ModelRecord rows={record} /> : null}
      {tab === "mine" ? (
        <>
          <View
            style={[
              styles.box,
              { backgroundColor: t.card, borderColor: t.border },
            ]}
          >
            <View style={styles.statsRow}>
              <Stat
                label="Profit"
                value={all ? signedMoney(all.pnl) : "$0.00"}
                color={all && all.pnl < 0 ? t.no : t.good}
              />
              <Stat
                label="ROI"
                value={all ? pct(all.pnl / all.staked, 1, true) : "-"}
              />
              <Stat
                label="Record"
                value={all ? `${all.won}-${all.n - all.won}` : "0-0"}
              />
            </View>
            <View style={styles.statsRow}>
              <Stat
                label="Avg CLV"
                value={
                  all && all.clvN ? pct(all.clvSum / all.clvN, 1, true) : "-"
                }
              />
              <Stat label="Open bets" value={String(pending.length)} />
              <Stat label="At risk" value={money(atRisk)} />
            </View>
            <Text style={{ color: t.muted, fontSize: 12 }}>
              Results settle from Kalshi automatically about every 4 hours after
              a game ends. CLV compares your price with the last fair line
              before the game, so scan close to start for a useful number.
            </Text>
          </View>

          {byType.length ? (
            <Breakdown title="By bet type" groups={byType} />
          ) : null}
          {bySport.length > 1 ? (
            <Breakdown title="By sport" groups={bySport} />
          ) : null}

          <Text style={[styles.h, { color: t.text }]}>Your bets</Text>
          {!bets.length && !loading ? (
            <Text style={{ color: t.muted }}>
              No bets yet. Open a bet and tap &quot;Log this bet&quot; after you
              place it on Kalshi.
            </Text>
          ) : null}
          {bets.map((b) => (
            <Pressable
              key={b.id}
              onPress={() => setOpen(open === b.id ? null : b.id)}
              style={[
                styles.bet,
                { backgroundColor: t.card, borderColor: t.border },
              ]}
              accessibilityRole="button"
            >
              <View style={styles.betTop}>
                <Text
                  style={[styles.pick, { color: t.text }]}
                  numberOfLines={2}
                >
                  {pick(asEdge(b))}
                </Text>
                <ResultTag bet={b} />
              </View>
              <Text style={{ color: t.muted, fontSize: 13 }}>
                {b.kalshi_side.toUpperCase()} {b.contracts} ×{" "}
                {Math.round(b.price * 100)}¢ · {b.sport.toUpperCase()} ·{" "}
                {startTime(b.commence_time)} · EV {pct(b.ev, 1, true)}
                {b.clv !== null ? ` · CLV ${pct(b.clv, 1, true)}` : ""}
              </Text>
              {open === b.id ? (
                <View style={styles.actions}>
                  {(["won", "lost", "void", "pending"] as BetResult[]).map(
                    (r) => (
                      <Pressable
                        key={r}
                        onPress={() => mark(b, r)}
                        style={[styles.action, { backgroundColor: t.chip }]}
                      >
                        <Text style={{ color: t.text, fontWeight: "600" }}>
                          {r[0].toUpperCase() + r.slice(1)}
                        </Text>
                      </Pressable>
                    ),
                  )}
                  <Pressable
                    onPress={() => remove(b)}
                    style={[styles.action, { backgroundColor: t.noBg }]}
                  >
                    <Text style={{ color: t.no, fontWeight: "600" }}>
                      Delete
                    </Text>
                  </Pressable>
                </View>
              ) : null}
            </Pressable>
          ))}
        </>
      ) : null}
    </ScrollView>
  );
}

function Stat({
  label,
  value,
  color,
}: {
  label: string;
  value: string;
  color?: string;
}) {
  const t = useTheme();
  return (
    <View style={styles.stat}>
      <Text style={{ color: t.muted, fontSize: 12 }}>{label}</Text>
      <Text style={{ color: color ?? t.text, fontSize: 20, fontWeight: "700" }}>
        {value}
      </Text>
    </View>
  );
}

function Breakdown({ title, groups }: { title: string; groups: Group[] }) {
  const t = useTheme();
  return (
    <>
      <Text style={[styles.h, { color: t.text }]}>{title}</Text>
      <View
        style={[styles.box, { backgroundColor: t.card, borderColor: t.border }]}
      >
        {groups.map((g) => (
          <View key={g.key} style={styles.groupRow}>
            <Text style={{ color: t.text, flex: 1, fontWeight: "600" }}>
              {g.key}
            </Text>
            <Text style={{ color: t.muted, width: 56 }}>
              {g.won}-{g.n - g.won}
            </Text>
            <Text
              style={{
                color: g.pnl < 0 ? t.no : t.good,
                width: 80,
                textAlign: "right",
                fontWeight: "600",
              }}
            >
              {signedMoney(g.pnl)}
            </Text>
            <Text style={{ color: t.muted, width: 64, textAlign: "right" }}>
              {pct(g.pnl / g.staked, 1, true)}
            </Text>
          </View>
        ))}
      </View>
    </>
  );
}

function ResultTag({ bet }: { bet: BetRow }) {
  const t = useTheme();
  const map = {
    pending: { bg: t.chip, fg: t.muted, label: "Open" },
    won: { bg: t.yesBg, fg: t.yes, label: `Won ${signedMoney(bet.pnl ?? 0)}` },
    lost: { bg: t.noBg, fg: t.no, label: `Lost ${signedMoney(bet.pnl ?? 0)}` },
    void: { bg: t.chip, fg: t.muted, label: "Void" },
  }[bet.result];
  return (
    <View style={[styles.tag, { backgroundColor: map.bg }]}>
      <Text style={{ color: map.fg, fontWeight: "700", fontSize: 13 }}>
        {map.label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  pad: { padding: 16, gap: 10 },
  tabs: { flexDirection: "row", borderRadius: 10, padding: 3 },
  tab: { flex: 1, alignItems: "center", paddingVertical: 8, borderRadius: 8 },
  h: { fontSize: 17, fontWeight: "700", marginTop: 8 },
  note: { padding: 10, borderRadius: 8, overflow: "hidden" },
  box: {
    borderRadius: 12,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 14,
    gap: 12,
  },
  statsRow: { flexDirection: "row" },
  stat: { flex: 1, gap: 2 },
  groupRow: { flexDirection: "row", alignItems: "center", gap: 8 },
  bet: {
    borderRadius: 12,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 12,
    gap: 6,
  },
  betTop: { flexDirection: "row", alignItems: "flex-start", gap: 10 },
  pick: { flex: 1, fontSize: 16, fontWeight: "600" },
  tag: { borderRadius: 8, paddingHorizontal: 8, paddingVertical: 4 },
  actions: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 4 },
  action: { borderRadius: 8, paddingHorizontal: 12, paddingVertical: 8 },
});

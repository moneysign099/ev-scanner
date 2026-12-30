import { MEASURED } from '@/lib/correlation.data';
import type { EdgeRow } from '@/lib/types';

// How two picks' results move together, from measured box-score data
// (scripts/measure_correlation.py). Positive: they tend to hit together.
//
// The feed doesn't say which team a player is on, so a same-game pair could be
// teammates or opponents: we take whichever of the two is worse for the slip.
// Picks on different sides (More vs Less) flip the sign.
export function hitCorr(a: EdgeRow, b: EdgeRow): number {
  if (a.event_id !== b.event_id || a.sport !== b.sport) return 0;
  const [s1, s2] = [a.market, b.market].sort();
  const sign = isMore(a) === isMore(b) ? 1 : -1;
  const team = sign * (MEASURED[`${a.sport}|team|${s1}|${s2}`] ?? 0);
  const opp = sign * (MEASURED[`${a.sport}|opp|${s1}|${s2}`] ?? 0);
  return Math.min(team, opp);
}

const isMore = (e: EdgeRow) => / Over$/.test(e.outcome);

// Chance of each number of hits for legs that may move together. Pairs that
// tend to win together could raise a Flex slip's value, but PrizePicks can cut
// payouts for correlated picks, so only pairs that work against each other are
// counted; the rest are treated as independent.
export function hitDistribution(legs: EdgeRow[]): number[] {
  const n = legs.length;
  const probs = legs.map((e) => e.fair_prob);
  // latent-normal correlation for each pair (phi -> r, for chances near 50%)
  const R = legs.map((a, i) =>
    legs.map((b, j) => (i === j ? 1 : Math.sin((Math.PI / 2) * Math.min(0, hitCorr(a, b))))),
  );
  const L = R.some((row, i) => row.some((r, j) => i !== j && r !== 0)) ? cholesky(R) : null;
  if (!L) return independent(probs);
  const cut = probs.map(normInv);
  const dist = new Array(n + 1).fill(0);
  const rand = mulberry32(7);
  const DRAWS = 40000;
  const z = new Array(n);
  for (let d = 0; d < DRAWS; d++) {
    for (let i = 0; i < n; i++) z[i] = gauss(rand);
    let hits = 0;
    for (let i = 0; i < n; i++) {
      let x = 0;
      for (let k = 0; k <= i; k++) x += L[i][k] * z[k];
      if (x < cut[i]) hits++;
    }
    dist[hits] += 1 / DRAWS;
  }
  return dist;
}

export function independent(probs: number[]): number[] {
  let dist = [1];
  for (const p of probs) {
    const next = new Array(dist.length + 1).fill(0);
    dist.forEach((q, k) => {
      next[k] += q * (1 - p);
      next[k + 1] += q * p;
    });
    dist = next;
  }
  return dist;
}

function cholesky(A: number[][]): number[][] | null {
  const n = A.length;
  const L = A.map(() => new Array(n).fill(0));
  for (let i = 0; i < n; i++) {
    for (let j = 0; j <= i; j++) {
      let s = A[i][j];
      for (let k = 0; k < j; k++) s -= L[i][k] * L[j][k];
      if (i === j) {
        if (s <= 1e-9) return null;
        L[i][i] = Math.sqrt(s);
      } else L[i][j] = s / L[j][j];
    }
  }
  return L;
}

function mulberry32(seed: number) {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function gauss(rand: () => number): number {
  return Math.sqrt(-2 * Math.log(1 - rand())) * Math.cos(2 * Math.PI * rand());
}

// Inverse of the standard normal CDF (Acklam's approximation).
function normInv(p: number): number {
  const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239];
  const b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572];
  const c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
  const d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
  const lo = 0.02425;
  if (p < lo) {
    const q = Math.sqrt(-2 * Math.log(p));
    return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
  }
  if (p > 1 - lo) return -normInv(1 - p);
  const q = p - 0.5;
  const r = q * q;
  return ((((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q) / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
}

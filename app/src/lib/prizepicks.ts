import type { EdgeRow } from '@/lib/types';

// Standard PrizePicks Flex payouts (check yours in the app; they can differ by
// lineup and state). Break-even is the chance each pick needs for the slip to
// pay back its entry on average.
export const SLIPS = {
  flex5: { label: '5-pick Flex', picks: 5, breakEven: 0.5425, pays: '10x · 2x · 0.4x', payout: { 5: 10, 4: 2, 3: 0.4 } },
  flex6: { label: '6-pick Flex', picks: 6, breakEven: 0.5421, pays: '25x · 2x · 0.4x', payout: { 6: 25, 5: 2, 4: 0.4 } },
} as const;
export type SlipKey = keyof typeof SLIPS;

// Prop markets the scanner can price, per sport (1 credit each per game).
export const PP_MARKETS: Record<string, { key: string; label: string; unit: string }[]> = {
  nba: [
    { key: 'player_points', label: 'Points', unit: 'points' },
    { key: 'player_rebounds', label: 'Rebounds', unit: 'rebounds' },
    { key: 'player_assists', label: 'Assists', unit: 'assists' },
    { key: 'player_threes', label: '3-pointers', unit: '3-pointers made' },
    { key: 'player_points_rebounds_assists', label: 'Pts+Reb+Ast', unit: 'pts + reb + ast' },
  ],
  nfl: [
    { key: 'player_pass_yds', label: 'Pass yds', unit: 'passing yards' },
    { key: 'player_rush_yds', label: 'Rush yds', unit: 'rushing yards' },
    { key: 'player_reception_yds', label: 'Rec yds', unit: 'receiving yards' },
    { key: 'player_receptions', label: 'Receptions', unit: 'receptions' },
  ],
};
export const DEFAULT_PP_MARKETS = [
  'player_points',
  'player_rebounds',
  'player_assists',
  'player_pass_yds',
  'player_reception_yds',
  'player_receptions',
];

const UNIT: Record<string, string> = Object.fromEntries(
  Object.values(PP_MARKETS)
    .flat()
    .map((m) => [m.key, m.unit]),
);
const LABEL: Record<string, string> = Object.fromEntries(
  Object.values(PP_MARKETS)
    .flat()
    .map((m) => [m.key, m.label]),
);

export const isPP = (e: { book: string }) => e.book === 'prizepicks';
// Goblins (lower line) and demons (higher line): More only, different payout.
export const isAlt = (e: { tier?: string | null }) => e.tier === 'goblin' || e.tier === 'demon';

// "Zion Williamson Over" -> { player, more }
export function ppPick(e: EdgeRow): { player: string; more: boolean; line: number; unit: string; label: string } {
  const i = e.outcome.lastIndexOf(' ');
  return {
    player: e.outcome.slice(0, i),
    more: e.outcome.slice(i + 1) === 'Over',
    line: e.point ?? 0,
    unit: UNIT[e.market] ?? e.market.replace(/^player_/, '').replace(/_/g, ' '),
    label: LABEL[e.market] ?? e.market,
  };
}

// Edge = fair chance minus the slip's break-even per pick.
export const ppEdge = (e: EdgeRow, slip: SlipKey) => e.fair_prob - SLIPS[slip].breakEven;

// Legs from the same game can win or lose together in ways we haven't measured
// yet, so a slip takes at most this many from one game.
export const MAX_PER_GAME = 2;

// The strongest picks for one slip: every leg clears the bar on its own, one per
// player, at most MAX_PER_GAME per game (PrizePicks also needs two teams). Fewer
// than the slip's size means there's no slip worth playing.
export function bestSlip(picks: EdgeRow[], slip: SlipKey, minEdge: number): EdgeRow[] {
  const n = SLIPS[slip].picks;
  const out: EdgeRow[] = [];
  const players = new Set<string>();
  const perGame = new Map<string, number>();
  for (const e of [...picks].sort((a, b) => b.fair_prob - a.fair_prob)) {
    if (ppEdge(e, slip) < minEdge) break;
    const p = ppPick(e).player;
    if (players.has(p) || (perGame.get(e.event_id) ?? 0) >= MAX_PER_GAME) continue;
    out.push(e);
    players.add(p);
    perGame.set(e.event_id, (perGame.get(e.event_id) ?? 0) + 1);
    if (out.length === n) break;
  }
  return out;
}

// The slip's return per $1 entered, treating legs as independent: chance of
// each number of hits, times the payout for it.
export function slipValue(probs: number[], slip: SlipKey): { ev: number; sd: number; allHit: number } {
  let dist = [1];
  for (const p of probs) {
    const next = new Array(dist.length + 1).fill(0);
    dist.forEach((q, k) => {
      next[k] += q * (1 - p);
      next[k + 1] += q * p;
    });
    dist = next;
  }
  const pay = SLIPS[slip].payout as Record<number, number>;
  const mean = dist.reduce((s, q, k) => s + q * (pay[k] ?? 0), 0);
  const second = dist.reduce((s, q, k) => s + q * (pay[k] ?? 0) ** 2, 0);
  return { ev: mean - 1, sd: Math.sqrt(Math.max(second - mean * mean, 0)), allHit: dist[dist.length - 1] };
}

// Entry size as a share of bankroll: a quarter of the Kelly stake (edge over
// variance), kept between 0.1% and 0.3%. Zero when the slip has no edge.
export function stakeShare(ev: number, sd: number): number {
  if (ev <= 0 || sd <= 0) return 0;
  return Math.min(0.003, Math.max(0.001, (0.25 * ev) / (sd * sd)));
}

// Odds API team names to short codes for compact cards ("New Orleans Pelicans" -> "Pelicans").
export const shortTeam = (team: string) => team.split(' ').slice(-1)[0];

import { hitCorr, hitDistribution } from '@/lib/correlation';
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

// Measured from a season of box scores: NBA picks from different players in one
// game are close to independent, so NBA slips have no per-game limit. In the
// NFL a quarterback and his receivers win and lose together, and the feed
// doesn't say who's on which team, so NFL slips take at most 2 per game.
export const MAX_PER_GAME: Record<string, number> = { nfl: 2 };

// The strongest picks for one slip: every leg clears the bar on its own, one per
// player, and no leg that tends to lose when another one wins (measured), unless
// there aren't enough other legs. Fewer than the slip's size means no slip.
export function bestSlip(picks: EdgeRow[], slip: SlipKey, minEdge: number): EdgeRow[] {
  const n = SLIPS[slip].picks;
  const pool = [...picks].sort((a, b) => b.fair_prob - a.fair_prob).filter((e) => ppEdge(e, slip) >= minEdge);
  const out: EdgeRow[] = [];
  for (const strict of [true, false]) {
    for (const e of pool) {
      if (out.length === n) break;
      if (out.includes(e)) continue;
      const p = ppPick(e).player;
      const sameGame = out.filter((o) => o.event_id === e.event_id).length;
      if (out.some((o) => ppPick(o).player === p)) continue;
      if (sameGame >= (MAX_PER_GAME[e.sport] ?? Infinity)) continue;
      if (strict && out.some((o) => hitCorr(o, e) < 0)) continue;
      out.push(e);
    }
  }
  return out;
}

// The slip's return per $1 entered: chance of each number of hits (counting
// measured pairs that work against each other), times the payout for it.
export function slipValue(legs: EdgeRow[], slip: SlipKey): { ev: number; sd: number; allHit: number; linked: number } {
  const dist = hitDistribution(legs);
  const pay = SLIPS[slip].payout as Record<number, number>;
  const mean = dist.reduce((s, q, k) => s + q * (pay[k] ?? 0), 0);
  const second = dist.reduce((s, q, k) => s + q * (pay[k] ?? 0) ** 2, 0);
  let linked = 0;
  legs.forEach((a, i) => legs.slice(i + 1).forEach((b) => (linked += hitCorr(a, b) < 0 ? 1 : 0)));
  return { ev: mean - 1, sd: Math.sqrt(Math.max(second - mean * mean, 0)), allHit: dist[dist.length - 1], linked };
}

// Entry size as a share of bankroll: a quarter of the Kelly stake (edge over
// variance), kept between 0.1% and 0.3%. Zero when the slip has no edge.
export function stakeShare(ev: number, sd: number): number {
  if (ev <= 0 || sd <= 0) return 0;
  return Math.min(0.003, Math.max(0.001, (0.25 * ev) / (sd * sd)));
}

// Odds API team names to short codes for compact cards ("New Orleans Pelicans" -> "Pelicans").
export const shortTeam = (team: string) => team.split(' ').slice(-1)[0];

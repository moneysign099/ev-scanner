import 'react-native-url-polyfill/auto';
import { createClient, type SupabaseClient } from '@supabase/supabase-js';

import demo from './demoEdges.json';
import type { BetResult, BetRow, ClvSummary, EdgeRow, LastRun, ScanRequestRow } from './types';

const url = process.env.EXPO_PUBLIC_SUPABASE_URL;
const anonKey = process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;

// Without Supabase settings the app runs on bundled sample data.
export const isDemo = !url || !anonKey;

const supabase: SupabaseClient | null = isDemo
  ? null
  : createClient(url!, anonKey!, { auth: { persistSession: false, autoRefreshToken: false } });

function demoEdges(): EdgeRow[] {
  // Shift the snapshot so its games are always in the future.
  const shift = Date.now() - new Date(demo.snapshot).getTime();
  const move = (iso: string) => new Date(new Date(iso).getTime() + shift).toISOString();
  return (demo.edges as EdgeRow[]).map((e) => ({
    ...e,
    commence_time: move(e.commence_time),
    first_seen_at: move(e.first_seen_at),
    last_seen_at: move(e.last_seen_at),
  }));
}

// Sample PrizePicks picks for the demo (made up, not real lines).
function demoPP(): EdgeRow[] {
  const base = demoEdges()[0];
  const tip = new Date(Date.now() + 5 * 3600_000).toISOString();
  const rows: [string, string, string, number, number, string, string][] = [
    ['Zion Williamson', 'Over', 'player_points', 21.5, 0.587, 'pinnacle', 'g1'],
    ['Cade Cunningham', 'Under', 'player_assists', 9.5, 0.571, 'pinnacle', 'g1'],
    ['Jalen Brunson', 'Over', 'player_points', 27.5, 0.566, '3 books', 'g2'],
    ['Lauri Markkanen', 'Under', 'player_rebounds', 7.5, 0.561, 'pinnacle', 'g2'],
    ['Jayson Tatum', 'Over', 'player_rebounds', 8.5, 0.559, 'pinnacle', 'g3'],
    ['Coby White', 'Under', 'player_points', 19.5, 0.556, '2 books', 'g3'],
    ['Jalen Duren', 'Over', 'player_rebounds', 11.5, 0.554, 'pinnacle', 'g1'],
    ['Josh Giddey', 'Over', 'player_assists', 7.5, 0.553, '3 books', 'g3'],
  ];
  const teams: Record<string, [string, string]> = {
    g1: ['New Orleans Pelicans', 'Detroit Pistons'],
    g2: ['New York Knicks', 'Utah Jazz'],
    g3: ['Boston Celtics', 'Chicago Bulls'],
  };
  const alts: [string, string, number, number, string, 'goblin' | 'demon'][] = [
    ['Isaiah Joe', 'player_points', 9.5, 0.829, '6 books', 'goblin'],
    ['Jalen Duren', 'player_rebounds', 6.5, 0.808, '3 books', 'goblin'],
    ['Cade Cunningham', 'player_points', 33.5, 0.212, '5 books', 'demon'],
  ];
  const altRows = alts.map(([player, market, point, p, src, tier]) => ({
    ...base,
    edge_key: `demo-alt|${player}|${market}|${point}`,
    event_id: 'g1',
    sport: 'nba',
    book: 'prizepicks',
    market,
    outcome: `${player} Over`,
    point,
    fair_prob: p,
    fair_source: src,
    ev: 0,
    away_team: teams.g1[0],
    home_team: teams.g1[1],
    commence_time: tip,
    kalshi_ticker: null,
    kalshi_side: null,
    kalshi_price: null,
    tier,
  }));
  return [...altRows, ...rows.map(([player, side, market, point, p, src, g]) => ({
    ...base,
    edge_key: `demo-pp|${player}|${market}`,
    event_id: g,
    sport: 'nba',
    book: 'prizepicks',
    market,
    outcome: `${player} ${side}`,
    point,
    fair_prob: p,
    fair_source: src,
    ev: p - 0.5425,
    away_team: teams[g][0],
    home_team: teams[g][1],
    commence_time: tip,
    kalshi_ticker: null,
    kalshi_side: null,
    kalshi_price: null,
    tier: 'edge' as const,
  }))];
}

export async function fetchLiveEdges(): Promise<EdgeRow[]> {
  if (!supabase) return [...demoEdges(), ...demoPP()];
  const { data, error } = await supabase
    .from('live_edges')
    .select('*')
    .order('ev', { ascending: false })
    .limit(500);
  if (error) throw new Error(error.message);
  return (data ?? []) as EdgeRow[];
}

export async function fetchEdge(edgeKey: string): Promise<EdgeRow | null> {
  if (!supabase) return demoEdges().find((e) => e.edge_key === edgeKey) ?? null;
  const { data, error } = await supabase.from('edges').select('*').eq('edge_key', edgeKey).maybeSingle();
  if (error) throw new Error(error.message);
  return data as EdgeRow | null;
}

export async function fetchStats(): Promise<{ clv: ClvSummary | null; lastRun: LastRun | null }> {
  if (!supabase) {
    return {
      clv: null,
      lastRun: {
        id: 0,
        started_at: new Date().toISOString(),
        finished_at: null,
        sports: 'nba,nfl',
        credits_left: null,
        events: 49,
        kalshi_matched: 49,
        edges: demo.edges.length,
      },
    };
  }
  const [clv, run] = await Promise.all([
    supabase.from('clv_summary').select('*').maybeSingle(),
    supabase.from('last_run').select('*').maybeSingle(),
  ]);
  if (clv.error) throw new Error(clv.error.message);
  if (run.error) throw new Error(run.error.message);
  return { clv: clv.data as ClvSummary | null, lastRun: run.data as LastRun | null };
}

export async function savePushToken(token: string, minEv: number): Promise<void> {
  if (!supabase) return;
  const { error } = await supabase
    .from('push_tokens')
    .upsert({ token, min_ev: minEv, created_at: new Date().toISOString() }, { onConflict: 'token' });
  if (error) throw new Error(error.message);
}

// ---- scans on request --------------------------------------------------
// The app never calls the odds API itself. It adds a scan request; the
// backend scans once and fills in the result.

let demoRequest: ScanRequestRow | null = null;

// Every scan covers all games left today (Pacific), or tomorrow once today's
// have started. With props on, each of those games also gets one prop market.

// PrizePicks scan: every game left today, the chosen prop types for each.
export async function requestScan(sports: string[], markets: string[]): Promise<ScanRequestRow> {
  const row = {
    sports: sports.join(','),
    props_games: 0,
    props_markets: 1,
    day_scan: 1,
    mode: 'prizepicks',
    markets: markets.join(','),
  };
  if (!supabase) {
    demoRequest = {
      id: 1,
      requested_at: new Date().toISOString(),
      status: 'pending',
      ...row,
      finished_at: null,
      note: null,
      credits_used: null,
      credits_left: null,
      edges: null,
    };
    return demoRequest;
  }
  const { data, error } = await supabase.from('scan_requests').insert(row).select('*').single();
  if (error) throw new Error(error.message);
  return data as ScanRequestRow;
}

// Games left today per sport, counted for free every few hours (and on each scan).
export async function fetchSlate(): Promise<{ games: Record<string, number>; countedAt: string | null }> {
  if (!supabase) return { games: { nba: 6, nfl: 2 }, countedAt: new Date().toISOString() };
  const { data, error } = await supabase.from('slate').select('sport, games, counted_at');
  if (error) return { games: {}, countedAt: null }; // table not there yet: cost shown as a formula
  const games: Record<string, number> = {};
  let countedAt: string | null = null;
  for (const r of data ?? []) {
    games[r.sport] = r.games;
    if (!countedAt || r.counted_at > countedAt) countedAt = r.counted_at;
  }
  return { games, countedAt };
}

export async function fetchScanRequest(id: number): Promise<ScanRequestRow | null> {
  if (!supabase) {
    if (demoRequest && Date.now() - new Date(demoRequest.requested_at).getTime() > 3000) {
      demoRequest = {
        ...demoRequest,
        status: 'done',
        finished_at: new Date().toISOString(),
        note: 'Sample data: no credits were used',
        credits_used: 0,
        credits_left: 500,
        edges: demo.edges.length,
      };
    }
    return demoRequest;
  }
  const { data, error } = await supabase.from('scan_requests').select('*').eq('id', id).maybeSingle();
  if (error) throw new Error(error.message);
  return data as ScanRequestRow | null;
}

// The latest scan request (to resume one in progress) and the latest known credit balance.
export async function fetchScanState(): Promise<{ latest: ScanRequestRow | null; creditsLeft: number | null }> {
  if (!supabase) return { latest: demoRequest, creditsLeft: demoRequest?.credits_left ?? 500 };
  const [req, credits, run] = await Promise.all([
    supabase.from('scan_requests').select('*').order('id', { ascending: false }).limit(1).maybeSingle(),
    supabase
      .from('scan_requests')
      .select('credits_left, finished_at')
      .not('credits_left', 'is', null)
      .order('id', { ascending: false })
      .limit(1)
      .maybeSingle(),
    supabase.from('last_run').select('credits_left, started_at').maybeSingle(),
  ]);
  if (req.error) throw new Error(req.error.message);
  const fromReq = credits.data as { credits_left: number; finished_at: string | null } | null;
  const fromRun = run.data as { credits_left: number | null; started_at: string } | null;
  let creditsLeft = fromReq?.credits_left ?? fromRun?.credits_left ?? null;
  if (fromReq && fromRun?.credits_left != null && fromReq.finished_at && fromRun.started_at > fromReq.finished_at) {
    creditsLeft = fromRun.credits_left;
  }
  return { latest: req.data as ScanRequestRow | null, creditsLeft };
}

// ---- bet log -------------------------------------------------------------
// Results settle automatically from Kalshi on the backend (every 4 hours).

let demoBets: BetRow[] = [];

export type NewBet = Omit<BetRow, 'id' | 'created_at' | 'closing_fair_prob' | 'clv' | 'result' | 'pnl' | 'settled_at'>;

export async function logBet(bet: NewBet): Promise<BetRow> {
  if (!supabase) {
    const row: BetRow = {
      ...bet,
      id: demoBets.length + 1,
      created_at: new Date().toISOString(),
      closing_fair_prob: null,
      clv: null,
      result: 'pending',
      pnl: null,
      settled_at: null,
    };
    demoBets = [row, ...demoBets];
    return row;
  }
  const { data, error } = await supabase.from('bets').insert(bet).select('*').single();
  if (error) throw new Error(error.message);
  return data as BetRow;
}

export async function fetchBets(): Promise<BetRow[]> {
  if (!supabase) return demoBets;
  const { data, error } = await supabase
    .from('bets')
    .select('*')
    .order('commence_time', { ascending: false })
    .limit(500);
  if (error) throw new Error(error.message);
  return (data ?? []) as BetRow[];
}

export async function fetchBetsForEdge(edgeKey: string): Promise<BetRow[]> {
  if (!supabase) return demoBets.filter((b) => b.edge_key === edgeKey);
  const { data, error } = await supabase.from('bets').select('*').eq('edge_key', edgeKey);
  if (error) throw new Error(error.message);
  return (data ?? []) as BetRow[];
}

// Set a result by hand (normally Kalshi settles it automatically).
export async function setBetResult(bet: BetRow, result: BetResult): Promise<void> {
  const pnl =
    result === 'pending'
      ? null
      : result === 'void'
        ? 0
        : Math.round(
            (result === 'won' ? bet.contracts * (1 - bet.price) - bet.fee : -(bet.contracts * bet.price) - bet.fee) * 100,
          ) / 100;
  const patch = { result, pnl, settled_at: result === 'pending' ? null : new Date().toISOString() };
  if (!supabase) {
    demoBets = demoBets.map((b) => (b.id === bet.id ? { ...b, ...patch } : b));
    return;
  }
  const { error } = await supabase.from('bets').update(patch).eq('id', bet.id);
  if (error) throw new Error(error.message);
}

export async function deleteBet(id: number): Promise<void> {
  if (!supabase) {
    demoBets = demoBets.filter((b) => b.id !== id);
    return;
  }
  const { error } = await supabase.from('bets').delete().eq('id', id);
  if (error) throw new Error(error.message);
}

// Every flagged bet that has settled, placed or not: the model's track record.
// Flagged picks from recent scans that have no result yet: games still to be
// played, or finished games Kalshi hasn't settled. Graded hourly.
export async function fetchPendingPicks(): Promise<EdgeRow[]> {
  if (!supabase) return demoEdges().filter((e) => e.book === 'kalshi').map((e) => ({ ...e, result: null }));
  const since = new Date(Date.now() - 3 * 86_400_000).toISOString();
  const { data, error } = await supabase
    .from('edges')
    .select('*')
    .in('book', ['kalshi', 'prizepicks'])
    .is('result', null)
    .gte('commence_time', since)
    .gte('ev', 0) // PrizePicks: at or above break-even; Kalshi: positive EV
    .order('commence_time', { ascending: true })
    .order('ev', { ascending: false })
    .limit(500);
  if (error) throw new Error(error.message);
  return (data ?? []) as EdgeRow[];
}

export async function fetchModelRecord(): Promise<EdgeRow[]> {
  if (!supabase) {
    // sample: grade the demo's Kalshi bets alternately
    return demoEdges()
      .filter((e) => e.book === 'kalshi')
      .map((e, i) => ({
        ...e,
        result: i % 2 ? ('lost' as const) : ('won' as const),
        units: i % 2 ? -1 : e.decimal_odds - 1,
      }));
  }
  const { data, error } = await supabase
    .from('edges')
    .select('*')
    .not('result', 'is', null)
    .neq('result', 'void')
    .gte('ev', 0)
    .order('commence_time', { ascending: false })
    .limit(2000);
  if (error) throw new Error(error.message);
  return (data ?? []) as EdgeRow[];
}

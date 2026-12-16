import 'react-native-url-polyfill/auto';
import { createClient, type SupabaseClient } from '@supabase/supabase-js';

import demo from './demoEdges.json';
import type { ClvSummary, EdgeRow, LastRun } from './types';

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

export async function fetchLiveEdges(): Promise<EdgeRow[]> {
  if (!supabase) return demoEdges();
  const { data, error } = await supabase
    .from('live_edges')
    .select('*')
    .order('ev', { ascending: false })
    .limit(200);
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
        sports: 'nba,nfl,nhl',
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

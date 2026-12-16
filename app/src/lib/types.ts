// Rows from the backend's `live_edges` view (see evscan/store.py).
export type EdgeRow = {
  edge_key: string;
  event_id: string;
  sport: string;
  commence_time: string;
  home_team: string;
  away_team: string;
  book: string;
  market: 'h2h' | 'spreads' | 'totals';
  outcome: string;
  point: number | null;
  first_seen_at: string;
  last_seen_at: string;
  decimal_odds: number;
  fair_prob: number;
  fair_source: string;
  ev: number;
  best_ev: number;
  consensus_ev: number | null;
  kelly: number;
  stake: number;
  kalshi_ticker: string | null;
  kalshi_side: 'yes' | 'no' | null;
  kalshi_price: number | null;
  kalshi_size: number | null;
};

export type ClvSummary = {
  settled: number;
  avg_clv: number | null;
  beat_close: number;
};

export type LastRun = {
  id: number;
  started_at: string;
  finished_at: string | null;
  sports: string;
  credits_left: number | null;
  events: number | null;
  kalshi_matched: number | null;
  edges: number | null;
};

// Rows from the backend's `live_edges` view (see evscan/store.py).
export type EdgeRow = {
  edge_key: string;
  event_id: string;
  sport: string;
  commence_time: string;
  home_team: string;
  away_team: string;
  book: string;
  market: string; // h2h, spreads, totals, or a player prop such as player_points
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
  result?: 'won' | 'lost' | 'void' | null; // how the flagged bet turned out
  units?: number | null; // profit of a flat 1-unit stake
  settled_at?: string | null;
  closing_fair_prob?: number | null;
  clv?: number | null; // PrizePicks: move in the pick's chance from scan to tip-off
  tier?: 'edge' | 'best' | 'goblin' | 'demon' | null; // best: below the EV bar, kept so a scan always shows picks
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

// Rows of `scan_requests`: scans asked for from the app.
export type ScanStatus = 'pending' | 'running' | 'done' | 'skipped' | 'error';

export type ScanRequestRow = {
  id: number;
  requested_at: string;
  status: ScanStatus;
  sports: string;
  props_games: number;
  props_markets: number;
  day_scan?: number | boolean;
  mode?: string; // kalshi or prizepicks
  markets?: string | null;
  finished_at: string | null;
  note: string | null;
  credits_used: number | null;
  credits_left: number | null;
  edges: number | null;
};

// Rows of `bets`: bets you placed on Kalshi, logged from the app.
export type BetResult = 'pending' | 'won' | 'lost' | 'void';

export type BetRow = {
  id: number;
  created_at: string;
  edge_key: string | null;
  event_id: string | null;
  sport: string;
  commence_time: string;
  home_team: string;
  away_team: string;
  market: string;
  outcome: string;
  point: number | null;
  kalshi_ticker: string;
  kalshi_side: 'yes' | 'no';
  price: number;
  contracts: number;
  fee: number;
  fair_prob: number;
  ev: number;
  fair_source: string | null;
  closing_fair_prob: number | null;
  clv: number | null;
  result: BetResult;
  pnl: number | null;
  settled_at: string | null;
};

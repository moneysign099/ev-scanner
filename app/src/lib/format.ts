import type { EdgeRow } from './types';

export function toAmerican(decimal: number): string {
  if (decimal <= 1) return '-';
  const a = decimal >= 2 ? Math.round((decimal - 1) * 100) : Math.round(-100 / (decimal - 1));
  return a > 0 ? `+${a}` : `${a}`;
}

export function pct(x: number | null | undefined, digits = 1, signed = false): string {
  if (x === null || x === undefined) return '-';
  const s = (x * 100).toFixed(digits);
  return signed && x > 0 ? `+${s}%` : `${s}%`;
}

export function money(x: number): string {
  return `$${x.toFixed(2)}`;
}

export function pick(e: EdgeRow): string {
  if (e.market === 'h2h') return `${e.outcome} ML`;
  // Kalshi spreads, totals and props already carry the full pick, e.g. "Ja Morant 25+ points"
  if (e.book === 'kalshi') return e.outcome;
  if (e.market === 'spreads' && e.point !== null) {
    return `${e.outcome} ${e.point > 0 ? '+' : ''}${e.point}`;
  }
  return `${e.outcome} ${e.point ?? ''}`.trim();
}

const BOOK_NAMES: Record<string, string> = {
  draftkings: 'DraftKings',
  fanduel: 'FanDuel',
  betmgm: 'BetMGM',
  williamhill_us: 'Caesars',
  betrivers: 'BetRivers',
  espnbet: 'ESPN BET',
  fanatics: 'Fanatics',
  hardrockbet: 'Hard Rock',
  ballybet: 'Bally Bet',
  kalshi: 'Kalshi',
  pinnacle: 'Pinnacle',
};

export function bookName(key: string): string {
  return BOOK_NAMES[key] ?? key;
}

export function startTime(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' });
}

export function ago(iso: string, now = Date.now()): string {
  const mins = Math.round((now - new Date(iso).getTime()) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m ago`;
  const h = Math.round(mins / 60);
  return h < 48 ? `${h}h ago` : `${Math.round(h / 24)}d ago`;
}

const MARKET_NAMES: Record<string, string> = {
  h2h: 'Winner',
  spreads: 'Spread',
  totals: 'Total',
};

export function isProp(market: string): boolean {
  return market.startsWith('player_');
}

export function marketName(market: string): string {
  if (MARKET_NAMES[market]) return MARKET_NAMES[market];
  const words = market.replace(/^player_/, '').replace(/_/g, ' ').replace('yds', 'yards');
  return `Player ${words}`;
}

// Where the fair price came from, in words.
export function fairSource(src: string): string {
  const model = src.endsWith('+model');
  const base = src.replace('+model', '');
  const from = base === 'pinnacle' ? 'Pinnacle, vig removed' : `Average of ${base.replace(/\D/g, '')} books`;
  return model ? `${from}, adjusted to Kalshi's line` : from;
}

// Odds API credits a scan can cost: 3 per sport, plus 1 per game with props.
export function scanCost(sports: number, propsGames: number, propsMarkets = 1): number {
  return 3 * sports + propsGames * propsMarkets;
}

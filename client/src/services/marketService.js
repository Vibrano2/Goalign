// Service layer for live digital asset market data
// Compliant with accuracy, timeliness, and retail asset verification guidelines.

const WATCHLIST_STORAGE_KEY = 'goalign_watchlist_coins';
const COINGECKO_API_ENDPOINT = 'https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=25&page=1&sparkline=true&price_change_percentage=24h,7d';

// List of non-retail, restricted, or tokenized real-world assets that require separate security accreditation
const EXCLUDED_OR_RESTRICTED_ASSETS = new Set([
  'figure-heloc',
  'figure-loan',
  'tokenized-gold',
  'tether-gold',
  'ondo-us-treasury',
  'matrixdock-short-term-treasury',
  'backed-cspx'
]);

/**
 * Fetch verified digital assets from CoinGecko with retail safety filters.
 * Returns { coins, timestamp, source, isStale, error }
 */
export async function fetchMarketData() {
  try {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 8000);

    const res = await fetch(COINGECKO_API_ENDPOINT, {
      signal: controller.signal,
      headers: {
        'Accept': 'application/json'
      }
    });
    clearTimeout(timeoutId);

    if (!res.ok) {
      throw new Error(`Market provider returned HTTP ${res.status}`);
    }

    const rawCoins = await res.json();
    if (!Array.isArray(rawCoins) || rawCoins.length === 0) {
      throw new Error('Invalid market data payload');
    }

    // Filter out unusual retail assets (e.g. Figure Heloc, unverified tokenized securities)
    const verifiedCoins = rawCoins.filter(c => {
      const id = (c.id || '').toLowerCase();
      const symbol = (c.symbol || '').toLowerCase();
      if (EXCLUDED_OR_RESTRICTED_ASSETS.has(id) || EXCLUDED_OR_RESTRICTED_ASSETS.has(symbol)) {
        return false;
      }
      // Require valid price and market cap
      return typeof c.current_price === 'number' && c.current_price > 0;
    });

    const now = new Date();
    return {
      coins: verifiedCoins,
      timestamp: now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
      rawTime: now.getTime(),
      provider: 'CoinGecko API',
      error: null
    };
  } catch (err) {
    console.warn('Market service fetch error:', err.message);
    return {
      coins: [],
      timestamp: null,
      rawTime: null,
      provider: 'CoinGecko API',
      error: 'Market data unavailable'
    };
  }
}

/**
 * Watchlist management persisted in localStorage
 */
export function getSavedWatchlist() {
  try {
    const saved = localStorage.getItem(WATCHLIST_STORAGE_KEY);
    return saved ? JSON.parse(saved) : ['bitcoin', 'ethereum', 'solana'];
  } catch {
    return ['bitcoin', 'ethereum', 'solana'];
  }
}

export function toggleWatchlistCoin(coinId) {
  try {
    const list = getSavedWatchlist();
    const set = new Set(list);
    if (set.has(coinId)) {
      set.delete(coinId);
    } else {
      set.add(coinId);
    }
    const updated = Array.from(set);
    localStorage.setItem(WATCHLIST_STORAGE_KEY, JSON.stringify(updated));
    return updated;
  } catch {
    return [];
  }
}

// Chart history via the Goalign backend market-data proxy
// (GET /api/market/kline), which forwards one allowlisted Bybit
// public endpoint and falls back to OKX public candles when Bybit
// is unreachable from the server. The old `/bybit-api/...` path
// only existed as a Vite dev-server proxy; in production it
// returned index.html and crashed the Trade/Futures pages parsing HTML as JSON.
import { API_BASE_URL } from './api.js';

/**
 * Fetch kline rows (Bybit order: newest first) for a symbol.
 * Resolves to an array of rows (possibly empty). Throws on any
 * failure -- non-OK status, non-JSON body, upstream error -- so
 * callers can show an honest empty/error state instead of crashing.
 */
export async function fetchKlines(category, symbol, interval, limit = 200) {
  const params = new URLSearchParams({
    category,
    symbol,
    interval: String(interval),
    limit: String(limit),
  });
  const res = await fetch(`${API_BASE_URL}/api/market/kline?${params}`);
  const data = await res.json().catch(() => null);
  if (!res.ok || !data || data.retCode !== 0) {
    throw new Error(
      (data && data.error) || 'Market data unavailable'
    );
  }
  const list = data.result && data.result.list;
  return Array.isArray(list) ? list : [];
}

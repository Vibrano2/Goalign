// Shared balance valuation for Wallet, Profile and the desktop
// Overview (Home). One calculation everywhere so the three screens
// can never disagree:
//
//   account total (USD) = sum over that account's coins of
//                         total amount x live USD price
//   Total Balance       = Spot + Futures + Earn
//
// Amounts come from GET /api/wallet/balances/<id> (total / available /
// locked per asset + account_type). Prices come from the existing
// CoinGecko market service (services/marketService.js) -- the same
// source Home already uses. Nothing here is hardcoded: a coin with
// no live price is reported as unpriced (valueUSD: null) and excluded
// from totals, never valued at an invented price.

export const ACCOUNT_TYPES = ['spot', 'futures', 'earn'];

// Display names only (labels, not data). A live market name from
// CoinGecko overrides these when available.
export const ASSET_NAMES = {
  USDT: 'Tether',
  USDC: 'USD Coin',
  BTC: 'Bitcoin',
  ETH: 'Ethereum',
  SOL: 'Solana',
  XRP: 'XRP',
  BNB: 'BNB',
  DOGE: 'Dogecoin',
  ADA: 'Cardano',
  TRX: 'TRON',
  LINK: 'Chainlink',
  LTC: 'Litecoin',
  SHIB: 'Shiba Inu',
  PYUSD: 'PayPal USD',
};

/**
 * Build { SYMBOL: { price, change24h, name, image } } from CoinGecko
 * market rows (fetchMarketData().coins).
 */
export function buildPriceMap(coins) {
  const map = {};
  for (const coin of coins || []) {
    const symbol = String(coin?.symbol || '').toUpperCase();
    const price = Number(coin?.current_price);
    if (!symbol || !Number.isFinite(price) || price <= 0) continue;
    // First (highest market-cap) row wins for duplicate symbols.
    if (map[symbol]) continue;
    map[symbol] = {
      price,
      change24h:
        coin.price_change_percentage_24h == null
          ? null
          : Number(coin.price_change_percentage_24h),
      name: coin.name || ASSET_NAMES[symbol] || symbol,
      image: coin.image || null,
    };
  }
  return map;
}

function toNumber(value) {
  const n = parseFloat(value);
  return Number.isFinite(n) ? n : 0;
}

/**
 * Value raw balance rows against a price map.
 * Returns per-account rows (sorted by USD value desc, unpriced last),
 * per-account USD totals, the combined Total Balance, and the list of
 * assets that had no live price (excluded from every total).
 */
export function valueBalances(balances, priceMap) {
  const accounts = {};
  for (const type of ACCOUNT_TYPES) {
    accounts[type] = { rows: [], totalUSD: 0, unpriced: [] };
  }
  const unpricedAssets = new Set();

  for (const b of balances || []) {
    const accountType = ACCOUNT_TYPES.includes(b.account_type)
      ? b.account_type
      : null;
    if (!accountType) continue;
    const asset = String(b.asset || '').toUpperCase();
    if (!asset) continue;
    const total = toNumber(b.total);
    const available = toNumber(b.available);
    const locked = toNumber(b.locked);
    const quote = priceMap?.[asset] || null;
    const row = {
      asset,
      name: quote?.name || ASSET_NAMES[asset] || asset,
      image: quote?.image || null,
      accountType,
      total,
      available,
      locked,
      price: quote ? quote.price : null,
      change24h: quote ? quote.change24h : null,
      valueUSD: quote ? total * quote.price : null,
    };
    accounts[accountType].rows.push(row);
    if (quote) {
      accounts[accountType].totalUSD += row.valueUSD;
    } else if (total !== 0) {
      accounts[accountType].unpriced.push(asset);
      unpricedAssets.add(asset);
    }
  }

  for (const type of ACCOUNT_TYPES) {
    accounts[type].rows.sort((a, b2) => {
      if (a.valueUSD == null && b2.valueUSD == null) {
        return a.asset.localeCompare(b2.asset);
      }
      if (a.valueUSD == null) return 1;
      if (b2.valueUSD == null) return -1;
      return b2.valueUSD - a.valueUSD;
    });
  }

  const totalUSD =
    accounts.spot.totalUSD +
    accounts.futures.totalUSD +
    accounts.earn.totalUSD;

  return {
    accounts,
    spotTotalUSD: accounts.spot.totalUSD,
    futuresTotalUSD: accounts.futures.totalUSD,
    earnTotalUSD: accounts.earn.totalUSD,
    totalUSD,
    unpricedAssets: [...unpricedAssets],
    // True when every non-zero holding had a live price.
    complete: unpricedAssets.size === 0,
  };
}

/**
 * Convert a USD amount into USD / USDT / BTC using live prices.
 * Returns null when the needed price is unavailable (never guesses).
 */
export function convertUSD(amountUSD, unit, priceMap) {
  if (amountUSD == null || !Number.isFinite(amountUSD)) return null;
  if (unit === 'USD') return amountUSD;
  const quote = priceMap?.[unit];
  if (!quote || !(quote.price > 0)) return null;
  return amountUSD / quote.price;
}

export function formatUSD(value) {
  if (value == null || !Number.isFinite(value)) return '—';
  return `$${value.toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function formatConverted(value, unit) {
  if (value == null || !Number.isFinite(value)) return '—';
  if (unit === 'BTC') {
    return `${value.toLocaleString('en-US', {
      minimumFractionDigits: 8,
      maximumFractionDigits: 8,
    })} BTC`;
  }
  if (unit === 'USDT') {
    return `${value.toLocaleString('en-US', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })} USDT`;
  }
  return formatUSD(value);
}

export function formatAmount(value) {
  if (value == null || !Number.isFinite(value)) return '—';
  return value.toLocaleString('en-US', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 8,
  });
}

export function formatPrice(value) {
  if (value == null || !Number.isFinite(value)) return '—';
  return `$${value.toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: value < 1 ? 6 : 2,
  })}`;
}

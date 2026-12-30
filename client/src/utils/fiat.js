// Display-only fiat conversion for Home and Wallet.
//
// Rates come from GET {API_BASE_URL}/api/market/fx:
//   { base: 'USD', rates: { EUR, GBP, AED, ZAR, KES, GHS, NGN },
//     date, source, fetched_at, stale, age_seconds }
// or HTTP 503 when no rate is available. These are reference rates
// for showing approximate equivalents only. They never change a
// balance, a price, or any amount that can be traded or withdrawn.
//
// The chosen display currency persists in localStorage. The fx
// response is fetched once per page load and cached at module
// level, so Home, Wallet and every selector share one request.

import { useCallback, useEffect, useState } from 'react';
import { API_BASE_URL } from './api.js';

// USA-first order: USD default, NGN last.
export const DISPLAY_CURRENCIES = [
  'USD',
  'EUR',
  'GBP',
  'AED',
  'ZAR',
  'KES',
  'GHS',
  'NGN',
];

export const CURRENCY_NAMES = {
  USD: 'US dollar',
  NGN: 'Nigerian naira',
  EUR: 'Euro',
  GBP: 'British pound',
  GHS: 'Ghanaian cedi',
  KES: 'Kenyan shilling',
  ZAR: 'South African rand',
  AED: 'UAE dirham',
};

export const DISPLAY_CURRENCY_STORAGE_KEY = 'goalign_display_currency';

const CURRENCY_CHANGE_EVENT = 'goalign:display-currency';

export function isDisplayCurrency(code) {
  return DISPLAY_CURRENCIES.includes(code);
}

export function getStoredCurrency() {
  try {
    const stored = window.localStorage.getItem(
      DISPLAY_CURRENCY_STORAGE_KEY
    );
    return isDisplayCurrency(stored) ? stored : 'USD';
  } catch {
    return 'USD';
  }
}

export function setStoredCurrency(code) {
  if (!isDisplayCurrency(code)) return;
  try {
    window.localStorage.setItem(DISPLAY_CURRENCY_STORAGE_KEY, code);
  } catch {
    // Storage can be unavailable (private mode); the choice still
    // applies for this page load via the change event below.
  }
  window.dispatchEvent(
    new CustomEvent(CURRENCY_CHANGE_EVENT, { detail: code })
  );
}

// Module-level cache: one fx request per page load, shared by every
// hook instance. A failed request clears the cache so a later mount
// can retry instead of being stuck with the failure.
let fxPromise = null;
let fxCache = null;

export function fetchFx() {
  if (fxCache) return Promise.resolve(fxCache);
  if (!fxPromise) {
    fxPromise = fetch(`${API_BASE_URL}/api/market/fx`)
      .then(async (res) => {
        if (!res.ok) {
          throw new Error(`Reference rates unavailable (HTTP ${res.status})`);
        }
        const data = await res.json();
        if (!data || typeof data.rates !== 'object' || data.rates === null) {
          throw new Error('Reference rates unavailable');
        }
        fxCache = data;
        return data;
      })
      .catch((err) => {
        fxPromise = null;
        throw err;
      });
  }
  return fxPromise;
}

/**
 * Format a USD amount in the selected display currency.
 * Returns null when the amount or the rate is missing, so callers
 * show nothing rather than an invented figure.
 */
export function formatFiat(usdAmount, currency, rates) {
  if (usdAmount === null || usdAmount === undefined || usdAmount === '') {
    return null;
  }
  const usd = Number(usdAmount);
  if (!Number.isFinite(usd) || !isDisplayCurrency(currency)) return null;
  const rate = currency === 'USD' ? 1 : Number(rates?.[currency]);
  if (!Number.isFinite(rate) || rate <= 0) return null;
  const converted = usd * rate;
  const abs = Math.abs(converted);
  // Small coin prices need more decimals than balances do.
  const maximumFractionDigits = abs >= 1 ? 2 : abs >= 0.01 ? 4 : 6;
  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency,
      currencyDisplay: 'narrowSymbol',
      minimumFractionDigits: 2,
      maximumFractionDigits,
    }).format(converted);
  } catch {
    return null;
  }
}

/**
 * Format an ISO date (YYYY-MM-DD) the US way, e.g. "Dec 30, 2026".
 * Parsed as UTC so the shown day never shifts with local timezone.
 * Returns the raw value when it is not a plain ISO date.
 */
export function formatUsDate(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value || ''));
  if (!match) return value ? String(value) : null;
  const date = new Date(
    Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
  );
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  });
}

/**
 * Source label shown beside every approximate equivalent, e.g.
 * "Reference rate, Dec 30, 2026, Frankfurter (central bank)".
 * Adds a plain stale note when the backend flags the rate stale.
 */
export function fxLabel(fx) {
  if (!fx) return 'Reference rate, Frankfurter (central bank)';
  const parts = ['Reference rate'];
  if (fx.date) parts.push(formatUsDate(fx.date));
  parts.push('Frankfurter (central bank)');
  let label = parts.join(', ');
  if (fx.stale) label += ', may be out of date';
  return label;
}

/**
 * Shared display-currency state: the persisted choice, the cached
 * fx response, and a setter that keeps every mounted selector and
 * equivalent on the page in sync.
 */
export function useDisplayCurrency() {
  const [currency, setCurrencyState] = useState(getStoredCurrency);
  const [fx, setFx] = useState(fxCache);
  const [fxError, setFxError] = useState(null);
  const [fxLoading, setFxLoading] = useState(!fxCache);

  useEffect(() => {
    let cancelled = false;
    fetchFx()
      .then((data) => {
        if (cancelled) return;
        setFx(data);
        setFxError(null);
        setFxLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setFxError(err);
        setFxLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const onChange = (event) => {
      if (isDisplayCurrency(event.detail)) setCurrencyState(event.detail);
    };
    const onStorage = (event) => {
      if (event.key === DISPLAY_CURRENCY_STORAGE_KEY) {
        setCurrencyState(getStoredCurrency());
      }
    };
    window.addEventListener(CURRENCY_CHANGE_EVENT, onChange);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener(CURRENCY_CHANGE_EVENT, onChange);
      window.removeEventListener('storage', onStorage);
    };
  }, []);

  const setCurrency = useCallback((code) => {
    if (!isDisplayCurrency(code)) return;
    setCurrencyState(code);
    setStoredCurrency(code);
  }, []);

  return {
    currency,
    setCurrency,
    fx,
    rates: fx?.rates || null,
    fxError,
    fxLoading,
  };
}

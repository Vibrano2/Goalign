import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Info, RefreshCw } from 'lucide-react';
import { API_BASE_URL } from '../utils/api';
import { getAccessToken } from '../utils/authTokens';

const SYMBOLS = [
  { value: 'BTCUSDT', label: 'BTC' },
  { value: 'ETHUSDT', label: 'ETH' },
];

// Default view centres on the ATM strike: this many strikes below and
// above it (17 strikes total), instead of starting at the far
// in-the-money end of the chain.
const ATM_WINDOW = 8;

function isNumber(value) {
  return typeof value === 'number' && Number.isFinite(value);
}

function formatUsd(value) {
  if (!isNumber(value)) return '-';
  const decimals = Math.abs(value) >= 1 ? 2 : 4;
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(value);
}

function formatStrike(value) {
  if (!isNumber(value)) return '-';
  const decimals = Number.isInteger(value) ? 0 : 2;
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(value);
}

function formatIv(value) {
  if (!isNumber(value)) return '-';
  return `${(value * 100).toFixed(1)}%`;
}

function formatOpenInterest(value) {
  if (!isNumber(value)) return '-';
  if (Math.abs(value) < 1000) {
    return new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(value);
  }
  return new Intl.NumberFormat('en-US', {
    notation: 'compact',
    maximumFractionDigits: 1,
  }).format(value);
}

function formatAge(seconds) {
  if (!isNumber(seconds) || seconds < 0) return null;
  if (seconds < 60) return `${Math.round(seconds)}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)}h`;
  return `${Math.round(seconds / 86400)}d`;
}

function parseExpiry(value) {
  if (typeof value !== 'string') return null;
  const dateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (dateOnly) {
    return {
      date: new Date(Date.UTC(Number(dateOnly[1]), Number(dateOnly[2]) - 1, Number(dateOnly[3]))),
      utc: true,
    };
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : { date, utc: false };
}

function formatExpiry(value) {
  const parsed = parseExpiry(value);
  if (!parsed) return String(value);
  return new Intl.DateTimeFormat('en-GB', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    ...(parsed.utc ? { timeZone: 'UTC' } : {}),
  }).format(parsed.date);
}

function formatUpdated(value) {
  if (!value) return '-';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '-';
  return new Intl.DateTimeFormat(undefined, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(date);
}

function sourceLabel(source) {
  if (source === 'okx') return 'OKX';
  if (source === 'deribit') return 'Deribit';
  return source ? String(source) : '-';
}

function QuoteCell({ value, className = 'text-slate-300' }) {
  return (
    <td className={`whitespace-nowrap border-b border-slate-800/60 px-3 py-2.5 text-right font-mono ${className}`}>
      {formatUsd(value)}
    </td>
  );
}

function StatCell({ children }) {
  return (
    <td className="whitespace-nowrap border-b border-slate-800/60 px-3 py-2.5 text-right font-mono text-slate-400">
      {children}
    </td>
  );
}

async function paperFetch(path, options = {}) {
  const token = getAccessToken();
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers || {}),
    },
  });
  const payload = await res.json().catch(() => null);
  if (!res.ok) {
    throw new Error(payload?.error || 'Paper trading request failed.');
  }
  return payload;
}

function newIdempotencyKey() {
  return window.crypto?.randomUUID
    ? window.crypto.randomUUID()
    : `paper-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function formatCountdown(expiry) {
  const ms = new Date(expiry).getTime() - Date.now();
  if (Number.isNaN(ms)) return '-';
  if (ms <= 0) return 'Expired';
  const days = Math.floor(ms / 86400000);
  const hours = Math.floor((ms % 86400000) / 3600000);
  const minutes = Math.floor((ms % 3600000) / 60000);
  if (days > 0) return `${days}d ${hours}h`;
  if (hours > 0) return `${hours}h ${minutes}m`;
  return `${minutes}m`;
}

function MobileSide({ title, contract, titleClassName, quoteClassName, onBuy }) {
  const rows = [
    ['Mark', formatUsd(contract?.mark), 'font-black text-white'],
    ['Bid', formatUsd(contract?.bid), quoteClassName],
    ['Ask', formatUsd(contract?.ask), quoteClassName],
    ['IV', formatIv(contract?.iv), 'text-slate-300'],
    ['OI', formatOpenInterest(contract?.open_interest), 'text-slate-300'],
  ];
  return (
    <div className="rounded-xl border border-slate-800 bg-[#0D152D] p-3">
      <p className={`text-[11px] font-black uppercase tracking-wider ${titleClassName}`}>{title}</p>
      <dl className="mt-2 space-y-1.5">
        {rows.map(([label, value, valueClassName]) => (
          <div key={label} className="flex items-baseline justify-between gap-2">
            <dt className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
              {label}
            </dt>
            <dd className={`whitespace-nowrap font-mono text-xs font-semibold ${valueClassName}`}>
              {value}
            </dd>
          </div>
        ))}
      </dl>
      <button
        type="button"
        disabled={!contract || !isNumber(contract.ask)}
        onClick={onBuy}
        className="mt-3 min-h-11 w-full rounded-lg bg-[#00B4D8] px-3 py-2 text-xs font-black text-[#03045E] transition hover:bg-[#90E0EF] disabled:cursor-not-allowed disabled:opacity-40"
      >
        Paper Buy
      </button>
    </div>
  );
}

async function fetchChain(symbol, signal) {
  const res = await fetch(`${API_BASE_URL}/api/options/chain/${symbol}`, { signal });
  const payload = await res.json().catch(() => null);
  if (!res.ok) {
    throw new Error(
      payload?.error ||
        (res.status === 503
          ? 'Options market data is unavailable right now. Please try again shortly.'
          : 'Could not load the options chain. Please try again.')
    );
  }
  return payload;
}

export default function Options() {
  const [symbol, setSymbol] = useState('BTCUSDT');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [isFetching, setIsFetching] = useState(true);
  const [selectedExpiry, setSelectedExpiry] = useState(null);
  const [showAllStrikes, setShowAllStrikes] = useState(false);
  const [paperAccount, setPaperAccount] = useState(null);
  const [paperPositions, setPaperPositions] = useState([]);
  const [paperHistory, setPaperHistory] = useState([]);
  const [paperTab, setPaperTab] = useState('positions');
  const [paperError, setPaperError] = useState(null);
  const [ticket, setTicket] = useState(null);
  const [quantity, setQuantity] = useState('0.10');
  const [paperBusy, setPaperBusy] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const abortRef = useRef(null);
  const listRef = useRef(null);
  const scrolledToAtmRef = useRef(null);
  const cacheRef = useRef(new Map());
  const symbolRef = useRef(symbol);
  useEffect(() => {
    symbolRef.current = symbol;
  }, [symbol]);

  // Prefetch the other underlying in the background so switching BTC/ETH
  // is instant. The server caches each chain for 45s, so a prefetched
  // copy younger than that is reused without another provider call.
  const prefetchOther = useCallback((currentSymbol) => {
    const other = SYMBOLS.find((item) => item.value !== currentSymbol)?.value;
    if (!other) return;
    const cached = cacheRef.current.get(other);
    if (cached && Date.now() - cached.at < 40000) return;
    fetchChain(other)
      .then((payload) => cacheRef.current.set(other, { payload, at: Date.now() }))
      .catch(() => {});
  }, []);

  const load = useCallback(
    (force = false) => {
      const cached = cacheRef.current.get(symbol);
      if (cached && !force) {
        setData(cached.payload);
        setError(null);
        if (Date.now() - cached.at < 40000) {
          setIsFetching(false);
          prefetchOther(symbol);
          return Promise.resolve();
        }
      }
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      return fetchChain(symbol, controller.signal)
        .then((payload) => {
          cacheRef.current.set(symbol, { payload, at: Date.now() });
          if (symbolRef.current === symbol) {
            setData(payload);
            setError(null);
          }
          prefetchOther(symbol);
        })
        .catch((err) => {
          if (err?.name === 'AbortError' || symbolRef.current !== symbol) return;
          setError(
            err instanceof TypeError
              ? 'Could not reach the market data service. Check your connection and try again.'
              : err.message || 'Could not load the options chain. Please try again.'
          );
        })
        .finally(() => {
          if (abortRef.current === controller) {
            setIsFetching(false);
          }
        });
    },
    [symbol, prefetchOther]
  );

  useEffect(() => {
    load();
    return () => abortRef.current?.abort();
  }, [load]);

  const loadPaper = useCallback(async () => {
    if (!getAccessToken()) return;
    try {
      const [account, positions, history] = await Promise.all([
        paperFetch('/api/options/paper/account'),
        paperFetch('/api/options/paper/positions'),
        paperFetch('/api/options/paper/history'),
      ]);
      setPaperAccount(account);
      setPaperPositions(positions.positions || []);
      setPaperHistory(history.entries || []);
      setPaperError(null);
    } catch (err) {
      setPaperError(err.message);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    Promise.resolve().then(() => {
      if (!cancelled) loadPaper();
    });
    return () => {
      cancelled = true;
    };
  }, [loadPaper]);

  const openTicket = (row, optionType) => {
    const contract = row[optionType];
    if (!contract || !isNumber(contract.ask)) return;
    setTicket({ row, optionType, contract });
    setQuantity('0.10');
    setPaperError(null);
  };

  const submitBuy = async () => {
    if (!ticket) return;
    setPaperBusy(true);
    try {
      await paperFetch('/api/options/paper/buy', {
        method: 'POST',
        body: JSON.stringify({
          symbol,
          option_type: ticket.optionType,
          strike: String(ticket.row.strike),
          expiry: ticket.row.expiry,
          quantity,
          idempotency_key: newIdempotencyKey(),
        }),
      });
      setTicket(null);
      await loadPaper();
      setPaperTab('positions');
    } catch (err) {
      setPaperError(err.message);
    } finally {
      setPaperBusy(false);
    }
  };

  const closePosition = async (position) => {
    setPaperBusy(true);
    try {
      await paperFetch(`/api/options/paper/close/${position.id}`, {
        method: 'POST',
        body: JSON.stringify({ idempotency_key: newIdempotencyKey() }),
      });
      await loadPaper();
    } catch (err) {
      setPaperError(err.message);
    } finally {
      setPaperBusy(false);
    }
  };

  const resetPaper = async () => {
    setPaperBusy(true);
    try {
      await paperFetch('/api/options/paper/reset', {
        method: 'POST',
        body: JSON.stringify({ confirm: true }),
      });
      setConfirmReset(false);
      await loadPaper();
    } catch (err) {
      setPaperError(err.message);
    } finally {
      setPaperBusy(false);
    }
  };

  const handleSymbolChange = (nextSymbol) => {
    if (nextSymbol === symbol) return;
    const cached = cacheRef.current.get(nextSymbol);
    setSymbol(nextSymbol);
    setData(cached?.payload ?? null);
    setError(null);
    setSelectedExpiry(null);
    setIsFetching(!cached);
  };

  const handleRefresh = () => {
    setError(null);
    setIsFetching(true);
    load(true);
  };

  const expiries = useMemo(() => {
    const list = Array.isArray(data?.expiries) ? [...data.expiries] : [];
    return list.sort((a, b) => {
      const timeA = parseExpiry(a)?.date.getTime() ?? Number.POSITIVE_INFINITY;
      const timeB = parseExpiry(b)?.date.getTime() ?? Number.POSITIVE_INFINITY;
      return timeA - timeB;
    });
  }, [data]);

  const activeExpiry =
    selectedExpiry && expiries.includes(selectedExpiry) ? selectedExpiry : expiries[0] ?? null;

  const rows = useMemo(() => {
    if (!Array.isArray(data?.chain) || !activeExpiry) return [];
    return data.chain
      .filter((row) => row && row.expiry === activeExpiry && isNumber(row.strike))
      .sort((a, b) => a.strike - b.strike);
  }, [data, activeExpiry]);

  const markPrice = isNumber(data?.markPrice) ? data.markPrice : null;

  const atmIndex = useMemo(() => {
    if (markPrice === null || rows.length === 0) return -1;
    let closest = 0;
    rows.forEach((row, index) => {
      if (Math.abs(row.strike - markPrice) < Math.abs(rows[closest].strike - markPrice)) {
        closest = index;
      }
    });
    return closest;
  }, [rows, markPrice]);

  const atmStrike = atmIndex >= 0 ? rows[atmIndex].strike : null;

  // Near-ATM window: ATM_WINDOW strikes either side of ATM. Near the
  // ends of the chain the window shifts so it still shows a full
  // 2 * ATM_WINDOW + 1 strikes where the chain has that many. With no
  // mark price there is no ATM, so everything shows.
  const windowSize = ATM_WINDOW * 2 + 1;
  const canWindow = atmIndex >= 0 && rows.length > windowSize;
  const visibleRows = useMemo(() => {
    if (showAllStrikes || !canWindow) return rows;
    const start = Math.min(
      Math.max(atmIndex - ATM_WINDOW, 0),
      rows.length - windowSize
    );
    return rows.slice(start, start + windowSize);
  }, [rows, showAllStrikes, canWindow, atmIndex, windowSize]);

  // Start at ATM: once per symbol/expiry/view, bring the ATM row or
  // card into the middle of the viewport so it is visible immediately
  // instead of below the strikes under it. Refresh keeps the same key,
  // so it never yanks the page while the user is reading.
  useEffect(() => {
    if (showAllStrikes || atmIndex < 0 || visibleRows.length === 0) return;
    const key = `${symbol}|${activeExpiry}|near`;
    if (scrolledToAtmRef.current === key) return;
    const frame = requestAnimationFrame(() => {
      const candidates = listRef.current?.querySelectorAll('[data-atm-row="true"]') ?? [];
      const target = [...candidates].find((el) => el.offsetParent !== null);
      if (!target) return;
      scrolledToAtmRef.current = key;
      const rect = target.getBoundingClientRect();
      if (rect.top >= 0 && rect.bottom <= window.innerHeight) return;
      window.scrollTo({
        top: rect.top + window.scrollY - window.innerHeight / 2 + rect.height / 2,
        behavior: 'auto',
      });
    });
    return () => cancelAnimationFrame(frame);
  }, [symbol, activeExpiry, showAllStrikes, atmIndex, visibleRows]);

  const underlying =
    data?.underlying || SYMBOLS.find((item) => item.value === symbol)?.label || symbol;
  const age = formatAge(data?.age_seconds);
  const isLoading = isFetching && !data;

  return (
    <div className="min-h-screen bg-[#0D152D] p-4 pb-24 font-sans text-white md:p-6">
      <div className="mx-auto max-w-7xl space-y-4">
        <div className="rounded-2xl border border-slate-800 bg-[#131E3D] p-5 shadow-xl">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h1 className="text-2xl font-black tracking-tight">Options Chain</h1>
              <p className="mt-0.5 text-xs text-slate-400">
                Call and put quotes by strike and expiry.
              </p>
            </div>

            <dl className="flex flex-wrap items-stretch gap-3">
              <div className="rounded-xl border border-slate-700/60 bg-[#0D152D] px-4 py-2">
                <dt className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                  {underlying} Mark Price
                </dt>
                <dd className="text-base font-black text-white">{formatUsd(markPrice)}</dd>
              </div>
              <div className="rounded-xl border border-slate-700/60 bg-[#0D152D] px-4 py-2">
                <dt className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                  Source
                </dt>
                <dd className="text-base font-black text-white">{sourceLabel(data?.source)}</dd>
              </div>
              <div className="rounded-xl border border-slate-700/60 bg-[#0D152D] px-4 py-2">
                <dt className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                  Updated
                </dt>
                <dd className="flex flex-wrap items-center gap-2 text-sm font-bold text-white">
                  {formatUpdated(data?.fetched_at)}
                  {data?.stale && (
                    <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[10px] font-black uppercase tracking-wider text-amber-300">
                      Stale{age ? ` · ${age} old` : ''}
                    </span>
                  )}
                </dd>
              </div>
            </dl>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-3">
            <div
              className="flex rounded-xl border border-slate-700/60 bg-[#0D152D] p-1"
              role="group"
              aria-label="Underlying"
            >
              {SYMBOLS.map((item) => (
                <button
                  key={item.value}
                  type="button"
                  aria-pressed={symbol === item.value}
                  onClick={() => handleSymbolChange(item.value)}
                  className={`rounded-lg px-4 py-1.5 text-sm font-bold transition ${
                    symbol === item.value
                      ? 'bg-[#00B4D8] text-slate-950'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </div>

            <label className="flex items-center gap-2 rounded-xl border border-slate-700/60 bg-[#0D152D] px-3 py-2">
              <span className="text-xs font-semibold text-slate-400">Expiry</span>
              <select
                value={activeExpiry ?? ''}
                disabled={expiries.length === 0}
                onChange={(event) => setSelectedExpiry(event.target.value)}
                className="cursor-pointer bg-transparent text-sm font-bold text-white focus:outline-none disabled:cursor-not-allowed disabled:text-slate-500"
              >
                {expiries.length === 0 && <option value="">No expiries</option>}
                {expiries.map((expiry) => (
                  <option key={expiry} value={expiry} className="bg-[#0D152D] text-white">
                    {formatExpiry(expiry)}
                  </option>
                ))}
              </select>
            </label>

            <button
              type="button"
              onClick={handleRefresh}
              disabled={isFetching}
              className="flex items-center gap-2 rounded-xl border border-slate-700/60 bg-[#0D152D] px-4 py-2 text-sm font-bold text-slate-200 transition hover:border-[#00B4D8]/60 hover:text-white disabled:cursor-not-allowed disabled:opacity-60"
            >
              <RefreshCw className={`h-4 w-4 ${isFetching ? 'animate-spin text-[#00B4D8]' : ''}`} />
              Refresh
            </button>
          </div>
        </div>

        <div className="flex items-start gap-3 rounded-2xl border border-[#00B4D8]/40 bg-[#131E3D] px-5 py-4">
          <Info className="mt-0.5 h-5 w-5 shrink-0 text-[#00B4D8]" />
          <p className="text-sm font-semibold text-slate-200">
            Paper trading only. Long calls and puts with Paper USDT. No real money,
            no real balances, max loss is the premium plus paper fees.
          </p>
          <div className="ml-auto flex flex-wrap items-center gap-3">
            <p className="text-sm font-black text-[#CAF0F8]">
              {paperAccount
                ? `${formatUsd(Number(paperAccount.balance))} Paper USDT`
                : 'Sign in for 100,000 Paper USDT'}
            </p>
            {paperAccount && (
              <button
                type="button"
                onClick={() => setConfirmReset(true)}
                className="min-h-11 rounded-lg border border-[#90E0EF] px-3 py-2 text-xs font-black text-[#CAF0F8] hover:bg-[#0077B6]"
              >
                Reset paper
              </button>
            )}
          </div>
        </div>
        {paperError && (
          <p role="alert" className="rounded-xl border border-[#90E0EF] bg-[#03045E] px-4 py-3 text-sm font-semibold text-[#CAF0F8]">
            {paperError}
          </p>
        )}

        {error && data && (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-red-500/40 bg-[#131E3D] px-5 py-4"
          >
            <p className="flex items-center gap-2 text-sm font-semibold text-red-200">
              <AlertTriangle className="h-5 w-5 shrink-0 text-red-400" />
              Refresh failed: {error} Showing the last loaded chain.
            </p>
            <button
              type="button"
              onClick={handleRefresh}
              disabled={isFetching}
              className="rounded-lg bg-red-500 px-4 py-1.5 text-sm font-bold text-white transition hover:bg-red-400 disabled:cursor-not-allowed disabled:opacity-60"
            >
              Retry
            </button>
          </div>
        )}

        <div className="overflow-hidden rounded-2xl border border-slate-800 bg-[#131E3D] shadow-xl">
          {isLoading ? (
            <div className="px-5 py-16 text-center text-slate-400" aria-live="polite">
              <RefreshCw className="mx-auto mb-3 h-6 w-6 animate-spin text-[#00B4D8]" />
              <p className="text-sm font-semibold">Loading options chain...</p>
            </div>
          ) : error && !data ? (
            <div className="px-5 py-16 text-center" role="alert">
              <AlertTriangle className="mx-auto mb-3 h-7 w-7 text-red-400" />
              <p className="text-sm font-semibold text-slate-200">{error}</p>
              <button
                type="button"
                onClick={handleRefresh}
                disabled={isFetching}
                className="mt-4 rounded-xl bg-[#00B4D8] px-5 py-2 text-sm font-bold text-slate-950 transition hover:bg-[#33c3e3] disabled:cursor-not-allowed disabled:opacity-60"
              >
                Retry
              </button>
            </div>
          ) : expiries.length === 0 ? (
            <div className="px-5 py-16 text-center text-slate-400">
              <p className="text-sm font-semibold">
                No option expiries were returned for {underlying} right now.
              </p>
              <button
                type="button"
                onClick={handleRefresh}
                disabled={isFetching}
                className="mt-4 rounded-xl bg-[#00B4D8] px-5 py-2 text-sm font-bold text-slate-950 transition hover:bg-[#33c3e3] disabled:cursor-not-allowed disabled:opacity-60"
              >
                Refresh
              </button>
            </div>
          ) : rows.length === 0 ? (
            <div className="px-5 py-16 text-center text-slate-400">
              <p className="text-sm font-semibold">
                No contracts were returned for the {formatExpiry(activeExpiry)} expiry.
              </p>
            </div>
          ) : (
            <>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-[#0D152D] px-4 py-2.5">
              <p className="text-xs font-semibold text-slate-400" aria-live="polite">
                {canWindow && !showAllStrikes
                  ? `Showing ${visibleRows.length} of ${rows.length} strikes near ATM`
                  : `Showing all ${rows.length} strikes`}
              </p>
              {canWindow && (
                <button
                  type="button"
                  aria-pressed={showAllStrikes}
                  onClick={() => setShowAllStrikes((value) => !value)}
                  className="rounded-lg border border-slate-700/60 px-3 py-1.5 text-xs font-bold text-slate-200 transition hover:border-[#00B4D8]/60 hover:text-white"
                >
                  {showAllStrikes ? 'Near ATM' : 'Show all strikes'}
                </button>
              )}
            </div>
            <div ref={listRef}>
            <div className="divide-y divide-slate-800/60 md:hidden">
              {visibleRows.map((row) => {
                const isAtm = row.strike === atmStrike;
                return (
                  <article
                    key={`${row.expiry}-${row.strike}`}
                    data-atm-row={isAtm ? 'true' : undefined}
                    className={`p-3 ${isAtm ? 'bg-[#00B4D8]/10' : ''}`}
                  >
                    <div className="flex items-center justify-between gap-3 px-1">
                      <span className="text-[10px] font-black uppercase tracking-wider text-slate-500">
                        Strike
                      </span>
                      <span className="flex items-center gap-2 font-mono text-base font-black text-white">
                        {formatStrike(row.strike)}
                        {isAtm && (
                          <span className="rounded bg-[#00B4D8] px-1.5 py-0.5 text-[9px] font-black tracking-wider text-slate-950">
                            ATM
                          </span>
                        )}
                      </span>
                      <span className="w-10" aria-hidden="true" />
                    </div>
                    <div className="mt-2 grid grid-cols-2 gap-2">
                      <MobileSide
                        title="Calls"
                        contract={row.call}
                        titleClassName="text-[#90E0EF]"
                        quoteClassName="text-[#CAF0F8]"
                        onBuy={() => openTicket(row, 'call')}
                      />
                      <MobileSide
                        title="Puts"
                        contract={row.put}
                        titleClassName="text-[#90E0EF]"
                        quoteClassName="text-[#CAF0F8]"
                        onBuy={() => openTicket(row, 'put')}
                      />
                    </div>
                  </article>
                );
              })}
            </div>
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full min-w-[920px] border-separate border-spacing-0 text-xs">
                <caption className="sr-only">
                  {underlying} options chain for expiry {formatExpiry(activeExpiry)}
                </caption>
                <thead>
                  <tr className="bg-[#0D152D] text-[11px] font-black uppercase tracking-wider">
                    <th scope="colgroup" colSpan={5} className="border-b border-slate-800 px-3 py-2.5 text-center text-emerald-400">
                      Calls
                    </th>
                    <th
                      scope="col"
                      className="sticky left-0 z-20 border-x border-b border-slate-700 bg-[#0D152D] px-4 py-2.5 text-center text-white shadow-[8px_0_12px_-8px_rgba(0,0,0,0.8)]"
                    >
                      Strike
                    </th>
                    <th scope="colgroup" colSpan={5} className="border-b border-slate-800 px-3 py-2.5 text-center text-red-400">
                      Puts
                    </th>
                  </tr>
                  <tr className="bg-[#0D152D] text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    <th scope="col" className="border-b border-slate-800 px-3 py-2 text-right">Bid</th>
                    <th scope="col" className="border-b border-slate-800 px-3 py-2 text-right">Ask</th>
                    <th scope="col" className="border-b border-slate-800 px-3 py-2 text-right">Mark</th>
                    <th scope="col" className="border-b border-slate-800 px-3 py-2 text-right">IV</th>
                    <th scope="col" className="border-b border-slate-800 px-3 py-2 text-right">OI</th>
                    <th
                      scope="col"
                      className="sticky left-0 z-20 border-x border-b border-slate-700 bg-[#0D152D] px-4 py-2 text-center text-slate-300 shadow-[8px_0_12px_-8px_rgba(0,0,0,0.8)]"
                    >
                      USD
                    </th>
                    <th scope="col" className="border-b border-slate-800 px-3 py-2 text-right">Mark</th>
                    <th scope="col" className="border-b border-slate-800 px-3 py-2 text-right">Bid</th>
                    <th scope="col" className="border-b border-slate-800 px-3 py-2 text-right">Ask</th>
                    <th scope="col" className="border-b border-slate-800 px-3 py-2 text-right">IV</th>
                    <th scope="col" className="border-b border-slate-800 px-3 py-2 text-right">OI</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleRows.map((row) => {
                    const isAtm = row.strike === atmStrike;
                    return (
                      <tr
                        key={`${row.expiry}-${row.strike}`}
                        data-atm-row={isAtm ? 'true' : undefined}
                        className={isAtm ? 'bg-[#00B4D8]/10' : 'hover:bg-[#0D152D]/60'}
                      >
                        <QuoteCell value={row.call?.bid} className="font-semibold text-emerald-400" />
                        <td className="whitespace-nowrap border-b border-slate-800/60 px-3 py-2.5 text-right font-mono"><button type="button" disabled={!isNumber(row.call?.ask)} onClick={() => openTicket(row, 'call')} className="min-h-11 rounded-lg bg-[#00B4D8] px-2 py-1 font-black text-[#03045E] disabled:opacity-40" aria-label={`Paper buy call strike ${row.strike}`}>{formatUsd(row.call?.ask)}</button></td>
                        <QuoteCell value={row.call?.mark} className="font-bold text-white" />
                        <StatCell>{formatIv(row.call?.iv)}</StatCell>
                        <StatCell>{formatOpenInterest(row.call?.open_interest)}</StatCell>
                        <td
                          className={`sticky left-0 z-10 whitespace-nowrap border-x border-b border-slate-700 px-4 py-2.5 text-center font-mono font-black text-white shadow-[8px_0_12px_-8px_rgba(0,0,0,0.8)] ${
                            isAtm ? 'bg-[#16324F]' : 'bg-[#0D152D]'
                          }`}
                        >
                          {formatStrike(row.strike)}
                          {isAtm && (
                            <span className="ml-2 rounded bg-[#00B4D8] px-1.5 py-0.5 align-middle text-[9px] font-black tracking-wider text-slate-950">
                              ATM
                            </span>
                          )}
                        </td>
                        <QuoteCell value={row.put?.mark} className="font-bold text-white" />
                        <QuoteCell value={row.put?.bid} className="font-semibold text-red-400" />
                        <td className="whitespace-nowrap border-b border-slate-800/60 px-3 py-2.5 text-right font-mono"><button type="button" disabled={!isNumber(row.put?.ask)} onClick={() => openTicket(row, 'put')} className="min-h-11 rounded-lg bg-[#00B4D8] px-2 py-1 font-black text-[#03045E] disabled:opacity-40" aria-label={`Paper buy put strike ${row.strike}`}>{formatUsd(row.put?.ask)}</button></td>
                        <StatCell>{formatIv(row.put?.iv)}</StatCell>
                        <StatCell>{formatOpenInterest(row.put?.open_interest)}</StatCell>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            </div>
            </>
          )}
        </div>

        <section className="rounded-2xl border border-[#0077B6] bg-[#03045E] p-4 text-[#CAF0F8] shadow-xl">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-lg font-black">Paper positions and history</h2>
            <div className="flex rounded-xl border border-[#0077B6] p-1" role="tablist" aria-label="Paper records">
              {['positions', 'history'].map((tab) => (
                <button
                  key={tab}
                  type="button"
                  role="tab"
                  aria-selected={paperTab === tab}
                  onClick={() => setPaperTab(tab)}
                  className={`min-h-11 rounded-lg px-4 py-2 text-sm font-black capitalize ${paperTab === tab ? 'bg-[#00B4D8] text-[#03045E]' : 'text-[#90E0EF]'}`}
                >
                  {tab}
                </button>
              ))}
            </div>
          </div>
          {!paperAccount ? (
            <p className="mt-4 text-sm font-semibold text-[#90E0EF]">
              Sign in to start paper trading with 100,000 Paper USDT.
            </p>
          ) : paperTab === 'positions' ? (
            paperPositions.length === 0 ? (
              <p className="mt-4 text-sm font-semibold text-[#90E0EF]">
                No paper positions yet. Tap Paper Buy on a call or put.
              </p>
            ) : (
              <div className="mt-4 grid gap-3 md:grid-cols-2">
                {paperPositions.map((position) => (
                  <article key={position.id} className="rounded-xl border border-[#0077B6] bg-[#0077B6]/20 p-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <h3 className="font-black">
                        Paper {position.underlying} {position.option_type} {formatStrike(Number(position.strike))}
                      </h3>
                      <span className="rounded bg-[#00B4D8] px-2 py-0.5 text-[10px] font-black uppercase text-[#03045E]">
                        {position.status.replaceAll('_', ' ')}
                      </span>
                    </div>
                    <dl className="mt-2 grid grid-cols-2 gap-2 text-xs">
                      <div><dt className="text-[#90E0EF]">Quantity</dt><dd className="font-mono font-bold">{position.quantity}</dd></div>
                      <div><dt className="text-[#90E0EF]">Entry</dt><dd className="font-mono font-bold">{formatUsd(Number(position.entry_price))}</dd></div>
                      <div><dt className="text-[#90E0EF]">Mark</dt><dd className="font-mono font-bold">{position.mark_price ? formatUsd(Number(position.mark_price)) : '-'}</dd></div>
                      <div><dt className="text-[#90E0EF]">Expiry in</dt><dd className="font-mono font-bold">{formatCountdown(position.expiry)}</dd></div>
                      <div><dt className="text-[#90E0EF]">Unrealized PnL</dt><dd className="font-mono font-bold">{position.unrealized_pnl ? formatUsd(Number(position.unrealized_pnl)) : '-'}</dd></div>
                      <div><dt className="text-[#90E0EF]">Realized PnL</dt><dd className="font-mono font-bold">{position.realized_pnl ? formatUsd(Number(position.realized_pnl)) : '-'}</dd></div>
                    </dl>
                    {position.status === 'open' && (
                      <button
                        type="button"
                        disabled={paperBusy}
                        onClick={() => closePosition(position)}
                        className="mt-3 min-h-11 w-full rounded-lg bg-[#00B4D8] px-3 py-2 text-sm font-black text-[#03045E] disabled:opacity-50"
                      >
                        Close at bid (paper)
                      </button>
                    )}
                  </article>
                ))}
              </div>
            )
          ) : paperHistory.length === 0 ? (
            <p className="mt-4 text-sm font-semibold text-[#90E0EF]">No paper history yet.</p>
          ) : (
            <ul className="mt-4 divide-y divide-[#0077B6]">
              {paperHistory.map((entry) => (
                <li key={entry.id} className="flex flex-wrap justify-between gap-2 py-3 text-sm">
                  <span>
                    <strong className="capitalize">{entry.entry_type.replaceAll('_', ' ')}</strong>
                    <span className="block text-xs text-[#90E0EF]">{entry.description}</span>
                  </span>
                  <span className="text-right font-mono font-bold">
                    {formatUsd(Number(entry.amount))}
                    <span className="block text-xs text-[#90E0EF]">
                      Balance {formatUsd(Number(entry.balance_after))} Paper USDT
                    </span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <p className="px-1 text-[11px] text-slate-500">
          IV is implied volatility. OI is open interest. Prices are shown in USD. A dash means the
          source did not provide that value. Paper fee is 0.03% of premium or proceeds.
        </p>

        {ticket && (
          <div className="fixed inset-0 z-50 flex items-end justify-center bg-[#03045E]/80 p-3 sm:items-center" role="dialog" aria-modal="true" aria-label="Paper buy ticket">
            <div className="w-full max-w-md rounded-2xl border border-[#0077B6] bg-[#03045E] p-5 text-[#CAF0F8] shadow-xl">
              <h2 className="text-xl font-black">
                Paper buy {underlying} {ticket.optionType}
              </h2>
              <p className="mt-1 text-sm text-[#90E0EF]">
                Strike {formatStrike(ticket.row.strike)}, expiry {formatExpiry(ticket.row.expiry)}.
                Long only. Max loss is premium plus paper fees.
              </p>
              <dl className="mt-4 space-y-2 text-sm">
                <div className="flex justify-between"><dt>Ask price</dt><dd className="font-mono font-black">{formatUsd(ticket.contract.ask)}</dd></div>
                <div className="flex justify-between"><dt>Paper balance</dt><dd className="font-mono font-black">{paperAccount ? `${formatUsd(Number(paperAccount.balance))} Paper USDT` : 'Sign in required'}</dd></div>
              </dl>
              <label className="mt-4 block text-sm font-bold">
                Quantity (0.01 to 10 contracts)
                <input
                  type="number"
                  min="0.01"
                  max="10"
                  step="0.01"
                  value={quantity}
                  onChange={(event) => setQuantity(event.target.value)}
                  className="mt-2 min-h-11 w-full rounded-xl border border-[#0077B6] bg-[#0077B6]/20 px-3 py-2 font-mono text-white"
                />
              </label>
              {(() => {
                const qty = Number(quantity);
                const premium = Number.isFinite(qty) ? ticket.contract.ask * qty : 0;
                const fee = premium * 0.0003;
                return (
                  <dl className="mt-4 space-y-2 text-sm">
                    <div className="flex justify-between"><dt>Premium</dt><dd className="font-mono font-bold">{formatUsd(premium)} Paper USDT</dd></div>
                    <div className="flex justify-between"><dt>Paper fee 0.03%</dt><dd className="font-mono font-bold">{formatUsd(fee)}</dd></div>
                    <div className="flex justify-between border-t border-[#0077B6] pt-2"><dt>Total paper debit</dt><dd className="font-mono font-black">{formatUsd(premium + fee)}</dd></div>
                  </dl>
                );
              })()}
              <div className="mt-5 grid grid-cols-2 gap-3">
                <button type="button" onClick={() => setTicket(null)} className="min-h-11 rounded-xl border border-[#90E0EF] px-4 py-2 font-black text-[#CAF0F8]">
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={paperBusy || !paperAccount}
                  onClick={submitBuy}
                  className="min-h-11 rounded-xl bg-[#00B4D8] px-4 py-2 font-black text-[#03045E] disabled:opacity-50"
                >
                  {paperBusy ? 'Buying...' : 'Paper Buy'}
                </button>
              </div>
            </div>
          </div>
        )}

        {confirmReset && (
          <div className="fixed inset-0 z-50 flex items-end justify-center bg-[#03045E]/80 p-3 sm:items-center" role="dialog" aria-modal="true" aria-label="Confirm paper reset">
            <div className="w-full max-w-md rounded-2xl border border-[#0077B6] bg-[#03045E] p-5 text-[#CAF0F8]">
              <h2 className="text-xl font-black">Reset paper account?</h2>
              <p className="mt-2 text-sm text-[#90E0EF]">
                Balance returns to 100,000 Paper USDT and open paper positions close by reset.
                Real balances are not affected.
              </p>
              <div className="mt-5 grid grid-cols-2 gap-3">
                <button type="button" onClick={() => setConfirmReset(false)} className="min-h-11 rounded-xl border border-[#90E0EF] px-4 py-2 font-black">
                  Cancel
                </button>
                <button type="button" disabled={paperBusy} onClick={resetPaper} className="min-h-11 rounded-xl bg-[#00B4D8] px-4 py-2 font-black text-[#03045E] disabled:opacity-50">
                  Reset paper
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Info, RefreshCw } from 'lucide-react';
import { API_BASE_URL } from '../utils/api';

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

function MobileSide({ title, contract, titleClassName, quoteClassName }) {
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
            Live market data for information only. Options trading is not available on Goaling yet.
          </p>
        </div>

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
                        titleClassName="text-emerald-400"
                        quoteClassName="text-emerald-400"
                      />
                      <MobileSide
                        title="Puts"
                        contract={row.put}
                        titleClassName="text-red-400"
                        quoteClassName="text-red-400"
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
                        <QuoteCell value={row.call?.ask} className="font-semibold text-emerald-400" />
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
                        <QuoteCell value={row.put?.ask} className="font-semibold text-red-400" />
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

        <p className="px-1 text-[11px] text-slate-500">
          IV is implied volatility. OI is open interest. Prices are shown in USD. A dash means the
          source did not provide that value.
        </p>
      </div>
    </div>
  );
}

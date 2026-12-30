import { useEffect, useMemo, useState } from 'react';
import { API_BASE_URL } from '../utils/api';

// Home market widgets row.
//
// Data: GET {API_BASE_URL}/api/market/widgets
//   { fear_greed: { value, classification, timestamp, source,
//                   attribution, fetched_at, stale } | null,
//     global: { total_market_cap_usd, btc_dominance, eth_dominance,
//               source, attribution, fetched_at, stale } | null,
//     global_available: bool }
//
// Top movers are derived from the `coins` prop (the listed markets
// Home already loaded), never from a separate universe, and the
// card says so. The global card renders only when the backend
// reports global_available with data present; otherwise it is
// hidden entirely rather than shown empty.

const CARD_CLASS =
  'min-w-0 h-full rounded-xl bg-white shadow-sm border border-palette-100 p-4 sm:p-5';

// Solid scale segments, extreme fear to extreme greed, in the
// exact brand palette only (no gold, no gradients).
const SCALE_SEGMENTS = [
  { label: 'Extreme fear', color: '#03045E' },
  { label: 'Fear', color: '#0077B6' },
  { label: 'Neutral', color: '#00B4D8' },
  { label: 'Greed', color: '#90E0EF' },
  { label: 'Extreme greed', color: '#CAF0F8' },
];

function StaleBadge() {
  return (
    <span className="shrink-0 rounded-full bg-palette-100 px-2 py-0.5 text-[11px] font-bold text-primary">
      May be out of date
    </span>
  );
}

function CardTitle({ children, stale }) {
  return (
    <div className="flex items-start justify-between gap-2 min-w-0">
      <h3 className="text-sm font-bold text-primary min-w-0">{children}</h3>
      {stale ? <StaleBadge /> : null}
    </div>
  );
}

function formatCompactUSD(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return null;
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    notation: 'compact',
    maximumFractionDigits: 2,
  }).format(n);
}

function formatPercent(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return null;
  return `${n.toFixed(1)}%`;
}

function formatTimestamp(value) {
  if (value == null) return null;
  const date =
    typeof value === 'number'
      ? new Date(value > 1e12 ? value : value * 1000)
      : new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return date.toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

function FearGreedCard({ data, loading, error }) {
  const value =
    data && Number.isFinite(Number(data.value))
      ? Math.min(100, Math.max(0, Number(data.value)))
      : null;
  const updated = data ? formatTimestamp(data.timestamp) : null;
  return (
    <div className={CARD_CLASS}>
      <CardTitle stale={Boolean(data?.stale)}>Fear &amp; Greed</CardTitle>
      {loading ? (
        <div className="mt-3 space-y-3" aria-label="Loading Fear and Greed">
          <div className="h-10 w-24 animate-pulse rounded bg-palette-100" />
          <div className="h-3 w-full animate-pulse rounded bg-palette-100" />
          <div className="h-4 w-40 animate-pulse rounded bg-palette-100" />
        </div>
      ) : error || !data || value === null ? (
        <p className="mt-3 text-sm text-secondary">
          Fear &amp; Greed data unavailable right now.
        </p>
      ) : (
        <>
          <div className="mt-2 flex flex-wrap items-baseline gap-x-2 gap-y-1 min-w-0">
            <span className="text-4xl font-extrabold text-primary">
              {Math.round(value)}
            </span>
            <span className="text-sm font-semibold text-secondary">
              / 100
            </span>
            {data.classification && (
              <span className="text-sm font-bold text-secondary">
                {data.classification}
              </span>
            )}
          </div>
          <div
            className="relative mt-3"
            role="img"
            aria-label={`Fear and Greed value ${Math.round(value)} out of 100${
              data.classification ? `, ${data.classification}` : ''
            }`}
          >
            <div className="flex gap-1" aria-hidden="true">
              {SCALE_SEGMENTS.map((segment) => (
                <span
                  key={segment.label}
                  className="h-2.5 flex-1 rounded-full"
                  style={{ backgroundColor: segment.color }}
                />
              ))}
            </div>
            <span
              aria-hidden="true"
              className="absolute top-1/2 h-4 w-1.5 -translate-x-1/2 -translate-y-1/2 rounded bg-primary ring-2 ring-white"
              style={{ left: `${value}%` }}
            />
          </div>
          <div
            className="mt-1.5 flex justify-between text-[11px] font-semibold text-secondary"
            aria-hidden="true"
          >
            <span>Extreme fear</span>
            <span>Extreme greed</span>
          </div>
          <p className="mt-3 text-xs text-secondary">
            Fear &amp; Greed Index by Alternative.me
            {updated ? ` · Updated ${updated}` : ''}
          </p>
        </>
      )}
    </div>
  );
}

function MoverRows({ title, coins, onSelectCoin, emptyText }) {
  return (
    <div className="min-w-0">
      <h4 className="text-xs font-bold uppercase tracking-wide text-secondary">
        {title}
      </h4>
      {coins.length === 0 ? (
        <p className="mt-1.5 text-xs text-secondary">{emptyText}</p>
      ) : (
        <ul className="mt-1.5 space-y-1.5">
          {coins.map((coin) => {
            const change = Number(coin.price_change_percentage_24h);
            const positive = change >= 0;
            const row = (
              <>
                <span className="font-bold uppercase truncate text-primary">
                  {coin.symbol}
                </span>
                <span
                  className={`ml-auto shrink-0 font-semibold ${
                    positive ? 'text-secondary' : 'text-primary'
                  }`}
                >
                  {positive ? '+' : ''}
                  {change.toFixed(2)}%
                </span>
              </>
            );
            return (
              <li key={coin.id} className="min-w-0">
                {onSelectCoin ? (
                  <button
                    type="button"
                    onClick={() => onSelectCoin(coin)}
                    className="flex w-full items-center gap-2 text-sm min-w-0 hover:underline"
                  >
                    {row}
                  </button>
                ) : (
                  <span className="flex items-center gap-2 text-sm min-w-0">
                    {row}
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function TopMoversCard({ coins, marketLoading, onSelectCoin }) {
  const { gainers, losers } = useMemo(() => {
    const ranked = (coins || []).filter((coin) =>
      Number.isFinite(Number(coin?.price_change_percentage_24h))
    );
    const sorted = [...ranked].sort(
      (a, b) =>
        Number(b.price_change_percentage_24h) -
        Number(a.price_change_percentage_24h)
    );
    return {
      gainers: sorted
        .filter((coin) => Number(coin.price_change_percentage_24h) > 0)
        .slice(0, 3),
      losers: sorted
        .filter((coin) => Number(coin.price_change_percentage_24h) < 0)
        .slice(-3)
        .reverse(),
    };
  }, [coins]);

  return (
    <div className={CARD_CLASS}>
      <CardTitle>Top movers (listed markets, 24h)</CardTitle>
      {marketLoading ? (
        <div className="mt-3 space-y-2" aria-label="Loading top movers">
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <div key={i} className="h-5 animate-pulse rounded bg-palette-100" />
          ))}
        </div>
      ) : !coins || coins.length === 0 ? (
        <p className="mt-3 text-sm text-secondary">
          Market data unavailable right now.
        </p>
      ) : (
        <>
          <div className="mt-3 grid grid-cols-2 gap-4 min-w-0">
            <MoverRows
              title="Gainers"
              coins={gainers}
              onSelectCoin={onSelectCoin}
              emptyText="No gainers right now."
            />
            <MoverRows
              title="Losers"
              coins={losers}
              onSelectCoin={onSelectCoin}
              emptyText="No losers right now."
            />
          </div>
          <p className="mt-3 text-xs text-secondary">
            From {coins.length} listed pairs on Goaling.
          </p>
        </>
      )}
    </div>
  );
}

function GlobalCard({ data }) {
  const marketCap = formatCompactUSD(data.total_market_cap_usd);
  const btcDominance = formatPercent(data.btc_dominance);
  const ethDominance = formatPercent(data.eth_dominance);
  const attribution = data.attribution || data.source || null;
  return (
    <div className={CARD_CLASS}>
      <CardTitle stale={Boolean(data.stale)}>Global market</CardTitle>
      <dl className="mt-3 space-y-3">
        {marketCap && (
          <div className="min-w-0">
            <dt className="text-xs font-semibold text-secondary">
              Total market cap
            </dt>
            <dd className="text-2xl font-extrabold text-primary truncate">
              {marketCap}
            </dd>
          </div>
        )}
        <div className="flex flex-wrap gap-x-6 gap-y-2 min-w-0">
          {btcDominance && (
            <div className="min-w-0">
              <dt className="text-xs font-semibold text-secondary">
                BTC dominance
              </dt>
              <dd className="text-lg font-bold text-primary">
                {btcDominance}
              </dd>
            </div>
          )}
          {ethDominance && (
            <div className="min-w-0">
              <dt className="text-xs font-semibold text-secondary">
                ETH dominance
              </dt>
              <dd className="text-lg font-bold text-primary">
                {ethDominance}
              </dd>
            </div>
          )}
        </div>
      </dl>
      {attribution && (
        <p className="mt-3 text-xs text-secondary">{attribution}</p>
      )}
    </div>
  );
}

export default function HomeWidgets({
  coins = [],
  marketLoading = false,
  onSelectCoin = null,
}) {
  const [widgets, setWidgets] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${API_BASE_URL}/api/market/widgets`, {
      signal: controller.signal,
    })
      .then(async (res) => {
        if (!res.ok) {
          throw new Error(`Widgets unavailable (HTTP ${res.status})`);
        }
        return res.json();
      })
      .then((data) => {
        setWidgets(data);
        setError(null);
        setLoading(false);
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setError(err);
        setLoading(false);
      });
    return () => controller.abort();
  }, []);

  const globalData =
    !loading && widgets?.global_available && widgets?.global
      ? widgets.global
      : null;

  // While loading, reserve the three-card row at a fixed height so
  // the Markets section below does not jump. If the global card
  // turns out to be unavailable, the row settles to two cards.
  if (loading) {
    return (
      <section
        aria-label="Market overview"
        className="mt-5 grid grid-cols-1 gap-3 md:grid-cols-3"
      >
        {[0, 1, 2].map((i) => (
          <div
            key={i}
            className="h-48 animate-pulse rounded-xl bg-white border border-palette-100"
            aria-label="Loading market widgets"
          />
        ))}
      </section>
    );
  }

  return (
    <section
      aria-label="Market overview"
      className={`mt-5 grid grid-cols-1 gap-3 ${
        globalData ? 'md:grid-cols-3' : 'md:grid-cols-2'
      }`}
    >
      <FearGreedCard
        data={widgets?.fear_greed || null}
        loading={false}
        error={error}
      />
      <TopMoversCard
        coins={coins}
        marketLoading={marketLoading}
        onSelectCoin={onSelectCoin}
      />
      {globalData && <GlobalCard data={globalData} />}
    </section>
  );
}

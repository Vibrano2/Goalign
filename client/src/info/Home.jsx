import { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ArrowDownToLine,
  ArrowLeftRight,
  ArrowUpFromLine,
  Crown,
  Eye,
  EyeOff,
  HelpCircle,
  Plus,
  Search,
  Star,
  TrendingUp,
} from 'lucide-react';
import useAuthStore from '../store/useAuthStore';
import useWalletBalances from '../hooks/useWalletBalances';
import { formatUSD } from '../utils/balances';
import {
  fetchMarketData,
  getSavedWatchlist,
  toggleWatchlistCoin,
} from '../services/marketService';
import { AVAILABLE_SYMBOLS } from '../utils/symbols';
import HomeWidgets from '../components/HomeWidgets';
import CurrencySelector from '../components/CurrencySelector';
import { formatFiat, fxLabel, useDisplayCurrency } from '../utils/fiat';

const TABS = ['Favorites', 'Spot', 'Futures'];

function Sparkline({ data, positive }) {
  if (!data || data.length < 2) return null;
  const min = Math.min(...data);
  const max = Math.max(...data);
  const range = max - min || 1;
  const width = 96;
  const height = 28;
  const points = data
    .map((val, i) => {
      const x = (i / (data.length - 1)) * width;
      const y = height - ((val - min) / range) * height;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="h-7 w-24 max-w-full"
      aria-hidden="true"
      preserveAspectRatio="none"
    >
      <polyline
        fill="none"
        stroke={positive ? '#10B981' : '#EF4444'}
        strokeWidth="1.5"
        points={points}
      />
    </svg>
  );
}

function CoinIcon({ coin, size = 'w-9 h-9' }) {
  return (
    <div className={`relative ${size} shrink-0`}>
      <div className="absolute inset-0 rounded-full bg-blue-100 text-primary flex items-center justify-center font-bold text-xs">
        {coin.symbol.charAt(0).toUpperCase()}
      </div>
      {coin.image && (
        <img
          src={coin.image}
          alt=""
          className={`absolute inset-0 ${size} rounded-full object-cover z-10`}
          referrerPolicy="no-referrer"
          onError={(e) => {
            e.currentTarget.style.display = 'none';
          }}
        />
      )}
    </div>
  );
}

function formatPrice(price) {
  if (typeof price !== 'number' || !Number.isFinite(price)) return '—';
  return `$${price.toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: price < 1 ? 6 : 2,
  })}`;
}

const Home = () => {
  const navigate = useNavigate();
  const { user } = useAuthStore();
  const [coins, setCoins] = useState([]);
  const [search, setSearch] = useState('');
  const [activeTab, setActiveTab] = useState('Spot');
  const [marketLoading, setMarketLoading] = useState(true);
  const [marketError, setMarketError] = useState(null);
  const [hideBalances, setHideBalances] = useState(false);
  const [favorites, setFavorites] = useState(() => getSavedWatchlist());
  // Display-only fiat equivalents (reference rates, never balances).
  const { currency, setCurrency, fx, rates, fxError } =
    useDisplayCurrency();
  const fiatEquivalent = (usd) =>
    currency !== 'USD' ? formatFiat(usd, currency, rates) : null;

  // Same shared balance calculation as Wallet/Profile. Never hardcoded.
  const {
    valuation,
    isLoading: balancesLoading,
    error: balancesError,
    priceError,
    reload: reloadBalances,
  } = useWalletBalances(user);

  const loadMarket = useCallback(async () => {
    setMarketLoading(true);
    const result = await fetchMarketData();
    setCoins(result.coins || []);
    setMarketError(result.error || null);
    setMarketLoading(false);
  }, []);

  useEffect(() => {
    // Fetch-on-mount; setState happens after the awaited request.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    loadMarket();
  }, [loadMarket]);

  const goProtected = (path) => navigate(user ? path : '/login');

  const toggleFavorite = (coinId) => {
    setFavorites(toggleWatchlistCoin(coinId));
  };

  const spotPair = (coin) => `${coin.symbol.toUpperCase()}USDT`;
  const openSpot = (coin) => {
    const pair = spotPair(coin);
    goProtected(
      AVAILABLE_SYMBOLS.includes(pair) ? `/trade?symbol=${pair}` : '/trade'
    );
  };

  const futuresCoins = useMemo(
    () =>
      coins.filter((c) => AVAILABLE_SYMBOLS.includes(spotPair(c))),
    [coins]
  );

  const tabCoins = useMemo(() => {
    let result;
    if (activeTab === 'Favorites') {
      result = coins.filter((c) => favorites.includes(c.id));
    } else if (activeTab === 'Futures') {
      result = futuresCoins;
    } else {
      result = coins;
    }
    const q = search.trim().toLowerCase();
    if (q) {
      result = result.filter(
        (c) =>
          c.name.toLowerCase().includes(q) ||
          c.symbol.toLowerCase().includes(q)
      );
    }
    return result;
  }, [coins, futuresCoins, favorites, activeTab, search]);

  const topCoins = coins.slice(0, 4);
  const initial = (
    user?.displayName?.charAt(0) ||
    user?.email?.charAt(0) ||
    ''
  ).toUpperCase();

  const quickActions = [
    { label: 'Deposit', icon: ArrowDownToLine, path: '/wallet?tab=deposit' },
    { label: 'Withdraw', icon: ArrowUpFromLine, path: '/wallet?tab=withdraw' },
    { label: 'P2P', icon: ArrowLeftRight, path: '/p2p' },
    { label: 'VIP', icon: Crown, path: '/vip' },
  ];

  return (
    <div className="min-h-screen bg-background text-primary w-full max-w-full overflow-x-clip">
      {/* Top: avatar, market search, help (no notifications system exists) */}
      <div className="bg-primary text-white">
        <div className="mx-auto w-full max-w-6xl min-w-0 px-4 pt-4 pb-6">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => goProtected('/profile')}
              aria-label={user ? 'Open profile' : 'Log in'}
              className="w-10 h-10 shrink-0 rounded-full bg-secondary flex items-center justify-center font-bold text-white"
            >
              {user && initial ? initial : <span aria-hidden="true">G</span>}
            </button>
            <div className="relative flex-1 min-w-0">
              <Search
                size={16}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-blue-200"
                aria-hidden="true"
              />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search markets"
                aria-label="Search markets"
                className="w-full min-w-0 rounded-full bg-white/10 border border-white/15 py-2 pl-9 pr-4 text-sm text-white placeholder:text-blue-200 focus:outline-none focus:ring-2 focus:ring-accent"
              />
            </div>
            <button
              type="button"
              onClick={() => navigate('/help')}
              aria-label="Help center"
              className="shrink-0 text-blue-100 hover:text-white"
            >
              <HelpCircle size={22} />
            </button>
          </div>

          {/* Total asset value */}
          <div className="mt-6 min-w-0">
            <div className="flex items-center gap-2 text-sm text-blue-200">
              <span>Total asset value (est.)</span>
              {user && (
                <button
                  type="button"
                  onClick={() => setHideBalances((v) => !v)}
                  aria-label={hideBalances ? 'Show balances' : 'Hide balances'}
                  className="text-blue-200 hover:text-white"
                >
                  {hideBalances ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              )}
              <CurrencySelector
                currency={currency}
                onChange={setCurrency}
                tone="dark"
                className="ml-auto shrink-0"
              />
            </div>

            {!user ? (
              <div className="mt-2 min-w-0">
                <p className="text-blue-100 text-sm">
                  Log in to see your balance and trade.
                </p>
                <div className="mt-3 flex flex-wrap gap-3">
                  <button
                    type="button"
                    onClick={() => navigate('/register')}
                    className="bg-accent text-primary px-5 py-2.5 rounded-md font-bold hover:shadow-[0_0_20px_rgba(0,180,216,0.4)] transition"
                  >
                    Create account
                  </button>
                  <button
                    type="button"
                    onClick={() => navigate('/login')}
                    className="border border-white/30 px-5 py-2.5 rounded-md font-semibold hover:bg-white/10 transition"
                  >
                    Log in
                  </button>
                </div>
              </div>
            ) : balancesLoading && !valuation ? (
              <div
                className="mt-3 h-10 w-48 max-w-full animate-pulse rounded bg-white/15"
                aria-label="Loading balance"
              />
            ) : balancesError && !valuation ? (
              <div className="mt-2 text-sm text-blue-100">
                <p>Couldn&apos;t load your balance.</p>
                <button
                  type="button"
                  onClick={reloadBalances}
                  className="mt-2 underline font-semibold text-white"
                >
                  Retry
                </button>
              </div>
            ) : (
              <div className="mt-1 flex flex-wrap items-end justify-between gap-3 min-w-0">
                <div className="min-w-0">
                  <button
                    type="button"
                    onClick={() => navigate('/wallet')}
                    className="text-3xl sm:text-4xl font-extrabold tracking-tight truncate max-w-full text-left"
                  >
                    {hideBalances ? '••••••' : formatUSD(valuation?.totalUSD)}
                  </button>
                  <div className="text-xs sm:text-sm text-blue-200 mt-1 truncate">
                    {hideBalances
                      ? 'Balances hidden'
                      : `Spot ${formatUSD(valuation?.spotTotalUSD)} · Futures ${formatUSD(valuation?.futuresTotalUSD)} · Earn ${formatUSD(valuation?.earnTotalUSD)}`}
                  </div>
                  {currency !== 'USD' &&
                    (fiatEquivalent(valuation?.totalUSD) ? (
                      <div className="mt-1 min-w-0">
                        <span className="text-base sm:text-lg font-bold text-white">
                          ≈{' '}
                          {hideBalances
                            ? '••••••'
                            : fiatEquivalent(valuation?.totalUSD)}
                        </span>
                        <span className="block text-[11px] text-palette-300">
                          {fxLabel(fx)}. Display only.
                        </span>
                      </div>
                    ) : fxError ? (
                      <div className="text-xs text-palette-300 mt-1">
                        Reference rate unavailable right now.
                      </div>
                    ) : null)}
                  {priceError && (
                    <div className="text-xs text-amber-200 mt-1">
                      Live prices unavailable — total may be incomplete.
                    </div>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => navigate('/wallet')}
                  className="shrink-0 inline-flex items-center gap-1.5 bg-accent text-primary px-4 py-2.5 rounded-full font-bold text-sm hover:shadow-[0_0_20px_rgba(0,180,216,0.4)] transition"
                >
                  <Plus size={17} strokeWidth={2.5} /> Add funds
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="mx-auto w-full max-w-6xl min-w-0 px-4">
        {/* Quick actions */}
        <div className="grid grid-cols-4 gap-2 sm:gap-4 -mt-0 py-5">
          {quickActions.map(({ label, icon: Icon, path }) => (
            <button
              key={label}
              type="button"
              onClick={() => goProtected(path)}
              className="min-w-0 bg-white rounded-xl shadow-sm border border-blue-50 py-4 px-1 flex flex-col items-center gap-2 hover:border-blue-100 hover:-translate-y-0.5 transition"
            >
              <span className="w-11 h-11 rounded-full bg-blue-50 text-secondary flex items-center justify-center">
                <Icon size={22} strokeWidth={2.2} />
              </span>
              <span className="text-xs sm:text-sm font-semibold truncate max-w-full">
                {label}
              </span>
            </button>
          ))}
        </div>

        {/* VIP info banner: real fee tiers from the VIP page, no offer claim */}
        <button
          type="button"
          onClick={() => goProtected('/vip')}
          className="w-full min-w-0 text-left rounded-xl bg-gradient-to-r from-primary to-secondary text-white p-4 sm:p-5 flex items-center gap-3 hover:shadow-lg transition"
        >
          <Crown size={26} className="shrink-0 text-accent" aria-hidden="true" />
          <span className="min-w-0">
            <span className="block font-bold truncate">VIP fee tiers</span>
            <span className="block text-xs sm:text-sm text-blue-100">
              Taker fees from 0.10% down to 0.02% by VIP level. Activate
              a V1 to V8 package from your USDT balance.
            </span>
          </span>
        </button>
        <p className="mt-2 text-[11px] leading-snug text-secondary">
          Risk notice: crypto prices are volatile and you can lose money.
          Nothing here is financial advice or a promise of returns.
        </p>

        {/* Fear & Greed, top movers from listed markets, global stats */}
        <HomeWidgets
          coins={coins}
          marketLoading={marketLoading}
          onSelectCoin={openSpot}
        />

        {/* 2x2 market cards (4 across on desktop) */}
        <h2 className="text-lg sm:text-2xl font-bold mt-7 mb-3 flex items-center gap-2">
          <TrendingUp size={20} className="text-secondary" aria-hidden="true" />
          Markets
        </h2>
        {marketLoading ? (
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3" aria-label="Loading markets">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="h-32 animate-pulse rounded-xl bg-white border border-blue-50" />
            ))}
          </div>
        ) : marketError && topCoins.length === 0 ? (
          <div className="rounded-xl bg-white border border-blue-50 p-6 text-center text-sm text-secondary">
            <p>Market data unavailable right now.</p>
            <button
              type="button"
              onClick={loadMarket}
              className="mt-2 font-semibold text-secondary underline"
            >
              Retry
            </button>
          </div>
        ) : topCoins.length === 0 ? (
          <div className="rounded-xl bg-white border border-blue-50 p-6 text-center text-sm text-secondary">
            No market data yet.
          </div>
        ) : (
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {topCoins.map((coin) => {
              const change = coin.price_change_percentage_24h || 0;
              const positive = change >= 0;
              return (
                <button
                  key={coin.id}
                  type="button"
                  onClick={() => openSpot(coin)}
                  className="min-w-0 text-left bg-white rounded-xl shadow-sm border border-blue-50 p-3 sm:p-4 hover:border-blue-100 transition"
                >
                  <span className="flex items-center gap-2 min-w-0">
                    <CoinIcon coin={coin} size="w-7 h-7" />
                    <span className="font-bold uppercase truncate">
                      {coin.symbol}
                    </span>
                    <span
                      className={`ml-auto text-xs font-semibold ${positive ? 'text-green-600' : 'text-red-500'}`}
                    >
                      {positive ? '+' : ''}
                      {change.toFixed(2)}%
                    </span>
                  </span>
                  <span className="block mt-2 font-bold truncate">
                    {formatPrice(coin.current_price)}
                  </span>
                  {fiatEquivalent(coin.current_price) && (
                    <span className="block text-xs text-secondary truncate">
                      ≈ {fiatEquivalent(coin.current_price)}
                    </span>
                  )}
                  <span className="block mt-1">
                    <Sparkline
                      data={coin.sparkline_in_7d?.price || []}
                      positive={positive}
                    />
                  </span>
                </button>
              );
            })}
          </div>
        )}

        {/* Tabs: Favorites / Spot / Futures (no Stocks product exists) */}
        <div
          className="mt-7 flex gap-1 overflow-x-auto hide-scrollbar max-w-full"
          role="tablist"
          aria-label="Market lists"
        >
          {TABS.map((tab) => (
            <button
              key={tab}
              type="button"
              role="tab"
              aria-selected={activeTab === tab}
              onClick={() => setActiveTab(tab)}
              className={`shrink-0 px-4 py-2 rounded-full text-sm font-semibold transition ${
                activeTab === tab
                  ? 'bg-primary text-white shadow'
                  : 'bg-white text-secondary border border-blue-100 hover:bg-blue-50'
              }`}
            >
              {tab}
            </button>
          ))}
        </div>

        <div className="mt-3 mb-10 bg-white rounded-xl shadow-sm border border-blue-100 overflow-hidden min-w-0">
          {marketLoading ? (
            <div className="p-4 space-y-3" aria-label="Loading market list">
              {[0, 1, 2, 3, 4].map((i) => (
                <div key={i} className="h-12 animate-pulse rounded bg-blue-50" />
              ))}
            </div>
          ) : marketError && coins.length === 0 ? (
            <div className="px-4 py-10 text-center text-sm text-secondary">
              <p>Couldn&apos;t load markets.</p>
              <button
                type="button"
                onClick={loadMarket}
                className="mt-2 font-semibold underline"
              >
                Retry
              </button>
            </div>
          ) : tabCoins.length === 0 ? (
            <div className="px-4 py-10 text-center text-sm text-secondary">
              {search
                ? `No markets match “${search}”.`
                : activeTab === 'Favorites'
                  ? 'No favorites yet. Tap the star on any market to add it here.'
                  : 'No markets available.'}
            </div>
          ) : (
            <ul className="divide-y divide-blue-50">
              {tabCoins.map((coin) => {
                const change = coin.price_change_percentage_24h || 0;
                const positive = change >= 0;
                const isFavorite = favorites.includes(coin.id);
                return (
                  <li key={coin.id} className="flex items-center gap-2 px-3 sm:px-4 py-3 min-w-0 hover:bg-blue-50/50">
                    <button
                      type="button"
                      onClick={() => toggleFavorite(coin.id)}
                      aria-label={
                        isFavorite
                          ? `Remove ${coin.symbol.toUpperCase()} from favorites`
                          : `Add ${coin.symbol.toUpperCase()} to favorites`
                      }
                      className={isFavorite ? 'text-amber-400 shrink-0' : 'text-gray-300 hover:text-amber-400 shrink-0'}
                    >
                      <Star size={18} fill={isFavorite ? 'currentColor' : 'none'} />
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        activeTab === 'Futures'
                          ? goProtected('/futures')
                          : openSpot(coin)
                      }
                      className="flex flex-1 items-center gap-3 min-w-0 text-left"
                    >
                      <CoinIcon coin={coin} />
                      <span className="min-w-0 flex-1">
                        <span className="block font-bold truncate">
                          {activeTab === 'Futures'
                            ? `${coin.symbol.toUpperCase()}/USDT`
                            : coin.name}
                        </span>
                        <span className="block text-xs text-gray-400 uppercase font-semibold truncate">
                          {activeTab === 'Futures'
                            ? 'Futures'
                            : coin.symbol}
                        </span>
                      </span>
                      <span className="hidden sm:block shrink-0">
                        <Sparkline
                          data={coin.sparkline_in_7d?.price || []}
                          positive={positive}
                        />
                      </span>
                      <span className="shrink-0 text-right">
                        <span className="block font-semibold">
                          {formatPrice(coin.current_price)}
                        </span>
                        {fiatEquivalent(coin.current_price) && (
                          <span className="block text-xs text-secondary">
                            ≈ {fiatEquivalent(coin.current_price)}
                          </span>
                        )}
                        <span
                          className={`block text-xs font-semibold ${positive ? 'text-green-600' : 'text-red-500'}`}
                        >
                          {positive ? '+' : ''}
                          {change.toFixed(2)}%
                        </span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {activeTab === 'Futures' && (
          <p className="-mt-8 mb-10 text-[11px] text-secondary">
            Prices shown are spot market prices. Futures trading carries
            additional risk, including liquidation.
          </p>
        )}
      </div>
    </div>
  );
};

export default Home;

import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowRightLeft,
  ArrowUp,
  ChevronDown,
  Eye,
  EyeOff,
  History,
  Plus,
  Search,
  TrendingUp,
} from 'lucide-react';
import useAuthStore from '../store/useAuthStore';
import { API_BASE_URL } from '../utils/api';
import ManualDepositPanel from '../components/ManualDepositPanel';
import useWalletBalances from '../hooks/useWalletBalances';
import {
  convertUSD,
  formatAmount,
  formatConverted,
  formatPrice,
  formatUSD,
} from '../utils/balances';
import CurrencySelector from '../components/CurrencySelector';
import { formatFiat, fxLabel, useDisplayCurrency } from '../utils/fiat';

const MAIN_TABS = ['Overview', 'Spot', 'Futures', 'Earn'];
const UNITS = ['USD', 'USDT', 'BTC'];
const MASK = '••••••';

// Crypto withdrawals only (fiat/mobile-money payout rail removed).
// Pairs mirror ASSET_NETWORKS in the backend validation module.
const PAYOUT_NETWORKS = {
  USDT: ['TRC20', 'ERC20', 'BEP20', 'SOL'],
  USDC: ['ERC20', 'BEP20', 'SOL'],
  BTC: ['BTC'],
  ETH: ['ERC20'],
  SOL: ['SOL'],
};

const Wallet = () => {
  const { user } = useAuthStore();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  // Deep links from the Mine page: /wallet?tab=deposit|withdraw|transfer|history
  const [activeTab, setActiveTab] = useState(() => {
    const tab = (searchParams.get('tab') || '').toLowerCase();
    return {
      deposit: 'Deposit',
      withdraw: 'Withdraw',
      transfer: 'Transfer',
      history: 'Transaction History',
      spot: 'Spot',
      futures: 'Futures',
      earn: 'Earn',
    }[tab] || 'Overview';
  });
  const [unit, setUnit] = useState('USD');
  const [hideBalances, setHideBalances] = useState(false);
  const [search, setSearch] = useState('');
  const [expandedCoin, setExpandedCoin] = useState(null);
  const [showPnlNote, setShowPnlNote] = useState(false);
  const [depositAsset, setDepositAsset] = useState('BTC');
  const [withdrawals, setWithdrawals] = useState([]);

  // Form states
  const [withdrawAsset, setWithdrawAsset] = useState('USDT');
  const [withdrawAmount, setWithdrawAmount] = useState('');
  const [withdrawTotpCode, setWithdrawTotpCode] = useState('');
  const [withdrawAddress, setWithdrawAddress] = useState('');
  const [withdrawNetwork, setWithdrawNetwork] = useState('TRC20');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [transferAsset, setTransferAsset] = useState('USDT');
  const [transferFrom, setTransferFrom] = useState('spot');
  const [transferTo, setTransferTo] = useState('futures');
  const [transferAmount, setTransferAmount] = useState('');
  const [isTransferring, setIsTransferring] = useState(false);
  const [vipStatus, setVipStatus] = useState(null);
  const [transferError, setTransferError] = useState('');

  // Shared balance calculation (same hook Profile and Home use):
  // amounts from /api/wallet/balances, live CoinGecko prices.
  const { balances, priceMap, valuation, isLoading, error, priceError, reload } =
    useWalletBalances(user);

  // Display-only fiat equivalent of the USD total (reference rate).
  const { currency, setCurrency, fx, rates, fxError } =
    useDisplayCurrency();
  const totalFiatEquivalent =
    currency !== 'USD'
      ? formatFiat(valuation?.totalUSD, currency, rates)
      : null;

  const fetchWithdrawals = async () => {
    if (!user) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/wallet/withdrawals`);
      if (res.ok) {
        const data = await res.json();
        if (data.withdrawals) setWithdrawals(data.withdrawals);
      }
    } catch (err) {
      console.error('Failed to fetch withdrawals', err);
    }
  };

  useEffect(() => {
    if (activeTab === 'Transaction History' && user) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      fetchWithdrawals();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeTab, user]);

  // USDT internal transfer limit usage for the transfer form, same
  // VIP status endpoint Profile and VIP use. If it cannot load, the
  // form still works and a blocked transfer surfaces the remaining
  // amounts from the error response.
  const fetchVipStatus = async () => {
    if (!user) return;
    try {
      const res = await fetch(
        `${API_BASE_URL}/api/vip/status/${user.dbId || user.uid}`);
      if (res.ok) setVipStatus(await res.json());
    } catch (err) {
      console.error('Failed to fetch VIP status', err);
    }
  };

  useEffect(() => {
    if (activeTab === 'Transfer' && user) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      fetchVipStatus();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeTab, user]);

  const spotRows = valuation?.accounts.spot.rows || [];
  const futuresRows = valuation?.accounts.futures.rows || [];
  const earnRows = valuation?.accounts.earn.rows || [];

  const masked = (text) => (hideBalances ? MASK : text);
  const headline = (usd) =>
    isLoading && !valuation
      ? '...'
      : masked(formatConverted(convertUSD(usd, unit, priceMap), unit));

  const openDeposit = (asset) => {
    if (asset) setDepositAsset(asset);
    setActiveTab('Deposit');
  };
  const openWithdraw = (asset) => {
    if (asset && PAYOUT_NETWORKS[asset]) {
      setWithdrawAsset(asset);
      setWithdrawNetwork(PAYOUT_NETWORKS[asset][0]);
    }
    setActiveTab('Withdraw');
  };
  const openTrade = (asset) => {
    // Stablecoins trade as the quote side of the BTC pair.
    const symbol =
      asset === 'USDT' || asset === 'USDC' ? `BTC${asset}` : `${asset}USDT`;
    navigate(`/trade?symbol=${symbol}`);
  };

  const unitSwitcher = (
    <div className="flex rounded-full border border-blue-200 overflow-hidden shrink-0" role="group" aria-label="Display currency">
      {UNITS.map((u) => (
        <button
          key={u}
          type="button"
          onClick={() => setUnit(u)}
          aria-pressed={unit === u}
          className={`px-3 py-1 text-xs font-bold transition ${
            unit === u ? 'bg-primary text-white' : 'bg-white text-secondary hover:bg-blue-50'
          }`}
        >
          {u}
        </button>
      ))}
    </div>
  );

  const eyeButton = (
    <button
      type="button"
      onClick={() => setHideBalances((v) => !v)}
      aria-label={hideBalances ? 'Show balances' : 'Hide balances'}
      aria-pressed={hideBalances}
      className="p-1.5 rounded-full text-secondary hover:text-primary hover:bg-blue-50 transition shrink-0"
    >
      {hideBalances ? <EyeOff size={18} /> : <Eye size={18} />}
    </button>
  );

  // No PnL history endpoint exists yet (no daily snapshots / realized
  // PnL ledger exposed to the client), so this is an honest
  // unavailable state -- never an invented figure.
  const pnlRow = (
    <div className="mt-3 text-sm text-secondary">
      <span className="font-medium">Today&apos;s PnL</span>{' '}
      <span className="text-gray-400">— not available yet</span>
      {showPnlNote && (
        <p className="mt-1 text-xs text-gray-400">
          PnL tracking needs balance-history data the backend does not
          record yet, so no figure is shown rather than an estimate.
        </p>
      )}
    </div>
  );

  const quickActions = (
    <div className="grid grid-cols-4 gap-2 sm:gap-4 mt-6">
      {[
        { label: 'Deposit', icon: Plus, onClick: () => openDeposit() },
        { label: 'Withdraw', icon: ArrowUp, onClick: () => openWithdraw() },
        { label: 'Transfer', icon: ArrowRightLeft, onClick: () => setActiveTab('Transfer') },
        { label: 'PnL', icon: TrendingUp, onClick: () => setShowPnlNote((v) => !v) },
      ].map(({ label, icon: Icon, onClick }) => (
        <button
          key={label}
          type="button"
          onClick={onClick}
          className="flex flex-col items-center gap-2 py-3 rounded-xl bg-blue-50/50 border border-blue-100 hover:bg-blue-50 transition min-w-0"
        >
          <span className="w-10 h-10 rounded-full bg-white text-secondary flex items-center justify-center shadow-sm shrink-0">
            <Icon size={20} />
          </span>
          <span className="text-xs sm:text-sm font-semibold text-primary truncate max-w-full">{label}</span>
        </button>
      ))}
    </div>
  );

  const priceNote = (priceError || (valuation && !valuation.complete)) && (
    <p className="mt-3 text-xs text-amber-600">
      {priceError
        ? 'Live prices unavailable right now — USD values cannot be shown.'
        : `No live price for ${valuation.unpricedAssets.join(', ')} — excluded from totals.`}
    </p>
  );

  const renderCoinList = (rows, accountLabel) => {
    const query = search.trim().toLowerCase();
    const filtered = query
      ? rows.filter(
          (r) =>
            r.asset.toLowerCase().includes(query) ||
            r.name.toLowerCase().includes(query)
        )
      : rows;
    return (
      <div className="bg-white rounded-xl shadow-sm border border-blue-50 overflow-hidden min-w-0">
        <div className="p-4 border-b border-blue-50 flex flex-col sm:flex-row sm:justify-between sm:items-center gap-3 bg-blue-50/30">
          <h3 className="font-bold text-primary">{accountLabel} Assets</h3>
          <div className="relative w-full sm:w-64 min-w-0">
            <Search size={16} className="absolute left-3 top-2.5 text-gray-400" />
            <input
              type="text"
              placeholder="Search coin"
              aria-label="Search coin"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pl-9 pr-3 py-2 text-sm border border-blue-200 rounded-md focus:outline-none focus:border-secondary bg-white"
            />
          </div>
        </div>
        {isLoading && !valuation ? (
          <div className="px-4 py-8 text-center text-secondary text-sm">Loading balances...</div>
        ) : error ? (
          <div className="px-4 py-8 text-center text-sm">
            <p className="text-red-500 mb-3">{error}</p>
            <button type="button" onClick={reload} className="text-secondary font-semibold hover:underline">
              Retry
            </button>
          </div>
        ) : filtered.length === 0 ? (
          <div className="px-4 py-8 text-center text-secondary text-sm">
            {rows.length === 0 ? 'No assets found.' : 'No coins match your search.'}
          </div>
        ) : (
          <ul className="divide-y divide-blue-50">
            {filtered.map((row) => {
              const key = `${row.accountType}-${row.asset}`;
              const expanded = expandedCoin === key;
              return (
                <li key={key} className="min-w-0">
                  <button
                    type="button"
                    onClick={() => setExpandedCoin(expanded ? null : key)}
                    aria-expanded={expanded}
                    className="w-full text-left px-4 py-3 hover:bg-blue-50/50 transition min-w-0"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      {row.image ? (
                        <img src={row.image} alt="" className="w-8 h-8 rounded-full shrink-0" referrerPolicy="no-referrer" />
                      ) : (
                        <span className="w-8 h-8 rounded-full bg-blue-100 text-primary font-bold flex items-center justify-center text-xs shrink-0">
                          {row.asset[0]}
                        </span>
                      )}
                      <span className="flex-1 min-w-0">
                        <span className="block font-bold text-primary truncate">
                          {row.asset}{' '}
                          <span className="font-normal text-xs text-secondary">{row.name}</span>
                        </span>
                        <span className="block text-xs text-secondary truncate">
                          {formatPrice(row.price)}
                          {row.change24h != null && (
                            <span className={row.change24h >= 0 ? ' text-green-500' : ' text-red-500'}>
                              {' '}{row.change24h >= 0 ? '+' : ''}{row.change24h.toFixed(2)}% 24h
                            </span>
                          )}
                          {row.locked > 0 && (
                            <span> · Locked {masked(formatAmount(row.locked))}</span>
                          )}
                        </span>
                      </span>
                      <span className="text-right shrink-0 min-w-0">
                        <span className="block font-semibold text-primary truncate">
                          {masked(formatAmount(row.total))}
                        </span>
                        <span className="block text-xs text-secondary truncate">
                          {masked(formatUSD(row.valueUSD))}
                        </span>
                      </span>
                      <ChevronDown
                        size={16}
                        className={`text-gray-400 shrink-0 transition-transform ${expanded ? 'rotate-180' : ''}`}
                      />
                    </div>
                  </button>
                  {expanded && (
                    <div className="px-4 pb-4 min-w-0">
                      <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm mb-4">
                        <div className="min-w-0">
                          <dt className="text-xs text-secondary">Amount</dt>
                          <dd className="font-medium text-primary truncate">{masked(`${formatAmount(row.total)} ${row.asset}`)}</dd>
                        </div>
                        <div className="min-w-0">
                          <dt className="text-xs text-secondary">Available</dt>
                          <dd className="font-medium text-primary truncate">{masked(formatAmount(row.available))}</dd>
                        </div>
                        <div className="min-w-0">
                          <dt className="text-xs text-secondary">Locked</dt>
                          <dd className="font-medium text-primary truncate">{masked(formatAmount(row.locked))}</dd>
                        </div>
                        <div className="min-w-0">
                          <dt className="text-xs text-secondary">Value (USD)</dt>
                          <dd className="font-medium text-primary truncate">{masked(formatUSD(row.valueUSD))}</dd>
                        </div>
                      </dl>
                      <div className="grid grid-cols-3 gap-2">
                        <button type="button" onClick={() => openDeposit(row.asset)} className="py-2.5 rounded-lg bg-accent text-primary font-bold text-sm hover:bg-opacity-90 transition">
                          Deposit
                        </button>
                        <button
                          type="button"
                          onClick={() => openWithdraw(row.asset)}
                          disabled={!PAYOUT_NETWORKS[row.asset]}
                          title={PAYOUT_NETWORKS[row.asset] ? undefined : `Withdrawals are not available for ${row.asset}`}
                          className="py-2.5 rounded-lg bg-blue-50 text-primary font-bold text-sm border border-blue-100 hover:bg-blue-100 transition disabled:opacity-50"
                        >
                          Withdraw
                        </button>
                        <button type="button" onClick={() => openTrade(row.asset)} className="py-2.5 rounded-lg bg-primary text-white font-bold text-sm hover:bg-opacity-90 transition">
                          Trade
                        </button>
                      </div>
                      {!PAYOUT_NETWORKS[row.asset] && (
                        <p className="mt-2 text-xs text-gray-400">
                          Withdrawals are not available for {row.asset} yet.
                        </p>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    );
  };

  const balanceHeader = (label, usd) => (
    <div className="bg-white p-5 sm:p-6 rounded-xl shadow-sm border border-blue-50 min-w-0">
      <div className="flex items-center justify-between gap-3 min-w-0">
        <h3 className="text-secondary text-sm font-medium flex items-center gap-1 min-w-0">
          <span className="truncate">{label}</span>
          {eyeButton}
        </h3>
        {unitSwitcher}
      </div>
      <div className="text-3xl sm:text-4xl font-bold text-primary mt-2 break-words">
        {headline(usd)}
      </div>
      {unit !== 'USD' && (
        <div className="text-secondary mt-1 text-sm">
          ≈ {masked(formatUSD(usd))}
        </div>
      )}
      {pnlRow}
      {priceNote}
      {quickActions}
    </div>
  );

  const renderOverview = () => (
    <div className="space-y-6 min-w-0">
      <div className="bg-white p-5 sm:p-6 rounded-xl shadow-sm border border-blue-50 min-w-0">
        <div className="flex items-center justify-between gap-3 min-w-0">
          <h3 className="text-secondary text-sm font-medium flex items-center gap-1 min-w-0">
            <span className="truncate">Total Balance</span>
            {eyeButton}
          </h3>
          <div className="flex flex-wrap items-center justify-end gap-2 min-w-0">
            <CurrencySelector currency={currency} onChange={setCurrency} />
            {unitSwitcher}
          </div>
        </div>
        <div className="text-3xl sm:text-4xl font-bold text-primary mt-2 break-words">
          {headline(valuation?.totalUSD)}
        </div>
        {currency !== 'USD' &&
          (totalFiatEquivalent ? (
            <div className="mt-1 min-w-0">
              <span className="text-base sm:text-lg font-bold text-primary">
                ≈ {masked(totalFiatEquivalent)}
              </span>
              <span className="block text-[11px] text-secondary">
                {fxLabel(fx)}. Display only.
              </span>
            </div>
          ) : fxError ? (
            <div className="text-xs text-secondary mt-1">
              Reference rate unavailable right now.
            </div>
          ) : null)}
        <div className="text-secondary mt-1 text-sm">
          Spot value (est.) {masked(formatUSD(valuation?.spotTotalUSD))}
        </div>
        {pnlRow}
        {priceNote}
        {quickActions}
        <div className="mt-6 grid grid-cols-1 sm:grid-cols-3 gap-3">
          {[
            { label: 'Spot Account', tab: 'Spot', usd: valuation?.spotTotalUSD },
            { label: 'Futures Account', tab: 'Futures', usd: valuation?.futuresTotalUSD },
            { label: 'Earn Account', tab: 'Earn', usd: valuation?.earnTotalUSD },
          ].map(({ label, tab, usd }) => (
            <button
              key={tab}
              type="button"
              onClick={() => setActiveTab(tab)}
              className="p-4 bg-blue-50/50 rounded-lg border border-blue-100 text-left hover:bg-blue-50 transition min-w-0"
            >
              <div className="text-sm text-secondary mb-1">{label}</div>
              <div className="text-lg font-bold text-primary truncate">
                {isLoading && !valuation ? '...' : masked(formatUSD(usd))}
              </div>
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={() => setActiveTab('Transaction History')}
          className="mt-5 inline-flex items-center gap-2 text-sm font-semibold text-secondary hover:underline"
        >
          <History size={16} /> Transaction History
        </button>
      </div>
      {renderCoinList(spotRows, 'Spot')}
    </div>
  );

  const renderAccountTab = (label, rows, usd, linkPath, linkLabel, note) => (
    <div className="space-y-6 min-w-0">
      {balanceHeader(`${label} value (est.)`, usd)}
      {note}
      <button
        type="button"
        onClick={() => navigate(linkPath)}
        className="text-sm font-semibold text-secondary hover:underline"
      >
        {linkLabel} →
      </button>
      {renderCoinList(rows, label)}
    </div>
  );

  const handleWithdrawSubmit = async () => {
    if (!withdrawAmount || parseFloat(withdrawAmount) <= 0) return alert('Enter a valid amount');
    if (!withdrawAddress) return alert('Enter a destination address');
    if (!user) return alert('You must be logged in');

    setIsSubmitting(true);
    try {
      const idempotencyKey = crypto.randomUUID ? crypto.randomUUID() : `wd_${Date.now()}_${Math.random().toString(36).substring(2, 9)}`;
      const body = {
        asset: withdrawAsset,
        amount: withdrawAmount,
        payout_method: 'crypto',
        address: withdrawAddress,
        network: withdrawNetwork,
        idempotencyKey,
        totp_code: withdrawTotpCode.trim() || undefined,
      };
      const res = await fetch(`${API_BASE_URL}/api/wallet/withdraw`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        alert(data.message || `Withdrawal request submitted! Status: ${data.status || 'pending'}`);
        setWithdrawAmount('');
        setWithdrawAddress('');
        reload();
        fetchWithdrawals();
      } else {
        alert(`Withdrawal Failed: ${data.error || 'Server rejected withdrawal'}`);
      }
    } catch (err) {
      alert('Network Error');
      console.error(err);
    }
    setIsSubmitting(false);
  };

  const renderWithdraw = () => {
    const selectedAssetBalance =
      spotRows.find((b) => b.asset === withdrawAsset)?.available ?? 0;
    const inputClass = 'w-full px-4 py-3 rounded-md border border-blue-200 focus:outline-none focus:ring-2 focus:ring-secondary min-w-0';
    return (
      <div className="bg-white p-5 sm:p-6 rounded-xl shadow-sm border border-blue-50 max-w-2xl mx-auto min-w-0">
        <h3 className="text-xl font-bold text-primary mb-6">Withdraw</h3>
        <div className="space-y-6">
          <p className="text-xs text-secondary">
            Crypto withdrawals only. Fiat and mobile-money withdrawals
            are not available.
          </p>
          <div>
            <label className="block text-sm font-medium text-secondary mb-1">Select Coin</label>
            <select value={withdrawAsset} onChange={(e) => {
                setWithdrawAsset(e.target.value);
                setWithdrawNetwork((PAYOUT_NETWORKS[e.target.value] || ['TRC20'])[0]);
              }} className={inputClass}>
              <option value="USDT">USDT (Tether)</option>
              <option value="USDC">USDC (USD Coin)</option>
              <option value="BTC">BTC (Bitcoin)</option>
              <option value="ETH">ETH (Ethereum)</option>
              <option value="SOL">SOL (Solana)</option>
            </select>
          </div>
          <div>
            <label className="block text-sm font-medium text-secondary mb-1">Send to Address</label>
            <input type="text" value={withdrawAddress} onChange={(e) => setWithdrawAddress(e.target.value)} placeholder="Enter Destination Address" className={`${inputClass} font-mono text-sm`} />
          </div>
          <div>
            <label className="block text-sm font-medium text-secondary mb-1">Select Network</label>
            <select value={withdrawNetwork} onChange={(e) => setWithdrawNetwork(e.target.value)} className={inputClass}>
              {(PAYOUT_NETWORKS[withdrawAsset] || []).map((net) => (
                <option key={net} value={net}>{net}</option>
              ))}
            </select>
          </div>
          <div>
            <div className="flex justify-between gap-3 mb-1 min-w-0">
              <label className="block text-sm font-medium text-secondary">Withdrawal Amount ({withdrawAsset})</label>
              <span className="text-xs text-primary font-medium cursor-pointer truncate" onClick={() => setWithdrawAmount(String(selectedAssetBalance))}>Available: {masked(formatAmount(selectedAssetBalance))} {withdrawAsset}</span>
            </div>
            <div className="relative">
              <input type="number" min="0" step="any" value={withdrawAmount} onChange={(e) => setWithdrawAmount(e.target.value)} placeholder="0.00" className={`${inputClass} font-mono`} />
              <button onClick={() => setWithdrawAmount(String(selectedAssetBalance))} className="absolute right-3 top-3 text-secondary font-bold text-sm hover:opacity-80">MAX</button>
            </div>
          </div>
          <div>
            <label className="block text-sm font-medium text-secondary mb-1">Authenticator Code (required if 2FA is enabled)</label>
            <input type="text" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={withdrawTotpCode} onChange={(e) => setWithdrawTotpCode(e.target.value)} placeholder="6-digit code" className={`${inputClass} font-mono`} />
            <p className="text-xs text-secondary mt-1">
              Your email must be verified before withdrawing — verify it in the
              security panel on your profile if needed.
            </p>
          </div>
          <p className="text-xs text-secondary">
            Withdrawals are reviewed by an admin before the payout is
            sent to your address.
          </p>
          <button onClick={handleWithdrawSubmit}
            disabled={isSubmitting}
            className="w-full py-4 bg-primary text-white rounded-md font-bold text-lg hover:bg-opacity-90 transition disabled:opacity-50">
            {isSubmitting ? 'Processing...' : 'Submit Withdrawal'}
          </button>
        </div>
      </div>
    );
  };

  const handleTransferSubmit = async () => {
    if (!transferAmount || parseFloat(transferAmount) <= 0) {
      alert('Please enter a valid transfer amount');
      return;
    }
    if (transferFrom === transferTo) {
      alert('From and To accounts must be different');
      return;
    }
    if (!user) {
      alert('You must be logged in');
      return;
    }

    setTransferError('');
    setIsTransferring(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/wallet/transfer`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          user_id: user.uid || user.dbId,
          asset: transferAsset,
          from_account: transferFrom,
          to_account: transferTo,
          amount: parseFloat(transferAmount),
          // One key per submit attempt; a retry after a network
          // error replays server-side instead of moving twice.
          idempotency_key: crypto.randomUUID ? crypto.randomUUID() : `xfer_${Date.now()}_${Math.random().toString(36).substring(2, 9)}`,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        setTransferError('');
        alert(data.message || `Successfully transferred ${transferAmount} ${transferAsset} from ${transferFrom.toUpperCase()} to ${transferTo.toUpperCase()}!`);
        setTransferAmount('');
        reload();
        fetchVipStatus();
      } else if (data.code === 'transfer_limit_exceeded') {
        // Blocked by the VIP USDT limit: show what is left and
        // refresh the remaining amounts shown in the form.
        const daily = formatAmount(Number(data.daily_remaining));
        const monthly = formatAmount(Number(data.monthly_remaining));
        setTransferError(
          `${data.error || 'USDT transfer limit exceeded.'} ` +
          `Remaining: ${daily} USDT today, ${monthly} USDT this month.`
        );
        setVipStatus((prev) => (prev?.transfer_usage
          ? {
              ...prev,
              transfer_usage: {
                ...prev.transfer_usage,
                daily_remaining: data.daily_remaining,
                monthly_remaining: data.monthly_remaining,
              },
            }
          : prev));
      } else {
        setTransferError(data.error || 'Transfer failed. Server error.');
      }
    } catch (err) {
      setTransferError('Network error. Please try again.');
      console.error(err);
    }
    setIsTransferring(false);
  };

  const renderTransfer = () => {
    const availableBalance =
      (balances || []).find(
        (b) => b.account_type === transferFrom && b.asset === transferAsset
      )?.available ?? '0';

    const swapAccounts = () => {
      const temp = transferFrom;
      setTransferFrom(transferTo);
      setTransferTo(temp);
    };

    const selectClass = 'w-full bg-white px-3 py-2 rounded-lg border border-blue-200 font-bold text-primary text-sm focus:outline-none focus:ring-2 focus:ring-secondary min-w-0';

    return (
      <div className="bg-white p-5 sm:p-6 rounded-xl shadow-sm border border-blue-50 max-w-2xl mx-auto min-w-0">
        <h3 className="text-xl font-bold text-primary mb-2">Internal Transfer</h3>
        <p className="text-secondary text-sm mb-6">Instantly move funds between your Spot, Futures, and Earn accounts with 0 fees.</p>

        <div className="space-y-6">
          <div className="bg-blue-50/50 p-4 rounded-xl border border-blue-100 flex items-center justify-between gap-3 min-w-0">
            <div className="flex-1 min-w-0">
              <label className="block text-xs font-semibold text-secondary uppercase mb-1">From</label>
              <select value={transferFrom} onChange={(e) => setTransferFrom(e.target.value)} className={selectClass}>
                <option value="spot">Spot Account</option>
                <option value="futures">Futures Account</option>
                <option value="earn">Earn Account</option>
              </select>
            </div>
            <button
              onClick={swapAccounts}
              title="Swap From / To"
              className="p-2.5 rounded-full bg-white shadow-sm border border-blue-200 text-secondary hover:bg-blue-50 hover:scale-105 transition mt-4 shrink-0"
            >
              ⇄
            </button>
            <div className="flex-1 min-w-0">
              <label className="block text-xs font-semibold text-secondary uppercase mb-1">To</label>
              <select value={transferTo} onChange={(e) => setTransferTo(e.target.value)} className={selectClass}>
                <option value="futures">Futures Account</option>
                <option value="spot">Spot Account</option>
                <option value="earn">Earn Account</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-sm font-medium text-secondary mb-1">Select Coin</label>
            <select
              value={transferAsset}
              onChange={(e) => { setTransferAsset(e.target.value); setTransferError(''); }}
              className="w-full px-4 py-3 rounded-md border border-blue-200 focus:outline-none focus:ring-2 focus:ring-secondary font-bold min-w-0"
            >
              <option value="USDT">USDT (Tether)</option>
              <option value="BTC">BTC (Bitcoin)</option>
              <option value="ETH">ETH (Ethereum)</option>
              <option value="SOL">SOL (Solana)</option>
            </select>
          </div>

          {transferAsset === 'USDT' && vipStatus?.transfer_usage ? (
            <div className="bg-[#CAF0F8] border border-[#90E0EF] rounded-lg p-4 text-sm space-y-1">
              <div className="flex justify-between gap-3">
                <span className="text-[#03045E] font-semibold">
                  Daily USDT limit remaining
                </span>
                <span className="font-black text-[#0077B6] shrink-0">
                  {formatAmount(Number(vipStatus.transfer_usage.daily_remaining))} USDT
                </span>
              </div>
              <div className="flex justify-between gap-3">
                <span className="text-[#03045E] font-semibold">
                  Monthly USDT limit remaining
                </span>
                <span className="font-black text-[#0077B6] shrink-0">
                  {formatAmount(Number(vipStatus.transfer_usage.monthly_remaining))} USDT
                </span>
              </div>
              <p className="text-xs text-[#03045E] pt-1">
                VIP{vipStatus.vip_level ?? 0} limits apply to USDT
                internal transfers only. Other assets are not counted.
                Usage resets on UTC boundaries.
              </p>
            </div>
          ) : transferAsset !== 'USDT' ? (
            <p className="text-xs text-secondary">
              Transfer limits apply to USDT internal transfers only.{' '}
              {transferAsset} transfers are not counted toward them.
            </p>
          ) : null}

          <div>
            <div className="flex justify-between items-center gap-3 mb-1 min-w-0">
              <label className="block text-sm font-medium text-secondary">Transfer Amount</label>
              <span className="text-xs text-primary font-medium cursor-pointer truncate" onClick={() => setTransferAmount(String(availableBalance))}>
                Available in {transferFrom.toUpperCase()}: <span className="font-bold text-secondary">{masked(formatAmount(parseFloat(availableBalance)))} {transferAsset}</span>
              </span>
            </div>
            <div className="relative">
              <input
                type="number"
                value={transferAmount}
                onChange={(e) => setTransferAmount(e.target.value)}
                placeholder="0.00"
                className="w-full px-4 py-3 rounded-md border border-blue-200 focus:outline-none focus:ring-2 focus:ring-secondary font-mono text-base min-w-0"
              />
              <button
                type="button"
                onClick={() => setTransferAmount(String(availableBalance))}
                className="absolute right-3 top-3 text-secondary font-bold text-sm hover:opacity-80"
              >
                MAX
              </button>
            </div>
            <div className="grid grid-cols-4 gap-2 mt-2">
              {[0.25, 0.5, 0.75, 1.0].map((pct) => (
                <button
                  key={pct}
                  type="button"
                  onClick={() => setTransferAmount((parseFloat(availableBalance) * pct).toFixed(4))}
                  className="py-1 text-xs font-semibold bg-gray-100 hover:bg-blue-50 text-secondary hover:text-secondary rounded transition"
                >
                  {pct * 100}%
                </button>
              ))}
            </div>
          </div>

          <div className="bg-gray-50 p-4 rounded-lg border border-gray-100 space-y-1 text-sm">
            <div className="flex justify-between">
              <span className="text-secondary">Transfer Fee</span>
              <span className="font-bold text-green-600">0.00 {transferAsset} (Free)</span>
            </div>
            <div className="flex justify-between">
              <span className="text-secondary">Execution Speed</span>
              <span className="font-medium text-primary">Instant</span>
            </div>
          </div>

          {transferError && (
            <div
              role="alert"
              className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg px-4 py-3"
            >
              {transferError}
            </div>
          )}

          <button
            onClick={handleTransferSubmit}
            disabled={isTransferring}
            className="w-full py-4 bg-accent text-primary rounded-md font-bold text-lg hover:bg-opacity-90 transition disabled:opacity-50 shadow-md"
          >
            {isTransferring ? 'Processing...' : 'Confirm Transfer'}
          </button>
        </div>
      </div>
    );
  };

  const renderTransactionHistory = () => (
    <div className="bg-white rounded-xl shadow-sm border border-blue-50 overflow-hidden min-w-0">
      <div className="p-4 border-b border-blue-50 flex justify-between items-center gap-3 bg-blue-50/20">
        <h3 className="font-bold text-primary min-w-0 truncate">Withdrawal Requests &amp; Settlements</h3>
        <button onClick={fetchWithdrawals} className="text-xs text-secondary font-semibold hover:underline shrink-0">Refresh</button>
      </div>
      {withdrawals.length === 0 ? (
        <div className="p-12 text-center text-secondary">No recent withdrawal transactions found.</div>
      ) : (
        <div className="overflow-x-auto max-w-full">
          <table className="w-full min-w-[640px] text-left border-collapse">
            <thead>
              <tr className="text-gray-500 text-xs uppercase bg-gray-50/50">
                <th className="p-3">Time</th>
                <th className="p-3">Asset</th>
                <th className="p-3">Amount</th>
                <th className="p-3">Network</th>
                <th className="p-3">Destination</th>
                <th className="p-3">Status</th>
                <th className="p-3">Provider TXID</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-blue-50 text-sm">
              {withdrawals.map((w, i) => (
                <tr key={w.withdrawal_uuid || i} className="hover:bg-blue-50/20">
                  <td className="p-3 text-xs text-secondary">{new Date(w.created_at).toLocaleString()}</td>
                  <td className="p-3 font-bold text-primary">{w.asset}</td>
                  <td className="p-3 font-mono">{masked(formatAmount(parseFloat(w.amount)))}</td>
                  <td className="p-3 text-xs">{w.network || w.payout_method || 'crypto'}</td>
                  <td className="p-3 font-mono text-xs max-w-[120px] truncate" title={w.address || w.account_number}>{w.address || w.account_number || '—'}</td>
                  <td className="p-3">
                    <span className={`px-2 py-0.5 rounded text-xs font-semibold ${
                      w.status === 'completed' ? 'bg-green-100 text-green-700' :
                      w.status === 'rejected' ? 'bg-red-100 text-red-700' :
                      'bg-amber-100 text-amber-700'
                    }`}>
                      {w.status.toUpperCase()}
                    </span>
                  </td>
                  <td className="p-3 font-mono text-xs text-secondary max-w-[140px] truncate" title={w.provider_txid || 'Pending Settlement'}>
                    {w.provider_txid || '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );

  const isActionView = !MAIN_TABS.includes(activeTab);

  return (
    <div className="min-h-screen bg-background pb-20 overflow-x-clip w-full max-w-full">
      <div className="bg-primary pt-10 pb-20 px-4 rounded-b-3xl md:rounded-none w-full max-w-full">
        <div className="mx-auto w-full max-w-6xl min-w-0">
          <div className="flex justify-between items-center mb-6 min-w-0">
            <h1 className="text-3xl font-bold text-white">Wallet</h1>
          </div>
          <p className="text-blue-200 text-sm">
            Manage your centralized assets, deposit, and withdraw securely.
          </p>
        </div>
      </div>

      <div className="mx-auto w-full max-w-6xl px-4 -mt-10 min-w-0">
        {/* Mobile-first account tabs */}
        <div className="bg-white rounded-xl shadow-sm border border-blue-50 p-1.5 flex gap-1 mb-6 overflow-x-auto hide-scrollbar max-w-full" role="tablist" aria-label="Wallet accounts">
          {MAIN_TABS.map((tab) => (
            <button
              key={tab}
              type="button"
              role="tab"
              aria-selected={activeTab === tab}
              onClick={() => setActiveTab(tab)}
              className={`flex-1 min-w-0 px-3 py-2.5 rounded-lg font-semibold text-sm transition whitespace-nowrap ${
                activeTab === tab
                  ? 'bg-primary text-white'
                  : 'text-secondary hover:bg-blue-50'
              }`}
            >
              {tab}
            </button>
          ))}
        </div>

        {isActionView && (
          <button
            type="button"
            onClick={() => setActiveTab('Overview')}
            className="mb-4 inline-flex items-center gap-2 text-sm font-semibold text-secondary hover:underline"
          >
            <ArrowLeft size={16} /> Back to Overview
          </button>
        )}

        <div className="min-w-0 max-w-full">
          {activeTab === 'Overview' && renderOverview()}
          {activeTab === 'Spot' &&
            renderAccountTab('Spot', spotRows, valuation?.spotTotalUSD, '/trade', 'Open Spot Trading', null)}
          {activeTab === 'Futures' &&
            renderAccountTab('Futures', futuresRows, valuation?.futuresTotalUSD, '/futures', 'Open Derivatives', null)}
          {activeTab === 'Earn' &&
            renderAccountTab(
              'Earn',
              earnRows,
              valuation?.earnTotalUSD,
              '/earn',
              'Open Earn',
              <p className="text-xs text-secondary -mt-2">
                Earn subscriptions lock funds in your Spot account (shown as
                Locked there) rather than moving them here, so they are not
                counted twice in your Total Balance.
              </p>
            )}
          {activeTab === 'Deposit' && <ManualDepositPanel initialAsset={depositAsset} />}
          {activeTab === 'Withdraw' && renderWithdraw()}
          {activeTab === 'Transfer' && renderTransfer()}
          {activeTab === 'Transaction History' && renderTransactionHistory()}
        </div>
      </div>
    </div>
  );
};

export default Wallet;

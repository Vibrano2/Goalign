import React, { useState, useEffect } from 'react';
import useAuthStore from '../store/useAuthStore';
import { QRCodeSVG } from 'qrcode.react';
import { API_BASE_URL } from '../utils/api';
import ManualDepositPanel from '../components/ManualDepositPanel';

const Wallet = () => {
  const { user } = useAuthStore();
  const [activeTab, setActiveTab] = useState('Overview');
  const [depositMethod, setDepositMethod] = useState('Crypto');
  
  const [balances, setBalances] = useState([]);
  const [withdrawals, setWithdrawals] = useState([]);
  const [isLoading, setIsLoading] = useState(true);

  // Form States
  const [withdrawAsset, setWithdrawAsset] = useState('USDT');
  const [withdrawAmount, setWithdrawAmount] = useState('');
  const [withdrawAddress, setWithdrawAddress] = useState('');
  const [withdrawNetwork, setWithdrawNetwork] = useState('BSC_MAINNET');
  const [withdrawMethod, setWithdrawMethod] = useState('crypto');
  const [withdrawFiatCurrency, setWithdrawFiatCurrency] = useState('XOF');
  const [withdrawAccountNumber, setWithdrawAccountNumber] = useState('');
  const [withdrawBankCode, setWithdrawBankCode] = useState('');
  const [withdrawAccountName, setWithdrawAccountName] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  // Bank-transfer payout: bank directory + account resolution.
  const [withdrawBankPayoutCode, setWithdrawBankPayoutCode] = useState('');
  const [payoutBanks, setPayoutBanks] = useState([]);
  const [banksLoading, setBanksLoading] = useState(false);
  const [banksError, setBanksError] = useState('');
  const [resolvedAccount, setResolvedAccount] = useState(null);
  const [resolutionConfirmed, setResolutionConfirmed] = useState(false);
  const [resolveError, setResolveError] = useState('');
  const [isResolving, setIsResolving] = useState(false);
  const [resolutionUnavailable, setResolutionUnavailable] = useState(false);
  const [resolutionAck, setResolutionAck] = useState(false);

  // Transfer States
  const [transferAsset, setTransferAsset] = useState('USDT');
  const [transferFrom, setTransferFrom] = useState('spot');
  const [transferTo, setTransferTo] = useState('futures');
  const [transferAmount, setTransferAmount] = useState('');
  const [isTransferring, setIsTransferring] = useState(false);

  // Deposit States (Ivorypay Business collections, mode API)
  const [depositAsset, setDepositAsset] = useState('USDT');
  const SUPPORTED_NETWORKS = {
    USDT: ['BSC_MAINNET', 'POLYGON', 'BSC_TESTNET'],
    USDC: ['BSC_MAINNET', 'POLYGON', 'BSC_TESTNET'],
  };
  const PAYOUT_NETWORKS = {
    USDT: ['BSC_MAINNET', 'POLYGON', 'MAINNET', 'SOLANA'],
    USDC: ['BSC_MAINNET', 'POLYGON', 'MAINNET', 'SOLANA'],
    BTC: ['BITCOIN'],
    ETH: ['MAINNET'],
    SOL: ['SOLANA'],
  };
  const FIAT_CURRENCIES = ['XOF', 'NGN', 'KES', 'ZAR', 'USD', 'XAF', 'GHS'];
  const BANK_PAYOUT_CURRENCIES = ['NGN', 'KES', 'GHS', 'ZAR', 'XOF', 'USD'];
  const [depositNetwork, setDepositNetwork] = useState(SUPPORTED_NETWORKS['USDT'][0]);
  const [depositAmount, setDepositAmount] = useState('');
  const [depositFiatCurrency, setDepositFiatCurrency] = useState('XOF');
  const [depositPhone, setDepositPhone] = useState('');
  const [depositPayment, setDepositPayment] = useState(null);
  const [depositError, setDepositError] = useState('');
  const [isCreatingDeposit, setIsCreatingDeposit] = useState(false);
  const [depositQuote, setDepositQuote] = useState(null);
  const [realDepositAddress, setRealDepositAddress] = useState('');

  // Handle deposit coin change
  const handleDepositCoinChange = (e) => {
    const coin = e.target.value;
    setDepositAsset(coin);
    setDepositNetwork(SUPPORTED_NETWORKS[coin][0]); // Reset to first network of new coin
  };

  const fetchBalances = async () => {
    if (user?.dbId || user?.uid) {
      try {
        const targetId = user.dbId || user.uid;
        const res = await fetch(`${API_BASE_URL}/api/wallet/balances/${targetId}`);
        const data = await res.json();
        if (data.balances) setBalances(data.balances);
        setIsLoading(false);
      } catch (err) {
        console.error("Failed to fetch balances", err);
        setIsLoading(false);
      }
    } else {
      setIsLoading(false);
    }
  };

  const fetchWithdrawals = async () => {
    if (!user) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/wallet/withdrawals`);
      if (res.ok) {
        const data = await res.json();
        if (data.withdrawals) setWithdrawals(data.withdrawals);
      }
    } catch (err) {
      console.error("Failed to fetch withdrawals", err);
    }
  };

  const fetchDepositAddress = async (asset, network) => {
    if (!user) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/wallet/deposit-address?coin=${asset}&network=${network}`);
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        setRealDepositAddress(data.address);
      } else {
        setRealDepositAddress(data.error || 'Deposit address unavailable');
      }
    } catch (err) {
      console.error('Error fetching deposit address:', err);
      setRealDepositAddress('Deposit address unavailable');
    }
  };

  const depositRequestBody = () => (depositMethod === 'Crypto'
    ? { method: 'crypto', token: depositAsset, network: depositNetwork, amount: depositAmount }
    : {
        method: depositMethod === 'MobileMoney' ? 'mobile_money' : 'fiat',
        fiat_currency: depositFiatCurrency,
        amount: depositAmount,
        phone_number: depositPhone || undefined,
      });

  const requestDepositQuote = async () => {
    if (!depositAmount || parseFloat(depositAmount) <= 0) {
      setDepositError('Enter a valid deposit amount');
      return;
    }
    setIsCreatingDeposit(true);
    setDepositError('');
    setDepositPayment(null);
    setDepositQuote(null);
    try {
      const res = await fetch(`${API_BASE_URL}/api/wallet/deposit/ivorypay/quote`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(depositRequestBody()),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) setDepositQuote(data);
      else setDepositError(data.error || 'Could not get a quote');
    } catch {
      setDepositError('Network error getting quote');
    }
    setIsCreatingDeposit(false);
  };

  const createIvorypayDeposit = async () => {
    if (!depositAmount || parseFloat(depositAmount) <= 0) {
      setDepositError('Enter a valid deposit amount');
      return;
    }
    setIsCreatingDeposit(true);
    setDepositError('');
    setDepositPayment(null);
    try {
      const body = depositRequestBody();
      if (depositMethod !== 'Crypto' && depositQuote) {
        body.reference = depositQuote.reference;
        body.collection_quote = depositQuote.quote.collection_quote;
      }
      const res = await fetch(`${API_BASE_URL}/api/wallet/deposit/ivorypay`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const data = await res.json().catch(() => ({}));
      if (data.payment) setDepositPayment(data.payment);
      if (!res.ok) {
        setDepositError(data.error || 'Could not create deposit');
        if ((data.error || '').includes('quoted total')) setDepositQuote(null);
      } else {
        setDepositQuote(null);
      }
    } catch {
      setDepositError('Network error creating deposit');
    }
    setIsCreatingDeposit(false);
  };

  // Poll deposit status until terminal (webhook usually beats this).
  useEffect(() => {
    if (!depositPayment?.reference) return undefined;
    if (['success', 'failed', 'expired', 'mismatch'].includes(depositPayment.status)) {
      return undefined;
    }
    const timer = setInterval(async () => {
      try {
        const res = await fetch(
          `${API_BASE_URL}/api/wallet/deposit/ivorypay/${depositPayment.reference}`);
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.payment) {
          setDepositPayment(data.payment);
          if (data.payment.status === 'success') fetchBalances();
        }
      } catch { /* keep polling */ }
    }, 5000);
    return () => clearInterval(timer);
  }, [depositPayment?.reference, depositPayment?.status]);

  useEffect(() => {
    if (activeTab === 'Deposit' && depositMethod === 'Crypto' && user) {
      setRealDepositAddress('Loading your permanent address...');
      fetchDepositAddress(depositAsset, depositNetwork);
    } else if (activeTab === 'Transaction History' && user) {
      fetchWithdrawals();
    }
  }, [activeTab, depositMethod, depositAsset, depositNetwork, user]);

  useEffect(() => {
    fetchBalances();
  }, [user]);

  const resetBankResolution = (keepUnavailable = false) => {
    setResolvedAccount(null);
    setResolutionConfirmed(false);
    setResolveError('');
    if (!keepUnavailable) setResolutionUnavailable(false);
    setResolutionAck(false);
  };

  // Bank directory for bank-transfer withdrawals, per currency.
  useEffect(() => {
    if (withdrawMethod !== 'bank_transfer' || !user) return undefined;
    let cancelled = false;
    (async () => {
      setBanksLoading(true);
      setBanksError('');
      try {
        const res = await fetch(
          `${API_BASE_URL}/api/wallet/payout-banks?currency=${withdrawFiatCurrency}`);
        const data = await res.json().catch(() => ({}));
        if (cancelled) return;
        if (res.ok && Array.isArray(data.banks)) {
          setPayoutBanks(data.banks);
          if (data.banks.length === 0) {
            setBanksError(`No payout banks available for ${withdrawFiatCurrency}.`);
            setResolutionUnavailable(true);
          }
        } else {
          setPayoutBanks([]);
          setBanksError(data.error || 'Bank list unavailable.');
          setResolutionUnavailable(true);
        }
      } catch {
        if (!cancelled) {
          setPayoutBanks([]);
          setBanksError('Bank list unavailable (network error).');
          setResolutionUnavailable(true);
        }
      }
      if (!cancelled) setBanksLoading(false);
    })();
    return () => { cancelled = true; };
  }, [withdrawMethod, withdrawFiatCurrency, user]);

  const resolveBankAccount = async () => {
    if (!withdrawBankPayoutCode) { setResolveError('Select a bank first.'); return; }
    if (!withdrawAccountNumber) { setResolveError('Enter the bank account number.'); return; }
    if (withdrawFiatCurrency === 'ZAR' && !withdrawAccountName) {
      setResolveError('Enter the account holder name (required for ZAR).');
      return;
    }
    setIsResolving(true);
    setResolveError('');
    setResolvedAccount(null);
    setResolutionConfirmed(false);
    try {
      const res = await fetch(`${API_BASE_URL}/api/wallet/payout-account/resolve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          account_number: withdrawAccountNumber,
          bank_code: withdrawBankPayoutCode,
          currency: withdrawFiatCurrency,
          account_name: withdrawAccountName || undefined,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.account_name) {
        setResolvedAccount(data);
        setWithdrawAccountName(data.account_name);
        setResolutionUnavailable(false);
        setResolutionAck(false);
      } else if (res.status >= 502 || res.status === 503) {
        setResolutionUnavailable(true);
        setResolveError(data.error || 'Account resolution is unavailable right now.');
      } else {
        setResolveError(data.error || 'Account could not be resolved. Check the details.');
      }
    } catch {
      setResolutionUnavailable(true);
      setResolveError('Account resolution is unavailable (network error).');
    }
    setIsResolving(false);
  };

  const assetNames = { USDT: 'Tether', BTC: 'Bitcoin', ETH: 'Ethereum' };
  
  // Calculate Totals (Mock prices for now, ideally fetch from live ticker)
  const prices = { USDT: 1, BTC: 65000, ETH: 3500 };
  
  const spotBalances = balances.filter(b => b.account_type === 'spot');
  const futuresBalances = balances.filter(b => b.account_type === 'futures');
  const earnBalances = balances.filter(b => b.account_type === 'earn');

  const calculateTotalUSD = (accBalances) => {
    return accBalances.reduce((sum, b) => {
      const price = prices[b.asset] || 0;
      return sum + (parseFloat(b.total) * price);
    }, 0);
  };

  const spotTotalUSD = calculateTotalUSD(spotBalances);
  const futuresTotalUSD = calculateTotalUSD(futuresBalances);
  const earnTotalUSD = calculateTotalUSD(earnBalances);
  const totalBalanceUSD = spotTotalUSD + futuresTotalUSD + earnTotalUSD;
  const totalBalanceBTC = (totalBalanceUSD / prices.BTC).toFixed(8);

  const renderOverview = () => (
    <div className="space-y-6">
      {/* Total Balance Card */}
      <div className="bg-white p-6 rounded-xl shadow-sm border border-blue-50">
        <h3 className="text-secondary text-sm font-medium mb-2">Estimated Balance</h3>
        <div className="flex items-baseline space-x-3">
          <span className="text-4xl font-bold text-primary">{isLoading ? '...' : totalBalanceBTC}</span>
          <span className="text-xl font-medium text-secondary">BTC</span>
        </div>
        <div className="text-secondary mt-1">≈ ${totalBalanceUSD.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</div>
        
        <div className="mt-8 grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="p-4 bg-blue-50/50 rounded-lg border border-blue-100">
            <div className="text-sm text-secondary mb-1">Spot Account</div>
            <div className="text-lg font-bold text-primary">${spotTotalUSD.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</div>
          </div>
          <div className="p-4 bg-blue-50/50 rounded-lg border border-blue-100">
            <div className="text-sm text-secondary mb-1">Futures Account</div>
            <div className="text-lg font-bold text-primary">${futuresTotalUSD.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</div>
          </div>
          <div className="p-4 bg-blue-50/50 rounded-lg border border-blue-100">
            <div className="text-sm text-secondary mb-1">Earn Account</div>
            <div className="text-lg font-bold text-primary">${earnTotalUSD.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</div>
          </div>
        </div>
      </div>

      {/* Asset List */}
      <div className="bg-white rounded-xl shadow-sm border border-blue-50 overflow-hidden">
        <div className="p-4 border-b border-blue-50 flex justify-between items-center bg-blue-50/30">
          <h3 className="font-bold text-primary">My Spot Assets</h3>
          <input type="text" placeholder="Search Coin" className="px-3 py-1.5 text-sm border border-blue-200 rounded-md focus:outline-none focus:border-accent" />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="text-secondary text-xs uppercase bg-gray-50/50">
                <th className="px-6 py-4 font-semibold">Coin</th>
                <th className="px-6 py-4 font-semibold">Total</th>
                <th className="px-6 py-4 font-semibold">Available</th>
                <th className="px-6 py-4 font-semibold">Value (USD)</th>
                <th className="px-6 py-4 font-semibold text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-blue-50 text-sm">
              {isLoading ? (
                <tr>
                  <td colSpan="5" className="px-6 py-8 text-center text-secondary">Loading balances...</td>
                </tr>
              ) : spotBalances.length === 0 ? (
                <tr>
                  <td colSpan="5" className="px-6 py-8 text-center text-secondary">No assets found.</td>
                </tr>
              ) : spotBalances.map(b => (
                <tr key={b.asset} className="hover:bg-blue-50/50">
                  <td className="px-6 py-4">
                    <div className="flex items-center">
                      <div className="w-6 h-6 rounded-full bg-blue-100 text-primary font-bold flex items-center justify-center text-xs mr-3">
                        {b.asset[0]}
                      </div>
                      <div>
                        <div className="font-bold text-primary">{b.asset}</div>
                        <div className="text-xs text-secondary">{assetNames[b.asset] || b.asset}</div>
                      </div>
                    </div>
                  </td>
                  <td className="px-6 py-4 font-medium text-primary">{parseFloat(b.total).toFixed(6)}</td>
                  <td className="px-6 py-4 text-secondary">{parseFloat(b.available).toFixed(6)}</td>
                  <td className="px-6 py-4 text-secondary">${(parseFloat(b.total) * (prices[b.asset] || 0)).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</td>
                  <td className="px-6 py-4 text-right space-x-3">
                    <button onClick={() => setActiveTab('Deposit')} className="text-accent font-medium hover:underline">Deposit</button>
                    <button onClick={() => setActiveTab('Withdraw')} className="text-secondary hover:text-primary font-medium hover:underline">Withdraw</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );

  const renderDeposit = () => {
    const details = depositPayment?.collection_details || {};
    const instructions = details.paymentInstructions?.steps || [];
    return (
    <div className="bg-white p-6 rounded-xl shadow-sm border border-blue-50 max-w-2xl mx-auto">
      <h3 className="text-xl font-bold text-primary mb-6">Deposit Funds</h3>

      <div className="flex space-x-2 mb-8">
        {[['Crypto', 'Deposit Crypto'], ['MobileMoney', 'Mobile Money'], ['Fiat', 'Bank / Fiat']].map(([value, label]) => (
          <button
            key={value}
            onClick={() => { setDepositMethod(value); setDepositPayment(null); setDepositQuote(null); setDepositError(''); }}
            className={`flex-1 py-3 rounded-md font-bold transition ${depositMethod === value ? 'bg-primary text-white' : 'bg-gray-100 text-secondary hover:bg-gray-200'}`}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="space-y-6">
        {depositMethod === 'Crypto' ? (
          <>
            <div>
              <label className="block text-sm font-medium text-secondary mb-1">Select Coin</label>
              <select value={depositAsset} onChange={handleDepositCoinChange}
                className="w-full px-4 py-3 rounded-md border border-blue-200 focus:outline-none focus:ring-2 focus:ring-accent">
                <option value="USDT">USDT (Tether)</option>
                <option value="USDC">USDC (USD Coin)</option>
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium text-secondary mb-1">Select Network</label>
              <select value={depositNetwork} onChange={(e) => setDepositNetwork(e.target.value)}
                className="w-full px-4 py-3 rounded-md border border-blue-200 focus:outline-none focus:ring-2 focus:ring-accent">
                {SUPPORTED_NETWORKS[depositAsset].map(net => (
                  <option key={net} value={net}>{net}</option>
                ))}
              </select>
            </div>
          </>
        ) : (
          <>
            <div>
              <label className="block text-sm font-medium text-secondary mb-1">Currency</label>
              <select value={depositFiatCurrency} onChange={(e) => setDepositFiatCurrency(e.target.value)}
                className="w-full px-4 py-3 rounded-md border border-blue-200 focus:outline-none focus:ring-2 focus:ring-accent">
                {FIAT_CURRENCIES.map(c => <option key={c} value={c}>{c}</option>)}
              </select>
              <p className="text-xs text-secondary mt-1">Credited to your USDT balance at the settled amount after fees.</p>
            </div>
            {depositMethod === 'MobileMoney' && (
              <div>
                <label className="block text-sm font-medium text-secondary mb-1">Mobile Money Number (with country code)</label>
                <input type="tel" value={depositPhone} onChange={(e) => setDepositPhone(e.target.value)}
                  placeholder="+22997000000"
                  className="w-full px-4 py-3 rounded-md border border-blue-200 focus:outline-none focus:ring-2 focus:ring-accent font-mono text-sm" />
              </div>
            )}
          </>
        )}

        <div>
          <label className="block text-sm font-medium text-secondary mb-1">
            Amount {depositMethod === 'Crypto' ? `(${depositAsset})` : `(${depositFiatCurrency})`}
          </label>
          <input type="number" min="0" step="any" value={depositAmount}
            onChange={(e) => { setDepositAmount(e.target.value); setDepositQuote(null); }} placeholder="0.00"
            className="w-full px-4 py-3 rounded-md border border-blue-200 focus:outline-none focus:ring-2 focus:ring-accent font-mono" />
        </div>

        {depositError && (
          <div className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-md px-4 py-3">{depositError}</div>
        )}

        {depositMethod !== 'Crypto' && depositQuote && (
          <div className="bg-gray-50 p-4 rounded-lg border border-gray-100 space-y-2 text-sm">
            <div className="flex justify-between"><span className="text-secondary">Deposit amount</span><span className="font-mono">{depositQuote.quote.principal_amount} {depositQuote.quote.currency}</span></div>
            {depositQuote.quote.fee_bearer === 'CUSTOMER' ? (
              <div className="flex justify-between"><span className="text-secondary">Ivorypay fee</span><span className="font-mono">{depositQuote.quote.platform_fee} {depositQuote.quote.currency}</span></div>
            ) : (
              <div className="flex justify-between"><span className="text-secondary">Ivorypay fee</span><span className="font-medium text-green-700">Absorbed by platform</span></div>
            )}
            <div className="flex justify-between font-bold text-primary"><span>You pay</span><span className="font-mono">{depositQuote.quote.total_amount} {depositQuote.quote.currency}</span></div>
            <p className="text-xs text-secondary">Quote expires {depositQuote.quote.expires_at ? new Date(depositQuote.quote.expires_at).toLocaleTimeString() : 'in 5 minutes'}.</p>
          </div>
        )}

        {depositMethod === 'Crypto' || depositQuote ? (
          <button onClick={createIvorypayDeposit} disabled={isCreatingDeposit}
            className="w-full py-4 bg-primary text-white rounded-md font-bold text-lg hover:bg-opacity-90 transition disabled:opacity-50">
            {isCreatingDeposit ? 'Creating deposit...' : depositMethod === 'Crypto' ? 'Create Deposit' : 'Confirm & Pay'}
          </button>
        ) : (
          <button onClick={requestDepositQuote} disabled={isCreatingDeposit}
            className="w-full py-4 bg-primary text-white rounded-md font-bold text-lg hover:bg-opacity-90 transition disabled:opacity-50">
            {isCreatingDeposit ? 'Getting quote...' : 'Get Quote'}
          </button>
        )}

        {depositPayment && (
          <div className="bg-blue-50 p-6 rounded-lg border border-blue-100 space-y-3">
            <div className="flex justify-between text-sm">
              <span className="text-secondary">Status</span>
              <span className="font-bold text-primary uppercase">{depositPayment.status}</span>
            </div>
            {depositPayment.expected_amount && (
              <div className="flex justify-between text-sm">
                <span className="text-secondary">Send exactly</span>
                <span className="font-mono font-bold text-primary">
                  {depositPayment.expected_amount} {depositMethod === 'Crypto' ? depositPayment.token : depositPayment.fiat_currency}
                </span>
              </div>
            )}
            {details.address && (
              <>
                <div className="flex justify-center">
                  <div className="w-40 h-40 bg-white border border-gray-200 p-2 shadow-sm flex items-center justify-center">
                    <QRCodeSVG value={details.address} size={140} />
                  </div>
                </div>
                <div className="flex items-center">
                  <input readOnly value={details.address} className="w-full px-3 py-2 bg-white border border-blue-200 rounded-l-md text-sm text-primary font-mono text-center" />
                  <button onClick={() => navigator.clipboard.writeText(details.address)}
                    className="bg-accent text-primary px-4 py-2 rounded-r-md font-bold text-sm">Copy</button>
                </div>
                <p className="text-xs text-secondary text-center">
                  Send only {depositPayment.token} on {details.network || depositPayment.network} to this address before it expires.
                </p>
              </>
            )}
            {details.accountNumber && (
              <div className="text-sm space-y-1">
                <div className="flex justify-between"><span className="text-secondary">Bank</span><span className="font-medium">{details.bankName}</span></div>
                <div className="flex justify-between"><span className="text-secondary">Account number</span><span className="font-mono font-medium">{details.accountNumber}</span></div>
                <div className="flex justify-between"><span className="text-secondary">Account name</span><span className="font-medium">{details.accountName}</span></div>
              </div>
            )}
            {details.checkoutUrl && (
              <a href={details.checkoutUrl} target="_blank" rel="noreferrer"
                className="block text-center w-full py-3 bg-accent text-primary rounded-md font-bold">
                Approve payment
              </a>
            )}
            {instructions.length > 0 && (
              <ol className="list-decimal list-inside text-sm text-secondary space-y-1">
                {instructions.map((step, i) => <li key={i}>{typeof step === 'string' ? step : JSON.stringify(step)}</li>)}
              </ol>
            )}
            {depositPayment.expires_at && depositPayment.status === 'pending' && (
              <p className="text-xs text-secondary text-center">
                Expires {new Date(depositPayment.expires_at).toLocaleTimeString()} — status updates automatically.
              </p>
            )}
            {depositPayment.status === 'success' && (
              <p className="text-sm text-green-700 font-semibold text-center">
                Deposit credited: {depositPayment.credited_amount} {depositPayment.token}
              </p>
            )}
            {['failed', 'expired', 'mismatch'].includes(depositPayment.status) && (
              <p className="text-sm text-red-700 font-semibold text-center">
                Deposit {depositPayment.status}. {depositPayment.failure_reason || ''}
              </p>
            )}
          </div>
        )}

        {depositMethod === 'Crypto' && (
          <div className="border-t border-blue-50 pt-4">
            <p className="text-sm font-medium text-secondary mb-2">Your permanent {depositAsset} address ({depositNetwork})</p>
            <div className="flex items-center">
              <input readOnly value={realDepositAddress} className="w-full px-3 py-2 bg-gray-50 border border-blue-200 rounded-l-md text-sm text-primary font-mono text-center" />
              <button onClick={() => navigator.clipboard.writeText(realDepositAddress)}
                className="bg-accent text-primary px-4 py-2 rounded-r-md font-bold text-sm">Copy</button>
            </div>
            <p className="text-xs text-secondary mt-1">Reuse this address for repeat deposits; credited automatically on confirmation.</p>
          </div>
        )}
      </div>
    </div>
    );
  };

  const handleWithdrawSubmit = async () => {
    if (!withdrawAmount || parseFloat(withdrawAmount) <= 0) return alert("Enter a valid amount");
    if (withdrawMethod === 'crypto' && !withdrawAddress) return alert("Enter a destination address");
    if (withdrawMethod !== 'crypto' && !withdrawAccountNumber) return alert("Enter the payout account / mobile money number");
    if (withdrawMethod === 'bank_transfer' && !withdrawBankPayoutCode) return alert("Select a bank");
    if (withdrawMethod === 'bank_transfer' && resolvedAccount && !resolutionConfirmed) {
      return alert("Confirm the resolved account name before submitting");
    }
    if (withdrawMethod === 'bank_transfer' && !resolvedAccount
        && !(resolutionUnavailable && resolutionAck)) {
      return alert("Resolve the account and confirm the account name before submitting");
    }
    if (!user) return alert("You must be logged in");

    setIsSubmitting(true);
    try {
      const idempotencyKey = crypto.randomUUID ? crypto.randomUUID() : `wd_${Date.now()}_${Math.random().toString(36).substring(2, 9)}`;
      const body = {
        asset: withdrawAsset,
        amount: withdrawAmount,
        payout_method: withdrawMethod,
        idempotencyKey,
      };
      if (withdrawMethod === 'crypto') {
        body.address = withdrawAddress;
        body.network = withdrawNetwork;
      } else {
        body.fiat_currency = withdrawFiatCurrency;
        body.account_number = withdrawAccountNumber;
        body.bank_code = (withdrawMethod === 'bank_transfer'
          ? withdrawBankPayoutCode : withdrawBankCode) || undefined;
        body.account_name = withdrawAccountName || undefined;
      }
      const res = await fetch(`${API_BASE_URL}/api/wallet/withdraw`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        alert(data.message || `Withdrawal request submitted! Status: ${data.status || 'pending'}`);
        setWithdrawAmount('');
        setWithdrawAddress('');
        fetchBalances();
        fetchWithdrawals();
      } else {
        alert(`Withdrawal Failed: ${data.error || 'Server rejected withdrawal'}`);
      }
    } catch (err) {
      alert("Network Error");
      console.error(err);
    }
    setIsSubmitting(false);
  };

  const renderWithdraw = () => {
    const selectedAssetBalance = spotBalances.find(b => b.asset === withdrawAsset)?.available || "0.00";
    const inputClass = "w-full px-4 py-3 rounded-md border border-blue-200 focus:outline-none focus:ring-2 focus:ring-accent";
    return (
      <div className="bg-white p-6 rounded-xl shadow-sm border border-blue-50 max-w-2xl mx-auto">
        <h3 className="text-xl font-bold text-primary mb-6">Withdraw</h3>
        <div className="space-y-6">
          <div>
            <label className="block text-sm font-medium text-secondary mb-1">Payout Method</label>
            <select value={withdrawMethod} onChange={e => {
                setWithdrawMethod(e.target.value);
                if (e.target.value !== 'crypto' && !['USDT', 'USDC'].includes(withdrawAsset)) setWithdrawAsset('USDT');
                if (e.target.value === 'bank_transfer'
                    && !BANK_PAYOUT_CURRENCIES.includes(withdrawFiatCurrency)) {
                  setWithdrawFiatCurrency('NGN');
                }
                resetBankResolution();
              }} className={inputClass}>
              <option value="crypto">Crypto address</option>
              <option value="mobile_money">Mobile money</option>
              <option value="bank_transfer">Bank transfer</option>
            </select>
          </div>
          <div>
            <label className="block text-sm font-medium text-secondary mb-1">Select Coin</label>
            <select value={withdrawAsset} onChange={e => {
                setWithdrawAsset(e.target.value);
                setWithdrawNetwork((PAYOUT_NETWORKS[e.target.value] || ['BSC_MAINNET'])[0]);
              }} className={inputClass}>
              <option value="USDT">USDT (Tether)</option>
              <option value="USDC">USDC (USD Coin)</option>
              {withdrawMethod === 'crypto' && <option value="BTC">BTC (Bitcoin)</option>}
              {withdrawMethod === 'crypto' && <option value="ETH">ETH (Ethereum)</option>}
              {withdrawMethod === 'crypto' && <option value="SOL">SOL (Solana)</option>}
            </select>
            {withdrawMethod !== 'crypto' && (
              <p className="text-xs text-secondary mt-1">Amount is in {withdrawAsset}; converted to {withdrawFiatCurrency} at payout.</p>
            )}
          </div>

          {withdrawMethod === 'crypto' ? (
            <>
              <div>
                <label className="block text-sm font-medium text-secondary mb-1">Send to Address</label>
                <input type="text" value={withdrawAddress} onChange={e => setWithdrawAddress(e.target.value)} placeholder="Enter Destination Address" className={`${inputClass} font-mono text-sm`} />
              </div>
              <div>
                <label className="block text-sm font-medium text-secondary mb-1">Select Network</label>
                <select value={withdrawNetwork} onChange={e => setWithdrawNetwork(e.target.value)} className={inputClass}>
                  {(PAYOUT_NETWORKS[withdrawAsset] || []).map(net => (
                    <option key={net} value={net}>{net}</option>
                  ))}
                </select>
              </div>
            </>
          ) : (
            <>
              <div>
                <label className="block text-sm font-medium text-secondary mb-1">Currency</label>
                <select value={withdrawFiatCurrency} onChange={e => {
                    setWithdrawFiatCurrency(e.target.value);
                    setWithdrawBankPayoutCode('');
                    resetBankResolution();
                  }} className={inputClass}>
                  {(withdrawMethod === 'bank_transfer'
                    ? BANK_PAYOUT_CURRENCIES : FIAT_CURRENCIES)
                    .map(c => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
              <div>
                <label className="block text-sm font-medium text-secondary mb-1">
                  {withdrawMethod === 'mobile_money' ? 'Mobile Money Number (with country code)' : 'Bank Account Number'}
                </label>
                <input type="text" value={withdrawAccountNumber} onChange={e => {
                    setWithdrawAccountNumber(e.target.value);
                    if (withdrawMethod === 'bank_transfer') resetBankResolution(!!banksError);
                  }}
                  placeholder={withdrawMethod === 'mobile_money' ? '+221771234567' : '0123456789'}
                  className={`${inputClass} font-mono text-sm`} />
              </div>
              {withdrawMethod === 'mobile_money' && (
                <div>
                  <label className="block text-sm font-medium text-secondary mb-1">Correspondent / Network Code (required in TEST)</label>
                  <input type="text" value={withdrawBankCode} onChange={e => setWithdrawBankCode(e.target.value)} placeholder="e.g. MTN_BEN" className={`${inputClass} font-mono text-sm`} />
                  <p className="text-xs text-secondary mt-1">Network is auto-detected from the number in LIVE mode. Benin: MTN / Moov.</p>
                </div>
              )}
              {withdrawMethod === 'bank_transfer' && (
                <>
                  <div>
                    <label className="block text-sm font-medium text-secondary mb-1">Bank</label>
                    {payoutBanks.length > 0 ? (
                      <select value={withdrawBankPayoutCode} onChange={e => {
                          setWithdrawBankPayoutCode(e.target.value);
                          resetBankResolution(!!banksError);
                        }} className={inputClass}>
                        <option value="">Select a bank</option>
                        {payoutBanks.map(bank => (
                          <option key={`${bank.code}-${bank.name}`} value={bank.code}>
                            {bank.name} ({bank.code})
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input type="text" value={withdrawBankPayoutCode} onChange={e => {
                          setWithdrawBankPayoutCode(e.target.value);
                          resetBankResolution(!!banksError);
                        }} placeholder="Bank code, e.g. 044" className={`${inputClass} font-mono text-sm`} />
                    )}
                    {banksLoading && (
                      <p className="text-xs text-secondary mt-1">Loading banks…</p>
                    )}
                    {banksError && (
                      <p className="text-xs text-red-600 mt-1">
                        {banksError} Enter the bank code manually and check
                        the account details carefully.
                      </p>
                    )}
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-secondary mb-1">
                      Account Name{withdrawFiatCurrency === 'ZAR' ? ' (required for ZAR)' : ''}
                    </label>
                    <input type="text" value={withdrawAccountName} onChange={e => setWithdrawAccountName(e.target.value)} placeholder="Account holder name" className={inputClass} />
                  </div>
                  <div>
                    <button type="button" onClick={resolveBankAccount}
                      disabled={isResolving || !withdrawBankPayoutCode || !withdrawAccountNumber}
                      className="px-4 py-2 bg-primary text-white rounded-md font-medium hover:bg-opacity-90 transition disabled:opacity-50">
                      {isResolving ? 'Resolving…' : 'Resolve account'}
                    </button>
                    {resolveError && (
                      <p className="text-xs text-red-600 mt-2">{resolveError}</p>
                    )}
                    {resolvedAccount && (
                      <div className="mt-3 p-3 rounded-md border border-blue-200 bg-blue-50">
                        <p className="text-sm text-secondary">
                          {resolvedAccount.name_verified
                            ? 'Account holder' : 'Account holder (as supplied, not bank-verified)'}
                        </p>
                        <p className="font-bold text-primary">{resolvedAccount.account_name}</p>
                        <label className="flex items-center gap-2 mt-2 text-sm text-secondary">
                          <input type="checkbox" checked={resolutionConfirmed}
                            onChange={e => setResolutionConfirmed(e.target.checked)} />
                          This is the correct recipient account
                        </label>
                      </div>
                    )}
                    {!resolvedAccount && resolutionUnavailable && (
                      <div className="mt-3 p-3 rounded-md border border-yellow-300 bg-yellow-50">
                        <p className="text-sm text-secondary">
                          Account resolution is unavailable, so we cannot
                          verify the account holder name. Double-check the
                          bank, account number and account name before
                          submitting.
                        </p>
                        <label className="flex items-center gap-2 mt-2 text-sm text-secondary">
                          <input type="checkbox" checked={resolutionAck}
                            onChange={e => setResolutionAck(e.target.checked)} />
                          I checked the bank account details manually
                        </label>
                      </div>
                    )}
                  </div>
                </>
              )}
            </>
          )}

          <div>
            <div className="flex justify-between mb-1">
              <label className="block text-sm font-medium text-secondary">Withdrawal Amount ({withdrawAsset})</label>
              <span className="text-xs text-primary font-medium cursor-pointer" onClick={() => setWithdrawAmount(selectedAssetBalance)}>Available: {selectedAssetBalance} {withdrawAsset}</span>
            </div>
            <div className="relative">
              <input type="number" min="0" step="any" value={withdrawAmount} onChange={e => setWithdrawAmount(e.target.value)} placeholder="0.00" className={`${inputClass} font-mono`} />
              <button onClick={() => setWithdrawAmount(selectedAssetBalance)} className="absolute right-3 top-3 text-accent font-bold text-sm hover:opacity-80">MAX</button>
            </div>
          </div>

          <p className="text-xs text-secondary">
            Withdrawals are reviewed before payout via Ivorypay. Network/provider fees are charged to the platform balance on top of the amount above.
          </p>

          {withdrawMethod === 'bank_transfer' && !resolutionConfirmed
            && !(resolutionUnavailable && resolutionAck) && (
            <p className="text-xs text-secondary">
              Resolve the account and confirm the account holder name
              before submitting.
            </p>
          )}
          <button onClick={handleWithdrawSubmit}
            disabled={isSubmitting || (withdrawMethod === 'bank_transfer'
              && !resolutionConfirmed
              && !(resolutionUnavailable && resolutionAck))}
            className="w-full py-4 bg-primary text-white rounded-md font-bold text-lg hover:bg-opacity-90 transition disabled:opacity-50">
            {isSubmitting ? 'Processing...' : 'Submit Withdrawal'}
          </button>
        </div>
      </div>
    );
  };

  const handleTransferSubmit = async () => {
    if (!transferAmount || parseFloat(transferAmount) <= 0) {
      alert("Please enter a valid transfer amount");
      return;
    }
    if (transferFrom === transferTo) {
      alert("From and To accounts must be different");
      return;
    }
    if (!user) {
      alert("You must be logged in");
      return;
    }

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
          amount: parseFloat(transferAmount)
        })
      });
      const data = await res.json();
      if (res.ok) {
        alert(data.message || `Successfully transferred ${transferAmount} ${transferAsset} from ${transferFrom.toUpperCase()} to ${transferTo.toUpperCase()}!`);
        setTransferAmount('');
        fetchBalances();
      } else {
        alert(`Transfer Failed: ${data.error || 'Server error'}`);
      }
    } catch (err) {
      alert("Network Error");
      console.error(err);
    }
    setIsTransferring(false);
  };

  const renderTransfer = () => {
    const availableBalance = balances.find(b => b.account_type === transferFrom && b.asset === transferAsset)?.available || "0.00000000";

    const swapAccounts = () => {
      const temp = transferFrom;
      setTransferFrom(transferTo);
      setTransferTo(temp);
    };

    return (
      <div className="bg-white p-6 rounded-xl shadow-sm border border-blue-50 max-w-2xl mx-auto">
        <h3 className="text-xl font-bold text-primary mb-2">Internal Transfer</h3>
        <p className="text-secondary text-sm mb-6">Instantly move funds between your Spot, Futures, and Earn accounts with 0 fees.</p>

        <div className="space-y-6">
          {/* Account Route Box */}
          <div className="bg-blue-50/50 p-4 rounded-xl border border-blue-100 flex items-center justify-between gap-4">
            <div className="flex-1">
              <label className="block text-xs font-semibold text-secondary uppercase mb-1">From</label>
              <select
                value={transferFrom}
                onChange={e => setTransferFrom(e.target.value)}
                className="w-full bg-white px-3 py-2 rounded-lg border border-blue-200 font-bold text-primary text-sm focus:outline-none focus:ring-2 focus:ring-accent"
              >
                <option value="spot">Spot Account</option>
                <option value="futures">Futures Account</option>
                <option value="earn">Earn Account</option>
              </select>
            </div>

            <button
              onClick={swapAccounts}
              title="Swap From / To"
              className="p-2.5 rounded-full bg-white shadow-sm border border-blue-200 text-accent hover:bg-blue-50 hover:scale-105 transition mt-4"
            >
              ⇄
            </button>

            <div className="flex-1">
              <label className="block text-xs font-semibold text-secondary uppercase mb-1">To</label>
              <select
                value={transferTo}
                onChange={e => setTransferTo(e.target.value)}
                className="w-full bg-white px-3 py-2 rounded-lg border border-blue-200 font-bold text-primary text-sm focus:outline-none focus:ring-2 focus:ring-accent"
              >
                <option value="futures">Futures Account</option>
                <option value="spot">Spot Account</option>
                <option value="earn">Earn Account</option>
              </select>
            </div>
          </div>

          {/* Select Coin */}
          <div>
            <label className="block text-sm font-medium text-secondary mb-1">Select Coin</label>
            <select
              value={transferAsset}
              onChange={e => setTransferAsset(e.target.value)}
              className="w-full px-4 py-3 rounded-md border border-blue-200 focus:outline-none focus:ring-2 focus:ring-accent font-bold"
            >
              <option value="USDT">USDT (Tether)</option>
              <option value="BTC">BTC (Bitcoin)</option>
              <option value="ETH">ETH (Ethereum)</option>
              <option value="SOL">SOL (Solana)</option>
            </select>
          </div>

          {/* Amount Input */}
          <div>
            <div className="flex justify-between items-center mb-1">
              <label className="block text-sm font-medium text-secondary">Transfer Amount</label>
              <span className="text-xs text-primary font-medium cursor-pointer" onClick={() => setTransferAmount(availableBalance)}>
                Available in {transferFrom.toUpperCase()}: <span className="font-bold text-accent">{parseFloat(availableBalance).toFixed(4)} {transferAsset}</span>
              </span>
            </div>
            <div className="relative">
              <input
                type="number"
                value={transferAmount}
                onChange={e => setTransferAmount(e.target.value)}
                placeholder="0.00"
                className="w-full px-4 py-3 rounded-md border border-blue-200 focus:outline-none focus:ring-2 focus:ring-accent font-mono text-base"
              />
              <button
                type="button"
                onClick={() => setTransferAmount(availableBalance)}
                className="absolute right-3 top-3 text-accent font-bold text-sm hover:opacity-80"
              >
                MAX
              </button>
            </div>
            
            {/* Quick Percentage Buttons */}
            <div className="grid grid-cols-4 gap-2 mt-2">
              {[0.25, 0.5, 0.75, 1.0].map(pct => (
                <button
                  key={pct}
                  type="button"
                  onClick={() => setTransferAmount((parseFloat(availableBalance) * pct).toFixed(4))}
                  className="py-1 text-xs font-semibold bg-gray-100 hover:bg-blue-50 text-secondary hover:text-accent rounded transition"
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
    <div className="bg-white rounded-xl shadow-sm border border-blue-50 overflow-hidden">
      <div className="p-4 border-b border-blue-50 flex justify-between items-center bg-blue-50/20">
        <h3 className="font-bold text-primary">Withdrawal Requests & Settlements</h3>
        <button onClick={fetchWithdrawals} className="text-xs text-accent font-semibold hover:underline">Refresh</button>
      </div>
      {withdrawals.length === 0 ? (
        <div className="p-12 text-center text-secondary">No recent withdrawal transactions found.</div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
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
                  <td className="p-3 font-mono">{parseFloat(w.amount).toFixed(4)}</td>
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

  const renderExchangeView = () => (
    <div className="container mx-auto max-w-6xl px-4 -mt-10">
      <div className="flex flex-col md:flex-row gap-6">
        {/* Sidebar */}
        <div className="w-full md:w-64 shrink-0">
          <div className="bg-white rounded-xl shadow-sm border border-blue-50 overflow-hidden">
            <div className="p-4 border-b border-blue-50">
              <div className="flex items-center space-x-3">
                <div className="w-10 h-10 bg-blue-100 rounded-full flex items-center justify-center text-primary font-bold">
                  {user?.displayName ? user.displayName.charAt(0).toUpperCase() : 'U'}
                </div>
                <div>
                  <div className="font-bold text-primary truncate max-w-[150px]">{user?.displayName || 'User'}</div>
                  <div className="text-xs text-secondary">
                    UID: {user?.uid != null ? (/^\d+$/.test(String(user.uid)) ? String(198909 + Number(user.uid)) : String(user.uid)) : 'N/A'}
                  </div>
                </div>
              </div>
            </div>
            <div className="p-2 space-y-1">
              {['Overview', 'Deposit', 'Withdraw', 'Transfer', 'Transaction History'].map(tab => (
                <button
                  key={tab}
                  onClick={() => setActiveTab(tab)}
                  className={`w-full text-left px-4 py-3 rounded-lg font-medium transition ${
                    activeTab === tab 
                    ? 'bg-blue-50 text-primary border-l-4 border-accent' 
                    : 'text-secondary hover:bg-gray-50'
                  }`}
                >
                  {tab}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Main Content Area */}
        <div className="flex-1">
          {activeTab === 'Overview' && renderOverview()}
          {activeTab === 'Deposit' && <ManualDepositPanel />}
          {activeTab === 'Withdraw' && renderWithdraw()}
          {activeTab === 'Transfer' && renderTransfer()}
          {activeTab === 'Transaction History' && renderTransactionHistory()}
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-background pb-20">
      <div className="bg-primary pt-10 pb-20 px-4 rounded-b-3xl md:rounded-none">
        <div className="container mx-auto max-w-6xl">
          <div className="flex justify-between items-center mb-6">
            <h1 className="text-3xl font-bold text-white">Wallet</h1>
          </div>
          
          <p className="text-blue-200 text-sm">
            Manage your centralized assets, deposit, and withdraw securely.
          </p>
        </div>
      </div>

      {renderExchangeView()}
    </div>
  );
};

export default Wallet;

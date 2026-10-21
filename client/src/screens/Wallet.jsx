import React, { useState, useEffect, useMemo } from 'react';
import useAuthStore from '../store/useAuthStore';
import { QRCodeSVG } from 'qrcode.react';
import { auth } from '../firebase';
import { API_BASE_URL } from '../utils/api';
import { 
  Wallet as WalletIcon, 
  ArrowDownLeft, 
  ArrowUpRight, 
  ArrowLeftRight, 
  History, 
  Copy, 
  Check, 
  ExternalLink, 
  CheckCircle2, 
  XCircle, 
  ShieldCheck, 
  AlertCircle,
  Coins,
  RefreshCw,
  Search,
  Zap,
  CreditCard
} from 'lucide-react';

const Wallet = () => {
  const { user, profile } = useAuthStore();
  const [activeTab, setActiveTab] = useState('Overview');
  const [depositMethod, setDepositMethod] = useState('Crypto');
  
  const [balances, setBalances] = useState([]);
  const [withdrawals, setWithdrawals] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [copied, setCopied] = useState(false);
  const [isDepositing, setIsDepositing] = useState(false);

  // Toast feedback state
  const [toast, setToast] = useState(null);
  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  // Form States
  const [withdrawAsset, setWithdrawAsset] = useState('USDT');
  const [withdrawAmount, setWithdrawAmount] = useState('');
  const [withdrawAddress, setWithdrawAddress] = useState('');
  const [withdrawNetwork, setWithdrawNetwork] = useState('TRX');
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Transfer States
  const [transferAsset, setTransferAsset] = useState('USDT');
  const [transferFrom, setTransferFrom] = useState('spot');
  const [transferTo, setTransferTo] = useState('futures');
  const [transferAmount, setTransferAmount] = useState('');
  const [isTransferring, setIsTransferring] = useState(false);

  // Deposit States
  const [depositAsset, setDepositAsset] = useState('USDT');
  
  const SUPPORTED_NETWORKS = {
    USDT: ['TRX (TRC20)', 'ETH (ERC20)', 'BSC (BEP20)'],
    BTC: ['BTC (Bitcoin)'],
    ETH: ['ETH (ERC20)'],
    SOL: ['SOL (Solana)']
  };
  
  const [depositNetwork, setDepositNetwork] = useState(SUPPORTED_NETWORKS['USDT'][0]);
  const [realDepositAddress, setRealDepositAddress] = useState('Generating address...');
  const [txHistoryFilter, setTxHistoryFilter] = useState('all');

  // Handle deposit coin change
  const handleDepositCoinChange = (e) => {
    const coin = e.target.value;
    setDepositAsset(coin);
    if (SUPPORTED_NETWORKS[coin]) {
      setDepositNetwork(SUPPORTED_NETWORKS[coin][0]);
    }
  };

  const fetchBalances = async () => {
    if (user?.uid || user?.dbId) {
      try {
        const targetId = user.uid || user.dbId;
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
      const idToken = auth.currentUser ? await auth.currentUser.getIdToken().catch(() => '') : '';
      const uid = user.uid || user.dbId;
      const res = await fetch(`${API_BASE_URL}/api/wallet/withdrawals?userId=${uid}`, {
        headers: { 
          'Authorization': idToken ? `Bearer ${idToken}` : '',
          'x-user-id': uid
        }
      });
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
      const idToken = auth.currentUser ? await auth.currentUser.getIdToken().catch(() => '') : '';
      const chainType = network.includes('(') ? network.split(' ')[0] : network;
      const res = await fetch(`${API_BASE_URL}/api/wallet/deposit-address?coin=${asset}&network=${chainType}`, {
        headers: { 
          'Authorization': idToken ? `Bearer ${idToken}` : '',
          'x-user-id': user.uid || user.dbId
        }
      });
      if (res.ok) {
        const data = await res.json();
        setRealDepositAddress(data.address);
      }
    } catch (err) {
      console.error('Error fetching deposit address:', err);
    }
  };

  useEffect(() => {
    if (activeTab === 'Deposit' && depositMethod === 'Crypto' && user) {
      setRealDepositAddress('Generating address...');
      fetchDepositAddress(depositAsset, depositNetwork);
    } else if (activeTab === 'Transaction History' && user) {
      fetchWithdrawals();
    }
  }, [activeTab, depositMethod, depositAsset, depositNetwork, user]);

  useEffect(() => {
    fetchBalances();
  }, [user]);

  const assetNames = { USDT: 'Tether USD', BTC: 'Bitcoin', ETH: 'Ethereum', SOL: 'Solana' };
  const prices = { USDT: 1, BTC: 68500, ETH: 3650, SOL: 180 };
  
  const spotBalances = balances.filter(b => b.account_type === 'spot');
  const futuresBalances = balances.filter(b => b.account_type === 'futures');
  const earnBalances = balances.filter(b => b.account_type === 'earn');

  const calculateTotalUSD = (accBalances) => {
    return accBalances.reduce((sum, b) => {
      const price = prices[b.asset] || 0;
      return sum + (parseFloat(b.total || b.available || 0) * price);
    }, 0);
  };

  const spotTotalUSD = calculateTotalUSD(spotBalances);
  const futuresTotalUSD = calculateTotalUSD(futuresBalances);
  const earnTotalUSD = calculateTotalUSD(earnBalances);
  const totalBalanceUSD = spotTotalUSD + futuresTotalUSD + earnTotalUSD;
  const totalBalanceBTC = (totalBalanceUSD / (prices.BTC || 68500)).toFixed(6);

  const copyToClipboard = (text) => {
    navigator.clipboard.writeText(text);
    setCopied(true);
    showToast('Copied to clipboard!', 'success');
    setTimeout(() => setCopied(false), 2000);
  };

  const handleSimulateDeposit = async () => {
    if (!user) return showToast('Please login first', 'error');
    setIsDepositing(true);
    try {
      const amountToCredit = depositAsset === 'BTC' ? 0.05 : depositAsset === 'ETH' ? 0.5 : depositAsset === 'SOL' ? 5 : 500;
      const res = await fetch(`${API_BASE_URL}/api/wallet/deposit`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          user_id: user.uid || user.dbId,
          asset: depositAsset,
          amount: amountToCredit,
          account_type: 'spot'
        })
      });
      const data = await res.json();
      if (res.ok) {
        showToast(`Simulated deposit credited: +${amountToCredit} ${depositAsset} added to Spot Wallet!`, 'success');
        fetchBalances();
      } else {
        showToast(data.error || 'Deposit simulation failed', 'error');
      }
    } catch (err) {
      showToast('Network error during deposit', 'error');
    }
    setIsDepositing(false);
  };

  const renderOverview = () => (
    <div className="space-y-6">
      {/* Total Balance Card */}
      <div className="bg-[#0D152D] p-6 rounded-2xl shadow-xl border border-white/5 text-white relative overflow-hidden">
        <div className="flex flex-col sm:flex-row justify-between sm:items-center gap-4">
          <div>
            <span className="text-gray-400 text-xs font-semibold uppercase tracking-wider block mb-1">
              Estimated Total Portfolio Value
            </span>
            <div className="flex items-baseline space-x-3">
              <span className="text-4xl font-black text-white">{isLoading ? '...' : totalBalanceBTC}</span>
              <span className="text-lg font-bold text-[#00B4D8]">BTC</span>
            </div>
            <div className="text-sm font-mono text-gray-300 mt-1">
              ≈ ${totalBalanceUSD.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} USD
            </div>
          </div>

          <div className="flex flex-wrap gap-2.5">
            <button
              onClick={() => setActiveTab('Deposit')}
              className="px-4 py-2.5 bg-[#00B4D8] hover:bg-[#0096c7] text-[#03045E] font-bold text-xs rounded-xl transition shadow-lg shadow-blue-500/20 flex items-center space-x-1.5"
            >
              <ArrowDownLeft className="w-4 h-4" />
              <span>Deposit</span>
            </button>
            <button
              onClick={() => setActiveTab('Withdraw')}
              className="px-4 py-2.5 bg-white/10 hover:bg-white/15 text-white font-bold text-xs rounded-xl transition border border-white/10 flex items-center space-x-1.5"
            >
              <ArrowUpRight className="w-4 h-4" />
              <span>Withdraw</span>
            </button>
            <button
              onClick={() => setActiveTab('Transfer')}
              className="px-4 py-2.5 bg-white/10 hover:bg-white/15 text-white font-bold text-xs rounded-xl transition border border-white/10 flex items-center space-x-1.5"
            >
              <ArrowLeftRight className="w-4 h-4" />
              <span>Transfer</span>
            </button>
          </div>
        </div>
        
        {/* Account Split Cards */}
        <div className="mt-8 grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="p-4 bg-[#070B19]/80 rounded-xl border border-white/5">
            <div className="text-xs text-gray-400 mb-1 flex items-center justify-between">
              <span>Spot Trading Account</span>
              <span className="w-2 h-2 rounded-full bg-emerald-400"></span>
            </div>
            <div className="text-lg font-black text-white">
              ${spotTotalUSD.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </div>
          </div>
          <div className="p-4 bg-[#070B19]/80 rounded-xl border border-white/5">
            <div className="text-xs text-gray-400 mb-1 flex items-center justify-between">
              <span>Perpetual Futures Account</span>
              <span className="w-2 h-2 rounded-full bg-blue-400"></span>
            </div>
            <div className="text-lg font-black text-white">
              ${futuresTotalUSD.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </div>
          </div>
          <div className="p-4 bg-[#070B19]/80 rounded-xl border border-white/5">
            <div className="text-xs text-gray-400 mb-1 flex items-center justify-between">
              <span>Earn & Staking Vault</span>
              <span className="w-2 h-2 rounded-full bg-purple-400"></span>
            </div>
            <div className="text-lg font-black text-white">
              ${earnTotalUSD.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </div>
          </div>
        </div>
      </div>

      {/* Asset List */}
      <div className="bg-[#0D152D] rounded-2xl border border-white/5 overflow-hidden shadow-xl">
        <div className="p-5 border-b border-white/10 flex justify-between items-center bg-white/[0.02]">
          <h3 className="font-bold text-white text-base">Spot Wallet Balances</h3>
          <button onClick={fetchBalances} className="p-2 text-gray-400 hover:text-white transition" title="Refresh balances">
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="text-gray-400 text-xs uppercase bg-white/5 border-b border-white/10">
                <th className="px-6 py-4 font-semibold">Asset</th>
                <th className="px-6 py-4 font-semibold">Total Balance</th>
                <th className="px-6 py-4 font-semibold">Available</th>
                <th className="px-6 py-4 font-semibold">Estimated Value (USD)</th>
                <th className="px-6 py-4 font-semibold text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5 text-gray-200">
              {isLoading ? (
                <tr>
                  <td colSpan="5" className="px-6 py-8 text-center text-gray-400">Loading wallet balances...</td>
                </tr>
              ) : spotBalances.length === 0 ? (
                <tr>
                  <td colSpan="5" className="px-6 py-8 text-center text-gray-400">No assets found in spot wallet.</td>
                </tr>
              ) : spotBalances.map(b => (
                <tr key={b.asset} className="hover:bg-white/[0.02] transition">
                  <td className="px-6 py-4">
                    <div className="flex items-center space-x-3">
                      <div className="w-8 h-8 rounded-full bg-[#00B4D8]/20 border border-[#00B4D8]/30 text-[#00B4D8] font-bold flex items-center justify-center text-xs">
                        {b.asset[0]}
                      </div>
                      <div>
                        <div className="font-bold text-white">{b.asset}</div>
                        <div className="text-xs text-gray-400">{assetNames[b.asset] || b.asset}</div>
                      </div>
                    </div>
                  </td>
                  <td className="px-6 py-4 font-mono font-medium text-white">{parseFloat(b.total || b.available).toFixed(6)}</td>
                  <td className="px-6 py-4 font-mono text-gray-300">{parseFloat(b.available).toFixed(6)}</td>
                  <td className="px-6 py-4 font-mono text-gray-300">
                    ${(parseFloat(b.total || b.available) * (prices[b.asset] || 0)).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </td>
                  <td className="px-6 py-4 text-right space-x-2">
                    <button 
                      onClick={() => {
                        setDepositAsset(b.asset);
                        setActiveTab('Deposit');
                      }} 
                      className="px-3 py-1 bg-[#00B4D8]/20 text-[#00B4D8] hover:bg-[#00B4D8]/30 rounded-lg text-xs font-bold transition"
                    >
                      Deposit
                    </button>
                    <button 
                      onClick={() => {
                        setWithdrawAsset(b.asset);
                        setActiveTab('Withdraw');
                      }} 
                      className="px-3 py-1 bg-white/10 text-gray-300 hover:text-white rounded-lg text-xs font-bold transition"
                    >
                      Withdraw
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );

  const renderDeposit = () => (
    <div className="bg-[#0D152D] p-6 rounded-2xl shadow-xl border border-white/5 max-w-2xl mx-auto text-white">
      <div className="flex justify-between items-center mb-6">
        <div>
          <h3 className="text-xl font-bold text-white">Deposit Crypto Assets</h3>
          <p className="text-xs text-gray-400 mt-0.5">Fund your spot trading wallet via decentralized multi-chain transfer.</p>
        </div>
        <button
          onClick={handleSimulateDeposit}
          disabled={isDepositing}
          className="px-3.5 py-1.5 bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/30 text-emerald-300 text-xs font-bold rounded-xl transition flex items-center space-x-1.5"
          title="Instant Sandbox Credit for Testing"
        >
          <Zap className="w-3.5 h-3.5 text-emerald-400" />
          <span>{isDepositing ? 'Crediting...' : `+ Simulate Test Credit`}</span>
        </button>
      </div>

      <div className="space-y-6">
        <div>
          <label className="block text-xs font-semibold uppercase text-gray-400 mb-1.5">Select Asset</label>
          <select 
            value={depositAsset} 
            onChange={handleDepositCoinChange} 
            className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm text-white focus:outline-none focus:border-[#00B4D8]"
          >
            <option value="USDT">USDT (Tether USD)</option>
            <option value="BTC">BTC (Bitcoin)</option>
            <option value="ETH">ETH (Ethereum)</option>
            <option value="SOL">SOL (Solana)</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-semibold uppercase text-gray-400 mb-1.5">Select Blockchain Network</label>
          <select 
            value={depositNetwork} 
            onChange={(e) => setDepositNetwork(e.target.value)} 
            className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm text-white focus:outline-none focus:border-[#00B4D8]"
          >
            {SUPPORTED_NETWORKS[depositAsset]?.map(net => (
              <option key={net} value={net}>{net}</option>
            ))}
          </select>
        </div>

        {/* QR Code and Address Card */}
        <div className="bg-[#070B19] p-6 rounded-2xl border border-white/5 flex flex-col items-center justify-center">
          <div className="w-44 h-44 bg-white p-3 rounded-2xl mb-4 shadow-lg flex items-center justify-center">
            {realDepositAddress === 'Generating address...' ? (
              <span className="text-gray-500 text-xs text-center px-4 animate-pulse">{realDepositAddress}</span>
            ) : (
              <QRCodeSVG value={realDepositAddress} size={150} />
            )}
          </div>

          <div className="w-full">
            <label className="block text-xs font-semibold text-gray-400 mb-1 text-center">Your Personal Custodial Deposit Address</label>
            <div className="flex items-center">
              <input 
                readOnly 
                value={realDepositAddress} 
                className="w-full px-4 py-2.5 bg-[#0D152D] border border-white/10 rounded-l-xl text-xs text-white font-mono text-center focus:outline-none" 
              />
              <button 
                onClick={() => copyToClipboard(realDepositAddress)}
                className="bg-[#00B4D8] text-[#03045E] px-4 py-2.5 rounded-r-xl font-bold text-xs hover:bg-[#0096c7] transition flex items-center space-x-1 shrink-0"
              >
                {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                <span>{copied ? 'Copied' : 'Copy'}</span>
              </button>
            </div>
          </div>
        </div>

        {/* Security Alert Note */}
        <div className="p-4 bg-blue-500/10 border border-blue-500/20 rounded-xl text-xs text-blue-200 leading-relaxed flex items-start space-x-3">
          <ShieldCheck className="w-5 h-5 text-[#00B4D8] shrink-0 mt-0.5" />
          <div>
            <span className="font-bold text-white block mb-0.5">Deposit Verification Protocol</span>
            Send only <strong className="text-white">{depositAsset}</strong> on the <strong className="text-white">{depositNetwork}</strong> network. Deposits are automatically credited into your spot ledger after 12 confirmations.
          </div>
        </div>
      </div>
    </div>
  );

  const handleWithdrawSubmit = async () => {
    if (!withdrawAmount || parseFloat(withdrawAmount) <= 0) return showToast('Please enter a valid withdrawal amount', 'error');
    if (!withdrawAddress.trim()) return showToast('Please provide destination wallet address', 'error');
    if (!user) return showToast('You must be logged in', 'error');

    setIsSubmitting(true);
    try {
      const idToken = auth.currentUser ? await auth.currentUser.getIdToken().catch(() => '') : '';
      const idempotencyKey = crypto.randomUUID ? crypto.randomUUID() : `wd_${Date.now()}_${Math.random().toString(36).substring(2, 9)}`;
      
      const res = await fetch(`${API_BASE_URL}/api/wallet/withdraw`, {
        method: 'POST',
        headers: { 
          'Content-Type': 'application/json', 
          'Authorization': idToken ? `Bearer ${idToken}` : '',
          'x-user-id': user.uid || user.dbId
        },
        body: JSON.stringify({
          user_id: user.uid || user.dbId,
          asset: withdrawAsset,
          amount: parseFloat(withdrawAmount),
          address: withdrawAddress.trim(),
          network: withdrawNetwork,
          idempotencyKey
        })
      });
      
      const data = await res.json();
      if (res.ok) {
        showToast(data.message || `Withdrawal request submitted! Status: ${data.status || 'pending'}`, 'success');
        setWithdrawAmount('');
        setWithdrawAddress('');
        fetchBalances();
        fetchWithdrawals();
      } else {
        showToast(data.error || 'Server rejected withdrawal', 'error');
      }
    } catch (err) {
      showToast('Network error during withdrawal', 'error');
    }
    setIsSubmitting(false);
  };

  const renderWithdraw = () => {
    const selectedAssetBalance = spotBalances.find(b => b.asset === withdrawAsset)?.available || "0.00";
    const fee = withdrawAsset === 'BTC' ? 0.0005 : withdrawAsset === 'ETH' ? 0.005 : 1.0;
    const receiveAmt = Math.max(0, (parseFloat(withdrawAmount) || 0) - fee);

    return (
      <div className="bg-[#0D152D] p-6 rounded-2xl shadow-xl border border-white/5 max-w-2xl mx-auto text-white">
        <h3 className="text-xl font-bold text-white mb-2">Withdraw Crypto</h3>
        <p className="text-xs text-gray-400 mb-6">Custodial broadcast with atomic double-entry ledger lock.</p>
        
        <div className="space-y-5">
          <div>
            <label className="block text-xs font-semibold uppercase text-gray-400 mb-1.5">Select Asset</label>
            <select 
              value={withdrawAsset} 
              onChange={e => setWithdrawAsset(e.target.value)} 
              className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm text-white focus:outline-none focus:border-[#00B4D8]"
            >
              <option value="USDT">USDT (Tether USD)</option>
              <option value="BTC">BTC (Bitcoin)</option>
              <option value="ETH">ETH (Ethereum)</option>
              <option value="SOL">SOL (Solana)</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold uppercase text-gray-400 mb-1.5">Destination Address</label>
            <input 
              type="text" 
              value={withdrawAddress} 
              onChange={e => setWithdrawAddress(e.target.value)} 
              placeholder="Paste public recipient address" 
              className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm text-white font-mono placeholder-gray-600 focus:outline-none focus:border-[#00B4D8]" 
            />
          </div>

          <div>
            <label className="block text-xs font-semibold uppercase text-gray-400 mb-1.5">Network Protocol</label>
            <select 
              value={withdrawNetwork} 
              onChange={e => setWithdrawNetwork(e.target.value)} 
              className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm text-white focus:outline-none focus:border-[#00B4D8]"
            >
              <option value="TRX">TRX (TRC20 - Instant, Low Fee)</option>
              <option value="ETH">ETH (ERC20 - High Security)</option>
              <option value="BSC">BSC (BEP20 - Binance Smart Chain)</option>
              <option value="SOL">SOL (Solana Network)</option>
            </select>
          </div>

          <div>
            <div className="flex justify-between items-center mb-1.5">
              <label className="block text-xs font-semibold uppercase text-gray-400">Withdrawal Amount</label>
              <span className="text-xs text-gray-400">
                Available: <span className="text-[#00B4D8] font-bold font-mono">{parseFloat(selectedAssetBalance).toFixed(4)} {withdrawAsset}</span>
              </span>
            </div>
            <div className="relative">
              <input 
                type="number" 
                step="any"
                value={withdrawAmount} 
                onChange={e => setWithdrawAmount(e.target.value)} 
                placeholder="0.00" 
                className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm text-white font-mono placeholder-gray-600 focus:outline-none focus:border-[#00B4D8]" 
              />
              <button 
                type="button"
                onClick={() => setWithdrawAmount(selectedAssetBalance)} 
                className="absolute right-3 top-2.5 px-2.5 py-1 bg-white/10 text-[#00B4D8] rounded-lg text-xs font-bold hover:bg-white/20 transition"
              >
                MAX
              </button>
            </div>

            {/* Quick Percentage Chips */}
            <div className="grid grid-cols-4 gap-1.5 mt-2">
              {[25, 50, 75, 100].map(pct => (
                <button
                  key={pct}
                  type="button"
                  onClick={() => {
                    const avail = parseFloat(selectedAssetBalance) || 0;
                    setWithdrawAmount(((avail * pct) / 100).toFixed(4));
                  }}
                  className="py-1 text-xs font-semibold bg-[#070B19] border border-white/5 text-gray-400 hover:text-white hover:border-[#00B4D8] rounded-lg transition"
                >
                  {pct}%
                </button>
              ))}
            </div>
          </div>

          <div className="bg-[#070B19] p-4 rounded-xl border border-white/5 space-y-2 text-xs">
            <div className="flex justify-between text-gray-400">
              <span>Network Broadcast Fee</span>
              <span className="font-mono text-white">{fee} {withdrawAsset}</span>
            </div>
            <div className="flex justify-between text-sm font-bold pt-1 border-t border-white/5">
              <span className="text-gray-300">You Will Receive</span>
              <span className="text-[#00B4D8] font-mono">{receiveAmt.toFixed(4)} {withdrawAsset}</span>
            </div>
          </div>

          <button 
            onClick={handleWithdrawSubmit}
            disabled={isSubmitting}
            className="w-full py-3.5 bg-gradient-to-r from-[#00B4D8] to-[#0077B6] text-white rounded-xl font-bold text-sm hover:brightness-110 transition disabled:opacity-50 shadow-lg shadow-blue-500/20"
          >
            {isSubmitting ? 'Verifying & Submitting...' : 'Submit Withdrawal Request'}
          </button>
        </div>
      </div>
    );
  };

  const handleTransferSubmit = async () => {
    if (!transferAmount || parseFloat(transferAmount) <= 0) return showToast('Please enter a valid transfer amount', 'error');
    if (transferFrom === transferTo) return showToast('Source and destination accounts must be different', 'error');
    if (!user) return showToast('You must be logged in', 'error');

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
        showToast(data.message || `Successfully transferred ${transferAmount} ${transferAsset} to ${transferTo.toUpperCase()}!`, 'success');
        setTransferAmount('');
        fetchBalances();
      } else {
        showToast(data.error || 'Transfer failed', 'error');
      }
    } catch (err) {
      showToast('Network error during transfer', 'error');
    }
    setIsTransferring(false);
  };

  const renderTransfer = () => {
    const availableBalance = balances.find(b => b.account_type === transferFrom && b.asset === transferAsset)?.available || "0.000000";

    const swapAccounts = () => {
      const temp = transferFrom;
      setTransferFrom(transferTo);
      setTransferTo(temp);
    };

    return (
      <div className="bg-[#0D152D] p-6 rounded-2xl shadow-xl border border-white/5 max-w-2xl mx-auto text-white">
        <h3 className="text-xl font-bold text-white mb-2">Instant Account Transfer</h3>
        <p className="text-gray-400 text-xs mb-6">Zero-fee real-time liquidity transfer between your Spot, Futures, and Earn ledgers.</p>

        <div className="space-y-5">
          {/* Account Route Box */}
          <div className="bg-[#070B19] p-4 rounded-xl border border-white/5 flex items-center justify-between gap-3">
            <div className="flex-1">
              <label className="block text-[10px] font-bold text-gray-400 uppercase mb-1">From Account</label>
              <select
                value={transferFrom}
                onChange={e => setTransferFrom(e.target.value)}
                className="w-full bg-[#0D152D] px-3 py-2 rounded-lg border border-white/10 font-bold text-white text-xs focus:outline-none focus:border-[#00B4D8]"
              >
                <option value="spot">Spot Trading Account</option>
                <option value="futures">Futures Margin Account</option>
                <option value="earn">Earn Vault Account</option>
              </select>
            </div>

            <button
              type="button"
              onClick={swapAccounts}
              title="Swap From / To"
              className="p-2.5 rounded-full bg-white/5 border border-white/10 text-[#00B4D8] hover:bg-white/10 transition mt-3"
            >
              <ArrowLeftRight className="w-4 h-4" />
            </button>

            <div className="flex-1">
              <label className="block text-[10px] font-bold text-gray-400 uppercase mb-1">To Account</label>
              <select
                value={transferTo}
                onChange={e => setTransferTo(e.target.value)}
                className="w-full bg-[#0D152D] px-3 py-2 rounded-lg border border-white/10 font-bold text-white text-xs focus:outline-none focus:border-[#00B4D8]"
              >
                <option value="futures">Futures Margin Account</option>
                <option value="spot">Spot Trading Account</option>
                <option value="earn">Earn Vault Account</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold uppercase text-gray-400 mb-1.5">Select Asset</label>
            <select
              value={transferAsset}
              onChange={e => setTransferAsset(e.target.value)}
              className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm text-white font-bold focus:outline-none focus:border-[#00B4D8]"
            >
              <option value="USDT">USDT (Tether USD)</option>
              <option value="BTC">BTC (Bitcoin)</option>
              <option value="ETH">ETH (Ethereum)</option>
              <option value="SOL">SOL (Solana)</option>
            </select>
          </div>

          <div>
            <div className="flex justify-between items-center mb-1.5">
              <label className="block text-xs font-semibold uppercase text-gray-400">Transfer Amount</label>
              <span className="text-xs text-gray-400">
                Available in {transferFrom.toUpperCase()}: <span className="font-bold text-[#00B4D8] font-mono">{parseFloat(availableBalance).toFixed(4)} {transferAsset}</span>
              </span>
            </div>
            <div className="relative">
              <input
                type="number"
                step="any"
                value={transferAmount}
                onChange={e => setTransferAmount(e.target.value)}
                placeholder="0.00"
                className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm text-white font-mono placeholder-gray-600 focus:outline-none focus:border-[#00B4D8]"
              />
              <button
                type="button"
                onClick={() => setTransferAmount(availableBalance)}
                className="absolute right-3 top-2.5 px-2.5 py-1 bg-white/10 text-[#00B4D8] rounded-lg text-xs font-bold hover:bg-white/20 transition"
              >
                MAX
              </button>
            </div>
            
            <div className="grid grid-cols-4 gap-1.5 mt-2">
              {[0.25, 0.5, 0.75, 1.0].map(pct => (
                <button
                  key={pct}
                  type="button"
                  onClick={() => setTransferAmount((parseFloat(availableBalance) * pct).toFixed(4))}
                  className="py-1 text-xs font-semibold bg-[#070B19] border border-white/5 text-gray-400 hover:text-white hover:border-[#00B4D8] rounded-lg transition"
                >
                  {pct * 100}%
                </button>
              ))}
            </div>
          </div>

          <div className="bg-[#070B19] p-4 rounded-xl border border-white/5 space-y-1.5 text-xs">
            <div className="flex justify-between">
              <span className="text-gray-400">Internal Ledger Fee</span>
              <span className="font-bold text-emerald-400">0.00 {transferAsset} (Fee Free)</span>
            </div>
            <div className="flex justify-between">
              <span className="text-gray-400">Settlement Speed</span>
              <span className="font-medium text-white">Instant</span>
            </div>
          </div>

          <button
            onClick={handleTransferSubmit}
            disabled={isTransferring}
            className="w-full py-3.5 bg-gradient-to-r from-[#00B4D8] to-[#0077B6] text-white rounded-xl font-bold text-sm hover:brightness-110 transition disabled:opacity-50 shadow-lg shadow-blue-500/20"
          >
            {isTransferring ? 'Processing Ledger...' : 'Confirm Internal Transfer'}
          </button>
        </div>
      </div>
    );
  };

  const filteredWithdrawals = useMemo(() => {
    if (txHistoryFilter === 'all') return withdrawals;
    return withdrawals.filter(w => w.status === txHistoryFilter);
  }, [withdrawals, txHistoryFilter]);

  const renderTransactionHistory = () => (
    <div className="bg-[#0D152D] rounded-2xl border border-white/5 overflow-hidden shadow-xl text-white">
      <div className="p-5 border-b border-white/10 flex flex-col sm:flex-row justify-between sm:items-center gap-3 bg-white/[0.02]">
        <div>
          <h3 className="font-bold text-white text-base">Withdrawal Records & Ledger Status</h3>
          <p className="text-xs text-gray-400">Track on-chain settlements, broadcast hashes, and double-entry ledger audits.</p>
        </div>
        <div className="flex items-center space-x-2">
          <select
            value={txHistoryFilter}
            onChange={e => setTxHistoryFilter(e.target.value)}
            className="bg-[#070B19] border border-white/10 text-xs font-semibold text-gray-200 rounded-lg px-2.5 py-1.5 focus:outline-none focus:border-[#00B4D8]"
          >
            <option value="all">All Statuses</option>
            <option value="pending">Pending Settlement</option>
            <option value="completed">Completed / Broadcast</option>
            <option value="rejected">Rejected & Refunded</option>
          </select>
          <button 
            onClick={fetchWithdrawals} 
            className="p-1.5 bg-white/5 hover:bg-white/10 border border-white/10 rounded-lg text-gray-300 transition"
            title="Refresh"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {filteredWithdrawals.length === 0 ? (
        <div className="p-12 text-center text-gray-400">No withdrawal records matching your filter.</div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="text-gray-400 text-xs uppercase bg-white/5 border-b border-white/10">
                <th className="p-4">Time</th>
                <th className="p-4">Asset</th>
                <th className="p-4">Amount</th>
                <th className="p-4">Network</th>
                <th className="p-4">Destination Address</th>
                <th className="p-4 text-center">Status</th>
                <th className="p-4">Provider TXID</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {filteredWithdrawals.map((w, i) => (
                <tr key={w.withdrawal_uuid || i} className="hover:bg-white/[0.02] transition">
                  <td className="p-4 text-xs text-gray-400 whitespace-nowrap">
                    {w.created_at ? new Date(w.created_at).toLocaleString() : 'N/A'}
                  </td>
                  <td className="p-4 font-bold text-white">{w.asset}</td>
                  <td className="p-4 font-mono font-bold text-white">{parseFloat(w.amount).toFixed(4)}</td>
                  <td className="p-4 text-xs">
                    <span className="px-2 py-0.5 rounded bg-white/5 border border-white/10 font-mono">
                      {w.network}
                    </span>
                  </td>
                  <td className="p-4 font-mono text-xs text-gray-300 max-w-[140px] truncate" title={w.address}>
                    {w.address}
                  </td>
                  <td className="p-4 text-center">
                    <span className={`px-2.5 py-1 rounded-full text-xs font-bold inline-flex items-center space-x-1 ${
                      w.status === 'completed' ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30' :
                      w.status === 'rejected' ? 'bg-rose-500/20 text-rose-300 border border-rose-500/30' :
                      'bg-amber-500/20 text-amber-300 border border-amber-500/30 animate-pulse'
                    }`}>
                      <span>{w.status.toUpperCase()}</span>
                    </span>
                  </td>
                  <td className="p-4 font-mono text-xs text-gray-400 max-w-[140px] truncate" title={w.provider_txid || 'Pending Settlement'}>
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

  return (
    <div className="min-h-screen bg-[#070B19] pb-20">
      {/* Toast Notification */}
      {toast && (
        <div className={`fixed top-6 right-6 z-50 flex items-center space-x-3 px-5 py-3 rounded-xl shadow-2xl backdrop-blur-xl border ${
          toast.type === 'success' 
            ? 'bg-emerald-950/90 border-emerald-500 text-emerald-200' 
            : 'bg-red-950/90 border-red-500 text-red-200'
        } transition-all transform animate-bounce`}>
          {toast.type === 'success' ? <CheckCircle2 className="w-5 h-5 text-emerald-400" /> : <XCircle className="w-5 h-5 text-red-400" />}
          <span className="text-sm font-semibold">{toast.message}</span>
        </div>
      )}

      {/* Header Banner */}
      <div className="bg-gradient-to-b from-[#0D152D] to-[#070B19] border-b border-white/10 pt-10 pb-16 px-4">
        <div className="container mx-auto max-w-6xl">
          <div className="flex flex-col sm:flex-row justify-between sm:items-center gap-4">
            <div>
              <div className="flex items-center space-x-2 text-xs font-bold text-[#00B4D8] uppercase tracking-wider mb-1">
                <WalletIcon className="w-4 h-4" />
                <span>Enterprise Custodial Ledger</span>
              </div>
              <h1 className="text-3xl font-black text-white tracking-tight">Financial Wallet</h1>
              <p className="text-gray-400 text-sm mt-1">
                Manage your digital assets, deposit crypto via multi-chain networks, and withdraw securely.
              </p>
            </div>

            <div className="flex items-center space-x-3">
              <span className="text-xs px-3 py-1 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 font-semibold">
                Double-Entry Ledger Verified
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Main Container */}
      <div className="container mx-auto max-w-6xl px-4 -mt-8">
        <div className="flex flex-col md:flex-row gap-6">
          {/* Sidebar */}
          <div className="w-full md:w-64 shrink-0">
            <div className="bg-[#0D152D] rounded-2xl shadow-xl border border-white/5 overflow-hidden">
              <div className="p-4 border-b border-white/10 bg-white/[0.02]">
                <div className="flex items-center space-x-3">
                  <div className="w-10 h-10 rounded-full bg-gradient-to-tr from-[#00B4D8] to-[#0077B6] flex items-center justify-center text-white font-bold">
                    {user?.displayName ? user.displayName.charAt(0).toUpperCase() : 'U'}
                  </div>
                  <div>
                    <div className="font-bold text-white truncate max-w-[150px]">{user?.displayName || 'Trader'}</div>
                    <div className="text-xs text-gray-400 font-mono">{user?.email || 'Authenticated'}</div>
                  </div>
                </div>
              </div>

              <div className="p-2 space-y-1">
                {[
                  { id: 'Overview', label: 'Wallet Overview', icon: WalletIcon },
                  { id: 'Deposit', label: 'Deposit Crypto', icon: ArrowDownLeft },
                  { id: 'Withdraw', label: 'Withdraw Crypto', icon: ArrowUpRight },
                  { id: 'Transfer', label: 'Internal Transfer', icon: ArrowLeftRight },
                  { id: 'Transaction History', label: 'Transaction History', icon: History }
                ].map(tab => {
                  const Icon = tab.icon;
                  return (
                    <button
                      key={tab.id}
                      onClick={() => setActiveTab(tab.id)}
                      className={`w-full text-left px-4 py-3 rounded-xl font-bold text-xs transition flex items-center space-x-2.5 ${
                        activeTab === tab.id 
                        ? 'bg-[#00B4D8] text-[#03045E] shadow-lg shadow-blue-500/20' 
                        : 'text-gray-400 hover:text-white hover:bg-white/5'
                      }`}
                    >
                      <Icon className="w-4 h-4" />
                      <span>{tab.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Main Content Area */}
          <div className="flex-1">
            {activeTab === 'Overview' && renderOverview()}
            {activeTab === 'Deposit' && renderDeposit()}
            {activeTab === 'Withdraw' && renderWithdraw()}
            {activeTab === 'Transfer' && renderTransfer()}
            {activeTab === 'Transaction History' && renderTransactionHistory()}
          </div>
        </div>
      </div>
    </div>
  );
};

export default Wallet;

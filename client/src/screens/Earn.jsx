import React, { useState, useEffect } from 'react';
import useAuthStore from '../store/useAuthStore';
import { API_BASE_URL } from '../utils/api';
import { 
  PiggyBank, TrendingUp, ShieldCheck, Zap, Coins, 
  ArrowUpRight, CheckCircle2, AlertTriangle, X, RefreshCw, Calculator, Clock
} from 'lucide-react';

const PRODUCTS = [
  { asset: 'USDT', apy: 12.00, tag: 'High Yield', color: 'text-emerald-400', icon: '₮', min: 10 },
  { asset: 'BTC', apy: 5.00, tag: 'Institutional', color: 'text-amber-400', icon: '₿', min: 0.001 },
  { asset: 'ETH', apy: 4.50, tag: 'Validator', color: 'text-cyan-400', icon: 'Ξ', min: 0.01 },
  { asset: 'SOL', apy: 8.50, tag: 'Popular', color: 'text-purple-400', icon: '◎', min: 0.1 }
];

const DURATION_BOOSTS = [
  { label: 'Flexible', days: 0, boost: 0 },
  { label: '30 Days', days: 30, boost: 1.5 },
  { label: '90 Days', days: 90, boost: 3.0 },
  { label: '180 Days', days: 180, boost: 5.0 }
];

export default function Earn() {
  const { user } = useAuthStore();
  const [balances, setBalances] = useState({});
  const [subscriptions, setSubscriptions] = useState([]);
  const [selectedProduct, setSelectedProduct] = useState(null);
  const [selectedDuration, setSelectedDuration] = useState(DURATION_BOOSTS[0]);
  const [amount, setAmount] = useState('');
  const [isSubscribing, setIsSubscribing] = useState(false);
  const [isRedeemingId, setIsRedeemingId] = useState(null);
  const [toast, setToast] = useState(null);

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  const fetchData = async () => {
    if (!user) return;
    try {
      const [resBal, resSub] = await Promise.all([
        fetch(`${API_BASE_URL}/api/wallet/balances/${user.uid}`),
        fetch(`${API_BASE_URL}/api/earn/subscriptions/${user.uid}`)
      ]);

      const dataBal = await resBal.json();
      if (resBal.ok && dataBal.balances) {
        const balMap = {};
        dataBal.balances.forEach(b => {
          if (b.account_type === 'spot') balMap[b.asset] = parseFloat(b.available || 0);
        });
        setBalances(balMap);
      }

      const dataSub = await resSub.json();
      if (resSub.ok && dataSub.subscriptions) {
        setSubscriptions(dataSub.subscriptions);
      }
    } catch (err) {
      console.error('Failed to fetch earn data:', err);
    }
  };

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 6000);
    return () => clearInterval(interval);
  }, [user]);

  const effectiveApy = selectedProduct ? (selectedProduct.apy + selectedDuration.boost) : 0;
  const stakeAmount = parseFloat(amount) || 0;
  const dailyYield = stakeAmount > 0 ? (stakeAmount * (effectiveApy / 100)) / 365 : 0;
  const totalPeriodYield = selectedDuration.days > 0 ? (dailyYield * selectedDuration.days) : (dailyYield * 30);

  const handleSubscribe = async () => {
    if (!user) {
      showToast('Please login to stake assets', 'error');
      return;
    }
    if (!selectedProduct || stakeAmount <= 0) {
      showToast('Please enter a valid staking amount', 'error');
      return;
    }
    const avail = balances[selectedProduct.asset] || 0;
    if (stakeAmount > avail) {
      showToast(`Insufficient ${selectedProduct.asset} balance (${avail.toFixed(4)} available)`, 'error');
      return;
    }

    setIsSubscribing(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/earn/subscribe`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${user.accessToken}` },
        body: JSON.stringify({
          user_id: user.uid,
          asset: selectedProduct.asset,
          amount: stakeAmount,
          apy: (effectiveApy / 100).toFixed(4)
        })
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to subscribe');

      showToast(`Successfully staked ${stakeAmount} ${selectedProduct.asset} @ ${effectiveApy.toFixed(2)}% APY!`);
      setSelectedProduct(null);
      setAmount('');
      fetchData();
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setIsSubscribing(false);
    }
  };

  const handleRedeem = async (stakeId) => {
    if (!user) return;
    setIsRedeemingId(stakeId);
    try {
      const res = await fetch(`${API_BASE_URL}/api/earn/redeem`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${user.accessToken}` },
        body: JSON.stringify({ user_id: user.uid, stake_id: stakeId })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to redeem');

      showToast(`Redeemed Principal: ${data.principal} + Profit: ${data.earned}!`);
      fetchData();
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setIsRedeemingId(null);
    }
  };

  return (
    <div className="min-h-screen bg-[#070B19] text-white p-4 md:p-6 pb-24 font-sans">
      {/* Toast Notification */}
      {toast && (
        <div className={`fixed top-5 right-5 z-50 flex items-center gap-3 px-5 py-3 rounded-xl shadow-2xl backdrop-blur-md border ${
          toast.type === 'error' ? 'bg-red-500/20 border-red-500/50 text-red-200' : 'bg-emerald-500/20 border-emerald-500/50 text-emerald-200'
        }`}>
          {toast.type === 'error' ? <AlertTriangle className="w-5 h-5 text-red-400" /> : <CheckCircle2 className="w-5 h-5 text-emerald-400" />}
          <span className="text-sm font-semibold">{toast.message}</span>
          <button onClick={() => setToast(null)} className="ml-2 text-slate-400 hover:text-white">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      <div className="max-w-7xl mx-auto space-y-6">
        
        {/* Hero Header */}
        <div className="bg-[#0D152D] rounded-2xl p-6 md:p-8 border border-slate-800/80 shadow-2xl relative overflow-hidden">
          <div className="absolute -right-20 -top-20 w-80 h-80 bg-emerald-500/10 rounded-full blur-3xl pointer-events-none"></div>

          <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-6 relative z-10">
            <div>
              <div className="flex items-center gap-3 mb-2">
                <div className="w-10 h-10 rounded-xl bg-emerald-500/20 border border-emerald-500/30 flex items-center justify-center">
                  <PiggyBank className="w-5 h-5 text-emerald-400" />
                </div>
                <h1 className="text-2xl md:text-3xl font-black tracking-tight text-white">Goalign Staking & Earn</h1>
                <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-[#00B4D8]/20 text-[#00B4D8] border border-[#00B4D8]/30">
                  Institutional Yield
                </span>
              </div>
              <p className="text-sm text-slate-400 max-w-2xl">
                Lock your idle crypto assets into regulated institutional yield vaults. Accrue daily interest automatically and redeem your principal anytime.
              </p>
            </div>

            <div className="flex items-center gap-4">
              <div className="bg-[#131E3D] px-5 py-3 rounded-xl border border-slate-700/60">
                <div className="text-[10px] uppercase font-bold text-slate-400">Total Value Locked (TVL)</div>
                <div className="text-lg font-black text-emerald-400 font-mono">$48,920,400</div>
              </div>
            </div>
          </div>
        </div>

        {/* Available Staking Products Grid */}
        <div>
          <div className="flex justify-between items-center mb-4">
            <h2 className="text-lg font-bold text-white flex items-center gap-2">
              <Coins className="w-5 h-5 text-[#00B4D8]" />
              Staking Yield Pools
            </h2>
            <span className="text-xs text-slate-400">Yield paid daily directly to spot wallet</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-5">
            {PRODUCTS.map((prod) => {
              const avail = balances[prod.asset] || 0;
              return (
                <div 
                  key={prod.asset}
                  className="bg-[#0D152D] rounded-2xl border border-slate-800 p-5 shadow-xl flex flex-col justify-between hover:border-slate-700 transition group relative overflow-hidden"
                >
                  <div className="absolute -right-6 -top-6 w-24 h-24 bg-emerald-500/5 rounded-full blur-xl group-hover:bg-emerald-500/10 transition"></div>

                  <div>
                    <div className="flex justify-between items-start mb-4">
                      <div className="flex items-center gap-3">
                        <div className="w-10 h-10 rounded-xl bg-[#131E3D] border border-slate-700 flex items-center justify-center font-black text-lg text-white">
                          {prod.icon}
                        </div>
                        <div>
                          <h3 className="font-black text-base text-white">{prod.asset}</h3>
                          <span className="text-[11px] text-slate-400">Vault Plan</span>
                        </div>
                      </div>
                      <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-[#00B4D8]/20 text-[#00B4D8] border border-[#00B4D8]/30">
                        {prod.tag}
                      </span>
                    </div>

                    <div className="bg-[#131E3D] rounded-xl p-4 border border-slate-800 mb-4">
                      <div className="text-xs text-slate-400 mb-0.5">Annual Percentage Rate (APR)</div>
                      <div className={`text-3xl font-black font-mono tracking-tight ${prod.color}`}>
                        {prod.apy.toFixed(2)}%
                      </div>
                      <div className="text-[11px] text-slate-400 mt-1">Up to +5.0% bonus for fixed terms</div>
                    </div>

                    <div className="space-y-1.5 text-xs text-slate-400 mb-5">
                      <div className="flex justify-between">
                        <span>Available in Spot:</span>
                        <span className="font-mono font-bold text-white">{avail.toFixed(4)} {prod.asset}</span>
                      </div>
                      <div className="flex justify-between">
                        <span>Min. Deposit:</span>
                        <span className="font-mono text-slate-300">{prod.min} {prod.asset}</span>
                      </div>
                    </div>
                  </div>

                  <button
                    onClick={() => {
                      setSelectedProduct(prod);
                      setAmount('');
                    }}
                    className="w-full py-3 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 hover:from-emerald-400 hover:to-teal-400 text-slate-950 font-black text-xs tracking-wider uppercase transition shadow-lg shadow-emerald-500/10 flex items-center justify-center gap-2"
                  >
                    Stake & Earn
                    <ArrowUpRight className="w-4 h-4" />
                  </button>
                </div>
              );
            })}
          </div>
        </div>

        {/* Active Subscriptions Section */}
        {user && (
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 overflow-hidden shadow-xl">
            <div className="px-6 py-4 border-b border-slate-800 flex justify-between items-center">
              <div>
                <h3 className="font-bold text-base text-white flex items-center gap-2">
                  <ShieldCheck className="w-4 h-4 text-emerald-400" />
                  My Active Staking Deposits ({subscriptions.length})
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">Accrued profits compound daily and can be redeemed back to Spot instantly</p>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="bg-[#131E3D] border-b border-slate-800 text-slate-400 font-bold uppercase tracking-wider">
                    <th className="py-3 px-6">Asset</th>
                    <th className="py-3 px-4">Principal Locked</th>
                    <th className="py-3 px-4">Effective APR</th>
                    <th className="py-3 px-4">Live Yield Accrued</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-6 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {subscriptions.length === 0 ? (
                    <tr>
                      <td colSpan="6" className="py-12 text-center text-slate-500">
                        No active staking vaults found. Select an asset above to start earning interest.
                      </td>
                    </tr>
                  ) : subscriptions.map((sub) => (
                    <tr key={sub.id} className="hover:bg-slate-800/30 transition">
                      <td className="py-4 px-6 font-bold text-white font-mono flex items-center gap-2">
                        <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
                        {sub.asset}
                      </td>
                      <td className="py-4 px-4 font-mono font-bold text-slate-200">
                        {parseFloat(sub.amount).toFixed(4)} {sub.asset}
                      </td>
                      <td className="py-4 px-4 font-mono font-bold text-emerald-400">
                        {(parseFloat(sub.apy) * 100).toFixed(2)}%
                      </td>
                      <td className="py-4 px-4 font-mono font-bold text-[#00B4D8]">
                        +{sub.earned} {sub.asset}
                      </td>
                      <td className="py-4 px-4">
                        <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 uppercase">
                          {sub.status || 'Accruing'}
                        </span>
                      </td>
                      <td className="py-4 px-6 text-right">
                        <button
                          onClick={() => handleRedeem(sub.id)}
                          disabled={isRedeemingId === sub.id}
                          className="px-3.5 py-1.5 rounded-lg text-xs font-bold bg-slate-800 hover:bg-slate-700 text-white border border-slate-700 transition"
                        >
                          {isRedeemingId === sub.id ? 'Settling...' : 'Redeem Principal'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

      </div>

      {/* Stake Modal */}
      {selectedProduct && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 max-w-lg w-full p-6 shadow-2xl relative">
            <button 
              onClick={() => setSelectedProduct(null)}
              className="absolute top-5 right-5 text-slate-400 hover:text-white"
            >
              <X className="w-5 h-5" />
            </button>

            <div className="flex items-center gap-3 mb-6">
              <div className="w-12 h-12 rounded-xl bg-emerald-500/20 border border-emerald-500/30 flex items-center justify-center font-bold text-emerald-400 text-lg">
                {selectedProduct.icon}
              </div>
              <div>
                <h3 className="font-black text-lg text-white">Stake {selectedProduct.asset} Vault</h3>
                <p className="text-xs text-slate-400">Institutional yield accrued daily</p>
              </div>
            </div>

            <div className="space-y-4">
              {/* Duration Term Selector */}
              <div>
                <label className="text-xs font-bold text-slate-300 mb-2 block">Select Staking Period</label>
                <div className="grid grid-cols-4 gap-2">
                  {DURATION_BOOSTS.map((dur) => (
                    <button
                      key={dur.label}
                      type="button"
                      onClick={() => setSelectedDuration(dur)}
                      className={`py-2 px-1 rounded-xl text-xs font-bold border transition text-center ${
                        selectedDuration.label === dur.label
                          ? 'bg-[#00B4D8] text-slate-950 border-[#00B4D8]'
                          : 'bg-[#131E3D] text-slate-300 border-slate-700/60 hover:text-white'
                      }`}
                    >
                      <div>{dur.label}</div>
                      {dur.boost > 0 && <div className="text-[10px] text-emerald-400">+{dur.boost}%</div>}
                    </button>
                  ))}
                </div>
              </div>

              {/* Amount Input */}
              <div>
                <div className="flex justify-between items-center mb-1.5">
                  <label className="text-xs font-bold text-slate-300">Deposit Amount</label>
                  <span className="text-xs text-slate-400 font-mono">
                    Available: <strong className="text-white">{(balances[selectedProduct.asset] || 0).toFixed(4)}</strong> {selectedProduct.asset}
                  </span>
                </div>
                <div className="relative">
                  <input 
                    type="number"
                    step="0.001"
                    placeholder={`Min. ${selectedProduct.min}`}
                    value={amount}
                    onChange={(e) => setAmount(e.target.value)}
                    className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-3 text-white font-mono font-bold text-base focus:outline-none focus:border-emerald-500"
                  />
                  <span className="absolute right-4 top-3.5 text-xs font-bold text-slate-400">{selectedProduct.asset}</span>
                </div>

                {/* Percentage Quick Chips */}
                <div className="grid grid-cols-4 gap-2 mt-2">
                  {[25, 50, 75, 100].map((pct) => (
                    <button
                      key={pct}
                      type="button"
                      onClick={() => {
                        const maxVal = balances[selectedProduct.asset] || 0;
                        setAmount(((maxVal * pct) / 100).toFixed(4));
                      }}
                      className="py-1.5 text-xs font-bold rounded-lg bg-[#131E3D] hover:bg-slate-700/60 text-slate-300 border border-slate-700/60 transition"
                    >
                      {pct}%
                    </button>
                  ))}
                </div>
              </div>

              {/* Calculator Summary */}
              <div className="bg-[#131E3D] rounded-xl p-4 border border-slate-800 space-y-2 text-xs">
                <div className="flex justify-between text-slate-400">
                  <span>Effective Annual Yield (APR):</span>
                  <span className="font-mono font-bold text-emerald-400">{effectiveApy.toFixed(2)}%</span>
                </div>
                <div className="flex justify-between text-slate-400">
                  <span>Estimated Daily Earnings:</span>
                  <span className="font-mono font-bold text-white">~{dailyYield.toFixed(6)} {selectedProduct.asset}</span>
                </div>
                <div className="flex justify-between text-slate-400 pt-1 border-t border-slate-800/80">
                  <span>Est. Period Reward:</span>
                  <span className="font-mono font-bold text-[#00B4D8]">~{totalPeriodYield.toFixed(6)} {selectedProduct.asset}</span>
                </div>
              </div>

              {/* Action Button */}
              <button
                onClick={handleSubscribe}
                disabled={isSubscribing}
                className="w-full py-3.5 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 hover:from-emerald-400 hover:to-teal-400 text-slate-950 font-black text-sm tracking-wide transition shadow-lg shadow-emerald-500/20 flex items-center justify-center gap-2"
              >
                {isSubscribing ? (
                  <>
                    <RefreshCw className="w-4 h-4 animate-spin" />
                    Locking Into Vault...
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="w-4 h-4" />
                    Confirm Deposit ({amount || '0'} {selectedProduct.asset})
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}

    </div>
  );
}

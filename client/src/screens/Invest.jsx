import React, { useState, useEffect } from 'react';
import useAuthStore from '../store/useAuthStore';
import { API_BASE_URL } from '../utils/api';
import { 
  TrendingUp, ShieldCheck, Zap, Layers, DollarSign,
  CheckCircle2, AlertTriangle, X, RefreshCw, ArrowUpRight, Clock, Percent
} from 'lucide-react';

const PLEDGE_PRODUCTS = [
  { asset: 'USDT', apy: 0.18, min: 10, icon: '₮', color: 'text-emerald-400' },
  { asset: 'BTC', apy: 0.08, min: 0.001, icon: '₿', color: 'text-amber-400' },
  { asset: 'ETH', apy: 0.06, min: 0.01, icon: 'Ξ', color: 'text-cyan-400' }
];

export const DEFAULT_QUANTIFY_PLANS = [
  { id: 1, title: 'USDT Arbitrage 1-Day Flash Quantify', days: 1, dailyInterest: 0.28, min: 10, max: 200, soldOut: 24 },
  { id: 2, title: 'USDT Arbitrage 2-Day Accelerated Bot', days: 2, dailyInterest: 0.35, min: 100, max: 1000, soldOut: 52 },
  { id: 3, title: 'USDT Arbitrage 30-Day Cross-Exchange Pool', days: 30, dailyInterest: 0.50, min: 500, max: 5000, soldOut: 79 },
  { id: 4, title: 'USDT Arbitrage 90-Day High-Frequency Core', days: 90, dailyInterest: 0.80, min: 1000, max: 10000, soldOut: 88 },
  { id: 5, title: 'USDT Arbitrage 180-Day Institutional Alpha', days: 180, dailyInterest: 1.20, min: 5000, max: 25000, soldOut: 94 },
  { id: 6, title: 'USDT Arbitrage 360-Day Premier VIP Compound', days: 360, dailyInterest: 2.00, min: 10000, max: 100000, soldOut: 97 },
];

export default function Invest() {
  const { user } = useAuthStore();
  const [activeMainTab, setActiveMainTab] = useState('Quantify');
  const [quantifyFilter, setQuantifyFilter] = useState('All');
  
  const [quantifyPlans, setQuantifyPlans] = useState(DEFAULT_QUANTIFY_PLANS);
  const [balances, setBalances] = useState({});
  const [pledges, setPledges] = useState([]);
  
  const [selectedPlan, setSelectedPlan] = useState(null);
  const [planAmount, setPlanAmount] = useState('');
  
  const [selectedPledgeAsset, setSelectedPledgeAsset] = useState(null);
  const [pledgeAmount, setPledgeAmount] = useState('');
  
  const [isLoading, setIsLoading] = useState(false);
  const [toast, setToast] = useState(null);

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  const fetchQuantifyPlans = async () => {
    try {
      const quantRes = await fetch(`${API_BASE_URL}/api/invest/quantify-plans`);
      if (quantRes.ok) {
        const quantData = await quantRes.json();
        if (quantData && Array.isArray(quantData.plans) && quantData.plans.length > 0) {
          setQuantifyPlans(quantData.plans);
        }
      }
    } catch (err) {
      // Keep DEFAULT_QUANTIFY_PLANS fallback
    }
  };

  const fetchUserData = async () => {
    if (!user) return;
    try {
      const balRes = await fetch(`${API_BASE_URL}/api/wallet/balances/${user.uid}`);
      if (balRes.ok) {
        const balData = await balRes.json();
        if (balData.balances) {
          const spots = {};
          balData.balances.forEach(b => {
            if (b.account_type === 'spot') {
              spots[b.asset] = parseFloat(b.available || 0);
            }
          });
          setBalances(spots);
        }
      }
    } catch (err) {
      console.warn('Failed to fetch wallet balances:', err);
    }

    try {
      const pldRes = await fetch(`${API_BASE_URL}/api/invest/pledges/${user.uid}`);
      if (pldRes.ok) {
        const pldData = await pldRes.json();
        if (pldData.pledges) {
          setPledges(pldData.pledges);
        }
      }
    } catch (err) {
      console.warn('Failed to fetch pledges:', err);
    }
  };

  const fetchData = async () => {
    await Promise.allSettled([fetchQuantifyPlans(), fetchUserData()]);
  };

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 6000);
    return () => clearInterval(interval);
  }, [user]);

  const handlePledge = async () => {
    if (!user) {
      showToast('Please login to pledge assets', 'error');
      return;
    }
    const asset = selectedPledgeAsset?.asset;
    const amountVal = parseFloat(pledgeAmount);
    if (!asset || !amountVal || amountVal <= 0) {
      showToast('Please enter a valid amount', 'error');
      return;
    }
    const avail = balances[asset] || 0;
    if (amountVal > avail) {
      showToast(`Insufficient ${asset} balance (${avail.toFixed(4)} available)`, 'error');
      return;
    }

    setIsLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/invest/pledge`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${user.accessToken}` },
        body: JSON.stringify({ user_id: user.uid, asset, amount: amountVal })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to pledge');

      showToast(`Successfully pledged ${amountVal} ${asset}!`);
      setSelectedPledgeAsset(null);
      setPledgeAmount('');
      fetchData();
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setIsLoading(false);
    }
  };

  const handleRedeemPledge = async (stakeId) => {
    if (!user) return;
    setIsLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/invest/redeem`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${user.accessToken}` },
        body: JSON.stringify({ user_id: user.uid, stake_id: stakeId })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to redeem');

      showToast(`Redeemed! Earned: ${data.earned}`);
      fetchData();
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setIsLoading(false);
    }
  };

  const handleBuyQuantify = async () => {
    if (!user) {
      showToast('Please login first', 'error');
      return;
    }
    const amountVal = parseFloat(planAmount);
    if (!selectedPlan || !amountVal || amountVal < selectedPlan.min || amountVal > selectedPlan.max) {
      showToast(`Amount must be between ${selectedPlan.min} and ${selectedPlan.max} USDT`, 'error');
      return;
    }
    const avail = balances['USDT'] || 0;
    if (amountVal > avail) {
      showToast(`Insufficient USDT in spot balance ($${avail.toFixed(2)} available)`, 'error');
      return;
    }

    setIsLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/invest/quantify/buy`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${user.accessToken}` },
        body: JSON.stringify({ firebaseUid: user.uid, planId: selectedPlan.id, amount: amountVal })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to subscribe to quantify plan');

      showToast(`Subscribed to ${selectedPlan.title} (${amountVal} USDT)!`);
      setSelectedPlan(null);
      setPlanAmount('');
      fetchData();
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setIsLoading(false);
    }
  };

  const filteredPlans = quantifyFilter === 'All' 
    ? quantifyPlans 
    : quantifyPlans.filter(p => `${p.days} days` === quantifyFilter || (p.days === 1 && quantifyFilter === '1 days'));

  const durationFilters = ['All', '1 days', '2 days', '30 days', '90 days', '180 days', '360 days'];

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
        
        {/* Top Header Card */}
        <div className="bg-[#0D152D] rounded-2xl p-6 md:p-8 border border-slate-800 shadow-xl flex flex-col md:flex-row justify-between items-start md:items-center gap-6">
          <div>
            <div className="flex items-center gap-3 mb-2">
              <div className="w-10 h-10 rounded-xl bg-[#00B4D8]/20 border border-[#00B4D8]/30 flex items-center justify-center">
                <Layers className="w-5 h-5 text-[#00B4D8]" />
              </div>
              <h1 className="text-2xl md:text-3xl font-black tracking-tight text-white">Investment Portfolios</h1>
              <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-[#00B4D8]/20 text-[#00B4D8] border border-[#00B4D8]/30">
                Arbitrage & Staking
              </span>
            </div>
            <p className="text-sm text-slate-400 max-w-2xl">
              Earn reliable daily passive returns with automated high-frequency arbitrage bots and institutional liquidity pledge pools.
            </p>
          </div>

          <div className="bg-[#131E3D] px-5 py-3.5 rounded-xl border border-slate-700/60">
            <div className="text-[10px] uppercase font-bold text-slate-400">Available Spot USDT</div>
            <div className="text-lg font-black text-emerald-400 font-mono">${(balances['USDT'] || 0).toFixed(2)} USDT</div>
          </div>
        </div>

        {/* Main Tabs */}
        <div className="flex bg-[#0D152D] p-1.5 rounded-xl border border-slate-800 max-w-md">
          <button
            onClick={() => setActiveMainTab('Quantify')}
            className={`flex-1 py-2.5 rounded-lg text-xs font-bold transition ${
              activeMainTab === 'Quantify'
                ? 'bg-[#00B4D8] text-slate-950 shadow-md shadow-[#00B4D8]/20'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            Quantitative Arbitrage Plans
          </button>
          <button
            onClick={() => setActiveMainTab('Pledge')}
            className={`flex-1 py-2.5 rounded-lg text-xs font-bold transition ${
              activeMainTab === 'Pledge'
                ? 'bg-[#00B4D8] text-slate-950 shadow-md shadow-[#00B4D8]/20'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            DeFi Pledge Vaults
          </button>
        </div>

        {/* Quantify Tab Content */}
        {activeMainTab === 'Quantify' && (
          <div className="space-y-6">
            {/* Filter chips */}
            <div className="flex items-center gap-2 overflow-x-auto pb-1 hide-scrollbar">
              <span className="text-xs font-bold text-slate-400 uppercase tracking-wider mr-2">Duration:</span>
              {durationFilters.map((filter) => (
                <button
                  key={filter}
                  onClick={() => setQuantifyFilter(filter)}
                  className={`px-3 py-1 text-xs font-bold rounded-lg transition whitespace-nowrap ${
                    quantifyFilter === filter
                      ? 'bg-[#00B4D8]/20 text-[#00B4D8] border border-[#00B4D8]/40'
                      : 'bg-[#0D152D] text-slate-400 border border-slate-800 hover:text-white'
                  }`}
                >
                  {filter}
                </button>
              ))}
            </div>

            {/* Plans List */}
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
              {filteredPlans.map((plan) => (
                <div 
                  key={plan.id}
                  className="bg-[#0D152D] rounded-2xl border border-slate-800 p-6 shadow-xl flex flex-col justify-between hover:border-slate-700 transition relative overflow-hidden"
                >
                  <div className="absolute top-0 right-0 bg-blue-500/10 text-[#00B4D8] border-b border-l border-blue-500/20 text-[10px] font-bold px-3 py-1 rounded-bl-xl uppercase">
                    {plan.days} Days Lock
                  </div>

                  <div>
                    <h3 className="font-black text-base text-white mb-2 pr-16">{plan.title}</h3>
                    
                    <div className="bg-[#131E3D] rounded-xl p-4 border border-slate-800 mb-4">
                      <div className="flex justify-between items-center mb-1">
                        <span className="text-xs text-slate-400">Daily Return</span>
                        <span className="text-xs text-slate-400 font-mono">Total: {(plan.dailyInterest * plan.days).toFixed(2)}%</span>
                      </div>
                      <div className="text-3xl font-black text-emerald-400 font-mono tracking-tight">
                        +{plan.dailyInterest}% <span className="text-xs font-normal text-slate-400">/ day</span>
                      </div>
                    </div>

                    {/* Quota Progress */}
                    <div className="mb-4">
                      <div className="flex justify-between text-xs text-slate-400 mb-1">
                        <span>Subscription Capacity</span>
                        <span className="font-mono font-bold text-white">{plan.soldOut}% Filled</span>
                      </div>
                      <div className="w-full bg-[#131E3D] h-2 rounded-full overflow-hidden">
                        <div 
                          className="bg-gradient-to-r from-[#00B4D8] to-emerald-400 h-full rounded-full transition-all"
                          style={{ width: `${plan.soldOut}%` }}
                        />
                      </div>
                    </div>

                    <div className="space-y-1.5 text-xs text-slate-400 mb-6">
                      <div className="flex justify-between">
                        <span>Investment Range:</span>
                        <span className="font-mono font-bold text-white">${plan.min} - ${plan.max} USDT</span>
                      </div>
                      <div className="flex justify-between">
                        <span>Risk Protection:</span>
                        <span className="text-emerald-400 font-bold">100% Principal Protected</span>
                      </div>
                    </div>
                  </div>

                  <button
                    onClick={() => {
                      setSelectedPlan(plan);
                      setPlanAmount(plan.min.toString());
                    }}
                    className="w-full py-3 rounded-xl bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 font-black text-xs tracking-wider uppercase transition shadow-lg shadow-[#00B4D8]/10 flex items-center justify-center gap-2"
                  >
                    Invest Now
                    <ArrowUpRight className="w-4 h-4" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Pledge Tab Content */}
        {activeMainTab === 'Pledge' && (
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              {PLEDGE_PRODUCTS.map((prod) => (
                <div 
                  key={prod.asset}
                  className="bg-[#0D152D] rounded-2xl border border-slate-800 p-6 shadow-xl flex flex-col justify-between"
                >
                  <div>
                    <div className="flex justify-between items-center mb-4">
                      <div className="flex items-center gap-3">
                        <div className="w-12 h-12 rounded-xl bg-[#131E3D] border border-slate-700 flex items-center justify-center font-black text-xl text-white">
                          {prod.icon}
                        </div>
                        <div>
                          <h3 className="font-black text-lg text-white">{prod.asset} Pledge Vault</h3>
                          <span className="text-xs text-slate-400">Institutional Staking</span>
                        </div>
                      </div>
                    </div>

                    <div className="bg-[#131E3D] rounded-xl p-4 border border-slate-800 mb-4">
                      <div className="text-xs text-slate-400 mb-1">Fixed APY Rate</div>
                      <div className={`text-3xl font-black font-mono ${prod.color}`}>
                        {(prod.apy * 100).toFixed(0)}%
                      </div>
                    </div>

                    <div className="space-y-1.5 text-xs text-slate-400 mb-6">
                      <div className="flex justify-between">
                        <span>Spot Balance:</span>
                        <span className="font-mono font-bold text-white">{(balances[prod.asset] || 0).toFixed(4)} {prod.asset}</span>
                      </div>
                      <div className="flex justify-between">
                        <span>Minimum Lock:</span>
                        <span className="font-mono text-slate-300">{prod.min} {prod.asset}</span>
                      </div>
                    </div>
                  </div>

                  <button
                    onClick={() => {
                      setSelectedPledgeAsset(prod);
                      setPledgeAmount(prod.min.toString());
                    }}
                    className="w-full py-3 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 hover:from-emerald-400 hover:to-teal-400 text-slate-950 font-black text-xs tracking-wider uppercase transition shadow-lg shadow-emerald-500/10"
                  >
                    Pledge {prod.asset}
                  </button>
                </div>
              ))}
            </div>

            {/* Active Pledges Table */}
            {user && (
              <div className="bg-[#0D152D] rounded-2xl border border-slate-800 overflow-hidden shadow-xl mt-8">
                <div className="px-6 py-4 border-b border-slate-800">
                  <h3 className="font-bold text-base text-white">My Active Pledges ({pledges.length})</h3>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="bg-[#131E3D] border-b border-slate-800 text-slate-400 font-bold uppercase tracking-wider">
                        <th className="py-3 px-6">Asset</th>
                        <th className="py-3 px-4">Amount Pledged</th>
                        <th className="py-3 px-4">Yield Accrued</th>
                        <th className="py-3 px-4">Status</th>
                        <th className="py-3 px-6 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {pledges.length === 0 ? (
                        <tr>
                          <td colSpan="5" className="py-10 text-center text-slate-500">
                            No active pledges found. Choose an asset above to pledge.
                          </td>
                        </tr>
                      ) : pledges.map((p) => (
                        <tr key={p.id} className="hover:bg-slate-800/30 transition">
                          <td className="py-3.5 px-6 font-bold text-white font-mono">{p.asset}</td>
                          <td className="py-3.5 px-4 font-mono font-bold text-slate-200">{parseFloat(p.amount).toFixed(4)}</td>
                          <td className="py-3.5 px-4 font-mono font-bold text-emerald-400">+{p.earned}</td>
                          <td className="py-3.5 px-4">
                            <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 uppercase">
                              Active
                            </span>
                          </td>
                          <td className="py-3.5 px-6 text-right">
                            <button
                              onClick={() => handleRedeemPledge(p.id)}
                              disabled={isLoading}
                              className="px-3 py-1.5 rounded-lg text-xs font-bold bg-slate-800 hover:bg-slate-700 text-white border border-slate-700 transition"
                            >
                              Redeem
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
        )}

      </div>

      {/* Quantify Plan Purchase Modal */}
      {selectedPlan && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 max-w-md w-full p-6 shadow-2xl relative">
            <button 
              onClick={() => setSelectedPlan(null)}
              className="absolute top-5 right-5 text-slate-400 hover:text-white"
            >
              <X className="w-5 h-5" />
            </button>

            <h3 className="font-black text-lg text-white mb-1">{selectedPlan.title}</h3>
            <p className="text-xs text-slate-400 mb-4">{selectedPlan.days}-Day Arbitrage Lock @ +{selectedPlan.dailyInterest}% daily</p>

            <div className="space-y-4">
              <div>
                <div className="flex justify-between items-center mb-1.5 text-xs">
                  <span className="font-bold text-slate-300">Investment Amount (USDT)</span>
                  <span className="text-slate-400 font-mono">
                    Avail: ${(balances['USDT'] || 0).toFixed(2)} USDT
                  </span>
                </div>
                <input 
                  type="number"
                  min={selectedPlan.min}
                  max={selectedPlan.max}
                  value={planAmount}
                  onChange={(e) => setPlanAmount(e.target.value)}
                  className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-3 text-white font-mono font-bold text-base focus:outline-none focus:border-[#00B4D8]"
                />
                <div className="flex justify-between text-[11px] text-slate-400 mt-1">
                  <span>Min: ${selectedPlan.min}</span>
                  <span>Max: ${selectedPlan.max}</span>
                </div>
              </div>

              {/* Estimated Yield Summary */}
              <div className="bg-[#131E3D] rounded-xl p-3.5 border border-slate-800 text-xs space-y-1.5">
                <div className="flex justify-between text-slate-400">
                  <span>Estimated Daily Profit:</span>
                  <span className="font-mono font-bold text-emerald-400">
                    ~${(((parseFloat(planAmount) || 0) * selectedPlan.dailyInterest) / 100).toFixed(2)} USDT
                  </span>
                </div>
                <div className="flex justify-between text-slate-400">
                  <span>Estimated Total Return:</span>
                  <span className="font-mono font-bold text-[#00B4D8]">
                    ~${(((parseFloat(planAmount) || 0) * selectedPlan.dailyInterest * selectedPlan.days) / 100).toFixed(2)} USDT
                  </span>
                </div>
              </div>

              <button
                onClick={handleBuyQuantify}
                disabled={isLoading}
                className="w-full py-3.5 rounded-xl bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 font-black text-sm tracking-wide transition shadow-lg shadow-[#00B4D8]/20 flex items-center justify-center gap-2"
              >
                {isLoading ? (
                  <>
                    <RefreshCw className="w-4 h-4 animate-spin" />
                    Allocating Into Strategy...
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="w-4 h-4" />
                    Confirm Subscription ({planAmount || '0'} USDT)
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Pledge Modal */}
      {selectedPledgeAsset && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 max-w-md w-full p-6 shadow-2xl relative">
            <button 
              onClick={() => setSelectedPledgeAsset(null)}
              className="absolute top-5 right-5 text-slate-400 hover:text-white"
            >
              <X className="w-5 h-5" />
            </button>

            <h3 className="font-black text-lg text-white mb-1">Pledge {selectedPledgeAsset.asset}</h3>
            <p className="text-xs text-slate-400 mb-4">Fixed {(selectedPledgeAsset.apy * 100).toFixed(0)}% APY yield vault</p>

            <div className="space-y-4">
              <div>
                <div className="flex justify-between items-center mb-1.5 text-xs">
                  <span className="font-bold text-slate-300">Amount ({selectedPledgeAsset.asset})</span>
                  <span className="text-slate-400 font-mono">
                    Avail: {(balances[selectedPledgeAsset.asset] || 0).toFixed(4)} {selectedPledgeAsset.asset}
                  </span>
                </div>
                <input 
                  type="number"
                  step="0.001"
                  min={selectedPledgeAsset.min}
                  value={pledgeAmount}
                  onChange={(e) => setPledgeAmount(e.target.value)}
                  className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-3 text-white font-mono font-bold text-base focus:outline-none focus:border-emerald-500"
                />
              </div>

              <button
                onClick={handlePledge}
                disabled={isLoading}
                className="w-full py-3.5 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 hover:from-emerald-400 hover:to-teal-400 text-slate-950 font-black text-sm tracking-wide transition shadow-lg shadow-emerald-500/20"
              >
                {isLoading ? 'Pledging...' : `Confirm Pledge (${pledgeAmount || '0'} ${selectedPledgeAsset.asset})`}
              </button>
            </div>
          </div>
        </div>
      )}

    </div>
  );
}

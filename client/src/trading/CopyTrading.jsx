import React, { useState, useEffect } from 'react';
import useAuthStore from '../store/useAuthStore';
import { API_BASE_URL } from '../utils/api';
import { 
  Users, TrendingUp, ShieldAlert, Award, Star, CheckCircle2,
  AlertTriangle, X, RefreshCw, Sliders, ArrowUpRight, ArrowDownRight,
  DollarSign, Activity, Percent
} from 'lucide-react';

export default function CopyTrading() {
  const { user } = useAuthStore();
  const [masters, setMasters] = useState([]);
  const [allocations, setAllocations] = useState([]);
  const [spotBalance, setSpotBalance] = useState(0);
  
  const [isLoading, setIsLoading] = useState(true);
  const [filterTab, setFilterTab] = useState('All');
  const [selectedMaster, setSelectedMaster] = useState(null);
  const [amount, setAmount] = useState('');
  const [stopLoss, setStopLoss] = useState('10');
  const [takeProfit, setTakeProfit] = useState('30');
  const [isProcessing, setIsProcessing] = useState(false);
  
  const [stopConfirmModal, setStopConfirmModal] = useState(null);
  const [toast, setToast] = useState(null);

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  const fetchData = async () => {
    try {
      setIsLoading(true);
      const [mastersRes, allocRes, balRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/copytrade/masters`),
        user ? fetch(`${API_BASE_URL}/api/copytrade/allocations/${user.uid}`) : Promise.resolve(null),
        user ? fetch(`${API_BASE_URL}/api/wallet/balances/${user.uid}`) : Promise.resolve(null)
      ]);

      const mastersData = await mastersRes.json();
      setMasters(mastersData.masters || []);

      if (allocRes) {
        const allocData = await allocRes.json();
        setAllocations(allocData.allocations || []);
      }

      if (balRes) {
        const balData = await balRes.json();
        if (balData.balances) {
          const usdt = balData.balances.find(b => b.asset === 'USDT' && b.account_type === 'spot');
          if (usdt) setSpotBalance(parseFloat(usdt.available || 0));
        }
      }
    } catch (err) {
      console.error('Failed to fetch copytrade data:', err);
      showToast('Failed to load copy trading data', 'error');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 8000);
    return () => clearInterval(interval);
  }, [user]);

  const handleCopy = async () => {
    if (!user) {
      showToast('Please login to copy trade', 'error');
      return;
    }
    const allocAmount = parseFloat(amount);
    if (!selectedMaster || !allocAmount || allocAmount <= 0) {
      showToast('Please enter a valid investment amount', 'error');
      return;
    }
    if (allocAmount > spotBalance) {
      showToast(`Insufficient Spot USDT balance ($${spotBalance.toFixed(2)} available)`, 'error');
      return;
    }

    setIsProcessing(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/copytrade/copy`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${user.accessToken}` },
        body: JSON.stringify({
          user_id: user.uid,
          master_name: selectedMaster.name,
          amount: allocAmount,
          stop_loss: parseFloat(stopLoss),
          take_profit: parseFloat(takeProfit)
        })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to start copying');

      showToast(`Successfully copied ${selectedMaster.name} with $${allocAmount.toFixed(2)} USDT!`);
      setSelectedMaster(null);
      setAmount('');
      fetchData();
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setIsProcessing(false);
    }
  };

  const handleStopCopy = async (allocationId) => {
    if (!user || !allocationId) return;
    setIsProcessing(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/copytrade/stop`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${user.accessToken}` },
        body: JSON.stringify({
          user_id: user.uid,
          allocation_id: allocationId
        })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to stop copy trading');

      showToast('Copy strategy stopped. Capital returned to your Spot wallet.');
      setStopConfirmModal(null);
      fetchData();
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setIsProcessing(false);
    }
  };

  const filteredMasters = masters.filter(m => {
    if (filterTab === 'High ROI') return parseFloat(m.roi || 0) > 100 || m.roi?.includes('2');
    if (filterTab === 'Low Risk') return m.risk === 'Low';
    if (filterTab === 'Popular') return (m.copiers || 0) > 1000;
    return true;
  });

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
          <div className="absolute -right-16 -top-16 w-80 h-80 bg-[#00B4D8]/10 rounded-full blur-3xl pointer-events-none"></div>
          
          <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-6 relative z-10">
            <div>
              <div className="flex items-center gap-3 mb-2">
                <div className="w-10 h-10 rounded-xl bg-[#00B4D8]/20 border border-[#00B4D8]/30 flex items-center justify-center">
                  <Users className="w-5 h-5 text-[#00B4D8]" />
                </div>
                <h1 className="text-2xl md:text-3xl font-black tracking-tight text-white">Copy Trading Hub</h1>
                <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-500/20 text-emerald-400 border border-emerald-500/30">
                  Automated Mirroring
                </span>
              </div>
              <p className="text-sm text-slate-400 max-w-2xl">
                Automatically mirror trades from elite institutional traders. Set your allocation, enable risk guard stop-losses, and earn profits in real-time.
              </p>
            </div>

            <div className="flex items-center gap-3">
              <div className="bg-[#131E3D] px-4 py-3 rounded-xl border border-slate-700/60">
                <div className="text-[10px] uppercase font-bold text-slate-400">Spot Balance Available</div>
                <div className="text-base font-black text-white font-mono">${spotBalance.toFixed(2)} USDT</div>
              </div>
              <button 
                onClick={() => {
                  setSelectedMaster({
                    name: 'Alpha Whale',
                    roi: '+148.5%',
                    win_rate: '82%',
                    copiers: 1420,
                    risk: 'Moderate'
                  });
                }}
                className="bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 font-bold px-5 py-3 rounded-xl transition shadow-lg shadow-[#00B4D8]/20 flex items-center gap-2 text-sm"
              >
                <Sliders className="w-4 h-4" />
                Quick Copy
              </button>
            </div>
          </div>

          {/* Quick Metrics */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 mt-8 pt-6 border-t border-slate-800">
            <div>
              <div className="text-xs text-slate-400">Total Master Traders</div>
              <div className="text-lg font-black text-white mt-0.5">148 Verified</div>
            </div>
            <div>
              <div className="text-xs text-slate-400">Total Follower Capital</div>
              <div className="text-lg font-black text-[#00B4D8] mt-0.5 font-mono">$18,450,200</div>
            </div>
            <div>
              <div className="text-xs text-slate-400">Top 30D Performance</div>
              <div className="text-lg font-black text-emerald-400 mt-0.5 font-mono">+234.1%</div>
            </div>
            <div>
              <div className="text-xs text-slate-400">Average Win Rate</div>
              <div className="text-lg font-black text-amber-400 mt-0.5 font-mono">81.4%</div>
            </div>
          </div>
        </div>

        {/* User Active Allocations Portfolio */}
        {user && allocations.length > 0 && (
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 overflow-hidden shadow-xl">
            <div className="px-6 py-4 border-b border-slate-800 flex justify-between items-center">
              <div>
                <h3 className="font-bold text-base text-white flex items-center gap-2">
                  <Activity className="w-4 h-4 text-emerald-400" />
                  My Copy Portfolio ({allocations.length})
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">Active strategies currently mirroring trades into your account</p>
              </div>
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-emerald-500/20 text-emerald-400 border border-emerald-500/30">
                <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
                Active Mirroring
              </span>
            </div>

            <div className="p-6 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {allocations.map((alloc) => {
                const principal = parseFloat(alloc.allocated_amount || 0);
                const currentVal = parseFloat(alloc.current_value || principal);
                const pnl = currentVal - principal;
                const pnlPercent = principal > 0 ? ((pnl / principal) * 100).toFixed(2) : '0.00';
                const isProfitable = pnl >= 0;

                return (
                  <div key={alloc.id} className="bg-[#131E3D] rounded-xl border border-slate-700/70 p-5 shadow-lg relative flex flex-col justify-between">
                    <div>
                      <div className="flex justify-between items-start mb-3">
                        <div>
                          <span className="text-[10px] font-bold uppercase tracking-wider text-[#00B4D8]">Master Trader</span>
                          <h4 className="font-black text-base text-white">{alloc.master_name}</h4>
                        </div>
                        <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 uppercase">
                          {alloc.status}
                        </span>
                      </div>

                      <div className="bg-[#0D152D] rounded-lg p-3 space-y-2 border border-slate-800 text-xs mb-4">
                        <div className="flex justify-between text-slate-400">
                          <span>Principal Allocated:</span>
                          <span className="font-mono font-bold text-white">${principal.toFixed(2)} USDT</span>
                        </div>
                        <div className="flex justify-between text-slate-400">
                          <span>Current Valuation:</span>
                          <span className="font-mono font-bold text-white">${currentVal.toFixed(2)} USDT</span>
                        </div>
                        <div className="flex justify-between text-slate-400 pt-1 border-t border-slate-800/80">
                          <span>Realized PnL:</span>
                          <span className={`font-mono font-bold flex items-center gap-1 ${isProfitable ? 'text-emerald-400' : 'text-red-400'}`}>
                            {isProfitable ? <ArrowUpRight className="w-3.5 h-3.5" /> : <ArrowDownRight className="w-3.5 h-3.5" />}
                            {isProfitable ? '+' : ''}${pnl.toFixed(2)} ({isProfitable ? '+' : ''}{pnlPercent}%)
                          </span>
                        </div>
                      </div>
                    </div>

                    <button
                      onClick={() => setStopConfirmModal(alloc)}
                      className="w-full py-2.5 rounded-lg text-xs font-bold border border-red-500/30 text-red-400 hover:bg-red-500/10 hover:border-red-500/50 transition flex items-center justify-center gap-2"
                    >
                      <X className="w-3.5 h-3.5" />
                      Stop Copying & Settle Funds
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Master Traders Filter Tabs */}
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 bg-[#0D152D] px-5 py-3 rounded-xl border border-slate-800">
          <div className="flex items-center gap-2">
            <span className="text-xs font-bold text-slate-400 uppercase tracking-wider mr-2">Filter:</span>
            {['All', 'High ROI', 'Low Risk', 'Popular'].map((tab) => (
              <button
                key={tab}
                onClick={() => setFilterTab(tab)}
                className={`px-3 py-1 text-xs font-bold rounded-lg transition ${
                  filterTab === tab
                    ? 'bg-[#00B4D8] text-slate-950 font-bold'
                    : 'bg-[#131E3D] text-slate-400 hover:text-white'
                }`}
              >
                {tab}
              </button>
            ))}
          </div>

          <div className="text-xs text-slate-400">
            Showing {filteredMasters.length} verified trading leaders
          </div>
        </div>

        {/* Master Traders Cards Grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {isLoading ? (
            <div className="col-span-full py-16 text-center text-slate-500">
              <RefreshCw className="w-8 h-8 animate-spin mx-auto mb-3 text-[#00B4D8]" />
              Loading Master Trader records...
            </div>
          ) : filteredMasters.map((m, idx) => (
            <div 
              key={m.name} 
              className="bg-[#0D152D] rounded-2xl border border-slate-800 p-6 shadow-xl flex flex-col justify-between hover:border-slate-700 transition relative overflow-hidden group"
            >
              <div className="absolute -right-8 -top-8 w-32 h-32 bg-[#00B4D8]/5 rounded-full blur-2xl group-hover:bg-[#00B4D8]/10 transition"></div>

              <div>
                {/* Header & Badges */}
                <div className="flex justify-between items-start mb-4">
                  <div className="flex items-center gap-3">
                    <div className="w-12 h-12 rounded-xl bg-gradient-to-tr from-[#131E3D] to-slate-800 border border-slate-700 flex items-center justify-center font-black text-lg text-[#00B4D8]">
                      {m.name.slice(0, 2).toUpperCase()}
                    </div>
                    <div>
                      <div className="flex items-center gap-1.5">
                        <h4 className="font-black text-base text-white">{m.name}</h4>
                        <Award className="w-4 h-4 text-amber-400" />
                      </div>
                      <span className="text-xs text-slate-400">{m.copiers || 1200} Copiers</span>
                    </div>
                  </div>

                  <span className={`px-2.5 py-0.5 rounded-full text-xs font-bold ${
                    m.risk === 'Low' ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30' :
                    m.risk === 'High' ? 'bg-red-500/20 text-red-400 border border-red-500/30' :
                    'bg-amber-500/20 text-amber-400 border border-amber-500/30'
                  }`}>
                    {m.risk || 'Moderate'} Risk
                  </span>
                </div>

                {/* 30D Performance Highlight */}
                <div className="bg-[#131E3D] rounded-xl p-4 border border-slate-800 mb-4">
                  <div className="flex justify-between items-center mb-1">
                    <span className="text-xs text-slate-400">30-Day Return (ROI)</span>
                    <span className="text-xs font-bold text-slate-400">Win Rate: {m.win_rate}</span>
                  </div>
                  <div className="flex justify-between items-baseline">
                    <div className="text-2xl font-black text-emerald-400 font-mono tracking-tight">
                      {m.roi}
                    </div>
                    <div className="text-xs font-bold text-slate-400 font-mono">
                      AUM: $2.4M
                    </div>
                  </div>

                  {/* Sparkline Visual Simulation */}
                  <div className="mt-3 h-8 w-full flex items-end gap-1">
                    {[40, 55, 48, 65, 58, 75, 82, 79, 90, 88, 95, 100].map((h, i) => (
                      <div 
                        key={i} 
                        style={{ height: `${h}%` }}
                        className="flex-1 bg-gradient-to-t from-emerald-500/20 to-emerald-400/80 rounded-t"
                      />
                    ))}
                  </div>
                </div>

                {/* Strategy tags */}
                <div className="flex flex-wrap gap-1.5 mb-6">
                  {(m.assets || ['BTC', 'ETH', 'SOL']).map((asset) => (
                    <span key={asset} className="px-2 py-0.5 bg-[#131E3D] rounded text-[11px] font-semibold text-slate-300 border border-slate-700/50">
                      {asset}
                    </span>
                  ))}
                  <span className="px-2 py-0.5 bg-[#131E3D] rounded text-[11px] font-semibold text-slate-400 border border-slate-700/50">
                    Max DD: 4.8%
                  </span>
                </div>
              </div>

              {/* Action Button */}
              <button
                onClick={() => setSelectedMaster(m)}
                className="w-full py-3 rounded-xl bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 font-black text-sm tracking-wide transition shadow-lg shadow-[#00B4D8]/10 flex items-center justify-center gap-2"
              >
                Copy Strategy
                <ArrowUpRight className="w-4 h-4" />
              </button>
            </div>
          ))}
        </div>

      </div>

      {/* Copy Strategy Modal */}
      {selectedMaster && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 max-w-lg w-full p-6 shadow-2xl relative">
            <button 
              onClick={() => setSelectedMaster(null)}
              className="absolute top-5 right-5 text-slate-400 hover:text-white"
            >
              <X className="w-5 h-5" />
            </button>

            <div className="flex items-center gap-3 mb-4">
              <div className="w-12 h-12 rounded-xl bg-[#00B4D8]/20 border border-[#00B4D8]/30 flex items-center justify-center font-bold text-[#00B4D8] text-lg">
                {selectedMaster.name.slice(0, 2).toUpperCase()}
              </div>
              <div>
                <h3 className="font-black text-lg text-white">Copy {selectedMaster.name}</h3>
                <p className="text-xs text-slate-400">ROI: {selectedMaster.roi} | Win Rate: {selectedMaster.win_rate}</p>
              </div>
            </div>

            <div className="space-y-4">
              {/* Allocation Amount */}
              <div>
                <div className="flex justify-between items-center mb-1.5">
                  <label className="text-xs font-bold text-slate-300">Investment Amount (USDT)</label>
                  <span className="text-xs text-slate-400 font-mono">
                    Available: <strong className="text-white">${spotBalance.toFixed(2)}</strong>
                  </span>
                </div>
                <div className="relative">
                  <input 
                    type="number"
                    min="10"
                    placeholder="Min. 10 USDT"
                    value={amount}
                    onChange={(e) => setAmount(e.target.value)}
                    className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-3 text-white font-mono font-bold text-base focus:outline-none focus:border-[#00B4D8]"
                  />
                  <span className="absolute right-4 top-3.5 text-xs font-bold text-slate-400">USDT</span>
                </div>

                {/* Percentage Chips */}
                <div className="grid grid-cols-4 gap-2 mt-2">
                  {[25, 50, 75, 100].map((pct) => (
                    <button
                      key={pct}
                      type="button"
                      onClick={() => setAmount(((spotBalance * pct) / 100).toFixed(2))}
                      className="py-1.5 text-xs font-bold rounded-lg bg-[#131E3D] hover:bg-slate-700/60 text-slate-300 border border-slate-700/60 transition"
                    >
                      {pct}%
                    </button>
                  ))}
                </div>
              </div>

              {/* Stop-Loss & Take-Profit Guard */}
              <div className="grid grid-cols-2 gap-3 pt-2">
                <div>
                  <label className="text-xs font-bold text-slate-300 mb-1 block">Stop-Loss Guard</label>
                  <select
                    value={stopLoss}
                    onChange={(e) => setStopLoss(e.target.value)}
                    className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-3 py-2 text-white text-xs font-bold focus:outline-none"
                  >
                    <option value="5">Stop at -5% Drawdown</option>
                    <option value="10">Stop at -10% Drawdown</option>
                    <option value="15">Stop at -15% Drawdown</option>
                    <option value="20">Stop at -20% Drawdown</option>
                  </select>
                </div>

                <div>
                  <label className="text-xs font-bold text-slate-300 mb-1 block">Take-Profit Target</label>
                  <select
                    value={takeProfit}
                    onChange={(e) => setTakeProfit(e.target.value)}
                    className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-3 py-2 text-white text-xs font-bold focus:outline-none"
                  >
                    <option value="20">Lock Profit at +20%</option>
                    <option value="30">Lock Profit at +30%</option>
                    <option value="50">Lock Profit at +50%</option>
                    <option value="100">Lock Profit at +100%</option>
                  </select>
                </div>
              </div>

              {/* Info summary */}
              <div className="bg-[#131E3D]/50 rounded-xl p-3 border border-slate-800 text-[11px] text-slate-400 space-y-1">
                <div className="flex justify-between">
                  <span>Profit Sharing:</span>
                  <span className="text-white font-semibold">10% on Net Profits Only</span>
                </div>
                <div className="flex justify-between">
                  <span>Execution:</span>
                  <span className="text-white font-semibold">Immediate Spot Replication</span>
                </div>
              </div>

              {/* Confirm CTA */}
              <button
                onClick={handleCopy}
                disabled={isProcessing}
                className="w-full py-3.5 rounded-xl bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 font-black text-sm tracking-wide transition shadow-lg shadow-[#00B4D8]/20 flex items-center justify-center gap-2"
              >
                {isProcessing ? (
                  <>
                    <RefreshCw className="w-4 h-4 animate-spin" />
                    Locking Ledger Allocation...
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="w-4 h-4" />
                    Confirm Allocation ({amount || '0'} USDT)
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Stop Copy Confirmation Modal */}
      {stopConfirmModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 max-w-md w-full p-6 shadow-2xl">
            <div className="w-12 h-12 rounded-full bg-red-500/20 border border-red-500/40 flex items-center justify-center text-red-400 mx-auto mb-4">
              <AlertTriangle className="w-6 h-6" />
            </div>

            <h3 className="text-center font-black text-lg text-white mb-2">Stop Copying Master?</h3>
            <p className="text-center text-xs text-slate-400 mb-6">
              You are stopping <strong className="text-white">{stopConfirmModal.master_name}</strong>. Your allocated principal (${parseFloat(stopConfirmModal.allocated_amount).toFixed(2)} USDT) and current returns will immediately unlock back to your Spot wallet.
            </p>

            <div className="flex gap-3">
              <button
                onClick={() => setStopConfirmModal(null)}
                className="flex-1 py-3 rounded-xl bg-[#131E3D] hover:bg-slate-700/60 text-slate-300 font-bold text-xs transition"
              >
                Keep Strategy
              </button>
              <button
                onClick={() => handleStopCopy(stopConfirmModal.id)}
                disabled={isProcessing}
                className="flex-1 py-3 rounded-xl bg-red-500 hover:bg-red-600 text-white font-bold text-xs transition shadow-lg shadow-red-500/20"
              >
                {isProcessing ? 'Settling...' : 'Confirm & Settle'}
              </button>
            </div>
          </div>
        </div>
      )}

    </div>
  );
}

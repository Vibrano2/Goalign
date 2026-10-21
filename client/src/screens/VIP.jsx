import React, { useState, useEffect } from 'react';
import useAuthStore from '../store/useAuthStore';
import { API_BASE_URL } from '../utils/api';
import { 
  Crown, Diamond, CheckCircle, ShieldAlert, ArrowUpRight,
  Zap, ShieldCheck, CheckCircle2, AlertTriangle, X, RefreshCw, Lock
} from 'lucide-react';

const VIP_PACKAGES = [
  { level: 1, daily: '$100,000', monthly: '$1,000,000', fee: '0.09%', price: 50, tag: 'Standard Pro', glow: 'from-blue-500/20 to-cyan-500/10 border-blue-500/40' },
  { level: 2, daily: '$250,000', monthly: '$3,000,000', fee: '0.08%', price: 500, tag: 'Active Trader', glow: 'from-purple-500/20 to-indigo-500/10 border-purple-500/40' },
  { level: 3, daily: '$500,000', monthly: '$5,000,000', fee: '0.06%', price: 3000, tag: 'High Volume', glow: 'from-amber-500/20 to-orange-500/10 border-amber-500/40' },
  { level: 4, daily: '$1,000,000', monthly: '$15,000,000', fee: '0.04%', price: 5000, tag: 'Institutional', glow: 'from-emerald-500/20 to-teal-500/10 border-emerald-500/40' },
  { level: 5, daily: '$2,500,000', monthly: '$50,000,000', fee: '0.02%', price: 10000, tag: 'Market Maker Premier', glow: 'from-rose-500/20 to-pink-500/10 border-rose-500/40' }
];

export default function VIP() {
  const { user } = useAuthStore();
  const [activeTab, setActiveTab] = useState('tiers');
  const [vipStatus, setVipStatus] = useState(null);
  const [spotBalance, setSpotBalance] = useState(0);
  const [loading, setLoading] = useState(true);
  
  const [selectedTier, setSelectedTier] = useState(null);
  const [safePassword, setSafePassword] = useState('');
  const [isUpgrading, setIsUpgrading] = useState(false);
  const [toast, setToast] = useState(null);

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  const fetchVipData = async () => {
    if (!user) return;
    try {
      setLoading(true);
      const [vipRes, balRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/vip/status/${user.uid}`),
        fetch(`${API_BASE_URL}/api/wallet/balances/${user.uid}`)
      ]);

      if (vipRes.ok) {
        const data = await vipRes.json();
        setVipStatus(data);
      }

      if (balRes.ok) {
        const balData = await balRes.json();
        if (balData?.balances) {
          const usdt = balData.balances.find(b => b.asset === 'USDT' && b.account_type === 'spot');
          if (usdt) setSpotBalance(parseFloat(usdt.available || 0));
        }
      }
    } catch (err) {
      console.error('Failed to fetch VIP status:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchVipData();
  }, [user]);

  const handleUpgrade = async () => {
    if (!user) {
      showToast('Please login first', 'error');
      return;
    }
    if (!selectedTier) {
      showToast('Please select a VIP tier to upgrade.', 'error');
      return;
    }
    if (!safePassword) {
      showToast('Please enter your safe password to authorize tier upgrade.', 'error');
      return;
    }

    if (spotBalance < selectedTier.price) {
      showToast(`Insufficient USDT spot balance. Required: $${selectedTier.price} USDT.`, 'error');
      return;
    }

    setIsUpgrading(true);
    try {
      const response = await fetch(`${API_BASE_URL}/api/vip/upgrade`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${user.accessToken}` },
        body: JSON.stringify({
          user_id: user.uid,
          target_level: selectedTier.level,
          safe_password: safePassword
        })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Failed to upgrade tier');

      showToast(`Congratulations! Upgraded to VIP Level ${data.vip_level || selectedTier.level}!`);
      setSelectedTier(null);
      setSafePassword('');
      fetchVipData();
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setIsUpgrading(false);
    }
  };

  const currentLevel = vipStatus?.vip_level ?? vipStatus?.vipLevel ?? 0;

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

      <div className="max-w-6xl mx-auto space-y-6">
        
        {/* VIP Header Banner */}
        <div className="bg-[#0D152D] rounded-2xl p-6 md:p-8 border border-slate-800 shadow-2xl relative overflow-hidden">
          <div className="absolute -right-20 -top-20 w-80 h-80 bg-amber-500/10 rounded-full blur-3xl pointer-events-none"></div>

          <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-6 relative z-10">
            <div>
              <div className="flex items-center gap-3 mb-2">
                <div className="w-12 h-12 rounded-xl bg-gradient-to-tr from-amber-500/20 to-orange-500/20 border border-amber-500/40 flex items-center justify-center text-amber-400">
                  <Crown className="w-6 h-6" />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <h1 className="text-2xl md:text-3xl font-black text-white">VIP Membership Club</h1>
                    <span className="px-2.5 py-0.5 rounded-full text-xs font-black bg-amber-500/20 text-amber-400 border border-amber-500/40">
                      Tier {currentLevel} Active
                    </span>
                  </div>
                  <p className="text-xs text-slate-400 mt-0.5">Tiered trading fee discounts, institutional liquidity limits, and priority settlement</p>
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3 w-full md:w-auto">
              <div className="bg-[#131E3D] px-4 py-2.5 rounded-xl border border-slate-700/60">
                <div className="text-[10px] uppercase font-bold text-slate-400">Taker Trading Fee</div>
                <div className="text-base font-black text-emerald-400 font-mono">
                  {vipStatus?.taker_fee_rate ? `${(parseFloat(vipStatus.taker_fee_rate) * 100).toFixed(2)}%` : '0.10%'}
                </div>
              </div>

              <div className="bg-[#131E3D] px-4 py-2.5 rounded-xl border border-slate-700/60">
                <div className="text-[10px] uppercase font-bold text-slate-400">Spot USDT Available</div>
                <div className="text-base font-black text-white font-mono">${spotBalance.toFixed(2)}</div>
              </div>
            </div>
          </div>

          {/* Current Limits Banner */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mt-6 pt-6 border-t border-slate-800">
            <div className="bg-[#131E3D]/60 p-4 rounded-xl border border-slate-800 flex justify-between items-center">
              <div>
                <span className="text-xs text-slate-400 block">Daily Transfer Limit</span>
                <span className="text-lg font-black text-white font-mono">{vipStatus?.limits?.daily || '$50,000'}</span>
              </div>
              <ShieldCheck className="w-6 h-6 text-[#00B4D8]" />
            </div>

            <div className="bg-[#131E3D]/60 p-4 rounded-xl border border-slate-800 flex justify-between items-center">
              <div>
                <span className="text-xs text-slate-400 block">Monthly Transfer Limit</span>
                <span className="text-lg font-black text-white font-mono">{vipStatus?.limits?.monthly || '$500,000'}</span>
              </div>
              <Zap className="w-6 h-6 text-amber-400" />
            </div>
          </div>
        </div>

        {/* Tab Selector */}
        <div className="flex bg-[#0D152D] p-1.5 rounded-xl border border-slate-800 max-w-xs">
          <button
            onClick={() => setActiveTab('tiers')}
            className={`flex-1 py-2 text-xs font-bold rounded-lg transition ${
              activeTab === 'tiers' ? 'bg-[#00B4D8] text-slate-950 shadow-md' : 'text-slate-400 hover:text-white'
            }`}
          >
            VIP Packages
          </button>
          <button
            onClick={() => setActiveTab('records')}
            className={`flex-1 py-2 text-xs font-bold rounded-lg transition ${
              activeTab === 'records' ? 'bg-[#00B4D8] text-slate-950 shadow-md' : 'text-slate-400 hover:text-white'
            }`}
          >
            Activation History
          </button>
        </div>

        {/* VIP Packages Grid */}
        {activeTab === 'tiers' && (
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
              {VIP_PACKAGES.map((pkg) => {
                const isCurrent = currentLevel === pkg.level;
                const isPast = currentLevel > pkg.level;
                const isSelected = selectedTier?.level === pkg.level;

                return (
                  <div
                    key={pkg.level}
                    className={`bg-gradient-to-br ${pkg.glow} bg-[#0D152D] rounded-2xl p-6 border shadow-xl flex flex-col justify-between transition relative overflow-hidden ${
                      isSelected ? 'ring-2 ring-[#00B4D8]' : ''
                    }`}
                  >
                    <div>
                      <div className="flex justify-between items-start mb-4">
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="text-3xl font-black italic tracking-tighter text-white">VIP {pkg.level}</span>
                            {isCurrent && (
                              <span className="px-2 py-0.5 rounded text-[10px] font-black uppercase bg-emerald-500/20 text-emerald-400 border border-emerald-500/30">
                                Current
                              </span>
                            )}
                          </div>
                          <span className="text-xs text-slate-400">{pkg.tag}</span>
                        </div>

                        <div className="w-12 h-12 rounded-xl bg-[#131E3D] border border-slate-700/80 flex items-center justify-center text-amber-400">
                          <Crown className="w-6 h-6" />
                        </div>
                      </div>

                      <div className="bg-[#131E3D]/80 rounded-xl p-4 border border-slate-800 space-y-2 text-xs mb-6">
                        <div className="flex justify-between text-slate-400">
                          <span>Daily Limit:</span>
                          <span className="font-bold text-white font-mono">{pkg.daily}</span>
                        </div>
                        <div className="flex justify-between text-slate-400">
                          <span>Monthly Limit:</span>
                          <span className="font-bold text-white font-mono">{pkg.monthly}</span>
                        </div>
                        <div className="flex justify-between text-slate-400">
                          <span>Taker Trading Fee:</span>
                          <span className="font-bold text-emerald-400 font-mono">{pkg.fee}</span>
                        </div>
                      </div>
                    </div>

                    <div className="space-y-3">
                      <div className="flex justify-between items-baseline">
                        <span className="text-xs text-slate-400">Upgrade Security Deposit</span>
                        <span className="text-xl font-black text-white font-mono">${pkg.price} USDT</span>
                      </div>

                      <button
                        onClick={() => setSelectedTier(pkg)}
                        disabled={isCurrent || isPast}
                        className={`w-full py-3 rounded-xl font-black text-xs uppercase tracking-wider transition shadow-lg ${
                          isCurrent
                            ? 'bg-slate-800 text-slate-500 cursor-not-allowed border border-slate-700'
                            : isPast
                            ? 'bg-slate-800/40 text-slate-500 cursor-not-allowed'
                            : isSelected
                            ? 'bg-[#00B4D8] text-slate-950 shadow-[#00B4D8]/20'
                            : 'bg-[#131E3D] hover:bg-[#00B4D8] text-white hover:text-slate-950 border border-slate-700'
                        }`}
                      >
                        {isCurrent ? 'Active Level' : isPast ? 'Unlocked' : isSelected ? 'Selected' : 'Upgrade to VIP ' + pkg.level}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="bg-[#0D152D] rounded-xl p-4 border border-slate-800 text-xs text-slate-400">
              <strong className="text-slate-200">Deposit Guarantee Policy:</strong> The USDT paid for VIP upgrades acts as a security margin. Upon tier maturity or when you no longer require high limits, you may submit a refund request to return the security deposit back into your Spot wallet.
            </div>
          </div>
        )}

        {/* Activation Records Tab */}
        {activeTab === 'records' && (
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 p-8 shadow-xl text-center">
            <div className="w-16 h-16 rounded-full bg-[#131E3D] border border-slate-700 flex items-center justify-center text-slate-400 mx-auto mb-4">
              <Crown className="w-8 h-8" />
            </div>
            <h3 className="font-bold text-base text-white mb-1">Activation Records</h3>
            <p className="text-xs text-slate-400 max-w-sm mx-auto">
              {currentLevel > 0 
                ? `Currently operating with active VIP Level ${currentLevel} institutional privileges.` 
                : 'No past VIP subscriptions recorded. Select a tier to upgrade your account.'}
            </p>
          </div>
        )}

      </div>

      {/* Upgrade Modal */}
      {selectedTier && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 max-w-md w-full p-6 shadow-2xl relative">
            <button 
              onClick={() => setSelectedTier(null)}
              className="absolute top-5 right-5 text-slate-400 hover:text-white"
            >
              <X className="w-5 h-5" />
            </button>

            <div className="flex items-center gap-3 mb-4">
              <div className="w-10 h-10 rounded-xl bg-amber-500/20 border border-amber-500/30 flex items-center justify-center text-amber-400 font-bold">
                <Crown className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-black text-lg text-white">Upgrade to VIP {selectedTier.level}</h3>
                <p className="text-xs text-slate-400">Unlock {selectedTier.daily} daily withdrawal capacity</p>
              </div>
            </div>

            <div className="space-y-4">
              <div className="bg-[#131E3D] rounded-xl p-3.5 border border-slate-700 space-y-2 text-xs">
                <div className="flex justify-between text-slate-400">
                  <span>Required Deposit:</span>
                  <span className="font-mono font-bold text-white">${selectedTier.price} USDT</span>
                </div>
                <div className="flex justify-between text-slate-400">
                  <span>Spot Balance:</span>
                  <span className="font-mono font-bold text-emerald-400">${spotBalance.toFixed(2)} USDT</span>
                </div>
                <div className="flex justify-between text-slate-400">
                  <span>Taker Fee Discount:</span>
                  <span className="font-mono font-bold text-[#00B4D8]">{selectedTier.fee}</span>
                </div>
              </div>

              <div>
                <label className="text-xs font-bold text-slate-300 mb-1.5 block">Safe Password Authorization</label>
                <div className="relative">
                  <input 
                    type="password"
                    placeholder="Enter safe password"
                    value={safePassword}
                    onChange={(e) => setSafePassword(e.target.value)}
                    className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-3 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                  />
                  <Lock className="w-4 h-4 text-slate-400 absolute right-4 top-3.5" />
                </div>
              </div>

              <button
                onClick={handleUpgrade}
                disabled={isUpgrading}
                className="w-full py-3.5 rounded-xl bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 font-black text-xs uppercase tracking-wider transition shadow-lg shadow-[#00B4D8]/20 flex items-center justify-center gap-2"
              >
                {isUpgrading ? (
                  <>
                    <RefreshCw className="w-4 h-4 animate-spin" />
                    Upgrading Tier...
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="w-4 h-4" />
                    Confirm VIP {selectedTier.level} Upgrade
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

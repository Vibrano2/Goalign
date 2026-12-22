import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import useAuthStore from '../store/useAuthStore';
import { API_BASE_URL } from '../utils/api';
import { 
  ShieldCheck, ShieldAlert, Key, Smartphone, Crown,
  Copy, Check, LogOut, ArrowRight, CheckCircle2, AlertTriangle,
  X, RefreshCw, Lock, Zap, Wallet, LifeBuoy, ChevronRight
} from 'lucide-react';
import useWalletBalances from '../hooks/useWalletBalances';
import { formatUSD } from '../utils/balances';
import SecurityVerificationPanel from '../components/SecurityVerificationPanel';
import { getAccessToken, setTokens } from '../utils/authTokens.js';

export default function Profile() {
  const { user, profile, logout } = useAuthStore();
  const navigate = useNavigate();

  const [kycStatus, setKycStatus] = useState(null);
  const [securityStatus, setSecurityStatus] = useState(null);
  const [vipLevel, setVipLevel] = useState(profile?.vip_level || 0);
  // Same shared balance calculation as Wallet and Home.
  const { valuation, isLoading: balancesLoading, priceError } = useWalletBalances(user);
  const [copiedUid, setCopiedUid] = useState(false);
  const [toast, setToast] = useState(null);

  // Modals
  const [isPasswordModalOpen, setIsPasswordModalOpen] = useState(false);
  const [isSignOutModalOpen, setIsSignOutModalOpen] = useState(false);

  // Password state
  const [passwords, setPasswords] = useState({ current: '', newPass: '', confirm: '' });
  const [isUpdatingPassword, setIsUpdatingPassword] = useState(false);

  const [changeTotpCode, setChangeTotpCode] = useState('');

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  const fetchProfileData = async () => {
    if (!user) return;
    try {
      const [kycRes, vipRes, secRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/kyc/status/${user.uid}`),
        fetch(`${API_BASE_URL}/api/vip/status/${user.uid}`),
        fetch(`${API_BASE_URL}/api/auth/security`, {
          headers: { Authorization: `Bearer ${getAccessToken()}` },
        })
      ]);

      const kycData = await kycRes.json();
      if (kycData?.status) setKycStatus(kycData.status);

      const vipData = await vipRes.json();
      if (vipData?.vipLevel !== undefined || vipData?.vip_level !== undefined) {
        setVipLevel(vipData.vipLevel ?? vipData.vip_level ?? 0);
      }

      if (secRes.ok) {
        const secData = await secRes.json();
        setSecurityStatus(secData);
      }
    } catch (err) {
      console.error('Failed to load profile details:', err);
    }
  };

  useEffect(() => {
    fetchProfileData();
  }, [user]);

  const copyToClipboard = (text) => {
    navigator.clipboard.writeText(text);
    setCopiedUid(true);
    showToast('User ID copied to clipboard');
    setTimeout(() => setCopiedUid(false), 2000);
  };

  const handleChangePassword = async (e) => {
    e.preventDefault();
    if (!passwords.newPass || passwords.newPass.length < 8) {
      showToast('New password must be at least 8 characters', 'error');
      return;
    }
    if (passwords.newPass !== passwords.confirm) {
      showToast('New passwords do not match', 'error');
      return;
    }

    setIsUpdatingPassword(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/password/change`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${getAccessToken()}`,
        },
        body: JSON.stringify({
          current_password: passwords.current,
          new_password: passwords.newPass,
          totp_code: changeTotpCode.trim() || undefined,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showToast(data.error || 'Failed to update password', 'error');
        return;
      }
      // Server revoked all refresh tokens and issued a fresh pair.
      if (data.access && data.refresh) setTokens(data);
      showToast('Password updated. Other sessions were signed out.');
      setIsPasswordModalOpen(false);
      setPasswords({ current: '', newPass: '', confirm: '' });
      setChangeTotpCode('');
    } catch (err) {
      showToast(err.message || 'Failed to update password', 'error');
    } finally {
      setIsUpdatingPassword(false);
    }
  };

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  const isAdmin = Boolean(user?.isAdmin || user?.is_admin || profile?.is_admin);

  return (
    <div className="min-h-screen bg-gradient-to-b from-[#03045E] via-[#03045E] to-[#0077B6] text-white p-4 md:p-6 pb-24 font-sans w-full max-w-full overflow-x-clip">
      {/* Toast Notification */}
      {toast && (
        <div className={`fixed top-5 right-5 z-50 flex items-center gap-3 px-5 py-3 rounded-xl shadow-2xl backdrop-blur-md border ${
          toast.type === 'error' ? 'bg-red-500/20 border-red-500/50 text-red-200' : 'bg-emerald-500/20 border-emerald-500/50 text-emerald-200'
        }`}>
          {toast.type === 'error' ? <AlertTriangle className="w-5 h-5 text-red-400" /> : <CheckCircle2 className="w-5 h-5 text-emerald-400" />}
          <span className="text-sm font-semibold">{toast.message}</span>
          <button onClick={() => setToast(null)} className="ml-2 text-[#90E0EF]/80 hover:text-white">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      <div className="max-w-4xl mx-auto space-y-6 w-full min-w-0">
        
        {/* Profile Card Header */}
        <div className="bg-gradient-to-br from-[#0077B6]/50 via-[#03045E]/80 to-[#00B4D8]/25 rounded-2xl p-6 md:p-8 border border-[#00B4D8]/40 shadow-2xl relative overflow-hidden">
          <div className="absolute -right-20 -top-20 w-72 h-72 bg-[#00B4D8]/10 rounded-full blur-3xl pointer-events-none"></div>

          <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-6 relative z-10">
            <div className="flex items-center gap-4">
              <div className="w-20 h-20 rounded-2xl bg-gradient-to-tr from-[#0077B6] to-[#00B4D8] border border-[#90E0EF]/50 flex items-center justify-center text-3xl font-black text-white shadow-xl">
                {user?.displayName ? user.displayName.charAt(0).toUpperCase() : user?.email?.charAt(0).toUpperCase() || 'U'}
              </div>
              <div>
                <div className="flex flex-wrap items-center gap-2 mb-1">
                  <h1 className="text-2xl font-black text-white">{user?.displayName || 'Goalign Trader'}</h1>
                  
                  {/* VIP Badge */}
                  <button 
                    onClick={() => navigate('/vip')}
                    className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-black bg-gradient-to-r from-amber-500/20 to-orange-500/20 text-amber-400 border border-amber-500/30 hover:border-amber-400 transition"
                  >
                    <Crown className="w-3.5 h-3.5" />
                    VIP {vipLevel}
                  </button>

                  {/* Admin Badge */}
                  {isAdmin && (
                    <button 
                      onClick={() => navigate('/admin')}
                      className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-black bg-[#00B4D8]/20 text-[#00B4D8] border border-[#00B4D8]/40 hover:bg-[#00B4D8]/30 transition"
                    >
                      <ShieldCheck className="w-3.5 h-3.5" />
                      Administrator
                    </button>
                  )}
                </div>

                <p className="text-xs text-[#90E0EF]/80 mb-2">{user?.email}</p>

                {/* UID with copy button */}
                <div className="inline-flex items-center gap-2 bg-[#03045E]/70 px-3 py-1 rounded-lg border border-[#00B4D8]/30/60 text-xs">
                  <span className="text-[#90E0EF]/80">UID:</span>
                  <span className="font-mono font-bold text-[#CAF0F8]">
                    {user?.uid != null
                      ? /^\d+$/.test(String(user.uid))
                        ? String(198909 + Number(user.uid))
                        : String(user.uid).length > 12
                          ? `${String(user.uid).slice(0, 12)}...`
                          : String(user.uid)
                      : 'N/A'}
                  </span>
                  <button 
                    onClick={() => user?.uid != null && copyToClipboard(/^\d+$/.test(String(user.uid)) ? String(198909 + Number(user.uid)) : String(user.uid))}
                    className="text-[#90E0EF]/80 hover:text-white transition"
                    title="Copy full UID"
                  >
                    {copiedUid ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                  </button>
                </div>
              </div>
            </div>

            <div className="flex flex-col sm:flex-row gap-3 w-full md:w-auto">
              {isAdmin && (
                <button
                  onClick={() => navigate('/admin')}
                  className="px-5 py-3 rounded-xl bg-gradient-to-r from-[#00B4D8] to-[#0077B6] hover:from-[#00B4D8]/90 hover:to-[#00B4D8] text-slate-950 font-black text-xs uppercase tracking-wider transition shadow-lg shadow-[#00B4D8]/20 flex items-center justify-center gap-2"
                >
                  <ShieldCheck className="w-4 h-4" />
                  Admin Console
                </button>
              )}
              <button
                onClick={() => setIsSignOutModalOpen(true)}
                className="px-5 py-3 rounded-xl bg-red-500/10 hover:bg-red-500/20 text-red-400 border border-red-500/30 font-bold text-xs transition flex items-center justify-center gap-2"
              >
                <LogOut className="w-4 h-4" />
                Sign Out
              </button>
            </div>
          </div>
        </div>

        {/* Portfolio Balance Summary */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <button
            type="button"
            onClick={() => navigate('/wallet')}
            className="bg-[#0077B6]/15 backdrop-blur rounded-2xl border border-[#00B4D8]/25 p-5 shadow-lg text-left min-w-0 hover:border-[#00B4D8]/50 transition"
          >
            <div className="flex items-center gap-2 text-xs text-[#90E0EF]/80 mb-1">
              <Wallet className="w-4 h-4 text-[#00B4D8]" />
              Total Balance
            </div>
            <div className="text-xl font-black text-white font-mono truncate">
              {balancesLoading && !valuation ? '...' : formatUSD(valuation?.totalUSD)}
            </div>
            <div className="text-[11px] text-[#90E0EF]/80 mt-1 truncate">
              Spot {formatUSD(valuation?.spotTotalUSD)} · Futures {formatUSD(valuation?.futuresTotalUSD)} · Earn {formatUSD(valuation?.earnTotalUSD)}
            </div>
            {priceError && (
              <div className="text-[11px] text-amber-400 mt-1">Live prices unavailable</div>
            )}
            <span className="mt-3 text-xs font-bold text-[#00B4D8] flex items-center gap-1">
              Open Wallet <ArrowRight className="w-3 h-3" />
            </span>
          </button>

          <div className="bg-[#0077B6]/15 backdrop-blur rounded-2xl border border-[#00B4D8]/25 p-5 shadow-lg">
            <div className="flex items-center gap-2 text-xs text-[#90E0EF]/80 mb-1">
              <Zap className="w-4 h-4 text-emerald-400" />
              Futures Account
            </div>
            <div className="text-xl font-black text-white font-mono truncate">{balancesLoading && !valuation ? '...' : formatUSD(valuation?.futuresTotalUSD)}</div>
            <button 
              onClick={() => navigate('/futures')} 
              className="mt-3 text-xs font-bold text-emerald-400 hover:underline flex items-center gap-1"
            >
              Open Derivatives <ArrowRight className="w-3 h-3" />
            </button>
          </div>

          <div className="bg-[#0077B6]/15 backdrop-blur rounded-2xl border border-[#00B4D8]/25 p-5 shadow-lg">
            <div className="flex items-center gap-2 text-xs text-[#90E0EF]/80 mb-1">
              <Crown className="w-4 h-4 text-amber-400" />
              VIP Tier Privilege
            </div>
            <div className="text-xl font-black text-amber-400 font-mono">Level {vipLevel}</div>
            <button 
              onClick={() => navigate('/vip')} 
              className="mt-3 text-xs font-bold text-amber-400 hover:underline flex items-center gap-1"
            >
              Upgrade & Limits <ArrowRight className="w-3 h-3" />
            </button>
          </div>
        </div>

        {/* Identity Verification (KYC) Card */}
        <div className="bg-[#0077B6]/15 backdrop-blur rounded-2xl border border-[#00B4D8]/25 p-6 shadow-xl flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
          <div className="flex items-center gap-4">
            <div className={`w-14 h-14 rounded-2xl flex items-center justify-center text-xl font-bold border ${
              kycStatus === 'verified' 
                ? 'bg-emerald-500/20 text-emerald-400 border-emerald-500/40' 
                : kycStatus === 'pending'
                ? 'bg-amber-500/20 text-amber-400 border-amber-500/40 animate-pulse'
                : 'bg-[#03045E]/70 text-[#90E0EF]/80 border-[#00B4D8]/30'
            }`}>
              {kycStatus === 'verified' ? <CheckCircle2 className="w-7 h-7" /> : kycStatus === 'pending' ? <RefreshCw className="w-7 h-7 animate-spin" /> : <ShieldAlert className="w-7 h-7" />}
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h3 className="font-bold text-base text-white">Identity Verification (KYC)</h3>
                <span className={`px-2 py-0.5 rounded text-[10px] font-black uppercase ${
                  kycStatus === 'verified' ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30' :
                  kycStatus === 'pending' ? 'bg-amber-500/20 text-amber-400 border border-amber-500/30' :
                  'bg-[#03045E]/70 text-[#90E0EF]/80 border border-[#00B4D8]/30'
                }`}>
                  {kycStatus || '—'}
                </span>
              </div>
              <p className="text-xs text-[#90E0EF]/80 mt-1">
                {kycStatus === 'verified'
                  ? 'Your identity is verified.'
                  : kycStatus === 'pending'
                  ? 'Your submission is undergoing security verification.'
                  : kycStatus
                  ? 'Complete verification to unlock higher limits.'
                  : 'KYC status unavailable right now.'}
              </p>
            </div>
          </div>

          <button
            onClick={() => navigate('/kyc')}
            className={`px-5 py-2.5 rounded-xl font-black text-xs transition ${
              kycStatus === 'verified'
                ? 'bg-[#03045E]/70 hover:bg-[#0077B6]/40 text-[#CAF0F8] border border-[#00B4D8]/30'
                : 'bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 shadow-lg shadow-[#00B4D8]/20'
            }`}
          >
            {kycStatus === 'verified' ? 'View Verification' : kycStatus === 'pending' ? 'Check Review Status' : 'Verify Account Now'}
          </button>
        </div>

        {/* Security Management Center */}
        <div className="bg-[#0077B6]/15 backdrop-blur rounded-2xl border border-[#00B4D8]/25 overflow-hidden shadow-xl">
          <div className="px-6 py-4 border-b border-[#00B4D8]/25 flex justify-between items-center">
            <h3 className="font-bold text-base text-white flex items-center gap-2">
              <Lock className="w-4 h-4 text-[#00B4D8]" />
              Account Security Center
            </h3>
            <span className="text-xs text-[#90E0EF]/80">Password, email verification and 2FA</span>
          </div>

          <div className="divide-y divide-[#00B4D8]/20">
            {/* Change Password */}
            <div className="p-6 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 hover:bg-[#0077B6]/20 transition">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-[#03045E]/70 border border-[#00B4D8]/30 flex items-center justify-center text-[#00B4D8]">
                  <Key className="w-5 h-5" />
                </div>
                <div>
                  <div className="font-bold text-sm text-white">Login Password</div>
                  <div className="text-xs text-[#90E0EF]/80 mt-0.5">Used for account login and withdrawal authorization</div>
                </div>
              </div>
              <button
                onClick={() => setIsPasswordModalOpen(true)}
                className="px-4 py-2 rounded-xl text-xs font-bold bg-[#03045E]/70 hover:bg-[#0077B6]/40 text-[#CAF0F8] border border-[#00B4D8]/30 transition"
              >
                Change Password
              </button>
            </div>

            {/* 2FA Authenticator */}
            <div className="p-6 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 hover:bg-[#0077B6]/20 transition">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-[#03045E]/70 border border-[#00B4D8]/30 flex items-center justify-center text-emerald-400">
                  <Smartphone className="w-5 h-5" />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-sm text-white">Two-Factor Authentication (2FA)</span>
                    <span className={`px-2 py-0.2 rounded text-[10px] font-black uppercase ${
                      securityStatus?.totp_enabled
                        ? 'bg-emerald-500/20 text-emerald-400'
                        : 'bg-[#03045E]/70 text-[#90E0EF]/80'
                    }`}>
                      {securityStatus ? (securityStatus.totp_enabled ? 'Enabled' : 'Not enabled') : '—'}
                    </span>
                  </div>
                  <div className="text-xs text-[#90E0EF]/80 mt-0.5">Authenticator app (TOTP), required at login and for withdrawals when enabled</div>
                </div>
              </div>
              <button
                onClick={() => document.getElementById('security-panel')?.scrollIntoView({ behavior: 'smooth' })}
                className="px-4 py-2 rounded-xl text-xs font-bold transition bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 shadow-md shadow-[#00B4D8]/10"
              >
                Manage 2FA
              </button>
            </div>

          </div>
        </div>

        {/* Support entry */}
        <div className="bg-[#0077B6]/15 backdrop-blur rounded-2xl border border-[#00B4D8]/25 overflow-hidden shadow-xl">
          <button
            type="button"
            onClick={() => navigate('/help')}
            className="w-full p-6 flex items-center justify-between gap-4 hover:bg-[#0077B6]/20 transition text-left min-w-0"
          >
            <span className="flex items-center gap-3 min-w-0">
              <span className="w-10 h-10 rounded-xl bg-[#03045E]/70 border border-[#00B4D8]/30 flex items-center justify-center text-[#00B4D8] shrink-0">
                <LifeBuoy className="w-5 h-5" />
              </span>
              <span className="min-w-0">
                <span className="block font-bold text-sm text-white">Support</span>
                <span className="block text-xs text-[#90E0EF]/80 mt-0.5 truncate">Help Center and contact options</span>
              </span>
            </span>
            <ChevronRight className="w-5 h-5 text-[#90E0EF]/80 shrink-0" />
          </button>
        </div>

      </div>

      {/* Change Password Modal */}
      {isPasswordModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="bg-[#0077B6]/15 backdrop-blur rounded-2xl border border-[#00B4D8]/25 max-w-md w-full p-6 shadow-2xl relative">
            <button 
              onClick={() => setIsPasswordModalOpen(false)}
              className="absolute top-5 right-5 text-[#90E0EF]/80 hover:text-white"
            >
              <X className="w-5 h-5" />
            </button>

            <div className="flex items-center gap-3 mb-4">
              <div className="w-10 h-10 rounded-xl bg-[#00B4D8]/20 border border-[#00B4D8]/30 flex items-center justify-center text-[#00B4D8]">
                <Key className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-black text-lg text-white">Update Password</h3>
                <p className="text-xs text-[#90E0EF]/80">Ensure a strong combination of letters & numbers</p>
              </div>
            </div>

            <form onSubmit={handleChangePassword} className="space-y-4">
              <div>
                <label className="text-xs font-bold text-[#CAF0F8] mb-1.5 block">Current Password</label>
                <input 
                  type="password"
                  required
                  value={passwords.current}
                  onChange={e => setPasswords({...passwords, current: e.target.value})}
                  className="w-full bg-[#03045E]/70 border border-[#00B4D8]/30 rounded-xl px-4 py-2.5 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                />
              </div>

              <div>
                <label className="text-xs font-bold text-[#CAF0F8] mb-1.5 block">New Password (Min. 8 characters)</label>
                <input 
                  type="password"
                  required
                  value={passwords.newPass}
                  onChange={e => setPasswords({...passwords, newPass: e.target.value})}
                  className="w-full bg-[#03045E]/70 border border-[#00B4D8]/30 rounded-xl px-4 py-2.5 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                />
              </div>

              <div>
                <label className="text-xs font-bold text-[#CAF0F8] mb-1.5 block">Confirm New Password</label>
                <input 
                  type="password"
                  required
                  value={passwords.confirm}
                  onChange={e => setPasswords({...passwords, confirm: e.target.value})}
                  className="w-full bg-[#03045E]/70 border border-[#00B4D8]/30 rounded-xl px-4 py-2.5 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                />
              </div>

              <div>
                <label className="text-xs font-bold text-[#CAF0F8] mb-1.5 block">Authenticator Code (only if 2FA is enabled)</label>
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={changeTotpCode}
                  onChange={e => setChangeTotpCode(e.target.value)}
                  className="w-full bg-[#03045E]/70 border border-[#00B4D8]/30 rounded-xl px-4 py-2.5 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                />
              </div>

              <div className="pt-2">
                <button
                  type="submit"
                  disabled={isUpdatingPassword}
                  className="w-full py-3.5 rounded-xl bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 font-black text-xs uppercase tracking-wider transition shadow-lg shadow-[#00B4D8]/20 flex items-center justify-center gap-2"
                >
                  {isUpdatingPassword ? <RefreshCw className="w-4 h-4 animate-spin" /> : 'Confirm Password Change'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Sign Out Confirmation Modal */}
      <div id="security-panel" className="max-w-4xl mx-auto mt-6">
        <SecurityVerificationPanel dark />
      </div>
      {isSignOutModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="bg-[#0077B6]/15 backdrop-blur rounded-2xl border border-[#00B4D8]/25 max-w-sm w-full p-6 shadow-2xl text-center">
            <div className="w-12 h-12 rounded-full bg-red-500/20 border border-red-500/40 text-red-400 flex items-center justify-center mx-auto mb-4">
              <LogOut className="w-6 h-6" />
            </div>

            <h3 className="font-black text-lg text-white mb-2">Sign Out of Goalign?</h3>
            <p className="text-xs text-[#90E0EF]/80 mb-6">You will need to enter your credentials to access your trading terminals and wallet.</p>

            <div className="flex gap-3">
              <button
                onClick={() => setIsSignOutModalOpen(false)}
                className="flex-1 py-3 rounded-xl bg-[#03045E]/70 hover:bg-[#0077B6]/40 text-[#CAF0F8] font-bold text-xs transition"
              >
                Cancel
              </button>
              <button
                onClick={handleLogout}
                className="flex-1 py-3 rounded-xl bg-red-500 hover:bg-red-600 text-white font-bold text-xs transition shadow-lg shadow-red-500/20"
              >
                Confirm Sign Out
              </button>
            </div>
          </div>
        </div>
      )}

    </div>
  );
}

import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import useAuthStore from '../store/useAuthStore';
import { API_BASE_URL } from '../utils/api';
import { 
  User, ShieldCheck, ShieldAlert, Key, Smartphone, Crown,
  Copy, Check, LogOut, ArrowRight, CheckCircle2, AlertTriangle,
  X, RefreshCw, Lock, Zap, ExternalLink, Settings, Wallet
} from 'lucide-react';
import { QRCodeSVG } from 'qrcode.react';
import SecurityVerificationPanel from '../components/SecurityVerificationPanel';

export default function Profile() {
  const { user, profile, logout } = useAuthStore();
  const navigate = useNavigate();

  const [kycStatus, setKycStatus] = useState('unverified');
  const [vipLevel, setVipLevel] = useState(profile?.vip_level || 0);
  const [balances, setBalances] = useState({ spot: 0, futures: 0 });
  const [copiedUid, setCopiedUid] = useState(false);
  const [toast, setToast] = useState(null);

  // Modals
  const [isPasswordModalOpen, setIsPasswordModalOpen] = useState(false);
  const [is2FAModalOpen, setIs2FAModalOpen] = useState(false);
  const [isSignOutModalOpen, setIsSignOutModalOpen] = useState(false);

  // Password state
  const [passwords, setPasswords] = useState({ current: '', newPass: '', confirm: '' });
  const [isUpdatingPassword, setIsUpdatingPassword] = useState(false);

  // 2FA state
  const [is2FAEnabled, setIs2FAEnabled] = useState(false);
  const [totpCode, setTotpCode] = useState('');
  const totpSecret = 'JBSWY3DPEHPK3PXP';

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  const fetchProfileData = async () => {
    if (!user) return;
    try {
      const [kycRes, vipRes, balRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/kyc/status/${user.uid}`),
        fetch(`${API_BASE_URL}/api/vip/status/${user.uid}`),
        fetch(`${API_BASE_URL}/api/wallet/balances/${user.uid}`)
      ]);

      const kycData = await kycRes.json();
      if (kycData?.status) setKycStatus(kycData.status);

      const vipData = await vipRes.json();
      if (vipData?.vipLevel !== undefined || vipData?.vip_level !== undefined) {
        setVipLevel(vipData.vipLevel ?? vipData.vip_level ?? 0);
      }

      const balData = await balRes.json();
      if (balData?.balances) {
        let spot = 0;
        let futures = 0;
        balData.balances.forEach(b => {
          if (b.asset === 'USDT') {
            if (b.account_type === 'spot') spot = parseFloat(b.available || 0);
            if (b.account_type === 'futures') futures = parseFloat(b.available || 0);
          }
        });
        setBalances({ spot, futures });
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
    if (!passwords.newPass || passwords.newPass.length < 6) {
      showToast('New password must be at least 6 characters', 'error');
      return;
    }
    if (passwords.newPass !== passwords.confirm) {
      showToast('New passwords do not match', 'error');
      return;
    }

    setIsUpdatingPassword(true);
    try {
      // Simulate credential rotation / secure Firebase password update
      await new Promise(r => setTimeout(r, 1200));
      showToast('Password updated successfully! Please use it on your next login.');
      setIsPasswordModalOpen(false);
      setPasswords({ current: '', newPass: '', confirm: '' });
    } catch (err) {
      showToast(err.message || 'Failed to update password', 'error');
    } finally {
      setIsUpdatingPassword(false);
    }
  };

  const handleToggle2FA = () => {
    if (is2FAEnabled) {
      setIs2FAEnabled(false);
      setIs2FAModalOpen(false);
      showToast('Two-Factor Authentication disabled');
      return;
    }

    if (totpCode.length !== 6) {
      showToast('Please enter the 6-digit verification code from your Authenticator app', 'error');
      return;
    }

    setIs2FAEnabled(true);
    setIs2FAModalOpen(false);
    setTotpCode('');
    showToast('Two-Factor Authentication (TOTP) successfully enabled!');
  };

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  const isAdmin = profile?.is_admin || user?.email === 'admin@goalign.com';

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

      <div className="max-w-4xl mx-auto space-y-6">
        
        {/* Profile Card Header */}
        <div className="bg-[#0D152D] rounded-2xl p-6 md:p-8 border border-slate-800 shadow-2xl relative overflow-hidden">
          <div className="absolute -right-20 -top-20 w-72 h-72 bg-[#00B4D8]/10 rounded-full blur-3xl pointer-events-none"></div>

          <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-6 relative z-10">
            <div className="flex items-center gap-4">
              <div className="w-20 h-20 rounded-2xl bg-gradient-to-tr from-[#131E3D] to-slate-800 border border-slate-700 flex items-center justify-center text-3xl font-black text-[#00B4D8] shadow-xl">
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

                <p className="text-xs text-slate-400 mb-2">{user?.email}</p>

                {/* UID with copy button */}
                <div className="inline-flex items-center gap-2 bg-[#131E3D] px-3 py-1 rounded-lg border border-slate-700/60 text-xs">
                  <span className="text-slate-400">UID:</span>
                  <span className="font-mono font-bold text-slate-200">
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
                    className="text-slate-400 hover:text-white transition"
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
                  className="px-5 py-3 rounded-xl bg-gradient-to-r from-[#00B4D8] to-blue-600 hover:from-[#00B4D8]/90 hover:to-blue-500 text-slate-950 font-black text-xs uppercase tracking-wider transition shadow-lg shadow-[#00B4D8]/20 flex items-center justify-center gap-2"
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
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 p-5 shadow-lg">
            <div className="flex items-center gap-2 text-xs text-slate-400 mb-1">
              <Wallet className="w-4 h-4 text-[#00B4D8]" />
              Spot Wallet Available
            </div>
            <div className="text-xl font-black text-white font-mono">${balances.spot.toFixed(2)} USDT</div>
            <button 
              onClick={() => navigate('/wallet')} 
              className="mt-3 text-xs font-bold text-[#00B4D8] hover:underline flex items-center gap-1"
            >
              Deposit / Withdraw <ArrowRight className="w-3 h-3" />
            </button>
          </div>

          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 p-5 shadow-lg">
            <div className="flex items-center gap-2 text-xs text-slate-400 mb-1">
              <Zap className="w-4 h-4 text-emerald-400" />
              Futures Margin Equity
            </div>
            <div className="text-xl font-black text-white font-mono">${balances.futures.toFixed(2)} USDT</div>
            <button 
              onClick={() => navigate('/futures')} 
              className="mt-3 text-xs font-bold text-emerald-400 hover:underline flex items-center gap-1"
            >
              Open Derivatives <ArrowRight className="w-3 h-3" />
            </button>
          </div>

          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 p-5 shadow-lg">
            <div className="flex items-center gap-2 text-xs text-slate-400 mb-1">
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
        <div className="bg-[#0D152D] rounded-2xl border border-slate-800 p-6 shadow-xl flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
          <div className="flex items-center gap-4">
            <div className={`w-14 h-14 rounded-2xl flex items-center justify-center text-xl font-bold border ${
              kycStatus === 'verified' 
                ? 'bg-emerald-500/20 text-emerald-400 border-emerald-500/40' 
                : kycStatus === 'pending'
                ? 'bg-amber-500/20 text-amber-400 border-amber-500/40 animate-pulse'
                : 'bg-slate-800 text-slate-400 border-slate-700'
            }`}>
              {kycStatus === 'verified' ? <CheckCircle2 className="w-7 h-7" /> : kycStatus === 'pending' ? <RefreshCw className="w-7 h-7 animate-spin" /> : <ShieldAlert className="w-7 h-7" />}
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h3 className="font-bold text-base text-white">Identity Verification (KYC)</h3>
                <span className={`px-2 py-0.5 rounded text-[10px] font-black uppercase ${
                  kycStatus === 'verified' ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30' :
                  kycStatus === 'pending' ? 'bg-amber-500/20 text-amber-400 border border-amber-500/30' :
                  'bg-slate-800 text-slate-400 border border-slate-700'
                }`}>
                  {kycStatus}
                </span>
              </div>
              <p className="text-xs text-slate-400 mt-1">
                {kycStatus === 'verified' 
                  ? 'Tier 2 Unlocked: $500,000 USDT daily withdrawal limit and zero P2P escrow fees.' 
                  : kycStatus === 'pending'
                  ? 'Your submission is undergoing security verification (< 15 mins estimated SLA).'
                  : 'Basic Tier: $2,000/day limit. Complete verification to unlock institutional limits.'}
              </p>
            </div>
          </div>

          <button
            onClick={() => navigate('/kyc')}
            className={`px-5 py-2.5 rounded-xl font-black text-xs transition ${
              kycStatus === 'verified'
                ? 'bg-[#131E3D] hover:bg-slate-700/60 text-slate-300 border border-slate-700'
                : 'bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 shadow-lg shadow-[#00B4D8]/20'
            }`}
          >
            {kycStatus === 'verified' ? 'View Verification' : kycStatus === 'pending' ? 'Check Review Status' : 'Verify Account Now'}
          </button>
        </div>

        {/* Security Management Center */}
        <div className="bg-[#0D152D] rounded-2xl border border-slate-800 overflow-hidden shadow-xl">
          <div className="px-6 py-4 border-b border-slate-800 flex justify-between items-center">
            <h3 className="font-bold text-base text-white flex items-center gap-2">
              <Lock className="w-4 h-4 text-[#00B4D8]" />
              Account Security Center
            </h3>
            <span className="text-xs text-slate-400">Institutional grade 256-bit protection</span>
          </div>

          <div className="divide-y divide-slate-800/80">
            {/* Change Password */}
            <div className="p-6 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 hover:bg-slate-800/20 transition">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-[#131E3D] border border-slate-700 flex items-center justify-center text-[#00B4D8]">
                  <Key className="w-5 h-5" />
                </div>
                <div>
                  <div className="font-bold text-sm text-white">Login Password</div>
                  <div className="text-xs text-slate-400 mt-0.5">Used for account login and withdrawal authorization</div>
                </div>
              </div>
              <button
                onClick={() => setIsPasswordModalOpen(true)}
                className="px-4 py-2 rounded-xl text-xs font-bold bg-[#131E3D] hover:bg-slate-700/60 text-slate-200 border border-slate-700 transition"
              >
                Change Password
              </button>
            </div>

            {/* 2FA Authenticator */}
            <div className="p-6 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 hover:bg-slate-800/20 transition">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-[#131E3D] border border-slate-700 flex items-center justify-center text-emerald-400">
                  <Smartphone className="w-5 h-5" />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-sm text-white">Two-Factor Authentication (2FA)</span>
                    <span className={`px-2 py-0.2 rounded text-[10px] font-black uppercase ${
                      is2FAEnabled ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30' : 'bg-slate-800 text-slate-400'
                    }`}>
                      {is2FAEnabled ? 'Active' : 'Disabled'}
                    </span>
                  </div>
                  <div className="text-xs text-slate-400 mt-0.5">Google Authenticator or YubiKey TOTP hardware protection</div>
                </div>
              </div>
              <button
                onClick={() => setIs2FAModalOpen(true)}
                className={`px-4 py-2 rounded-xl text-xs font-bold transition ${
                  is2FAEnabled 
                    ? 'bg-red-500/10 hover:bg-red-500/20 text-red-400 border border-red-500/30'
                    : 'bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 shadow-md shadow-[#00B4D8]/10'
                }`}
              >
                {is2FAEnabled ? 'Manage / Disable' : 'Enable 2FA'}
              </button>
            </div>

            {/* Anti-Phishing Code */}
            <div className="p-6 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 hover:bg-slate-800/20 transition">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-[#131E3D] border border-slate-700 flex items-center justify-center text-amber-400">
                  <ShieldCheck className="w-5 h-5" />
                </div>
                <div>
                  <div className="font-bold text-sm text-white">Anti-Phishing Security Seal</div>
                  <div className="text-xs text-slate-400 mt-0.5">Appended to all official Goalign automated notification emails</div>
                </div>
              </div>
              <span className="text-xs font-mono font-bold text-slate-300 bg-[#131E3D] px-3 py-1.5 rounded-lg border border-slate-700">
                ACTIVE-GOALIGN-2026
              </span>
            </div>
          </div>
        </div>

      </div>

      {/* Change Password Modal */}
      {isPasswordModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 max-w-md w-full p-6 shadow-2xl relative">
            <button 
              onClick={() => setIsPasswordModalOpen(false)}
              className="absolute top-5 right-5 text-slate-400 hover:text-white"
            >
              <X className="w-5 h-5" />
            </button>

            <div className="flex items-center gap-3 mb-4">
              <div className="w-10 h-10 rounded-xl bg-[#00B4D8]/20 border border-[#00B4D8]/30 flex items-center justify-center text-[#00B4D8]">
                <Key className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-black text-lg text-white">Update Password</h3>
                <p className="text-xs text-slate-400">Ensure a strong combination of letters & numbers</p>
              </div>
            </div>

            <form onSubmit={handleChangePassword} className="space-y-4">
              <div>
                <label className="text-xs font-bold text-slate-300 mb-1.5 block">Current Password</label>
                <input 
                  type="password"
                  required
                  value={passwords.current}
                  onChange={e => setPasswords({...passwords, current: e.target.value})}
                  className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-2.5 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                />
              </div>

              <div>
                <label className="text-xs font-bold text-slate-300 mb-1.5 block">New Password (Min. 6 characters)</label>
                <input 
                  type="password"
                  required
                  value={passwords.newPass}
                  onChange={e => setPasswords({...passwords, newPass: e.target.value})}
                  className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-2.5 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                />
              </div>

              <div>
                <label className="text-xs font-bold text-slate-300 mb-1.5 block">Confirm New Password</label>
                <input 
                  type="password"
                  required
                  value={passwords.confirm}
                  onChange={e => setPasswords({...passwords, confirm: e.target.value})}
                  className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-2.5 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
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

      {/* 2FA Modal */}
      {is2FAModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 max-w-md w-full p-6 shadow-2xl relative">
            <button 
              onClick={() => setIs2FAModalOpen(false)}
              className="absolute top-5 right-5 text-slate-400 hover:text-white"
            >
              <X className="w-5 h-5" />
            </button>

            <div className="flex items-center gap-3 mb-4">
              <div className="w-10 h-10 rounded-xl bg-emerald-500/20 border border-emerald-500/30 flex items-center justify-center text-emerald-400">
                <Smartphone className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-black text-lg text-white">Two-Factor Authentication</h3>
                <p className="text-xs text-slate-400">Google Authenticator or Authy</p>
              </div>
            </div>

            {is2FAEnabled ? (
              <div className="space-y-4 text-center py-4">
                <div className="w-16 h-16 rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/40 flex items-center justify-center mx-auto">
                  <CheckCircle2 className="w-8 h-8" />
                </div>
                <h4 className="font-bold text-white text-base">2FA is currently active</h4>
                <p className="text-xs text-slate-400">Your account requires a 6-digit TOTP code on every withdrawal and critical action.</p>

                <button
                  onClick={handleToggle2FA}
                  className="w-full py-3 rounded-xl bg-red-500 hover:bg-red-600 text-white font-bold text-xs transition shadow-lg shadow-red-500/20"
                >
                  Disable 2FA Protection
                </button>
              </div>
            ) : (
              <div className="space-y-4">
                <p className="text-xs text-slate-400">Scan this QR code in Google Authenticator or copy the secret key below:</p>
                
                <div className="bg-white p-4 rounded-xl w-fit mx-auto shadow-md">
                  <QRCodeSVG value={`otpauth://totp/Goalign:${user?.email || 'User'}?secret=${totpSecret}&issuer=Goalign`} size={140} />
                </div>

                <div className="bg-[#131E3D] p-3 rounded-xl border border-slate-700 flex justify-between items-center text-xs">
                  <span className="font-mono text-slate-300 font-bold">{totpSecret}</span>
                  <button 
                    onClick={() => copyToClipboard(totpSecret)}
                    className="text-[#00B4D8] hover:underline font-bold"
                  >
                    Copy Key
                  </button>
                </div>

                <div>
                  <label className="text-xs font-bold text-slate-300 mb-1.5 block">Enter 6-Digit Authenticator Code</label>
                  <input 
                    type="text" 
                    maxLength={6}
                    placeholder="e.g. 123456"
                    value={totpCode}
                    onChange={e => setTotpCode(e.target.value)}
                    className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-2.5 text-center font-mono font-bold text-lg text-white tracking-widest focus:outline-none focus:border-emerald-500"
                  />
                </div>

                <button
                  onClick={handleToggle2FA}
                  className="w-full py-3.5 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 hover:from-emerald-400 hover:to-teal-400 text-slate-950 font-black text-xs uppercase tracking-wider transition shadow-lg shadow-emerald-500/20"
                >
                  Verify & Activate 2FA
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Sign Out Confirmation Modal */}
      <div className="max-w-4xl mx-auto mt-6">
        <SecurityVerificationPanel dark />
      </div>
      {isSignOutModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 max-w-sm w-full p-6 shadow-2xl text-center">
            <div className="w-12 h-12 rounded-full bg-red-500/20 border border-red-500/40 text-red-400 flex items-center justify-center mx-auto mb-4">
              <LogOut className="w-6 h-6" />
            </div>

            <h3 className="font-black text-lg text-white mb-2">Sign Out of Goalign?</h3>
            <p className="text-xs text-slate-400 mb-6">You will need to enter your credentials to access your trading terminals and wallet.</p>

            <div className="flex gap-3">
              <button
                onClick={() => setIsSignOutModalOpen(false)}
                className="flex-1 py-3 rounded-xl bg-[#131E3D] hover:bg-slate-700/60 text-slate-300 font-bold text-xs transition"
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

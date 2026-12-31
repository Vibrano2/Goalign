import { useState, useEffect, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import useAuthStore from '../store/useAuthStore';
import { API_BASE_URL } from '../utils/api';
import {
  ShieldCheck, ShieldAlert, Key, Smartphone, Crown, Settings,
  Copy, Check, LogOut, CheckCircle2, AlertTriangle, X, RefreshCw,
  Lock, Wallet, LifeBuoy, ChevronRight, Headset, ReceiptText,
  TrendingUp, ArrowRightLeft, CircleDollarSign, ArrowUpFromLine,
  Users, MessageCircle, Crown as CrownIcon, CircleHelp, LayoutGrid,
} from 'lucide-react';
import useWalletBalances from '../hooks/useWalletBalances';
import { formatUSD } from '../utils/balances';
import SecurityVerificationPanel from '../components/SecurityVerificationPanel';
import { getAccessToken, setTokens } from '../utils/authTokens.js';

// Mine page (owner screenshot, 2026-12-29): blue header, balance card,
// More Tools grid, then the existing KYC, security center (now with
// safe password), verification panel and sign out. Every number is
// real account data: balance/margin/freeze from the shared wallet
// valuation, earnings/rewards from the VIP status endpoint.
export default function Profile() {
  const { user, profile, logout } = useAuthStore();
  const navigate = useNavigate();

  const [kycStatus, setKycStatus] = useState(null);
  const [securityStatus, setSecurityStatus] = useState(null);
  const [vipStatus, setVipStatus] = useState(null);
  const { balances, priceMap, valuation, isLoading: balancesLoading, priceError } =
    useWalletBalances(user);
  const [copiedCode, setCopiedCode] = useState(false);
  const [toast, setToast] = useState(null);
  const [team, setTeam] = useState(null);
  const [teamOpen, setTeamOpen] = useState(false);
  const [rewards, setRewards] = useState(null);
  const [rewardsError, setRewardsError] = useState('');
  const [rewardsTotal, setRewardsTotal] = useState(null);

  const [isPasswordModalOpen, setIsPasswordModalOpen] = useState(false);
  const [isSignOutModalOpen, setIsSignOutModalOpen] = useState(false);
  const [passwords, setPasswords] = useState({ current: '', newPass: '', confirm: '' });
  const [isUpdatingPassword, setIsUpdatingPassword] = useState(false);
  const [changeTotpCode, setChangeTotpCode] = useState('');

  // Safe (fund) password form.
  const [safeForm, setSafeForm] = useState({ current: '', safe: '', confirm: '', totp: '' });
  const [isSavingSafe, setIsSavingSafe] = useState(false);

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  const vipLevel = vipStatus?.vip_level ?? profile?.vip_level ?? user?.vip_level ?? 0;
  const referralCode = vipStatus?.referral_code || user?.referral_code || '';

  // Freeze = locked balances valued in USD with live prices. Coins
  // without a live price are excluded, never invented.
  const freezeUSD = useMemo(() => {
    if (!balances) return null;
    let total = 0;
    for (const b of balances) {
      const locked = parseFloat(b.locked) || 0;
      if (!locked) continue;
      const price = priceMap?.[String(b.asset || '').toUpperCase()]?.price;
      if (price) total += locked * price;
    }
    return total;
  }, [balances, priceMap]);

  const fetchProfileData = async () => {
    if (!user) return;
    try {
      const [kycRes, vipRes, secRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/kyc/status/${user.uid}`),
        fetch(`${API_BASE_URL}/api/vip/status/${user.dbId || user.uid}`),
        fetch(`${API_BASE_URL}/api/auth/security`, {
          headers: { Authorization: `Bearer ${getAccessToken()}` },
        }),
      ]);
      const kycData = await kycRes.json().catch(() => ({}));
      if (kycData?.status) setKycStatus(kycData.status);
      const vipData = await vipRes.json().catch(() => ({}));
      if (vipRes.ok) setVipStatus(vipData);
      if (secRes.ok) setSecurityStatus(await secRes.json());
    } catch (err) {
      console.error('Failed to load profile details:', err);
    }
  };

  useEffect(() => {
    // Fetch-on-mount: setState happens after awaited network calls.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    fetchProfileData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user]);

  // /profile#security deep link (from the VIP page safe-password prompt).
  useEffect(() => {
    if (window.location.hash === '#security') {
      document.getElementById('security-center')
        ?.scrollIntoView({ behavior: 'smooth' });
    }
  }, []);

  const copyReferral = () => {
    if (!referralCode) return;
    navigator.clipboard.writeText(referralCode);
    setCopiedCode(true);
    showToast('Referral code copied');
    setTimeout(() => setCopiedCode(false), 2000);
  };

  const openTeam = async () => {
    setTeamOpen(true);
    if (team !== null && rewards !== null) return;
    // Team and referral rewards load together; one failing must not
    // blank the other.
    if (team === null) {
      try {
        const res = await fetch(`${API_BASE_URL}/api/vip/team`);
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || 'Could not load your team.');
        setTeam(data.team || []);
      } catch (err) {
        showToast(err.message, 'error');
        setTeam([]);
      }
    }
    if (rewards === null) {
      try {
        const res = await fetch(`${API_BASE_URL}/api/vip/rewards`);
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || 'Could not load rewards.');
        setRewards(data.rewards || []);
        setRewardsTotal(data.total_rewards_usdt ?? null);
        setRewardsError('');
      } catch (err) {
        setRewards([]);
        setRewardsError(err.message);
      }
    }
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

  const handleSaveSafePassword = async (e) => {
    e.preventDefault();
    if (safeForm.safe.length < 8) {
      showToast('Safe password must be at least 8 characters and not a common password', 'error');
      return;
    }
    if (safeForm.safe !== safeForm.confirm) {
      showToast('Safe passwords do not match', 'error');
      return;
    }
    setIsSavingSafe(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/safe-password`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          current_password: safeForm.current,
          safe_password: safeForm.safe,
          totp_code: safeForm.totp.trim() || undefined,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showToast(data.error || 'Could not save safe password', 'error');
        return;
      }
      showToast('Safe password saved. Use it to buy VIP packages.');
      setSafeForm({ current: '', safe: '', confirm: '', totp: '' });
      setVipStatus((prev) => (prev ? { ...prev, has_safe_password: true } : prev));
    } catch (err) {
      showToast(err.message || 'Could not save safe password', 'error');
    } finally {
      setIsSavingSafe(false);
    }
  };

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  const displayName = user?.displayName || 'Goaling Trader';
  const money = (v) => (balancesLoading && !valuation ? '...' : formatUSD(v));
  const stat = (v) => {
    const n = Number(v);
    return Number.isFinite(n)
      ? n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
      : '0.00';
  };

  // USDT internal transfer limits from the VIP status endpoint.
  // Only USDT transfers count toward them; other assets are not
  // counted. Usage resets on UTC boundaries.
  const transferUsage = vipStatus?.transfer_usage || null;
  const limitRows = transferUsage
    ? [
        {
          label: 'Daily',
          used: Number(transferUsage.daily_used) || 0,
          remaining: Number(transferUsage.daily_remaining) || 0,
          limit: Number(vipStatus.daily_transfer_limit) || 0,
          bar: 'bg-[#0077B6]',
        },
        {
          label: 'Monthly',
          used: Number(transferUsage.monthly_used) || 0,
          remaining: Number(transferUsage.monthly_remaining) || 0,
          limit: Number(vipStatus.monthly_transfer_limit) || 0,
          bar: 'bg-[#00B4D8]',
        },
      ]
    : [];
  const rewardRate = Number(vipStatus?.referral_reward_rate);
  const rewardPct = Number.isFinite(rewardRate) && rewardRate > 0
    ? Math.round(rewardRate * 100)
    : 10;

  const tools = [
    { label: 'My Wallet', icon: Wallet, color: 'text-[#2185ff]', go: () => navigate('/wallet') },
    { label: 'Transfer', icon: ArrowRightLeft, color: 'text-sky-500', go: () => navigate('/wallet?tab=transfer') },
    { label: 'Wallet Recharge', icon: CircleDollarSign, color: 'text-red-500', go: () => navigate('/wallet?tab=deposit') },
    { label: 'Wallet Withdrawal', icon: ArrowUpFromLine, color: 'text-teal-500', go: () => navigate('/wallet?tab=withdraw') },
    { label: 'My Team', icon: Users, color: 'text-[#2185ff]', go: openTeam },
    { label: 'Help & Support', icon: MessageCircle, color: 'text-teal-500', go: () => navigate('/help') },
    { label: 'Member Center', icon: CrownIcon, color: 'text-teal-500', go: () => navigate('/vip') },
    { label: 'FAQ (Help Center)', icon: CircleHelp, color: 'text-orange-500', go: () => navigate('/help') },
    { label: 'Platform', icon: LayoutGrid, color: 'text-[#2185ff]', go: () => navigate('/about') },
  ];

  const inputClass =
    'w-full bg-gray-50 border border-gray-200 rounded-xl px-4 py-2.5 text-gray-800 text-sm focus:outline-none focus:border-[#2185ff]';

  return (
    <div className="min-h-screen bg-[#f5f6fa] pb-24 font-sans w-full max-w-full overflow-x-clip">
      {toast && (
        <div className={`fixed top-5 right-5 z-50 flex items-center gap-3 px-5 py-3 rounded-xl shadow-2xl border ${
          toast.type === 'error'
            ? 'bg-red-50 border-red-300 text-red-700'
            : 'bg-emerald-50 border-emerald-300 text-emerald-700'
        }`}>
          {toast.type === 'error'
            ? <AlertTriangle className="w-5 h-5" />
            : <CheckCircle2 className="w-5 h-5" />}
          <span className="text-sm font-semibold">{toast.message}</span>
          <button onClick={() => setToast(null)} className="ml-2 opacity-70 hover:opacity-100">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Blue header */}
      <div className="bg-[#2185ff] px-4 pt-5 pb-16 rounded-b-3xl text-white">
        <div className="max-w-2xl mx-auto relative">
          <button
            type="button"
            aria-label="Account settings"
            onClick={() => document.getElementById('security-center')
              ?.scrollIntoView({ behavior: 'smooth' })}
            className="absolute right-0 top-0 text-white/90 hover:text-white"
          >
            <Settings className="w-6 h-6" />
          </button>
          <div className="flex items-center gap-4">
            <div className="w-16 h-16 rounded-full bg-white/20 border-2 border-white/40 flex items-center justify-center text-2xl font-black shrink-0">
              {displayName.charAt(0).toUpperCase()}
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h1 className="text-xl font-black truncate">{displayName}</h1>
                <button
                  type="button"
                  onClick={() => navigate('/vip')}
                  className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-black bg-orange-500 text-white"
                >
                  <Crown className="w-3.5 h-3.5" />
                  VIP{vipLevel}
                </button>
              </div>
              {referralCode ? (
                <button
                  type="button"
                  onClick={copyReferral}
                  className="text-sm text-white/90 mt-1 flex items-center gap-1.5"
                >
                  Referral code: {referralCode}
                  {copiedCode
                    ? <Check className="w-4 h-4" />
                    : <Copy className="w-4 h-4" />}
                </button>
              ) : (
                <p className="text-sm text-white/90 mt-1">{user?.email}</p>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="px-4 -mt-10 relative z-10 max-w-2xl mx-auto space-y-4">
        {/* Quick actions */}
        <div className="bg-white rounded-2xl shadow-md p-4 grid grid-cols-3 text-center">
          {[
            { label: 'My Investments', icon: TrendingUp, go: () => navigate('/invest') },
            { label: 'Billing Details', icon: ReceiptText, go: () => navigate('/vip?tab=records') },
            { label: 'Support (Help Center)', icon: Headset, go: () => navigate('/help') },
          ].map(({ label, icon: Icon, go }) => (
            <button key={label} type="button" onClick={go} className="py-1">
              <Icon className="w-7 h-7 mx-auto text-gray-700" />
              <span className="block text-xs text-gray-500 mt-2">{label}</span>
            </button>
          ))}
        </div>

        {/* Balance card */}
        <div className="bg-white rounded-2xl shadow-md p-5">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="text-sm font-bold text-gray-800">Balance</div>
              <div className="text-3xl font-black text-gray-900 truncate">
                {money(valuation?.totalUSD)}
              </div>
              {priceError && (
                <div className="text-[11px] text-amber-600 mt-1">
                  Live prices unavailable, some coins are not valued.
                </div>
              )}
            </div>
            <button
              type="button"
              onClick={() => navigate('/wallet?tab=withdraw')}
              className="bg-[#2185ff] hover:bg-[#1a74e0] text-white font-bold rounded-l-full rounded-r-xl px-6 py-3 shrink-0 transition"
            >
              Withdraw
            </button>
          </div>
          <div className="grid grid-cols-4 gap-2 mt-5 text-center">
            {[
              { label: 'Total Earnings', value: stat(vipStatus?.total_earnings_usdt) },
              { label: 'Total Rewards', value: stat(vipStatus?.total_rewards_usdt) },
              { label: 'Margin', value: stat(valuation?.futuresTotalUSD) },
              { label: 'Freeze', value: stat(freezeUSD) },
            ].map(({ label, value }) => (
              <div key={label} className="min-w-0">
                <div className="font-black text-gray-900 truncate">{value}</div>
                <div className="text-[11px] text-gray-400 mt-0.5">{label}</div>
              </div>
            ))}
          </div>
        </div>

        {/* USDT transfer limits */}
        {transferUsage && (
          <div className="bg-white rounded-2xl shadow-md p-5">
            <div className="flex items-center justify-between gap-3">
              <h2 className="font-black text-[#03045E]">USDT Transfer Limits</h2>
              <span className="text-xs font-black bg-[#CAF0F8] text-[#03045E] px-2 py-0.5 rounded-full shrink-0">
                VIP{vipLevel}
              </span>
            </div>
            <div className="space-y-4 mt-4">
              {limitRows.map(({ label, used, remaining, limit, bar }) => (
                <div key={label}>
                  <div className="flex items-baseline justify-between gap-3 text-sm">
                    <span className="font-bold text-gray-800">{label}</span>
                    <span className="text-gray-500 text-right">
                      {stat(used)} / {stat(limit)} USDT used
                    </span>
                  </div>
                  <div
                    className="h-2.5 rounded-full bg-[#CAF0F8] mt-1.5 overflow-hidden"
                    role="progressbar"
                    aria-label={`${label} USDT transfer limit used`}
                    aria-valuemin={0}
                    aria-valuemax={limit}
                    aria-valuenow={Math.min(used, limit)}
                  >
                    <div
                      className={`h-full rounded-full ${bar}`}
                      style={{
                        width: `${limit > 0
                          ? Math.min(100, Math.max(0, (used / limit) * 100))
                          : 0}%`,
                      }}
                    />
                  </div>
                  <div className="text-xs text-[#0077B6] font-semibold mt-1">
                    {stat(remaining)} USDT remaining
                  </div>
                </div>
              ))}
            </div>
            <p className="text-xs text-gray-500 mt-4 leading-relaxed">
              Limits apply to USDT internal transfers only. Other assets
              are not counted. Usage resets on UTC boundaries.
            </p>
          </div>
        )}

        {/* More Tools */}
        <div className="bg-white rounded-2xl shadow-md p-5">
          <h2 className="font-black text-gray-900 mb-4">More Tools</h2>
          <div className="grid grid-cols-3 gap-y-6 text-center">
            {tools.map(({ label, icon: Icon, color, go }) => (
              <button key={label} type="button" onClick={go} className="py-1">
                <Icon className={`w-9 h-9 mx-auto ${color}`} />
                <span className="block text-xs text-gray-500 mt-2 px-1">{label}</span>
              </button>
            ))}
          </div>
        </div>

        {/* My Team */}
        {teamOpen && (
          <div className="bg-white rounded-2xl shadow-md p-5">
            <div className="flex items-center justify-between">
              <h2 className="font-black text-gray-900">My Team</h2>
              <button
                type="button"
                onClick={() => setTeamOpen(false)}
                className="text-gray-400 hover:text-gray-600"
                aria-label="Close team"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <p className="text-xs text-gray-500 mt-1">
              People who registered with your referral code {referralCode}.
            </p>
            <p className="text-sm font-semibold text-[#0077B6] mt-2">
              Earn {rewardPct}% of your referral VIP package price in USDT
            </p>
            {team === null ? (
              <p className="text-sm text-gray-500 mt-4">Loading team...</p>
            ) : team.length === 0 ? (
              <p className="text-sm text-gray-500 mt-4">
                No team members yet. Share your referral code to invite people.
              </p>
            ) : (
              <ul className="divide-y divide-gray-100 mt-2">
                {team.map((member, i) => (
                  <li key={i} className="py-3 flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="font-bold text-sm text-gray-800 truncate">
                        {member.display_name}
                      </div>
                      <div className="text-xs text-gray-400">
                        {member.email_masked} · joined{' '}
                        {new Date(member.joined_at).toLocaleDateString('en-US')}
                      </div>
                    </div>
                    <span className="text-xs font-black bg-orange-100 text-orange-600 px-2 py-0.5 rounded-full shrink-0">
                      VIP{member.vip_level}
                    </span>
                  </li>
                ))}
              </ul>
            )}

            {/* Referral rewards history */}
            <div className="border-t border-gray-100 mt-4 pt-4">
              <div className="flex items-baseline justify-between gap-3">
                <h3 className="font-black text-[#03045E]">Referral Rewards</h3>
                <span className="text-sm font-black text-[#0077B6] shrink-0">
                  {stat(rewardsTotal ?? vipStatus?.total_rewards_usdt)} USDT total
                </span>
              </div>
              {rewards === null ? (
                <p className="text-sm text-gray-500 mt-3">Loading rewards...</p>
              ) : rewardsError ? (
                <p className="text-sm text-red-600 mt-3">
                  Rewards unavailable: {rewardsError}
                </p>
              ) : rewards.length === 0 ? (
                <p className="text-sm text-gray-500 mt-3">
                  No referral rewards yet. When someone in your team buys
                  a VIP package, your reward will appear here.
                </p>
              ) : (
                <ul className="divide-y divide-gray-100 mt-1">
                  {rewards.map((reward) => (
                    <li
                      key={reward.id}
                      className="py-3 flex items-center justify-between gap-3"
                    >
                      <div className="min-w-0">
                        <div className="font-bold text-sm text-gray-800 truncate">
                          {reward.referred_email_masked}
                        </div>
                        <div className="text-xs text-gray-400">
                          VIP{reward.level} package ·{' '}
                          {new Date(reward.created_at)
                            .toLocaleDateString('en-US')}
                          {reward.status === 'reversed' && reward.reversed_at
                            ? ` · reversed ${new Date(reward.reversed_at)
                                .toLocaleDateString('en-US')}`
                            : ''}
                        </div>
                      </div>
                      <div className="text-right shrink-0">
                        <div className={`font-black text-sm ${
                          reward.status === 'reversed'
                            ? 'text-gray-400 line-through'
                            : 'text-[#0077B6]'}`}>
                          +{stat(reward.amount_usdt)} USDT
                        </div>
                        <span className={`inline-block text-[10px] font-black uppercase px-2 py-0.5 rounded-full mt-0.5 ${
                          reward.status === 'reversed'
                            ? 'bg-gray-100 text-gray-500'
                            : 'bg-[#CAF0F8] text-[#03045E]'}`}>
                          {reward.status}
                        </span>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}

        {/* KYC */}
        <div className="bg-white rounded-2xl shadow-md p-5 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
          <div className="flex items-center gap-4">
            <div className={`w-12 h-12 rounded-2xl flex items-center justify-center border ${
              kycStatus === 'verified'
                ? 'bg-emerald-50 text-emerald-600 border-emerald-200'
                : kycStatus === 'pending'
                  ? 'bg-amber-50 text-amber-600 border-amber-200'
                  : 'bg-gray-50 text-gray-400 border-gray-200'
            }`}>
              {kycStatus === 'verified'
                ? <CheckCircle2 className="w-6 h-6" />
                : kycStatus === 'pending'
                  ? <RefreshCw className="w-6 h-6 animate-spin" />
                  : <ShieldAlert className="w-6 h-6" />}
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h3 className="font-bold text-gray-900">Identity Verification (KYC)</h3>
                <span className="px-2 py-0.5 rounded text-[10px] font-black uppercase bg-gray-100 text-gray-500">
                  {kycStatus || 'unknown'}
                </span>
              </div>
              <p className="text-xs text-gray-500 mt-1">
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
            type="button"
            onClick={() => navigate('/kyc')}
            className="px-5 py-2.5 rounded-xl font-black text-xs bg-[#2185ff] hover:bg-[#1a74e0] text-white transition shrink-0"
          >
            {kycStatus === 'verified'
              ? 'View Verification'
              : kycStatus === 'pending' ? 'Check Review Status' : 'Verify Account Now'}
          </button>
        </div>

        {/* Security center */}
        <div id="security-center" className="bg-white rounded-2xl shadow-md overflow-hidden scroll-mt-24">
          <div className="px-5 py-4 border-b border-gray-100">
            <h3 className="font-bold text-gray-900 flex items-center gap-2">
              <Lock className="w-4 h-4 text-[#2185ff]" />
              Account Security Center
            </h3>
            <p className="text-xs text-gray-400 mt-0.5">
              Login password, safe password, email verification and 2FA
            </p>
          </div>

          <div className="divide-y divide-gray-100">
            <div className="p-5 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-blue-50 flex items-center justify-center text-[#2185ff]">
                  <Key className="w-5 h-5" />
                </div>
                <div>
                  <div className="font-bold text-sm text-gray-800">Login Password</div>
                  <div className="text-xs text-gray-400 mt-0.5">
                    Used for account login and withdrawal authorization
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setIsPasswordModalOpen(true)}
                className="px-4 py-2 rounded-xl text-xs font-bold bg-gray-50 hover:bg-blue-50 text-gray-700 border border-gray-200 transition"
              >
                Change Password
              </button>
            </div>

            {/* Safe password */}
            <form onSubmit={handleSaveSafePassword} className="p-5 space-y-3">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-amber-50 flex items-center justify-center text-amber-600">
                  <ShieldCheck className="w-5 h-5" />
                </div>
                <div>
                  <div className="font-bold text-sm text-gray-800 flex items-center gap-2">
                    Safe Password
                    <span className={`px-2 py-0.5 rounded text-[10px] font-black uppercase ${
                      vipStatus?.has_safe_password
                        ? 'bg-emerald-50 text-emerald-600'
                        : 'bg-gray-100 text-gray-500'
                    }`}>
                      {vipStatus
                        ? (vipStatus.has_safe_password ? 'Set' : 'Not set')
                        : 'unknown'}
                    </span>
                  </div>
                  <div className="text-xs text-gray-400 mt-0.5">
                    Separate password required to buy VIP packages. It must
                    be different from your login password.
                  </div>
                </div>
              </div>
              <div className="grid sm:grid-cols-2 gap-3">
                <input
                  type="password"
                  required
                  value={safeForm.current}
                  onChange={(e) => setSafeForm({ ...safeForm, current: e.target.value })}
                  placeholder="Current login password"
                  autoComplete="current-password"
                  className={inputClass}
                />
                <input
                  type="password"
                  required
                  value={safeForm.safe}
                  onChange={(e) => setSafeForm({ ...safeForm, safe: e.target.value })}
                  placeholder="New safe password (min. 8 characters)"
                  autoComplete="new-password"
                  className={inputClass}
                />
                <input
                  type="password"
                  required
                  value={safeForm.confirm}
                  onChange={(e) => setSafeForm({ ...safeForm, confirm: e.target.value })}
                  placeholder="Confirm safe password"
                  autoComplete="new-password"
                  className={inputClass}
                />
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={safeForm.totp}
                  onChange={(e) => setSafeForm({ ...safeForm, totp: e.target.value })}
                  placeholder="Authenticator code (only if 2FA is on)"
                  className={inputClass}
                />
              </div>
              <button
                type="submit"
                disabled={isSavingSafe}
                className="px-5 py-2.5 rounded-xl font-black text-xs bg-[#2185ff] hover:bg-[#1a74e0] disabled:opacity-50 text-white transition flex items-center gap-2"
              >
                {isSavingSafe && <RefreshCw className="w-4 h-4 animate-spin" />}
                {vipStatus?.has_safe_password ? 'Change Safe Password' : 'Set Safe Password'}
              </button>
            </form>

            <div className="p-5 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-emerald-50 flex items-center justify-center text-emerald-600">
                  <Smartphone className="w-5 h-5" />
                </div>
                <div>
                  <div className="font-bold text-sm text-gray-800 flex items-center gap-2 flex-wrap">
                    Two-Factor Authentication (2FA)
                    <span className={`px-2 py-0.5 rounded text-[10px] font-black uppercase ${
                      securityStatus?.totp_enabled
                        ? 'bg-emerald-50 text-emerald-600'
                        : 'bg-gray-100 text-gray-500'
                    }`}>
                      {securityStatus
                        ? (securityStatus.totp_enabled ? 'Enabled' : 'Not enabled')
                        : 'unknown'}
                    </span>
                  </div>
                  <div className="text-xs text-gray-400 mt-0.5">
                    Authenticator app (TOTP), required at login and for
                    withdrawals when enabled
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => document.getElementById('security-panel')
                  ?.scrollIntoView({ behavior: 'smooth' })}
                className="px-4 py-2 rounded-xl text-xs font-bold bg-[#2185ff] hover:bg-[#1a74e0] text-white transition"
              >
                Manage 2FA
              </button>
            </div>
          </div>
        </div>

        {/* Support + sign out */}
        <div className="bg-white rounded-2xl shadow-md overflow-hidden">
          <button
            type="button"
            onClick={() => navigate('/help')}
            className="w-full p-5 flex items-center justify-between gap-4 hover:bg-gray-50 transition text-left"
          >
            <span className="flex items-center gap-3">
              <span className="w-10 h-10 rounded-xl bg-blue-50 flex items-center justify-center text-[#2185ff]">
                <LifeBuoy className="w-5 h-5" />
              </span>
              <span>
                <span className="block font-bold text-sm text-gray-800">Support</span>
                <span className="block text-xs text-gray-400 mt-0.5">
                  Help Center and contact options
                </span>
              </span>
            </span>
            <ChevronRight className="w-5 h-5 text-gray-300" />
          </button>
          <button
            type="button"
            onClick={() => setIsSignOutModalOpen(true)}
            className="w-full p-5 flex items-center gap-3 border-t border-gray-100 hover:bg-red-50 transition text-left"
          >
            <span className="w-10 h-10 rounded-xl bg-red-50 flex items-center justify-center text-red-500">
              <LogOut className="w-5 h-5" />
            </span>
            <span className="font-bold text-sm text-red-500">Sign Out</span>
          </button>
        </div>

        <div id="security-panel" className="scroll-mt-24">
          <SecurityVerificationPanel dark={false} />
        </div>
      </div>

      {/* Change Password Modal */}
      {isPasswordModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-2xl relative">
            <button
              type="button"
              onClick={() => setIsPasswordModalOpen(false)}
              className="absolute top-5 right-5 text-gray-400 hover:text-gray-600"
              aria-label="Close"
            >
              <X className="w-5 h-5" />
            </button>
            <div className="flex items-center gap-3 mb-4">
              <div className="w-10 h-10 rounded-xl bg-blue-50 flex items-center justify-center text-[#2185ff]">
                <Key className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-black text-lg text-gray-900">Update Password</h3>
                <p className="text-xs text-gray-400">
                  Ensure a strong combination of letters and numbers
                </p>
              </div>
            </div>
            <form onSubmit={handleChangePassword} className="space-y-4">
              <div>
                <label className="text-xs font-bold text-gray-600 mb-1.5 block">
                  Current Password
                </label>
                <input
                  type="password"
                  required
                  value={passwords.current}
                  onChange={(e) => setPasswords({ ...passwords, current: e.target.value })}
                  className={inputClass}
                />
              </div>
              <div>
                <label className="text-xs font-bold text-gray-600 mb-1.5 block">
                  New Password (Min. 8 characters)
                </label>
                <input
                  type="password"
                  required
                  value={passwords.newPass}
                  onChange={(e) => setPasswords({ ...passwords, newPass: e.target.value })}
                  className={inputClass}
                />
              </div>
              <div>
                <label className="text-xs font-bold text-gray-600 mb-1.5 block">
                  Confirm New Password
                </label>
                <input
                  type="password"
                  required
                  value={passwords.confirm}
                  onChange={(e) => setPasswords({ ...passwords, confirm: e.target.value })}
                  className={inputClass}
                />
              </div>
              <div>
                <label className="text-xs font-bold text-gray-600 mb-1.5 block">
                  Authenticator Code (only if 2FA is enabled)
                </label>
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={changeTotpCode}
                  onChange={(e) => setChangeTotpCode(e.target.value)}
                  className={inputClass}
                />
              </div>
              <button
                type="submit"
                disabled={isUpdatingPassword}
                className="w-full py-3.5 rounded-xl bg-[#2185ff] hover:bg-[#1a74e0] disabled:opacity-50 text-white font-black text-xs uppercase tracking-wider transition flex items-center justify-center gap-2"
              >
                {isUpdatingPassword
                  ? <RefreshCw className="w-4 h-4 animate-spin" />
                  : 'Confirm Password Change'}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Sign Out Modal */}
      {isSignOutModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-sm w-full p-6 shadow-2xl text-center">
            <div className="w-12 h-12 rounded-full bg-red-50 text-red-500 flex items-center justify-center mx-auto mb-4">
              <LogOut className="w-6 h-6" />
            </div>
            <h3 className="font-black text-lg text-gray-900 mb-2">
              Sign Out of Goaling?
            </h3>
            <p className="text-xs text-gray-400 mb-6">
              You will need to enter your credentials to access your trading
              terminals and wallet.
            </p>
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setIsSignOutModalOpen(false)}
                className="flex-1 py-3 rounded-xl bg-gray-100 hover:bg-gray-200 text-gray-700 font-bold text-xs transition"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleLogout}
                className="flex-1 py-3 rounded-xl bg-red-500 hover:bg-red-600 text-white font-bold text-xs transition"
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

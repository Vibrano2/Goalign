import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import useAuthStore from '../store/useAuthStore';
import { Crown, Copy, Check, ShieldCheck } from 'lucide-react';
import { API_BASE_URL } from '../utils/api';

// Activate VIP (owner screenshots, 2026-12-29): V1-V8 packages paid
// from the USDT spot balance with the safe password. Package data,
// limits, balance and records all come from the API; nothing here is
// hardcoded except card colours.
const CARD_STYLES = {
  1: 'bg-[#e8edf5] text-gray-800',
  2: 'bg-[#e6def7] text-gray-800',
  3: 'bg-[#f7e3d3] text-gray-800',
  4: 'bg-[#dbeafe] text-gray-800',
  5: 'bg-[#fdf0c2] text-gray-800',
  6: 'bg-[#e9d5ff] text-gray-800',
  7: 'bg-[#1e3a5f] text-white',
  8: 'bg-[#171717] text-white',
};

const fmt = (value) => {
  const n = Number(value);
  if (!Number.isFinite(n)) return '0';
  return n.toLocaleString('en-US', { maximumFractionDigits: 2 });
};

const fmtDate = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ''
    : d.toLocaleString('en-GB', {
        year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit',
      });
};

const VIP = () => {
  const { user } = useAuthStore();
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = searchParams.get('tab') === 'records' ? 'records' : 'activate';
  const [status, setStatus] = useState(null);
  const [records, setRecords] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState(null);
  const [safePassword, setSafePassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [notice, setNotice] = useState('');
  const [copied, setCopied] = useState(false);
  // One idempotency key per purchase attempt: a double tap or retry
  // of the same attempt can never charge twice. Regenerated after a
  // completed purchase or when the selected package changes.
  const idempotencyKey = useRef(null);
  const newKey = () => {
    idempotencyKey.current =
      (window.crypto?.randomUUID && window.crypto.randomUUID()) ||
      `vip-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    return idempotencyKey.current;
  };

  const loadStatus = useCallback(async () => {
    if (!user) return;
    const response = await fetch(
      `${API_BASE_URL}/api/vip/status/${user.dbId || user.uid}`);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || 'Could not load VIP status.');
    setStatus(data);
    setSelected((prev) => {
      if (prev) return prev;
      const next = (data.packages || []).find(
        (p) => p.level >= Math.max(1, data.vip_level || 0));
      return next ? next.level : 1;
    });
  }, [user]);

  const loadRecords = useCallback(async () => {
    const response = await fetch(`${API_BASE_URL}/api/vip/records`);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || 'Could not load records.');
    setRecords(data.records || []);
  }, []);

  useEffect(() => {
    (async () => {
      try {
        await loadStatus();
      } catch (err) {
        setError(err.message);
      } finally {
        setLoading(false);
      }
    })();
  }, [loadStatus]);

  useEffect(() => {
    if (tab !== 'records') return;
    // Fetch-on-tab-open: setState happens after the awaited request.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    loadRecords().catch((err) => setError(err.message));
  }, [tab, loadRecords]);

  if (loading) {
    return (
      <div className="min-h-screen bg-[#f5f6fa] flex items-center justify-center">
        Loading VIP...
      </div>
    );
  }

  const currentLevel = status?.vip_level ?? 0;
  const packages = status?.packages || [];
  const selectedPkg = packages.find((p) => p.level === selected);
  const balance = Number(status?.usdt_spot_available || 0);
  const insufficient = selectedPkg && balance < Number(selectedPkg.price_usdt);

  const copyCode = () => {
    if (!status?.referral_code) return;
    navigator.clipboard.writeText(status.referral_code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const upgrade = async () => {
    if (!selectedPkg || submitting) return;
    setError('');
    setNotice('');
    if (!status?.has_safe_password) {
      setError('Set your safe password in Profile security before buying VIP.');
      return;
    }
    if (!safePassword) {
      setError('Enter your safe password.');
      return;
    }
    setSubmitting(true);
    try {
      const response = await fetch(`${API_BASE_URL}/api/vip/upgrade`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          target_level: selectedPkg.level,
          safe_password: safePassword,
          idempotency_key: idempotencyKey.current || newKey(),
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(data.error || 'Upgrade failed. Nothing was charged.');
      }
      setStatus(data);
      setNotice(data.message || `VIP${selectedPkg.level} activated.`);
      setSafePassword('');
      newKey();
      setRecords(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#f5f6fa] pb-24 font-sans">
      {/* Header */}
      <div className="bg-[#2185ff] px-4 pt-4 pb-14 rounded-b-3xl text-white">
        <div className="max-w-2xl mx-auto">
          <div className="flex gap-6 text-sm font-semibold mb-4">
            <button
              type="button"
              onClick={() => setSearchParams({})}
              className={tab === 'activate'
                ? 'border-b-2 border-white pb-1'
                : 'text-white/70 pb-1'}
            >
              Activate VIP
            </button>
            <button
              type="button"
              onClick={() => setSearchParams({ tab: 'records' })}
              className={tab === 'records'
                ? 'border-b-2 border-white pb-1'
                : 'text-white/70 pb-1'}
            >
              Activation record
            </button>
          </div>
          <div className="flex items-center space-x-3">
            <div className="w-12 h-12 bg-white/20 rounded-full flex items-center justify-center font-bold text-xl border-2 border-white/40 shrink-0">
              {user?.displayName ? user.displayName.charAt(0).toUpperCase() : 'U'}
            </div>
            <div className="min-w-0">
              <div className="flex items-center space-x-2 flex-wrap">
                <span className="font-bold">{user?.displayName || 'User'}</span>
                <span className="bg-orange-500 text-xs px-2 py-0.5 rounded-full font-bold flex items-center space-x-1">
                  <Crown className="w-3 h-3" />
                  <span>VIP{currentLevel}</span>
                </span>
              </div>
              {status?.referral_code && (
                <button
                  type="button"
                  onClick={copyCode}
                  className="text-xs text-white/85 mt-0.5 flex items-center gap-1"
                >
                  Referral code: {status.referral_code}
                  {copied
                    ? <Check className="w-3.5 h-3.5" />
                    : <Copy className="w-3.5 h-3.5" />}
                </button>
              )}
              {status?.vip_expires_at && (
                <div className="text-xs text-white/85">
                  Margin release time: {fmtDate(status.vip_expires_at)}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="px-4 -mt-10 relative z-10 max-w-2xl mx-auto">
        {error && (
          <div className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-xl px-4 py-3 mb-4">
            {error}
          </div>
        )}
        {notice && (
          <div className="bg-emerald-50 border border-emerald-200 text-emerald-700 text-sm rounded-xl px-4 py-3 mb-4">
            {notice}
          </div>
        )}

        {tab === 'records' ? (
          <div className="bg-white rounded-xl shadow-md p-4">
            {records === null ? (
              <p className="text-sm text-gray-500">Loading records...</p>
            ) : records.length === 0 ? (
              <p className="text-sm text-gray-500">
                No VIP activations yet. Your purchases will appear here.
              </p>
            ) : (
              <ul className="divide-y divide-gray-100">
                {records.map((r) => (
                  <li key={r.id} className="py-3 flex items-center justify-between gap-3">
                    <div>
                      <div className="font-black italic">V{r.level}</div>
                      <div className="text-xs text-gray-500">
                        {fmtDate(r.activated_at)} to {fmtDate(r.expires_at)}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="font-bold text-sm">{fmt(r.price_usdt)} USDT</div>
                      <div className={`text-xs font-semibold capitalize ${
                        r.status === 'active' ? 'text-emerald-600' : 'text-gray-400'}`}>
                        {r.status}
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        ) : (
          <>
            {/* Current limits */}
            <div className="bg-white rounded-xl shadow-md p-4 mb-6">
              <div className="grid grid-cols-2 text-center">
                <div>
                  <div className="font-black text-lg text-[#03045E]">
                    {status?.daily_transfer_limit != null
                      ? fmt(status.daily_transfer_limit) : '0'} USDT
                  </div>
                  <div className="text-xs text-gray-500">Daily transfer limit</div>
                </div>
                <div>
                  <div className="font-black text-lg text-[#03045E]">
                    {status?.monthly_transfer_limit != null
                      ? fmt(status.monthly_transfer_limit) : '0'} USDT
                  </div>
                  <div className="text-xs text-gray-500">Monthly transfer limit</div>
                </div>
              </div>
              <p className="text-xs text-gray-500 text-center mt-3 leading-relaxed">
                Your VIP{currentLevel} limits are enforced on USDT
                internal transfers only. Other assets are not counted.
                VIP0 (no package) limits are 100 USDT daily and
                1,000 USDT monthly.
              </p>
            </div>

            <div className="flex items-center space-x-1 mb-3">
              <div className="w-1 h-4 bg-[#2185ff] rounded-full"></div>
              <h3 className="font-bold text-gray-700 text-sm">VIP package</h3>
            </div>

            <div className="space-y-3">
              {packages.map((pkg) => {
                const isCurrent = currentLevel === pkg.level;
                const isSelected = selected === pkg.level;
                const belowCurrent = pkg.level < currentLevel;
                return (
                  <button
                    key={pkg.level}
                    type="button"
                    disabled={belowCurrent}
                    onClick={() => { setSelected(pkg.level); newKey(); }}
                    className={`w-full text-left rounded-2xl p-4 shadow-sm border-2 transition ${CARD_STYLES[pkg.level] || 'bg-white'} ${
                      isSelected ? 'border-[#2185ff]' : 'border-transparent'
                    } ${belowCurrent ? 'opacity-50' : ''}`}
                  >
                    <div className="flex justify-between items-center gap-3">
                      <div className="flex items-center gap-3 min-w-0">
                        <span className="font-black italic text-3xl tracking-tighter">
                          V{pkg.level}
                        </span>
                        <span className="text-[11px] leading-relaxed opacity-80">
                          Daily USDT transfer limit: {fmt(pkg.daily_transfer_limit)} USDT<br />
                          Monthly USDT transfer limit: {fmt(pkg.monthly_transfer_limit)} USDT<br />
                          Valid date: {pkg.validity_days} days
                          {isCurrent && (
                            <span className="block font-bold">Current package</span>
                          )}
                        </span>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <ShieldCheck className="w-10 h-10 opacity-40" />
                        <span className="font-black text-orange-500">
                          ${fmt(pkg.price_usdt)}
                        </span>
                        <span className={`w-5 h-5 rounded-full border-2 flex items-center justify-center ${
                          isSelected ? 'border-[#2185ff]' : 'border-gray-300'}`}>
                          {isSelected && (
                            <span className="w-2.5 h-2.5 rounded-full bg-[#2185ff]" />
                          )}
                        </span>
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>

            <p className="text-xs text-orange-500 mt-4 leading-relaxed">
              The package price is deducted from your USDT spot balance when
              you tap Upgrade now. Your VIP level stays active for the valid
              days shown on the package, then returns to VIP0 unless you
              activate again. Buying the same or a higher package resets the
              validity period. Package transfer limits are enforced on
              USDT internal transfers only; other assets are not counted
              toward them.
            </p>

            <div className="bg-white rounded-xl shadow-md p-4 mt-4 space-y-3">
              <label className="flex items-center justify-between gap-3 cursor-pointer">
                <span className="text-sm font-semibold text-gray-700">
                  Balance ({fmt(balance)} USDT)
                </span>
                <span className="w-5 h-5 rounded-full border-2 border-[#2185ff] flex items-center justify-center">
                  <span className="w-2.5 h-2.5 rounded-full bg-[#2185ff]" />
                </span>
              </label>

              {status && !status.has_safe_password ? (
                <div className="text-sm text-gray-600">
                  You have not set a safe password yet.{' '}
                  <Link to="/profile#security" className="text-[#2185ff] font-bold">
                    Set it in Profile security
                  </Link>{' '}
                  first, then come back to upgrade.
                </div>
              ) : (
                <input
                  type="password"
                  value={safePassword}
                  onChange={(e) => setSafePassword(e.target.value)}
                  placeholder="Enter safe password"
                  autoComplete="off"
                  className="w-full border border-gray-200 rounded-full px-4 py-3 text-sm focus:outline-none focus:border-[#2185ff]"
                />
              )}

              {insufficient && (
                <p className="text-xs text-red-600">
                  Insufficient USDT spot balance for V{selectedPkg.level}.{' '}
                  <Link to="/wallet?tab=deposit" className="font-bold underline">
                    Recharge your wallet
                  </Link>{' '}
                  first.
                </p>
              )}

              <button
                type="button"
                onClick={upgrade}
                disabled={submitting || !selectedPkg}
                className="w-full bg-[#2185ff] hover:bg-[#1a74e0] disabled:opacity-50 text-white font-bold rounded-full py-3.5 transition"
              >
                {submitting ? 'Upgrading...' : 'Upgrade now'}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
};

export default VIP;

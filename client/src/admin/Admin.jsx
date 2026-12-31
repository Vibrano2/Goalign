import { useCallback, useEffect, useRef, useState } from 'react';
import { API_BASE_URL } from '../utils/api';
import AdminManualDepositsPanel from '../components/AdminManualDepositsPanel';
import SecurityVerificationPanel from '../components/SecurityVerificationPanel';

const FUND_ASSETS = ['USDT', 'BTC', 'ETH', 'SOL'];
const AUDIT_ACTIONS = [
  'ADMIN_FUND_USER', 'ADMIN_VIP_CHANGE', 'KYC_APPROVED', 'KYC_REJECTED',
  'KYC_STATUS_CHANGED', 'KYC_APPLICATION_VIEWED', 'WITHDRAWAL_APPROVED',
  'WITHDRAWAL_REJECTED', 'WITHDRAWAL_STATUS_CHANGED', 'USER_SUSPENDED',
  'USER_ACTIVATED', 'ADMIN_GRANTED', 'ADMIN_REVOKED',
];

const formatAuditDetails = (metadata) => {
  if (!metadata) return '—';
  const skip = new Set(['actor_username', 'actor_email', 'actor_account_email', 'target_email']);
  const parts = Object.entries(metadata)
    .filter(([key]) => !skip.has(key))
    .map(([key, value]) => {
      const text = value && typeof value === 'object'
        ? Object.entries(value).map(([k, v]) => `${k}=${v}`).join(', ')
        : String(value);
      return text ? `${key}: ${text}` : null;
    })
    .filter(Boolean);
  return parts.length ? parts.join(' · ') : '—';
};
const PAGE_SIZE = 25;

async function adminFetch(path, options = {}) {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const message =
      res.status === 403
        ? 'Admin access required. Your account does not have the ADMIN role.'
        : data.error || data.detail || `Request failed (${res.status})`;
    throw new Error(message);
  }
  return data;
}

const SkeletonRows = ({ cols }) => (
  <>
    {[0, 1, 2, 3, 4].map((i) => (
      <tr key={i} className="animate-pulse">
        {Array.from({ length: cols }).map((_, j) => (
          <td key={j} className="px-6 py-4">
            <div className="h-4 bg-blue-50 rounded w-3/4" />
          </td>
        ))}
      </tr>
    ))}
  </>
);

const Pager = ({ page, pages, count, onPage }) => (
  <div className="flex items-center justify-between px-4 py-3 border-t border-blue-50 text-sm">
    <span className="text-secondary">
      {count} total · page {page} of {pages}
    </span>
    <div className="space-x-2">
      <button
        onClick={() => onPage(page - 1)}
        disabled={page <= 1}
        className="px-3 py-1.5 rounded-lg font-bold bg-blue-50 text-secondary hover:bg-blue-100 disabled:opacity-40"
      >
        ← Prev
      </button>
      <button
        onClick={() => onPage(page + 1)}
        disabled={page >= pages}
        className="px-3 py-1.5 rounded-lg font-bold bg-blue-50 text-secondary hover:bg-blue-100 disabled:opacity-40"
      >
        Next →
      </button>
    </div>
  </div>
);

const Admin = () => {
  const [adminTab, setAdminTab] = useState('users');
  const [stats, setStats] = useState(null);
  const [toast, setToast] = useState(null);
  const [error, setError] = useState('');
  const toastTimer = useRef(null);

  const showToast = useCallback((message, kind = 'success') => {
    setToast({ message, kind });
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 4000);
  }, []);

  // Users tab
  const [users, setUsers] = useState([]);
  const [usersMeta, setUsersMeta] = useState({ count: 0, page: 1, pages: 1 });
  const [usersLoading, setUsersLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [kycFilter, setKycFilter] = useState('');
  const [sort, setSort] = useState('newest');
  const [usersPage, setUsersPage] = useState(1);
  const [updatingVipId, setUpdatingVipId] = useState(null);
  // Mandatory admin TOTP: every money action (withdrawal, fund,
  // VIP, KYC) sends this code; unenrolled admins are blocked by
  // the API with enrolment instructions. Cleared after each use.
  const [totpCode, setTotpCode] = useState('');

  // Withdrawals tab
  const [withdrawals, setWithdrawals] = useState([]);
  const [wdMeta, setWdMeta] = useState({ count: 0, page: 1, pages: 1 });
  const [wdLoading, setWdLoading] = useState(true);
  const [wdStatus, setWdStatus] = useState('pending');
  const [wdPage, setWdPage] = useState(1);
  const [actingUuid, setActingUuid] = useState(null);

  // Audit log tab
  const [auditEntries, setAuditEntries] = useState([]);
  const [auditMeta, setAuditMeta] = useState({ count: 0, page: 1, pages: 1 });
  const [auditLoading, setAuditLoading] = useState(false);
  const [auditAction, setAuditAction] = useState('');
  const [auditTarget, setAuditTarget] = useState('');
  const [auditPage, setAuditPage] = useState(1);
  const [confirm, setConfirm] = useState(null); // {withdrawal, action, input}

  // Modals
  const [fundModal, setFundModal] = useState({
    open: false, userId: null, email: '', asset: 'USDT', amount: '', reason: '', idempotencyKey: '', busy: false, error: '',
  });
  const [kycModal, setKycModal] = useState({
    open: false, user: null, application: undefined, busy: false,
  });

  const fetchStats = useCallback(async () => {
    try {
      setStats(await adminFetch('/api/admin/stats'));
    } catch {
      // Stats strip is best-effort; tab errors surface separately.
    }
  }, []);

  const fetchUsers = useCallback(async () => {
    setUsersLoading(true);
    try {
      const params = new URLSearchParams({
        page: usersPage, page_size: PAGE_SIZE, sort,
      });
      if (search.trim()) params.set('search', search.trim());
      if (kycFilter) params.set('kyc_status', kycFilter);
      const data = await adminFetch(`/api/admin/users?${params}`);
      setUsers(data.users || []);
      setUsersMeta({ count: data.count ?? 0, page: data.page ?? 1, pages: data.pages ?? 1 });
      setError('');
    } catch (err) {
      setError(err.message);
    } finally {
      setUsersLoading(false);
    }
  }, [usersPage, search, kycFilter, sort]);

  const fetchWithdrawals = useCallback(async () => {
    setWdLoading(true);
    try {
      const params = new URLSearchParams({ page: wdPage, page_size: PAGE_SIZE });
      if (wdStatus !== 'all') params.set('status', wdStatus);
      const data = await adminFetch(`/api/admin/withdrawals?${params}`);
      setWithdrawals(data.withdrawals || []);
      setWdMeta({ count: data.count ?? 0, page: data.page ?? 1, pages: data.pages ?? 1 });
      setError('');
    } catch (err) {
      setError(err.message);
    } finally {
      setWdLoading(false);
    }
  }, [wdPage, wdStatus]);

  const fetchAuditLog = useCallback(async () => {
    setAuditLoading(true);
    try {
      const params = new URLSearchParams({ page: auditPage, page_size: PAGE_SIZE });
      if (auditAction) params.set('action', auditAction);
      if (auditTarget.trim()) params.set('target_user', auditTarget.trim());
      const data = await adminFetch(`/api/admin/audit-log?${params}`);
      setAuditEntries(data.entries || []);
      setAuditMeta({ count: data.count ?? 0, page: data.page ?? 1, pages: data.pages ?? 1 });
      setError('');
    } catch (err) {
      setError(err.message);
    } finally {
      setAuditLoading(false);
    }
  }, [auditPage, auditAction, auditTarget]);

  useEffect(() => { fetchStats(); }, [fetchStats]);
  useEffect(() => {
    if (adminTab !== 'audit') return undefined;
    const t = setTimeout(fetchAuditLog, auditTarget ? 350 : 0);
    return () => clearTimeout(t);
  }, [adminTab, fetchAuditLog, auditTarget]);
  useEffect(() => {
    const t = setTimeout(fetchUsers, search ? 350 : 0);
    return () => clearTimeout(t);
  }, [fetchUsers, search]);
  useEffect(() => { fetchWithdrawals(); }, [fetchWithdrawals]);

  const refreshAll = () => { fetchStats(); fetchUsers(); fetchWithdrawals(); if (adminTab === 'audit') fetchAuditLog(); };

  const handleUpdateVip = async (internalId, newLevel) => {
    setUpdatingVipId(internalId);
    try {
      await adminFetch(`/api/admin/user/${internalId}/vip`, {
        method: 'POST',
        body: JSON.stringify({ vip_level: parseInt(newLevel, 10), totp_code: totpCode.trim() }),
      });
      setUsers((prev) => prev.map((u) => (
        u.id === internalId ? { ...u, vip_level: parseInt(newLevel, 10) } : u
      )));
      setTotpCode('');
      showToast(`VIP level updated to ${newLevel}.`);
    } catch (err) {
      showToast(err.message, 'error');
      fetchUsers();
    } finally {
      setUpdatingVipId(null);
    }
  };

  const openKycReview = async (u) => {
    setKycModal({ open: true, user: u, application: undefined, busy: false });
    try {
      const data = await adminFetch(`/api/admin/user/${u.id}/kyc-application`);
      setKycModal((m) => ({ ...m, application: data.kyc_application }));
    } catch (err) {
      setKycModal((m) => ({ ...m, application: null }));
      showToast(err.message, 'error');
    }
  };

  const handleUpdateKyc = async (status) => {
    const target = kycModal.user;
    if (!target) return;
    setKycModal((m) => ({ ...m, busy: true }));
    try {
      await adminFetch(`/api/admin/user/${target.id}/kyc`, {
        method: 'POST',
        body: JSON.stringify({ kyc_status: status, totp_code: totpCode.trim() }),
      });
      setUsers((prev) => prev.map((u) => (
        u.id === target.id ? { ...u, kyc_status: status } : u
      )));
      setKycModal({ open: false, user: null, application: undefined, busy: false });
      setTotpCode('');
      showToast(status === 'verified' ? 'KYC approved.' : 'KYC rejected.');
      fetchStats();
    } catch (err) {
      setKycModal((m) => ({ ...m, busy: false }));
      showToast(err.message, 'error');
    }
  };

  const handleFundUser = async () => {
    const amount = parseFloat(fundModal.amount);
    if (!fundModal.amount || Number.isNaN(amount) || amount <= 0) {
      setFundModal((m) => ({ ...m, error: 'Enter an amount greater than zero.' }));
      return;
    }
    if (!fundModal.reason || fundModal.reason.trim().length < 3) {
      setFundModal((m) => ({ ...m, error: 'Enter a reason for this manual credit.' }));
      return;
    }
    setFundModal((m) => ({ ...m, busy: true, error: '' }));
    try {
      const data = await adminFetch(`/api/admin/user/${fundModal.userId}/fund`, {
        method: 'POST',
        body: JSON.stringify({
          asset: fundModal.asset,
          amount: fundModal.amount,
          reason: fundModal.reason.trim(),
          idempotency_key: fundModal.idempotencyKey,
          totp_code: totpCode.trim(),
        }),
      });
      setFundModal({ open: false, userId: null, email: '', asset: 'USDT', amount: '', reason: '', idempotencyKey: '', busy: false, error: '' });
      setTotpCode('');
      showToast(data.message || 'Funds added.');
      fetchUsers();
    } catch (err) {
      setFundModal((m) => ({ ...m, busy: false, error: err.message }));
    }
  };

  const handleWithdrawalAction = async () => {
    if (!confirm) return;
    const { withdrawal, action, input } = confirm;
    if (action === 'approve' && !input.trim()) {
      showToast('Provider transaction ID is required to approve.', 'error');
      return;
    }
    setActingUuid(withdrawal.withdrawal_uuid);
    try {
      const body = action === 'approve'
        ? { provider_txid: input.trim(), totp_code: totpCode.trim() }
        : action === 'reject'
          ? { reason: input.trim(), totp_code: totpCode.trim() }
          : { totp_code: totpCode.trim() };
      const url = `/api/admin/withdrawals/${withdrawal.withdrawal_uuid}/${action}`;
      const data = await adminFetch(
        url,
        { method: 'POST', body: JSON.stringify(body) },
      );
      setConfirm(null);
      setTotpCode('');
      showToast(data.message || `Withdrawal ${action}d.`);
      fetchWithdrawals();
      fetchStats();
    } catch (err) {
      // e.g. 409 already processed by another admin.
      showToast(err.message, 'error');
      setConfirm(null);
      fetchWithdrawals();
      fetchStats();
    } finally {
      setActingUuid(null);
    }
  };

  const pendingWithdrawals = stats?.pending_withdrawals ?? 0;

  return (
    <div className="min-h-screen bg-background text-primary">
      {toast && (
        <div
          className={`fixed top-4 right-4 z-[60] px-4 py-3 rounded-xl shadow-lg font-bold text-sm text-white ${
            toast.kind === 'error' ? 'bg-red-600' : 'bg-emerald-600'
          }`}
          role="status"
        >
          {toast.message}
        </div>
      )}

      <div className="bg-[#03045E] text-white py-12 px-4">
        <div className="container mx-auto max-w-6xl">
          <h1 className="text-3xl font-extrabold tracking-tight mb-2">Platform Admin Dashboard</h1>
          <p className="text-blue-200">Manage users, adjust VIP tiers, settle withdrawals, and oversee platform liquidity.</p>

          <div className="grid grid-cols-3 gap-3 mt-6 max-w-xl">
            {[
              ['Total users', stats?.total_users],
              ['Pending withdrawals', stats?.pending_withdrawals],
              ['Pending KYC', stats?.pending_kyc],
            ].map(([label, value]) => (
              <div key={label} className="bg-blue-800/60 rounded-xl px-4 py-3">
                <div className="text-2xl font-black">{value ?? '—'}</div>
                <div className="text-xs text-blue-200 font-bold uppercase tracking-wide">{label}</div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-3 mt-6">
            <button
              onClick={() => setAdminTab('users')}
              className={`px-5 py-2.5 rounded-lg font-bold text-sm transition ${
                adminTab === 'users' ? 'bg-white text-primary shadow' : 'bg-blue-800/60 text-blue-100 hover:bg-blue-800'
              }`}
            >
              Registered Users ({stats?.total_users ?? usersMeta.count})
            </button>
            <button
              onClick={() => setAdminTab('withdrawals')}
              className={`px-5 py-2.5 rounded-lg font-bold text-sm transition flex items-center space-x-2 ${
                adminTab === 'withdrawals' ? 'bg-white text-primary shadow' : 'bg-blue-800/60 text-blue-100 hover:bg-blue-800'
              }`}
            >
              <span>Withdrawals & Operations</span>
              {pendingWithdrawals > 0 && (
                <span className="bg-amber-400 text-blue-950 px-2 py-0.5 rounded-full text-xs font-black">
                  {pendingWithdrawals}
                </span>
              )}
            </button>
            <button
              onClick={() => setAdminTab('audit')}
              className={`px-5 py-2.5 rounded-lg font-bold text-sm transition ${
                adminTab === 'audit' ? 'bg-white text-primary shadow' : 'bg-blue-800/60 text-blue-100 hover:bg-blue-800'
              }`}
            >
              Audit Log
            </button>
            <button
              onClick={refreshAll}
              className="px-5 py-2.5 rounded-lg font-bold text-sm bg-blue-800/60 text-blue-100 hover:bg-blue-800 transition"
            >
              ↻ Refresh
            </button>
            <label className="flex items-center gap-2 text-sm font-bold text-blue-100">
              Authenticator code (required for money actions)
              <input
                value={totpCode}
                onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                placeholder="6-digit code"
                maxLength={6}
                inputMode="numeric"
                autoComplete="one-time-code"
                aria-label="Authenticator code, required for admin money actions"
                className="bg-[#0077B6] border border-[#00B4D8] rounded-lg px-3 py-2 text-white font-mono placeholder:text-[#CAF0F8] w-36"
              />
            </label>
          </div>
          <p className="text-xs text-[#90E0EF] mt-3">
            Admin two-factor authentication is mandatory: withdrawals, funding, VIP and KYC changes stay blocked until you enrol an authenticator app under Mine, then Security.
          </p>
        </div>
      </div>

      <div className="container mx-auto max-w-6xl px-4 py-8">
        {error && (
          <div className="mb-6 bg-red-50 border border-red-200 text-red-700 rounded-xl px-4 py-3 flex items-center justify-between">
            <span className="font-bold text-sm">{error}</span>
            <button onClick={refreshAll} className="px-3 py-1.5 rounded-lg font-bold text-sm bg-red-100 hover:bg-red-200">
              Retry
            </button>
          </div>
        )}

        {adminTab === 'audit' ? (
          <div className="bg-white rounded-xl shadow-sm border border-blue-100 overflow-hidden">
            <div className="p-4 border-b border-blue-50 bg-blue-50/30 flex flex-wrap gap-3 items-center">
              <h2 className="font-bold text-lg mr-auto">Admin Audit Log ({auditMeta.count})</h2>
              <input
                type="search"
                value={auditTarget}
                onChange={(e) => { setAuditTarget(e.target.value); setAuditPage(1); }}
                placeholder="Target user ID or email…"
                className="border border-gray-300 rounded-lg px-3 py-2 text-sm w-56 focus:ring-secondary focus:border-secondary"
              />
              <select
                value={auditAction}
                onChange={(e) => { setAuditAction(e.target.value); setAuditPage(1); }}
                className="border border-gray-300 rounded-lg px-3 py-2 text-sm bg-white"
                aria-label="Filter by action"
              >
                <option value="">All actions</option>
                {AUDIT_ACTIONS.map((action) => (
                  <option key={action} value={action}>{action}</option>
                ))}
              </select>
              <button
                onClick={fetchAuditLog}
                className="px-4 py-2 bg-blue-50 text-secondary hover:bg-blue-100 font-bold rounded-lg text-sm transition"
              >
                Refresh
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="text-gray-500 text-xs uppercase tracking-wider bg-gray-50/50">
                    <th className="px-4 py-3">Time</th>
                    <th className="px-4 py-3">Admin</th>
                    <th className="px-4 py-3">Action</th>
                    <th className="px-4 py-3">Target</th>
                    <th className="px-4 py-3">Details</th>
                    <th className="px-4 py-3">IP</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-blue-50 text-sm">
                  {auditLoading ? (
                    <SkeletonRows cols={6} />
                  ) : auditEntries.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-4 py-12 text-center text-secondary">
                        No audit entries match this filter.
                      </td>
                    </tr>
                  ) : auditEntries.map((entry) => (
                    <tr key={entry.id} className="hover:bg-blue-50/30">
                      <td className="px-4 py-3 text-xs text-secondary whitespace-nowrap">
                        {entry.timestamp ? new Date(entry.timestamp).toLocaleString() : '—'}
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-bold text-primary">
                          {entry.actor?.email || entry.actor?.username || 'System'}
                        </div>
                        {entry.actor?.account_id && (
                          <div className="text-xs text-gray-400 font-mono">#{entry.actor.account_id}</div>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <span className="px-2 py-1 rounded bg-blue-50 text-secondary text-xs font-bold whitespace-nowrap">
                          {entry.action}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <div className="text-sm font-medium">
                          {entry.metadata?.target_email || entry.target_type}
                        </div>
                        <div className="text-xs text-gray-400 font-mono break-all">
                          {entry.target_account_id ? `#${entry.target_account_id} · ` : ''}{entry.target_identifier}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs text-gray-600 max-w-[320px] break-words">
                        {formatAuditDetails(entry.metadata)}
                      </td>
                      <td className="px-4 py-3 text-xs font-mono text-secondary whitespace-nowrap">
                        {entry.ip_address || '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager
              page={auditMeta.page} pages={auditMeta.pages} count={auditMeta.count}
              onPage={(p) => setAuditPage(Math.min(Math.max(1, p), auditMeta.pages))}
            />
          </div>
        ) : adminTab === 'users' ? (
          <div className="bg-white rounded-xl shadow-sm border border-blue-100 overflow-hidden">
            <div className="p-4 border-b border-blue-50 bg-blue-50/30 flex flex-wrap gap-3 items-center">
              <h2 className="font-bold text-lg mr-auto">
                Registered Users ({usersMeta.count})
              </h2>
              <input
                type="search"
                value={search}
                onChange={(e) => { setSearch(e.target.value); setUsersPage(1); }}
                placeholder="Search email, name, or ID…"
                className="border border-gray-300 rounded-lg px-3 py-2 text-sm w-56 focus:ring-secondary focus:border-secondary"
              />
              <select
                value={kycFilter}
                onChange={(e) => { setKycFilter(e.target.value); setUsersPage(1); }}
                className="border border-gray-300 rounded-lg px-3 py-2 text-sm bg-white"
                aria-label="Filter by KYC status"
              >
                <option value="">All KYC</option>
                <option value="pending">Pending</option>
                <option value="verified">Verified</option>
                <option value="rejected">Rejected</option>
                <option value="unverified">Unverified</option>
              </select>
              <select
                value={sort}
                onChange={(e) => { setSort(e.target.value); setUsersPage(1); }}
                className="border border-gray-300 rounded-lg px-3 py-2 text-sm bg-white"
                aria-label="Sort users"
              >
                <option value="newest">Newest first</option>
                <option value="oldest">Oldest first</option>
              </select>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="text-gray-500 text-xs uppercase tracking-wider bg-gray-50/50">
                    <th className="px-6 py-4 font-semibold">User</th>
                    <th className="px-6 py-4 font-semibold">Email / ID</th>
                    <th className="px-6 py-4 font-semibold">Spot Balances</th>
                    <th className="px-6 py-4 font-semibold">VIP Level</th>
                    <th className="px-6 py-4 font-semibold text-center">KYC Status</th>
                    <th className="px-6 py-4 font-semibold text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-blue-50">
                  {usersLoading ? (
                    <SkeletonRows cols={6} />
                  ) : users.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-6 py-12 text-center text-secondary">
                        No users match{search ? ` “${search}”` : ' this filter'}.
                      </td>
                    </tr>
                  ) : users.map((u) => (
                    <tr key={u.id} className="hover:bg-blue-50/50 transition-colors">
                      <td className="px-6 py-4">
                        <div className="flex items-center">
                          <div className="w-8 h-8 rounded-full bg-accent/20 flex items-center justify-center text-secondary font-bold text-xs mr-3">
                            {u.display_name ? u.display_name.charAt(0).toUpperCase() : 'U'}
                          </div>
                          <div>
                            <div className="font-bold text-primary">{u.display_name || 'Anonymous'}</div>
                            {u.created_at && (
                              <div className="text-xs text-gray-400">
                                Joined {new Date(u.created_at).toLocaleDateString()}
                              </div>
                            )}
                          </div>
                        </div>
                      </td>
                      <td className="px-6 py-4">
                        <div className="text-sm font-medium">{u.email}</div>
                        <div className="text-xs text-gray-400 font-mono">#{u.id}</div>
                      </td>
                      <td className="px-6 py-4 text-sm text-gray-600">
                        {u.balances && u.balances.length > 0 ? u.balances.map((b) => (
                          <div key={b.asset}>{parseFloat(b.available).toFixed(2)} {b.asset}</div>
                        )) : 'No funds'}
                      </td>
                      <td className="px-6 py-4">
                        <select
                          className="bg-gray-50 border border-gray-300 text-sm rounded-lg focus:ring-secondary focus:border-secondary block w-full p-2 disabled:opacity-50"
                          value={u.vip_level}
                          disabled={updatingVipId === u.id}
                          onChange={(e) => handleUpdateVip(u.id, e.target.value)}
                          aria-label={`VIP level for ${u.email}`}
                        >
                          {[0, 1, 2, 3, 4, 5, 6, 7, 8].map((lvl) => (
                            <option key={lvl} value={lvl}>VIP {lvl}</option>
                          ))}
                        </select>
                      </td>
                      <td className="px-6 py-4 text-center">
                        {u.kyc_status === 'pending' ? (
                          <div className="flex flex-col items-center space-y-2">
                            <span className="text-orange-500 font-bold text-xs uppercase bg-orange-100 px-2 py-1 rounded">Pending</span>
                            <button
                              onClick={() => openKycReview(u)}
                              className="bg-[#0077B6] text-white px-3 py-1 rounded font-bold text-xs shadow hover:bg-opacity-90"
                            >
                              Review App
                            </button>
                          </div>
                        ) : (
                          <span className={`font-bold text-xs uppercase px-2 py-1 rounded ${
                            u.kyc_status === 'verified' ? 'text-green-600 bg-green-100' :
                            u.kyc_status === 'rejected' ? 'text-red-600 bg-red-100' : 'text-gray-600 bg-gray-100'
                          }`}>
                            {u.kyc_status || 'unverified'}
                          </span>
                        )}
                      </td>
                      <td className="px-6 py-4 text-right">
                        <button
                          onClick={() => setFundModal({
                            open: true, userId: u.id, email: u.email, asset: 'USDT', amount: '', reason: '',
                            // One key per modal open: a double tap or
                            // retry replays instead of crediting twice.
                            idempotencyKey: crypto.randomUUID ? crypto.randomUUID() : `fund_${Date.now()}_${Math.random().toString(36).substring(2, 9)}`,
                            busy: false, error: '',
                          })}
                          className="bg-[#0077B6] text-white px-3 py-1.5 rounded-md text-sm font-bold shadow-sm hover:bg-opacity-90 transition w-full"
                        >
                          + Fund
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager
              page={usersMeta.page} pages={usersMeta.pages} count={usersMeta.count}
              onPage={(p) => setUsersPage(Math.min(Math.max(1, p), usersMeta.pages))}
            />
          </div>
        ) : (
          <div className="space-y-6">
            <div className="flex flex-col sm:flex-row justify-between sm:items-center gap-4 bg-white p-5 rounded-xl shadow-sm border border-blue-100">
              <div>
                <h2 className="font-bold text-lg text-primary">Withdrawal Requests & Settlements</h2>
                <p className="text-xs text-secondary">Pay the withdrawal externally, then approve manually with the provider transaction ID, or reject and refund.</p>
              </div>
              <div className="flex space-x-3">
                <select
                  value={wdStatus}
                  onChange={(e) => { setWdStatus(e.target.value); setWdPage(1); }}
                  className="border border-gray-300 rounded-lg px-3 py-2.5 text-sm bg-white font-bold"
                  aria-label="Filter withdrawals by status"
                >
                  <option value="pending">Pending</option>
                  <option value="processing">Processing</option>
                  <option value="completed">Completed</option>
                  <option value="failed">Failed</option>
                  <option value="rejected">Rejected</option>
                  <option value="all">All</option>
                </select>
                <button
                  onClick={fetchWithdrawals}
                  className="px-4 py-2.5 bg-blue-50 text-secondary hover:bg-blue-100 font-bold rounded-lg text-sm transition"
                >
                  Refresh
                </button>
              </div>
            </div>

            <div className="bg-white rounded-xl shadow-sm border border-blue-100 overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="text-gray-500 text-xs uppercase tracking-wider bg-gray-50/50">
                      <th className="px-4 py-3">Time</th>
                      <th className="px-4 py-3">User</th>
                      <th className="px-4 py-3">Asset / Amount</th>
                      <th className="px-4 py-3">Network</th>
                      <th className="px-4 py-3">Destination Address</th>
                      <th className="px-4 py-3 text-center">Status</th>
                      <th className="px-4 py-3">Provider TXID</th>
                      <th className="px-4 py-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-blue-50 text-sm">
                    {wdLoading ? (
                      <SkeletonRows cols={8} />
                    ) : withdrawals.length === 0 ? (
                      <tr>
                        <td colSpan={8} className="px-4 py-12 text-center text-secondary">
                          No {wdStatus === 'all' ? '' : `${wdStatus} `}withdrawal requests.
                        </td>
                      </tr>
                    ) : withdrawals.map((w) => (
                      <tr key={w.withdrawal_uuid} className="hover:bg-blue-50/30">
                        <td className="px-4 py-3 text-xs text-secondary whitespace-nowrap">
                          {w.created_at ? new Date(w.created_at).toLocaleString() : '—'}
                        </td>
                        <td className="px-4 py-3">
                          <div className="font-bold text-primary">{w.display_name || 'User'}</div>
                          <div className="text-xs text-secondary">{w.email || `#${w.user_id}`}</div>
                        </td>
                        <td className="px-4 py-3 font-mono font-bold text-primary whitespace-nowrap">
                          {parseFloat(w.amount).toFixed(4)} {w.asset}
                        </td>
                        <td className="px-4 py-3 text-xs">{w.network || w.payout_method || 'crypto'}</td>
                        <td className="px-4 py-3 font-mono text-xs max-w-[140px] truncate" title={w.address || w.account_number || ''}>
                          {w.address || w.account_number || '—'}
                          {w.fiat_currency ? <span className="block text-secondary">{w.fiat_currency}{w.bank_code ? ` · ${w.bank_code}` : ''}</span> : null}
                        </td>
                        <td className="px-4 py-3 text-center">
                          <span className={`px-2.5 py-1 rounded-full text-xs font-bold ${
                            w.status === 'completed' ? 'bg-green-100 text-green-700' :
                            ['rejected', 'failed'].includes(w.status) ? 'bg-red-100 text-red-700' :
                            'bg-amber-100 text-amber-800 animate-pulse'
                          }`}>
                            {w.status.toUpperCase()}
                          </span>
                        </td>
                        <td className="px-4 py-3 font-mono text-xs text-secondary max-w-[140px] truncate" title={w.provider_txid || 'None'}>
                          {w.provider_txid || '—'}
                        </td>
                        <td className="px-4 py-3 text-right space-x-2 whitespace-nowrap">
                          {w.status === 'pending' ? (
                            <>
                              <button
                                onClick={() => setConfirm({ withdrawal: w, action: 'approve', input: '' })}
                                disabled={actingUuid === w.withdrawal_uuid}
                                className="px-3 py-1 bg-green-600 hover:bg-green-700 text-white rounded text-xs font-bold transition shadow-sm disabled:opacity-50"
                              >
                                Approve
                              </button>
                              <button
                                onClick={() => setConfirm({ withdrawal: w, action: 'reject', input: '' })}
                                disabled={actingUuid === w.withdrawal_uuid}
                                className="px-3 py-1 bg-red-100 hover:bg-red-200 text-red-700 rounded text-xs font-bold transition disabled:opacity-50"
                              >
                                Reject & Refund
                              </button>
                            </>
                          ) : w.status === 'processing' ? (
                            <span className="text-xs text-amber-700 italic">Processing</span>
                          ) : (
                            <span className="text-xs text-gray-400 italic">Settled</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager
                page={wdMeta.page} pages={wdMeta.pages} count={wdMeta.count}
                onPage={(p) => setWdPage(Math.min(Math.max(1, p), wdMeta.pages))}
              />
            </div>
          </div>
        )}
      </div>

      {/* Withdrawal confirm dialog */}
      {confirm && (
        <div className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-xl p-6 w-full max-w-md">
            <h3 className="text-xl font-bold mb-2">
              {confirm.action === 'approve' ? 'Approve withdrawal?' : 'Reject & refund withdrawal?'}
            </h3>
            <p className="text-sm text-secondary mb-4">
              {parseFloat(confirm.withdrawal.amount).toFixed(4)} {confirm.withdrawal.asset} to{' '}
              <span className="font-mono break-all">{confirm.withdrawal.address || confirm.withdrawal.account_number}</span>
              {confirm.withdrawal.email ? ` (${confirm.withdrawal.email})` : ''}.{' '}
              {confirm.action === 'reject'
                ? 'Funds will be refunded to the user spot balance. This cannot be undone.'
                : 'This marks the withdrawal completed. Only approve after the external payout has actually been sent. This cannot be undone.'}
            </p>
            <>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              {confirm.action === 'approve' ? 'Provider transaction ID (required)' : 'Rejection reason (optional)'}
            </label>
            <input
              type="text"
              className="w-full border border-gray-300 rounded-md p-2 font-mono text-sm"
              placeholder={confirm.action === 'approve' ? '0x…' : 'Compliance policy check failed'}
              value={confirm.input}
              onChange={(e) => setConfirm({ ...confirm, input: e.target.value })}
              autoFocus
            />
            </>
            <div className="flex space-x-3 mt-6">
              <button
                onClick={() => setConfirm(null)}
                disabled={actingUuid !== null}
                className="flex-1 px-4 py-2 bg-gray-100 text-gray-700 rounded-md font-bold hover:bg-gray-200 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                onClick={handleWithdrawalAction}
                disabled={actingUuid !== null || (confirm.action === 'approve' && !confirm.input.trim())}
                className={`flex-1 px-4 py-2 text-white rounded-md font-bold shadow-lg disabled:opacity-50 ${
                  confirm.action === 'reject' ? 'bg-red-600 hover:bg-red-700' : 'bg-green-600 hover:bg-green-700'
                }`}
              >
                {actingUuid !== null
                  ? 'Working…'
                  : confirm.action === 'approve' ? 'Approve' : 'Reject & Refund'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Fund User Modal */}
      {fundModal.open && (
        <div className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-xl p-6 w-full max-w-md">
            <h3 className="text-xl font-bold mb-1">Manual Deposit</h3>
            <p className="text-sm text-secondary mb-4">Credit spot balance for {fundModal.email}.</p>
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Asset</label>
                <select
                  className="w-full border border-gray-300 rounded-md p-2"
                  value={fundModal.asset}
                  onChange={(e) => setFundModal({ ...fundModal, asset: e.target.value })}
                >
                  {FUND_ASSETS.map((asset) => (
                    <option key={asset} value={asset}>{asset}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Amount</label>
                <input
                  type="number"
                  min="0"
                  step="any"
                  className="w-full border border-gray-300 rounded-md p-2 font-mono"
                  placeholder="1000"
                  value={fundModal.amount}
                  onChange={(e) => setFundModal({ ...fundModal, amount: e.target.value, error: '' })}
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Reason (required, audit logged)</label>
                <input
                  type="text"
                  className="w-full border border-gray-300 rounded-md p-2"
                  placeholder="e.g. Manual deposit validated"
                  value={fundModal.reason}
                  onChange={(e) => setFundModal({ ...fundModal, reason: e.target.value, error: '' })}
                />
              </div>
              {fundModal.error && (
                <p className="text-sm font-bold text-red-600">{fundModal.error}</p>
              )}
            </div>
            <div className="flex space-x-3 mt-6">
              <button
                onClick={() => setFundModal({ ...fundModal, open: false })}
                disabled={fundModal.busy}
                className="flex-1 px-4 py-2 bg-gray-100 text-gray-700 rounded-md font-bold hover:bg-gray-200 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                onClick={handleFundUser}
                disabled={fundModal.busy}
                className="flex-1 px-4 py-2 bg-[#0077B6] text-white rounded-md font-bold hover:bg-opacity-90 shadow-lg disabled:opacity-50"
              >
                {fundModal.busy ? 'Working…' : 'Execute Transfer'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* KYC Review Modal */}
      {kycModal.open && kycModal.user && (
        <div className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center p-4 overflow-y-auto">
          <div className="bg-white rounded-xl shadow-xl w-full max-w-2xl max-h-[90vh] flex flex-col">
            <div className="p-6 border-b border-gray-100 flex justify-between items-center sticky top-0 bg-white rounded-t-xl z-10">
              <h3 className="text-2xl font-bold text-primary">Review KYC Application</h3>
              <button
                onClick={() => setKycModal({ open: false, user: null, application: undefined, busy: false })}
                className="text-gray-400 hover:text-gray-600 text-2xl font-bold"
                aria-label="Close"
              >
                &times;
              </button>
            </div>

            <div className="p-6 overflow-y-auto">
              {kycModal.application === undefined ? (
                <div className="flex items-center justify-center py-12">
                  <div className="w-8 h-8 border-4 border-accent border-t-transparent rounded-full animate-spin" />
                </div>
              ) : !kycModal.application ? (
                <div className="text-orange-500 mb-4 bg-orange-50 p-4 rounded-lg">
                  This user has a pending status but no application data was found (legacy request).
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mb-6">
                  <div>
                    <p className="text-sm text-gray-500 font-bold mb-1">Full Name</p>
                    <p className="font-medium text-lg">{kycModal.application.full_name}</p>
                  </div>
                  <div>
                    <p className="text-sm text-gray-500 font-bold mb-1">Date of Birth</p>
                    <p className="font-medium text-lg">
                      {kycModal.application.date_of_birth
                        ? new Date(kycModal.application.date_of_birth).toLocaleDateString()
                        : '—'}
                    </p>
                  </div>
                  <div className="md:col-span-2">
                    <p className="text-sm text-gray-500 font-bold mb-1">Residential Address</p>
                    <p className="font-medium bg-gray-50 p-3 rounded-lg">{kycModal.application.address}</p>
                  </div>
                  <div className="md:col-span-2">
                    <p className="text-sm text-gray-500 font-bold mb-2">
                      ID Document
                      <span className="bg-blue-100 text-blue-700 px-2 py-0.5 rounded text-xs ml-2 uppercase">
                        {kycModal.application.id_type || 'ID'}
                      </span>
                    </p>
                    <div className="border-2 border-dashed border-gray-200 rounded-xl overflow-hidden bg-gray-50 p-2 flex justify-center">
                      <img
                        src={kycModal.application.id_document_base64}
                        alt="ID Document"
                        className="max-h-[300px] object-contain rounded"
                      />
                    </div>
                  </div>
                </div>
              )}
            </div>

            <div className="p-6 border-t border-gray-100 flex space-x-4 sticky bottom-0 bg-white rounded-b-xl">
              <button
                onClick={() => handleUpdateKyc('rejected')}
                disabled={kycModal.busy}
                className="flex-1 px-4 py-3 bg-red-100 text-red-600 rounded-xl font-bold hover:bg-red-200 transition disabled:opacity-50"
              >
                Reject Application
              </button>
              <button
                onClick={() => handleUpdateKyc('verified')}
                disabled={kycModal.busy}
                className="flex-1 px-4 py-3 bg-green-500 text-white rounded-xl font-bold hover:bg-green-600 transition shadow-lg shadow-green-500/30 disabled:opacity-50"
              >
                {kycModal.busy ? 'Working…' : 'Approve & Verify'}
              </button>
            </div>
          </div>
        </div>
      )}
      <div className="container mx-auto max-w-6xl px-4 pb-12 space-y-6">
        <SecurityVerificationPanel dark />
        <AdminManualDepositsPanel />
      </div>
    </div>
  );
};

export default Admin;

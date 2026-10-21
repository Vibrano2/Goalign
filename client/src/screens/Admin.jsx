import React, { useState, useEffect, useMemo } from 'react';
import useAuthStore from '../store/useAuthStore';
import { useNavigate } from 'react-router-dom';
import { API_BASE_URL } from '../utils/api';
import { 
  Users, 
  ArrowDownToLine, 
  ShieldCheck, 
  ShieldAlert, 
  CheckCircle2, 
  XCircle, 
  Search, 
  Filter, 
  RefreshCw, 
  ExternalLink, 
  DollarSign, 
  Coins, 
  Eye, 
  FileText,
  AlertTriangle,
  Clock,
  ArrowUpRight,
  TrendingUp,
  X
} from 'lucide-react';

const Admin = () => {
  const { user } = useAuthStore();
  const navigate = useNavigate();
  const [adminTab, setAdminTab] = useState('users');
  const [users, setUsers] = useState([]);
  const [withdrawals, setWithdrawals] = useState([]);
  const [loading, setLoading] = useState(true);
  const [syncingDeposits, setSyncingDeposits] = useState(false);
  const [error, setError] = useState('');
  const [searchTerm, setSearchTerm] = useState('');
  const [kycFilter, setKycFilter] = useState('all');

  // Toast feedback state
  const [toast, setToast] = useState(null);
  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  // Funding modal state
  const [fundModal, setFundModal] = useState({ open: false, userId: null, userEmail: '', asset: 'USDT', amount: '' });
  
  // KYC review modal state
  const [kycModal, setKycModal] = useState({ open: false, user: null });

  // Withdrawal action modals
  const [approveModal, setApproveModal] = useState({ open: false, withdrawal: null, txid: '' });
  const [rejectModal, setRejectModal] = useState({ open: false, withdrawal: null, reason: 'Compliance check failed' });

  const fetchWithdrawals = async () => {
    if (!user) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/withdrawals`, {
        headers: { 'x-user-uid': user.uid }
      });
      if (res.ok) {
        const data = await res.json();
        if (data.withdrawals) setWithdrawals(data.withdrawals);
      }
    } catch (err) {
      console.error('Failed to fetch admin withdrawals', err);
    }
  };

  const fetchAdminData = async () => {
    if (!user) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/users`, {
        headers: { 'x-user-uid': user.uid }
      });
      
      if (res.status === 403 || res.status === 401) {
        navigate('/');
        return;
      }

      const data = await res.json();
      if (data.users) {
        setUsers(data.users);
      } else {
        setError('Failed to load users');
      }
    } catch (err) {
      setError('Network error checking admin status');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!user) {
      navigate('/login');
      return;
    }
    fetchAdminData();
    fetchWithdrawals();
  }, [user, navigate]);

  const handleApproveWithdrawalSubmit = async () => {
    if (!approveModal.withdrawal) return;
    const { withdrawal_uuid } = approveModal.withdrawal;
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/withdrawals/${withdrawal_uuid}/approve`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'x-user-uid': user.uid
        },
        body: JSON.stringify({ providerTxid: approveModal.txid.trim() || undefined, dispatchBybit: false })
      });
      const data = await res.json();
      if (res.ok) {
        showToast('Withdrawal approved and dispatched successfully!', 'success');
        setApproveModal({ open: false, withdrawal: null, txid: '' });
        fetchWithdrawals();
      } else {
        showToast(data.error || 'Failed to approve withdrawal', 'error');
      }
    } catch (err) {
      showToast('Network error approving withdrawal', 'error');
    }
  };

  const handleRejectWithdrawalSubmit = async () => {
    if (!rejectModal.withdrawal) return;
    const { withdrawal_uuid } = rejectModal.withdrawal;
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/withdrawals/${withdrawal_uuid}/reject`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'x-user-uid': user.uid
        },
        body: JSON.stringify({ reason: rejectModal.reason })
      });
      const data = await res.json();
      if (res.ok) {
        showToast('Withdrawal rejected and funds refunded to user spot ledger!', 'success');
        setRejectModal({ open: false, withdrawal: null, reason: '' });
        fetchWithdrawals();
        fetchAdminData();
      } else {
        showToast(data.error || 'Failed to reject withdrawal', 'error');
      }
    } catch (err) {
      showToast('Network error rejecting withdrawal', 'error');
    }
  };

  const handleSyncDeposits = async () => {
    setSyncingDeposits(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/deposits/sync`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'x-user-uid': user.uid
        },
        body: JSON.stringify({ coin: 'USDT' })
      });
      const data = await res.json();
      if (res.ok) {
        showToast(`Deposit sync completed: ${data.result?.synced || 0} newly verified deposits.`, 'success');
        fetchAdminData();
      } else {
        showToast(data.error || 'Deposit sync failed', 'error');
      }
    } catch (err) {
      showToast('Network error syncing deposits', 'error');
    }
    setSyncingDeposits(false);
  };

  const handleUpdateVip = async (internalId, newLevel) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/user/${internalId}/vip`, {
        method: 'POST',
        headers: { 
          'Content-Type': 'application/json',
          'x-user-uid': user.uid 
        },
        body: JSON.stringify({ vip_level: parseInt(newLevel) })
      });
      if (res.ok) {
        setUsers(users.map(u => u.id === internalId ? { ...u, vip_level: parseInt(newLevel) } : u));
        showToast(`VIP Tier updated to Level ${newLevel}`, 'success');
      } else {
        showToast('Failed to update VIP tier', 'error');
      }
    } catch (err) {
      showToast('Error updating VIP tier', 'error');
    }
  };

  const handleUpdateKyc = async (internalId, status) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/user/${internalId}/kyc`, {
        method: 'POST',
        headers: { 
          'Content-Type': 'application/json',
          'x-user-uid': user.uid 
        },
        body: JSON.stringify({ kyc_status: status })
      });
      if (res.ok) {
        setUsers(users.map(u => u.id === internalId ? { ...u, kyc_status: status } : u));
        showToast(`KYC status updated to ${status}`, 'success');
      } else {
        showToast('Failed to update KYC status', 'error');
      }
    } catch (err) {
      showToast('Error updating KYC status', 'error');
    } finally {
      if (kycModal.open) {
        setKycModal({ open: false, user: null });
      }
    }
  };

  const handleFundUser = async () => {
    if (!fundModal.amount || parseFloat(fundModal.amount) <= 0) {
      showToast('Please specify a positive funding amount', 'error');
      return;
    }
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/user/${fundModal.userId}/fund`, {
        method: 'POST',
        headers: { 
          'Content-Type': 'application/json',
          'x-user-uid': user.uid 
        },
        body: JSON.stringify({ asset: fundModal.asset, amount: fundModal.amount })
      });
      
      if (res.ok) {
        showToast(`Successfully credited ${fundModal.amount} ${fundModal.asset} to user spot ledger!`, 'success');
        setFundModal({ open: false, userId: null, userEmail: '', asset: 'USDT', amount: '' });
        fetchAdminData();
      } else {
        showToast('Failed to credit funds', 'error');
      }
    } catch (err) {
      showToast('Network error adding funds', 'error');
    }
  };

  // Filtered users calculation
  const filteredUsers = useMemo(() => {
    return users.filter(u => {
      const query = searchTerm.toLowerCase();
      const matchesSearch = 
        (u.email && u.email.toLowerCase().includes(query)) ||
        (u.display_name && u.display_name.toLowerCase().includes(query)) ||
        (u.firebase_uid && u.firebase_uid.toLowerCase().includes(query));
      
      const matchesKyc = kycFilter === 'all' || u.kyc_status === kycFilter;
      return matchesSearch && matchesKyc;
    });
  }, [users, searchTerm, kycFilter]);

  // Aggregate Metrics
  const stats = useMemo(() => {
    const totalUsers = users.length;
    const pendingKyc = users.filter(u => u.kyc_status === 'pending').length;
    const pendingWd = withdrawals.filter(w => w.status === 'pending').length;
    const verifiedTraders = users.filter(u => u.kyc_status === 'verified').length;
    return { totalUsers, pendingKyc, pendingWd, verifiedTraders };
  }, [users, withdrawals]);

  if (loading) {
    return (
      <div className="min-h-screen bg-[#070B19] flex flex-col items-center justify-center text-white">
        <div className="w-12 h-12 border-4 border-[#00B4D8] border-t-transparent rounded-full animate-spin mb-4" />
        <p className="font-semibold text-gray-300">Loading Enterprise Backoffice Console...</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="min-h-screen bg-[#070B19] flex items-center justify-center text-red-400 p-4">
        <div className="bg-[#0D152D] border border-red-500/30 p-6 rounded-2xl max-w-md text-center">
          <AlertTriangle className="w-12 h-12 text-red-500 mx-auto mb-3" />
          <h2 className="text-xl font-bold text-white mb-2">Backoffice Error</h2>
          <p className="text-gray-400 text-sm mb-4">{error}</p>
          <button onClick={() => window.location.reload()} className="px-4 py-2 bg-blue-600 rounded-lg text-white font-bold text-sm">
            Reload Console
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#070B19] text-white">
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
      <div className="border-b border-white/10 bg-gradient-to-b from-[#0D152D] to-[#070B19] py-8 px-4 sm:px-6">
        <div className="container mx-auto max-w-7xl">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div>
              <div className="flex items-center space-x-3 mb-2">
                <span className="px-3 py-1 bg-[#00B4D8]/20 border border-[#00B4D8]/40 text-[#00B4D8] text-xs font-bold uppercase tracking-wider rounded-full">
                  Tier-1 Operations
                </span>
                <span className="text-xs text-emerald-400 flex items-center space-x-1">
                  <span className="w-2 h-2 rounded-full bg-emerald-400 animate-ping"></span>
                  <span>Ledger Engine Active</span>
                </span>
              </div>
              <h1 className="text-3xl font-black tracking-tight text-white">Platform Backoffice Console</h1>
              <p className="text-gray-400 text-sm mt-1">Manage accounts, approve custodial withdrawals, verify KYC credentials, and monitor platform health.</p>
            </div>

            <div className="flex items-center space-x-3">
              <a
                href="http://127.0.0.1:8000/admin/"
                target="_blank"
                rel="noopener noreferrer"
                className="px-4 py-2.5 bg-white/10 hover:bg-white/15 border border-white/10 rounded-xl font-bold text-xs text-white transition flex items-center space-x-2"
              >
                <span>Django Superuser Admin</span>
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
              <button
                onClick={() => {
                  fetchAdminData();
                  fetchWithdrawals();
                  showToast('Console metrics refreshed');
                }}
                className="p-2.5 bg-[#00B4D8] hover:bg-[#0096c7] text-white rounded-xl font-bold transition shadow-lg shadow-blue-500/20"
                title="Refresh Data"
              >
                <RefreshCw className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Quick Metrics Cards */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 mt-8">
            <div className="bg-[#0F1A3A]/80 border border-white/5 p-4 rounded-2xl backdrop-blur-md">
              <div className="flex items-center justify-between text-gray-400 text-xs font-semibold uppercase mb-1">
                <span>Total Traders</span>
                <Users className="w-4 h-4 text-blue-400" />
              </div>
              <div className="text-2xl font-black text-white">{stats.totalUsers}</div>
              <div className="text-xs text-emerald-400 mt-1 flex items-center">
                <TrendingUp className="w-3 h-3 mr-1" />
                <span>100% On-chain Registered</span>
              </div>
            </div>

            <div className="bg-[#0F1A3A]/80 border border-white/5 p-4 rounded-2xl backdrop-blur-md">
              <div className="flex items-center justify-between text-gray-400 text-xs font-semibold uppercase mb-1">
                <span>Pending KYC</span>
                <ShieldAlert className="w-4 h-4 text-amber-400" />
              </div>
              <div className="text-2xl font-black text-amber-300">{stats.pendingKyc}</div>
              <div className="text-xs text-gray-400 mt-1">Requires manual review</div>
            </div>

            <div className="bg-[#0F1A3A]/80 border border-white/5 p-4 rounded-2xl backdrop-blur-md">
              <div className="flex items-center justify-between text-gray-400 text-xs font-semibold uppercase mb-1">
                <span>Pending Withdrawals</span>
                <ArrowDownToLine className="w-4 h-4 text-rose-400" />
              </div>
              <div className="text-2xl font-black text-rose-300">{stats.pendingWd}</div>
              <div className="text-xs text-gray-400 mt-1">Queued for settlement</div>
            </div>

            <div className="bg-[#0F1A3A]/80 border border-white/5 p-4 rounded-2xl backdrop-blur-md">
              <div className="flex items-center justify-between text-gray-400 text-xs font-semibold uppercase mb-1">
                <span>Verified Traders</span>
                <ShieldCheck className="w-4 h-4 text-emerald-400" />
              </div>
              <div className="text-2xl font-black text-emerald-300">{stats.verifiedTraders}</div>
              <div className="text-xs text-gray-400 mt-1">Passed Compliance checks</div>
            </div>
          </div>

          {/* Navigation Tabs */}
          <div className="flex items-center space-x-2 mt-6 border-b border-white/10 pb-1">
            <button
              onClick={() => setAdminTab('users')}
              className={`px-5 py-2.5 rounded-xl font-bold text-sm transition flex items-center space-x-2 ${
                adminTab === 'users' 
                  ? 'bg-[#00B4D8] text-white shadow-lg shadow-blue-500/20' 
                  : 'text-gray-400 hover:text-white hover:bg-white/5'
              }`}
            >
              <Users className="w-4 h-4" />
              <span>Trader Accounts ({users.length})</span>
            </button>
            <button
              onClick={() => setAdminTab('withdrawals')}
              className={`px-5 py-2.5 rounded-xl font-bold text-sm transition flex items-center space-x-2 ${
                adminTab === 'withdrawals' 
                  ? 'bg-[#00B4D8] text-white shadow-lg shadow-blue-500/20' 
                  : 'text-gray-400 hover:text-white hover:bg-white/5'
              }`}
            >
              <ArrowDownToLine className="w-4 h-4" />
              <span>Withdrawals & Operations ({withdrawals.length})</span>
              {stats.pendingWd > 0 && (
                <span className="px-2 py-0.5 rounded-full text-xs font-black bg-rose-500 text-white ml-2">
                  {stats.pendingWd}
                </span>
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Main Content Area */}
      <div className="container mx-auto max-w-7xl px-4 sm:px-6 py-8">
        {adminTab === 'users' ? (
          <div className="space-y-4">
            {/* Filter and Search Bar */}
            <div className="flex flex-col sm:flex-row justify-between items-center gap-3 bg-[#0D152D] p-4 rounded-2xl border border-white/5">
              <div className="relative w-full sm:w-96">
                <Search className="w-4 h-4 text-gray-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  placeholder="Search by email, name, or UID..."
                  value={searchTerm}
                  onChange={e => setSearchTerm(e.target.value)}
                  className="w-full bg-[#070B19] border border-white/10 rounded-xl pl-10 pr-4 py-2 text-sm text-white placeholder-gray-500 focus:outline-none focus:border-[#00B4D8]"
                />
              </div>

              <div className="flex items-center space-x-2 w-full sm:w-auto">
                <Filter className="w-4 h-4 text-gray-400" />
                <select
                  value={kycFilter}
                  onChange={e => setKycFilter(e.target.value)}
                  className="bg-[#070B19] border border-white/10 rounded-xl px-3 py-2 text-sm text-gray-200 focus:outline-none focus:border-[#00B4D8]"
                >
                  <option value="all">All KYC Statuses</option>
                  <option value="pending">Pending Review</option>
                  <option value="verified">Verified</option>
                  <option value="unverified">Unverified</option>
                  <option value="rejected">Rejected</option>
                </select>
              </div>
            </div>

            {/* Users Table */}
            <div className="bg-[#0D152D] rounded-2xl border border-white/5 overflow-hidden shadow-xl">
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="text-gray-400 text-xs uppercase tracking-wider bg-white/5 border-b border-white/10">
                      <th className="px-6 py-4 font-semibold">User</th>
                      <th className="px-6 py-4 font-semibold">Email & UID</th>
                      <th className="px-6 py-4 font-semibold">Spot Balances</th>
                      <th className="px-6 py-4 font-semibold">VIP Level</th>
                      <th className="px-6 py-4 font-semibold text-center">KYC Status</th>
                      <th className="px-6 py-4 font-semibold text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/5 text-sm">
                    {filteredUsers.length === 0 ? (
                      <tr>
                        <td colSpan="6" className="text-center py-12 text-gray-400">
                          No users found matching your search criteria.
                        </td>
                      </tr>
                    ) : (
                      filteredUsers.map((u) => (
                        <tr key={u.id} className="hover:bg-white/[0.02] transition">
                          <td className="px-6 py-4">
                            <div className="flex items-center space-x-3">
                              <div className="w-9 h-9 rounded-full bg-gradient-to-tr from-[#00B4D8] to-[#0077B6] flex items-center justify-center text-white font-bold text-xs shadow">
                                {u.display_name ? u.display_name.charAt(0).toUpperCase() : 'U'}
                              </div>
                              <div>
                                <div className="font-bold text-white flex items-center space-x-2">
                                  <span>{u.display_name || 'Anonymous Trader'}</span>
                                  {u.is_admin && (
                                    <span className="px-2 py-0.5 bg-purple-500/20 text-purple-300 border border-purple-500/30 text-[10px] rounded-full font-bold">
                                      ADMIN
                                    </span>
                                  )}
                                </div>
                                <div className="text-xs text-gray-400">ID #{u.id}</div>
                              </div>
                            </div>
                          </td>
                          <td className="px-6 py-4">
                            <div className="font-medium text-gray-200">{u.email}</div>
                            <div className="text-xs text-gray-400 font-mono">
                              {u.firebase_uid ? `${u.firebase_uid.substring(0, 14)}...` : 'Local Account'}
                            </div>
                          </td>
                          <td className="px-6 py-4">
                            {u.balances && u.balances.length > 0 ? (
                              <div className="flex flex-wrap gap-1.5 max-w-xs">
                                {u.balances.map(b => (
                                  <span key={b.asset} className="px-2 py-0.5 bg-white/5 border border-white/10 rounded-md text-xs font-mono text-gray-300">
                                    <strong className="text-white">{parseFloat(b.available).toFixed(2)}</strong> {b.asset}
                                  </span>
                                ))}
                              </div>
                            ) : (
                              <span className="text-xs text-gray-500 italic">No balance record</span>
                            )}
                          </td>
                          <td className="px-6 py-4">
                            <select
                              value={u.vip_level}
                              onChange={(e) => handleUpdateVip(u.id, e.target.value)}
                              className="bg-[#070B19] border border-white/10 text-xs font-semibold text-gray-200 rounded-lg px-2.5 py-1.5 focus:border-[#00B4D8] focus:outline-none"
                            >
                              {[0, 1, 2, 3, 4, 5].map(lvl => (
                                <option key={lvl} value={lvl}>VIP {lvl}</option>
                              ))}
                            </select>
                          </td>
                          <td className="px-6 py-4 text-center">
                            {u.kyc_status === 'pending' ? (
                              <div className="flex flex-col items-center space-y-1.5">
                                <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-amber-500/20 text-amber-300 border border-amber-500/30 animate-pulse">
                                  Pending Review
                                </span>
                                <button
                                  onClick={() => setKycModal({ open: true, user: u })}
                                  className="text-xs text-[#00B4D8] hover:underline font-bold flex items-center space-x-1"
                                >
                                  <Eye className="w-3 h-3" />
                                  <span>Inspect Docs</span>
                                </button>
                              </div>
                            ) : (
                              <span className={`px-2.5 py-1 rounded-full text-xs font-bold inline-flex items-center space-x-1 ${
                                u.kyc_status === 'verified' ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30' :
                                u.kyc_status === 'rejected' ? 'bg-rose-500/20 text-rose-300 border border-rose-500/30' :
                                'bg-gray-500/20 text-gray-400 border border-gray-500/30'
                              }`}>
                                {u.kyc_status === 'verified' && <CheckCircle2 className="w-3 h-3" />}
                                {u.kyc_status === 'rejected' && <XCircle className="w-3 h-3" />}
                                <span>{(u.kyc_status || 'unverified').toUpperCase()}</span>
                              </span>
                            )}
                          </td>
                          <td className="px-6 py-4 text-right">
                            <button
                              onClick={() => setFundModal({ open: true, userId: u.id, userEmail: u.email, asset: 'USDT', amount: '' })}
                              className="px-3 py-1.5 bg-[#00B4D8]/20 hover:bg-[#00B4D8]/30 border border-[#00B4D8]/40 text-[#00B4D8] text-xs font-bold rounded-lg transition inline-flex items-center space-x-1"
                            >
                              <DollarSign className="w-3 h-3" />
                              <span>Credit Ledger</span>
                            </button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        ) : (
          /* Withdrawals Tab */
          <div className="space-y-4">
            <div className="flex flex-col sm:flex-row justify-between sm:items-center gap-4 bg-[#0D152D] p-5 rounded-2xl border border-white/5">
              <div>
                <h2 className="font-bold text-lg text-white">Custodial Withdrawals & Settlements</h2>
                <p className="text-xs text-gray-400">Review pending withdrawals, broadcast TXID hashes, or reject and refund into user balance.</p>
              </div>
              <div className="flex space-x-3">
                <button
                  onClick={handleSyncDeposits}
                  disabled={syncingDeposits}
                  className="px-4 py-2.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold rounded-xl text-xs transition disabled:opacity-50 flex items-center space-x-2 shadow-lg shadow-emerald-500/20"
                >
                  <Coins className="w-4 h-4" />
                  <span>{syncingDeposits ? 'Syncing...' : 'Sync Provider Deposits'}</span>
                </button>
                <button
                  onClick={fetchWithdrawals}
                  className="px-4 py-2.5 bg-white/10 hover:bg-white/15 text-white font-bold rounded-xl text-xs transition"
                >
                  Refresh Table
                </button>
              </div>
            </div>

            <div className="bg-[#0D152D] rounded-2xl border border-white/5 overflow-hidden shadow-xl">
              {withdrawals.length === 0 ? (
                <div className="p-12 text-center text-gray-400">No withdrawal records found.</div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse text-sm">
                    <thead>
                      <tr className="text-gray-400 text-xs uppercase tracking-wider bg-white/5 border-b border-white/10">
                        <th className="px-5 py-3.5">Time</th>
                        <th className="px-5 py-3.5">User</th>
                        <th className="px-5 py-3.5">Asset & Amount</th>
                        <th className="px-5 py-3.5">Network</th>
                        <th className="px-5 py-3.5">Destination Address</th>
                        <th className="px-5 py-3.5 text-center">Status</th>
                        <th className="px-5 py-3.5">Provider TXID</th>
                        <th className="px-5 py-3.5 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/5">
                      {withdrawals.map((w) => (
                        <tr key={w.withdrawal_uuid} className="hover:bg-white/[0.02] transition">
                          <td className="px-5 py-3.5 text-xs text-gray-400 whitespace-nowrap">
                            {w.created_at ? new Date(w.created_at).toLocaleString() : 'N/A'}
                          </td>
                          <td className="px-5 py-3.5">
                            <div className="font-bold text-white">{w.display_name || 'User'}</div>
                            <div className="text-xs text-gray-400">{w.email}</div>
                          </td>
                          <td className="px-5 py-3.5 font-mono font-bold text-white whitespace-nowrap">
                            {parseFloat(w.amount).toFixed(4)} <span className="text-[#00B4D8]">{w.asset}</span>
                          </td>
                          <td className="px-5 py-3.5 text-xs">
                            <span className="px-2 py-0.5 rounded bg-white/5 border border-white/10 font-mono">
                              {w.network || 'TRC20'}
                            </span>
                          </td>
                          <td className="px-5 py-3.5 font-mono text-xs text-gray-300 max-w-[140px] truncate" title={w.address}>
                            {w.address}
                          </td>
                          <td className="px-5 py-3.5 text-center">
                            <span className={`px-2.5 py-1 rounded-full text-xs font-bold inline-flex items-center space-x-1 ${
                              w.status === 'completed' ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30' :
                              w.status === 'rejected' ? 'bg-rose-500/20 text-rose-300 border border-rose-500/30' :
                              'bg-amber-500/20 text-amber-300 border border-amber-500/30 animate-pulse'
                            }`}>
                              <span>{w.status.toUpperCase()}</span>
                            </span>
                          </td>
                          <td className="px-5 py-3.5 font-mono text-xs text-gray-400 max-w-[140px] truncate" title={w.provider_txid || ''}>
                            {w.provider_txid || '—'}
                          </td>
                          <td className="px-5 py-3.5 text-right whitespace-nowrap">
                            {w.status === 'pending' ? (
                              <div className="inline-flex space-x-2">
                                <button
                                  onClick={() => setApproveModal({ open: true, withdrawal: w, txid: '' })}
                                  className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white rounded-lg text-xs font-bold transition shadow-sm"
                                >
                                  Approve
                                </button>
                                <button
                                  onClick={() => setRejectModal({ open: true, withdrawal: w, reason: 'Compliance review failed' })}
                                  className="px-3 py-1.5 bg-rose-600/20 hover:bg-rose-600/30 text-rose-300 border border-rose-500/30 rounded-lg text-xs font-bold transition"
                                >
                                  Reject & Refund
                                </button>
                              </div>
                            ) : (
                              <span className="text-xs text-gray-500 italic">Settled</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Approve Withdrawal Modal */}
      {approveModal.open && approveModal.withdrawal && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-[#0D152D] border border-white/10 rounded-2xl shadow-2xl p-6 w-full max-w-md">
            <h3 className="text-xl font-bold text-white mb-2">Approve Withdrawal Settlement</h3>
            <p className="text-sm text-gray-400 mb-4">
              Broadcasting settlement for <strong className="text-white">{approveModal.withdrawal.amount} {approveModal.withdrawal.asset}</strong> to {approveModal.withdrawal.address}.
            </p>
            <div className="space-y-3 mb-6">
              <label className="block text-xs font-bold text-gray-300 uppercase">Provider / Chain TXID (Optional)</label>
              <input
                type="text"
                placeholder="Leave blank to auto-generate standard cryptographic hash"
                value={approveModal.txid}
                onChange={e => setApproveModal({ ...approveModal, txid: e.target.value })}
                className="w-full bg-[#070B19] border border-white/10 rounded-xl p-3 text-sm font-mono text-white placeholder-gray-600 focus:outline-none focus:border-[#00B4D8]"
              />
            </div>
            <div className="flex space-x-3">
              <button
                onClick={() => setApproveModal({ open: false, withdrawal: null, txid: '' })}
                className="flex-1 px-4 py-2.5 bg-white/5 hover:bg-white/10 text-gray-300 rounded-xl font-bold text-sm"
              >
                Cancel
              </button>
              <button
                onClick={handleApproveWithdrawalSubmit}
                className="flex-1 px-4 py-2.5 bg-emerald-600 hover:bg-emerald-500 text-white rounded-xl font-bold text-sm shadow-lg shadow-emerald-500/20"
              >
                Confirm Approval
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Reject Withdrawal Modal */}
      {rejectModal.open && rejectModal.withdrawal && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-[#0D152D] border border-white/10 rounded-2xl shadow-2xl p-6 w-full max-w-md">
            <h3 className="text-xl font-bold text-white mb-2">Reject Withdrawal & Refund</h3>
            <p className="text-sm text-gray-400 mb-4">
              This will mark the withdrawal as rejected and atomically credit back <strong className="text-white">{rejectModal.withdrawal.amount} {rejectModal.withdrawal.asset}</strong> to the user's spot balance via the double-entry ledger.
            </p>
            <div className="space-y-3 mb-6">
              <label className="block text-xs font-bold text-gray-300 uppercase">Audit Rejection Reason</label>
              <input
                type="text"
                placeholder="Compliance AML / Address mismatch"
                value={rejectModal.reason}
                onChange={e => setRejectModal({ ...rejectModal, reason: e.target.value })}
                className="w-full bg-[#070B19] border border-white/10 rounded-xl p-3 text-sm text-white focus:outline-none focus:border-red-500"
              />
            </div>
            <div className="flex space-x-3">
              <button
                onClick={() => setRejectModal({ open: false, withdrawal: null, reason: '' })}
                className="flex-1 px-4 py-2.5 bg-white/5 hover:bg-white/10 text-gray-300 rounded-xl font-bold text-sm"
              >
                Cancel
              </button>
              <button
                onClick={handleRejectWithdrawalSubmit}
                className="flex-1 px-4 py-2.5 bg-rose-600 hover:bg-rose-500 text-white rounded-xl font-bold text-sm shadow-lg shadow-rose-500/20"
              >
                Reject & Refund
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Credit / Fund User Modal */}
      {fundModal.open && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-[#0D152D] border border-white/10 rounded-2xl shadow-2xl p-6 w-full max-w-md">
            <div className="flex justify-between items-center mb-4">
              <h3 className="text-xl font-bold text-white">Manual Ledger Credit</h3>
              <button onClick={() => setFundModal({ ...fundModal, open: false })} className="text-gray-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>
            <p className="text-xs text-gray-400 mb-4">
              Directly credit liquidity to <span className="text-white font-semibold">{fundModal.userEmail}</span>. Recorded in audit ledger under ADMIN_MANUAL_CREDIT.
            </p>
            <div className="space-y-4">
              <div>
                <label className="block text-xs font-semibold uppercase text-gray-400 mb-1">Asset</label>
                <select 
                  className="w-full bg-[#070B19] border border-white/10 rounded-xl p-2.5 text-sm text-white focus:border-[#00B4D8] focus:outline-none"
                  value={fundModal.asset}
                  onChange={e => setFundModal({ ...fundModal, asset: e.target.value })}
                >
                  <option value="USDT">USDT (Tether USD)</option>
                  <option value="BTC">BTC (Bitcoin)</option>
                  <option value="ETH">ETH (Ethereum)</option>
                  <option value="SOL">SOL (Solana)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold uppercase text-gray-400 mb-1">Amount</label>
                <input 
                  type="number" 
                  step="any"
                  className="w-full bg-[#070B19] border border-white/10 rounded-xl p-2.5 text-sm font-mono text-white placeholder-gray-600 focus:border-[#00B4D8] focus:outline-none"
                  placeholder="1000"
                  value={fundModal.amount}
                  onChange={e => setFundModal({ ...fundModal, amount: e.target.value })}
                />
              </div>
            </div>
            <div className="flex space-x-3 mt-6">
              <button 
                onClick={() => setFundModal({ ...fundModal, open: false })}
                className="flex-1 px-4 py-2.5 bg-white/5 hover:bg-white/10 text-gray-300 rounded-xl font-bold text-sm"
              >
                Cancel
              </button>
              <button 
                onClick={handleFundUser}
                className="flex-1 px-4 py-2.5 bg-[#00B4D8] hover:bg-[#0096c7] text-white rounded-xl font-bold text-sm shadow-lg shadow-blue-500/20"
              >
                Execute Credit
              </button>
            </div>
          </div>
        </div>
      )}

      {/* KYC Review Modal */}
      {kycModal.open && kycModal.user && (
        <div className="fixed inset-0 bg-black/80 backdrop-blur-md z-50 flex items-center justify-center p-4 overflow-y-auto">
          <div className="bg-[#0D152D] border border-white/10 rounded-2xl shadow-2xl w-full max-w-2xl max-h-[90vh] flex flex-col">
            <div className="p-6 border-b border-white/10 flex justify-between items-center bg-[#0D152D] rounded-t-2xl">
              <div>
                <h3 className="text-xl font-bold text-white">Review KYC Compliance Application</h3>
                <p className="text-xs text-gray-400 mt-0.5">Trader: {kycModal.user.email} (ID #{kycModal.user.id})</p>
              </div>
              <button onClick={() => setKycModal({ open: false, user: null })} className="text-gray-400 hover:text-white">
                <X className="w-6 h-6" />
              </button>
            </div>
            
            <div className="p-6 overflow-y-auto space-y-6">
              {!kycModal.user.kyc_application ? (
                <div className="bg-amber-500/10 border border-amber-500/30 p-4 rounded-xl text-amber-200 text-sm">
                  This user has a pending verification status flag but has not yet uploaded identity documents.
                </div>
              ) : (
                <>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div className="bg-white/5 p-4 rounded-xl border border-white/5">
                      <span className="text-xs text-gray-400 uppercase font-semibold">Legal Full Name</span>
                      <p className="text-white font-bold text-base mt-1">{kycModal.user.kyc_application.full_name || 'N/A'}</p>
                    </div>
                    <div className="bg-white/5 p-4 rounded-xl border border-white/5">
                      <span className="text-xs text-gray-400 uppercase font-semibold">Date of Birth</span>
                      <p className="text-white font-bold text-base mt-1">{kycModal.user.kyc_application.date_of_birth || 'N/A'}</p>
                    </div>
                    <div className="sm:col-span-2 bg-white/5 p-4 rounded-xl border border-white/5">
                      <span className="text-xs text-gray-400 uppercase font-semibold">Residential Address</span>
                      <p className="text-white font-medium text-sm mt-1">{kycModal.user.kyc_application.address || 'N/A'}</p>
                    </div>
                  </div>

                  <div>
                    <span className="text-xs text-gray-400 uppercase font-semibold mb-2 block">
                      Uploaded Identity Document ({kycModal.user.kyc_application.id_type || 'ID Document'})
                    </span>
                    <div className="border border-white/10 rounded-xl bg-black/40 p-4 flex justify-center items-center overflow-hidden min-h-[220px]">
                      {kycModal.user.kyc_application.id_document_base64 && kycModal.user.kyc_application.id_document_base64.startsWith('data:') ? (
                        <img 
                          src={kycModal.user.kyc_application.id_document_base64} 
                          alt="ID Document" 
                          className="max-h-[350px] object-contain rounded-lg shadow-lg"
                        />
                      ) : (
                        <div className="text-gray-400 text-xs font-mono text-center">
                          <FileText className="w-8 h-8 text-gray-500 mx-auto mb-2" />
                          <span>{kycModal.user.kyc_application.id_document_base64 || 'Document Placeholder / Secure Vault'}</span>
                        </div>
                      )}
                    </div>
                  </div>
                </>
              )}
            </div>

            <div className="p-6 border-t border-white/10 flex space-x-3 bg-[#0D152D] rounded-b-2xl">
              <button 
                onClick={() => handleUpdateKyc(kycModal.user.id, 'rejected')}
                className="flex-1 px-4 py-3 bg-rose-600/20 hover:bg-rose-600/30 text-rose-300 border border-rose-500/30 rounded-xl font-bold text-sm transition"
              >
                Reject Application
              </button>
              <button 
                onClick={() => handleUpdateKyc(kycModal.user.id, 'verified')}
                className="flex-1 px-4 py-3 bg-emerald-600 hover:bg-emerald-500 text-white rounded-xl font-bold text-sm transition shadow-lg shadow-emerald-500/20"
              >
                Approve & Grant Verified Status
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default Admin;

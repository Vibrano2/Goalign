import React, { useEffect, useState } from 'react';
import { API_BASE_URL } from '../utils/api';
import { getAccessToken } from '../utils/authTokens.js';
import useAuthStore from '../store/useAuthStore';

const ASSET_DEFAULT_NETWORK = {
  BTC: 'BTC',
  ETH: 'ERC20',
  SOL: 'SOL',
  XRP: 'XRP',
  USDC: 'ERC20',
  USDT: 'TRC20',
  PYUSD: 'ERC20',
  DOGE: 'DOGE',
  LINK: 'ERC20',
  ADA: 'ADA',
  LTC: 'LTC',
  SHIB: 'ERC20',
  TRX: 'TRC20',
  BNB: 'BEP20',
};

export default function AdminManualDepositsPanel() {
  const { user } = useAuthStore();
  const [deposits, setDeposits] = useState([]);
  const [loading, setLoading] = useState(false);
  const [statusFilter, setStatusFilter] = useState('pending');
  const [actingId, setActingId] = useState(null);
  const [feedback, setFeedback] = useState('');
  const [addresses, setAddresses] = useState([]);
  const [addrAsset, setAddrAsset] = useState('USDT');
  const [addrNetwork, setAddrNetwork] = useState('TRC20');
  const [addrValue, setAddrValue] = useState('');
  const [addrConfirm, setAddrConfirm] = useState('');
  const [addrNote, setAddrNote] = useState('');
  const [totpCode, setTotpCode] = useState('');

  const loadAddresses = async () => {
    const token = getAccessToken();
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/deposit-addresses`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) return;
      const data = await res.json();
      setAddresses(data.addresses || []);
    } catch (err) {
      console.error('Failed to load deposit addresses:', err);
    }
  };

  const handleSaveAddress = async (e) => {
    e.preventDefault();
    if (!addrValue.trim()) return;
    setFeedback('');
    const token = getAccessToken();
    const res = await fetch(`${API_BASE_URL}/api/admin/deposit-addresses`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({
        asset: addrAsset,
        network: addrNetwork,
        address: addrValue.trim(),
        confirm_address: addrConfirm.trim(),
        note: addrNote.trim(),
        totp_code: totpCode.trim() || undefined,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      setFeedback(data.error || 'Failed to save address.');
    } else {
      setFeedback(`Saved ${addrAsset} (${addrNetwork}) address.`);
      setAddrValue('');
      setAddrConfirm('');
      setAddrNote('');
      loadAddresses();
    }
  };

  const handleToggleAddress = async (addr) => {
    const action = addr.is_active ? 'deactivate' : 'reactivate';
    if (!window.confirm(`${action === 'deactivate' ? 'Deactivate' : 'Reactivate'} ${addr.asset} (${addr.network}) deposit address?`)) return;
    setFeedback('');
    const token = getAccessToken();
    const res = await fetch(
      `${API_BASE_URL}/api/admin/deposit-addresses/${addr.id}/${action}`,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ totp_code: totpCode.trim() || undefined }),
      }
    );
    const data = await res.json();
    if (!res.ok) {
      setFeedback(data.error || `Failed to ${action} address.`);
    } else {
      setFeedback(data.message || `Address ${action}d.`);
      loadAddresses();
    }
  };

  const loadDeposits = async () => {
    const token = getAccessToken();
    if (!token) return;
    setLoading(true);
    try {
      const q = statusFilter ? `?status=${statusFilter}` : '';
      const res = await fetch(`${API_BASE_URL}/api/admin/deposits/manual${q}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) return;
      const data = await res.json();
      setDeposits(data.deposits || []);
    } catch (err) {
      console.error('Failed to load admin manual deposits:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDeposits();
    loadAddresses();
  }, [user?.uid, statusFilter]);

  const handleAction = async (deposit, action) => {
    const id = deposit.id;
    const needsAdminTxid = action === 'approve'
      && ['admin_review', 'failed'].includes(deposit.verification_status);
    let body = { totp_code: totpCode.trim() || undefined };
    if (action === 'reject') {
      const note = window.prompt('Reason for rejection:');
      if (note === null) return;
      body = { ...body, admin_note: note };
    } else if (needsAdminTxid) {
      // Admin validation: enter what actually arrived + the real
      // txid. The server verifies it paid the deposit address and
      // credits the on-chain amount; typing alone never credits.
      const actual = window.prompt(
        `Actual amount received in wallet (${deposit.asset})? User claimed ${deposit.amount}.`);
      if (actual === null || !actual.trim()) return;
      const txid = window.prompt(
        'Real transaction ID from wallet/explorer (must have paid the deposit address):',
        deposit.tx_reference || '');
      if (txid === null || !txid.trim()) return;
      body = {
        ...body,
        verified_amount: actual.trim(),
        tx_reference: txid.replace(/\s+/g, ''),
      };
    } else {
      const note = window.prompt('Re-verify this deposit on-chain? Optional note:');
      if (note === null) return;
      body = { ...body, admin_note: note };
    }
    setActingId(id);
    setFeedback('');
    try {
      const res = await fetch(
        `${API_BASE_URL}/api/admin/deposits/manual/${id}/${action}`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${getAccessToken()}`,
          },
          body: JSON.stringify(body),
        }
      );
      const data = await res.json();
      if (!res.ok) {
        setFeedback(data.error || `Failed to ${action} deposit.`);
      } else {
        setFeedback(data.message || `Deposit ${action}d.`);
        loadDeposits();
      }
    } catch (err) {
      setFeedback('Network error.');
    } finally {
      setActingId(null);
    }
  };

  return (
    <div className="bg-[#0D152D] border border-slate-800 rounded-2xl p-6 text-white mt-6">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div>
          <h3 className="text-lg font-bold">Deposit Verification</h3>
          <p className="text-xs text-slate-400">
            Admin validates shared-address deposits before they show in user balances: check the wallet, then Approve with the actual amount received and the real transaction ID. The server verifies that transaction paid the deposit address and credits the on-chain amount at 3 confirmations — typing alone never credits.
          </p>
        </div>
        <div className="flex gap-2 text-xs">
          {['pending', 'approved', 'rejected', ''].map((st) => (
            <button
              key={st || 'all'}
              onClick={() => setStatusFilter(st)}
              className={`px-3 py-1.5 rounded-lg font-semibold border transition ${
                statusFilter === st
                  ? 'bg-[#00B4D8]/20 text-[#00B4D8] border-[#00B4D8]/40'
                  : 'bg-[#131E3D] text-slate-300 border-slate-700 hover:text-white'
              }`}
            >
              {st ? st.charAt(0).toUpperCase() + st.slice(1) : 'All'}
            </button>
          ))}
        </div>
      </div>

      <form onSubmit={handleSaveAddress} className="mb-6 p-4 rounded-xl bg-[#131E3D] border border-slate-700/60 grid grid-cols-1 md:grid-cols-4 gap-2 text-xs">
        <select
          value={addrAsset}
          onChange={(e) => {
            const nextAsset = e.target.value;
            setAddrAsset(nextAsset);
            if (ASSET_DEFAULT_NETWORK[nextAsset]) {
              setAddrNetwork(ASSET_DEFAULT_NETWORK[nextAsset]);
            }
          }}
          className="bg-[#0D152D] border border-slate-700 rounded-lg px-2 py-2 text-white"
        >
          {['BTC', 'ETH', 'SOL', 'XRP', 'USDC', 'USDT', 'PYUSD', 'DOGE', 'LINK', 'ADA', 'LTC', 'SHIB'].map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>
        <select value={addrNetwork} onChange={(e) => setAddrNetwork(e.target.value)} className="bg-[#0D152D] border border-slate-700 rounded-lg px-2 py-2 text-white">
          {['BTC', 'ERC20', 'SOL', 'XRP', 'TRC20', 'BEP20', 'DOGE', 'ADA', 'LTC'].map((n) => (
            <option key={n} value={n}>{n}</option>
          ))}
        </select>
        <input value={addrValue} onChange={(e) => setAddrValue(e.target.value)} placeholder="Wallet address" className="bg-[#0D152D] border border-slate-700 rounded-lg px-3 py-2 text-white" />
        <input value={addrConfirm} onChange={(e) => setAddrConfirm(e.target.value)} placeholder="Re-enter address to confirm" className="bg-[#0D152D] border border-slate-700 rounded-lg px-3 py-2 text-white" />
        <input value={totpCode} onChange={(e) => setTotpCode(e.target.value)} placeholder="Authenticator code (if 2FA enabled)" maxLength={6} inputMode="numeric" autoComplete="one-time-code" className="bg-[#0D152D] border border-slate-700 rounded-lg px-3 py-2 text-white font-mono" />
        <button type="submit" className="bg-[#00B4D8] text-slate-950 font-bold rounded-lg px-4 py-2 hover:opacity-90">
          Save Address ({addresses.length})
        </button>
      </form>

      {addresses.length > 0 && (
        <div className="mb-6 space-y-1 text-xs">
          {addresses.map((a) => (
            <div key={a.id} className="flex flex-wrap items-center gap-2 bg-[#131E3D] border border-slate-700/60 rounded-lg px-3 py-2">
              <span className="font-mono font-bold">{a.asset} / {a.network}</span>
              <span className="font-mono text-slate-300 break-all flex-1">{a.address}</span>
              <span className={a.is_active ? 'text-emerald-300 font-bold' : 'text-red-300 font-bold'}>
                {a.is_active ? 'ACTIVE' : 'INACTIVE'}
              </span>
              <button
                type="button"
                onClick={() => handleToggleAddress(a)}
                className="px-2 py-1 rounded bg-slate-700 text-white font-semibold hover:bg-slate-600"
              >
                {a.is_active ? 'Deactivate' : 'Reactivate'}
              </button>
            </div>
          ))}
        </div>
      )}

      {feedback && (
        <div className="mb-3 text-xs font-medium text-emerald-300 bg-emerald-500/10 border border-emerald-500/30 rounded-lg px-3 py-2">
          {feedback}
        </div>
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-800 text-slate-400 uppercase">
              <th className="py-2 pr-3">User</th>
              <th className="py-2 pr-3">Asset / Net</th>
              <th className="py-2 pr-3">Amount</th>
              <th className="py-2 pr-3">Tx / Reference / Proof</th>
              <th className="py-2 pr-3">Status</th>
              <th className="py-2 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60">
            {loading ? (
              <tr>
                <td colSpan="6" className="py-6 text-center text-slate-400">Loading...</td>
              </tr>
            ) : deposits.length === 0 ? (
              <tr>
                <td colSpan="6" className="py-6 text-center text-slate-400">No deposits found.</td>
              </tr>
            ) : (
              deposits.map((d) => (
                <tr key={d.id}>
                  <td className="py-3 pr-3">
                    <div className="font-semibold">{d.user_name || 'User'}</div>
                    <div className="text-slate-400">{d.user_email}</div>
                  </td>
                  <td className="py-3 pr-3 font-mono">
                    {d.asset} / {d.network}
                  </td>
                  <td className="py-3 pr-3 font-mono font-bold">
                    {d.amount}
                    {d.onchain_amount && (
                      <div className="text-emerald-300 font-normal">on-chain: {d.onchain_amount}</div>
                    )}
                    <div className="text-slate-400 font-normal">
                      {d.verification_status} · {d.confirmations ?? 0}/{d.required_confirmations ?? 3} conf
                    </div>
                  </td>
                  <td className="py-3 pr-3 text-slate-300 max-w-[320px]">
                    <div className="font-mono break-all">{d.tx_reference}</div>
                    {d.explorer_url && (
                      <a href={d.explorer_url} target="_blank" rel="noreferrer" className="text-[#00B4D8] underline">
                        View on explorer
                      </a>
                    )}
                    {d.destination_address && (
                      <div className="font-mono text-slate-400 break-all">to: {d.destination_address}</div>
                    )}
                    {d.proof_note && (
                      <div className="text-slate-400 whitespace-pre-wrap">Reference: {d.proof_note}</div>
                    )}
                    {d.created_at && (
                      <div className="text-slate-500">{new Date(d.created_at).toLocaleString()}</div>
                    )}
                    {d.verification_reason && (
                      <div className="text-amber-300 whitespace-pre-wrap">{d.verification_reason}</div>
                    )}
                  </td>
                  <td className="py-3 pr-3 uppercase font-bold">{d.verification_status === 'admin_review' ? 'pending admin review' : d.status}</td>
                  <td className="py-3 text-right space-x-2 whitespace-nowrap">
                    {d.status === 'pending' && (
                      <>
                        <button
                          disabled={actingId === d.id}
                          onClick={() => handleAction(d, 'approve')}
                          className="px-3 py-1 rounded bg-emerald-500 text-slate-950 font-bold hover:bg-emerald-400 disabled:opacity-50"
                        >
                          {['admin_review', 'failed'].includes(d.verification_status) ? 'Approve' : 'Re-verify'}
                        </button>
                        <button
                          disabled={actingId === d.id}
                          onClick={() => handleAction(d, 'reject')}
                          className="px-3 py-1 rounded bg-red-500/20 text-red-300 border border-red-500/40 font-bold hover:bg-red-500/30 disabled:opacity-50"
                        >
                          Reject
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

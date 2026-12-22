import React, { useEffect, useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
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

export default function ManualDepositPanel({ initialAsset } = {}) {
  const { user } = useAuthStore();
  const [channels, setChannels] = useState([]);
  const [deposits, setDeposits] = useState([]);
  const preselected =
    initialAsset && ASSET_DEFAULT_NETWORK[initialAsset] ? initialAsset : 'BTC';
  const [asset, setAsset] = useState(preselected);
  const [network, setNetwork] = useState(ASSET_DEFAULT_NETWORK[preselected]);

  // Coin tapped in the wallet list preselects the deposit asset.
  useEffect(() => {
    if (initialAsset && ASSET_DEFAULT_NETWORK[initialAsset]) {
      setAsset(initialAsset);
      setNetwork(ASSET_DEFAULT_NETWORK[initialAsset]);
    }
  }, [initialAsset]);
  const [amount, setAmount] = useState('');
  const [txReference, setTxReference] = useState('');
  const [proofNote, setProofNote] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);

  const handleCopyAddress = async (addr) => {
    try {
      await navigator.clipboard.writeText(addr);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError('Could not copy address. Please select and copy it manually.');
    }
  };

  const loadManualDeposits = async () => {
    const token = getAccessToken();
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/wallet/deposit/manual`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        setError(errData.detail || errData.error || 'Could not load deposit addresses.');
        return;
      }
      const data = await res.json();
      setChannels(data.channels || []);
      setDeposits(data.deposits || []);
    } catch (err) {
      console.error('Failed to load manual deposits:', err);
    }
  };

  useEffect(() => {
    loadManualDeposits();
  }, [user?.uid]);

  const activeChannel = channels.find(
    (c) => c.asset === asset && c.network === network
  );

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setMessage('');
    if (!amount || Number(amount) <= 0) {
      setError('Enter a valid deposit amount.');
      return;
    }
    if (!txReference.trim()) {
      setError('Enter your transaction hash or payment reference.');
      return;
    }
    setSubmitting(true);
    try {
      const token = getAccessToken();
      const res = await fetch(`${API_BASE_URL}/api/wallet/deposit/manual`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          asset,
          network,
          amount,
          tx_reference: txReference.trim(),
          proof_note: proofNote.trim(),
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.error || 'Could not submit deposit.');
      } else {
        const dep = data.deposit || {};
        if (dep.credited) {
          setMessage(`Deposit verified on-chain and credited: ${dep.verified_amount} ${dep.asset}.`);
        } else if (dep.verification_status === 'failed') {
          setError(`Deposit could not be verified: ${dep.verification_reason || 'transaction does not pay your address.'}`);
        } else {
          setMessage(`Deposit pending on-chain verification (${dep.confirmations ?? 0}/${dep.required_confirmations ?? 3} confirmations). It credits automatically once confirmed.`);
        }
        setAmount('');
        setTxReference('');
        setProofNote('');
        loadManualDeposits();
      }
    } catch (err) {
      setError('Network error submitting deposit.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mt-8 bg-white rounded-xl shadow-sm border border-blue-100 p-6">
      <h3 className="text-lg font-bold text-primary mb-1">
        Deposit Crypto
      </h3>
      <p className="text-xs text-secondary mb-4">
        Send funds to your unique deposit address below, then submit your transaction hash. Deposits credit automatically after on-chain verification (3 confirmations) for the amount actually received.
      </p>

      {activeChannel ? (
        <div className="mb-4 p-4 rounded-lg bg-blue-50 border border-blue-100 text-xs flex flex-col sm:flex-row items-center gap-4">
          <div className="shrink-0 bg-white p-2 rounded-lg border border-blue-100">
            <QRCodeSVG value={activeChannel.address} size={112} level="M" />
          </div>
          <div className="flex-1 w-full">
            <div className="font-semibold text-primary">{activeChannel.label}</div>
            <div className="flex items-center gap-2 mt-1">
              <div className="flex-1 font-mono text-gray-800 break-all bg-white border border-blue-100 rounded px-2.5 py-1.5 select-all">
                {activeChannel.address}
              </div>
              <button
                type="button"
                onClick={() => handleCopyAddress(activeChannel.address)}
                className="shrink-0 bg-primary text-white px-3 py-1.5 rounded font-semibold hover:opacity-90 transition"
              >
                {copied ? 'Copied!' : 'Copy'}
              </button>
            </div>
            <div className="text-secondary mt-1">{activeChannel.note}</div>
          </div>
        </div>
      ) : (
        <div className="mb-4 p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-800 font-medium">
          {asset} ({network}) — Coming soon. Deposit address is not available yet.
        </div>
      )}

      <form onSubmit={handleSubmit} className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div>
          <label className="block text-xs font-medium text-secondary mb-1">Asset</label>
          <select
            value={asset}
            onChange={(e) => {
              const nextAsset = e.target.value;
              setAsset(nextAsset);
              if (ASSET_DEFAULT_NETWORK[nextAsset]) {
                setNetwork(ASSET_DEFAULT_NETWORK[nextAsset]);
              }
            }}
            className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm text-primary"
          >
            <option value="BTC">Bitcoin (BTC)</option>
            <option value="ETH">Ethereum (ETH)</option>
            <option value="SOL">Solana (SOL)</option>
            <option value="XRP">XRP (XRP)</option>
            <option value="USDC">USD Coin (USDC)</option>
            <option value="USDT">Tether (USDT)</option>
            <option value="PYUSD">PayPal USD (PYUSD)</option>
            <option value="DOGE">Dogecoin (DOGE)</option>
            <option value="LINK">Chainlink (LINK)</option>
            <option value="ADA">Cardano (ADA)</option>
            <option value="LTC">Litecoin (LTC)</option>
            <option value="SHIB">Shiba Inu (SHIB)</option>
            <option value="TRX">TRON (TRX)</option>
            <option value="BNB">BNB (BNB)</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-medium text-secondary mb-1">Network / Method</label>
          <select
            value={network}
            onChange={(e) => setNetwork(e.target.value)}
            className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm text-primary"
          >
            <option value="TRC20">TRC20</option>
            <option value="BEP20">BEP20</option>
            <option value="ERC20">ERC20</option>
            <option value="BTC">BTC</option>
            <option value="SOL">SOL</option>
            <option value="XRP">XRP</option>
            <option value="DOGE">DOGE</option>
            <option value="ADA">ADA</option>
            <option value="LTC">LTC</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-medium text-secondary mb-1">Amount</label>
          <input
            type="number"
            step="any"
            min="0"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            placeholder="e.g. 100"
            className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm text-primary"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-secondary mb-1">
            Transaction Hash / Reference
          </label>
          <input
            type="text"
            value={txReference}
            onChange={(e) => setTxReference(e.target.value)}
            placeholder="Paste tx hash or receipt ref"
            className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm text-primary"
          />
        </div>

        <div className="md:col-span-2">
          <label className="block text-xs font-medium text-secondary mb-1">
            Note (optional)
          </label>
          <input
            type="text"
            value={proofNote}
            onChange={(e) => setProofNote(e.target.value)}
            placeholder="Sender wallet address or note (optional)"
            className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm text-primary"
          />
        </div>

        {error && (
          <div className="md:col-span-2 text-xs text-red-600 font-medium">{error}</div>
        )}
        {message && (
          <div className="md:col-span-2 text-xs text-emerald-700 font-medium">{message}</div>
        )}

        <div className="md:col-span-2">
          <button
            type="submit"
            disabled={submitting || !activeChannel}
            className="bg-primary text-white px-5 py-2.5 rounded-lg text-sm font-semibold hover:opacity-90 disabled:opacity-50"
          >
            {submitting ? 'Submitting...' : !activeChannel ? 'Coming Soon' : 'Confirm Deposit'}
          </button>
        </div>
      </form>

      {deposits.length > 0 && (
        <div className="mt-6">
          <h4 className="text-sm font-bold text-primary mb-2">Deposit History</h4>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-gray-100 text-secondary">
                  <th className="py-2 pr-3">Asset</th>
                  <th className="py-2 pr-3">Network</th>
                  <th className="py-2 pr-3">Amount</th>
                  <th className="py-2 pr-3">Reference</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody>
                {deposits.map((d) => (
                  <tr key={d.id} className="border-b border-gray-50">
                    <td className="py-2 pr-3 font-semibold text-primary">{d.asset}</td>
                    <td className="py-2 pr-3 text-secondary">{d.network}</td>
                    <td className="py-2 pr-3 font-mono text-primary">
                      {Number(d.amount).toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: 8 })}
                    </td>
                    <td className="py-2 pr-3 font-mono text-secondary truncate max-w-[160px]" title={d.tx_reference}>
                      {d.tx_reference}
                    </td>
                    <td className="py-2">
                      <span
                        className={`px-2 py-0.5 rounded font-semibold uppercase ${
                          d.status === 'approved'
                            ? 'bg-emerald-100 text-emerald-700'
                            : d.status === 'rejected' || d.verification_status === 'failed'
                              ? 'bg-red-100 text-red-700'
                              : 'bg-amber-100 text-amber-700'
                        }`}
                        title={d.verification_reason || ''}
                      >
                        {d.status === 'approved'
                          ? 'credited'
                          : d.verification_status === 'failed'
                            ? 'verification failed'
                            : `pending ${d.confirmations ?? 0}/${d.required_confirmations ?? 3}`}
                      </span>
                      {d.verification_status === 'failed' && d.verification_reason && (
                        <div className="text-red-600 mt-1 max-w-[220px]">{d.verification_reason}</div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

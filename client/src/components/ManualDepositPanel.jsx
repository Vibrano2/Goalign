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
  const [channelsLoading, setChannelsLoading] = useState(true);
  const [channelsError, setChannelsError] = useState('');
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
  const [showAdvanced, setShowAdvanced] = useState(false);

  const handleCopyAddress = async (addr) => {
    try {
      await navigator.clipboard.writeText(addr);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError('Could not copy address. Please select and copy it manually.');
    }
  };

  const handlePasteTxid = async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) setTxReference(text.replace(/\s+/g, ''));
    } catch {
      setError('Could not read the clipboard. Long-press the field and tap Paste instead.');
    }
  };

  const loadManualDeposits = async (attempt = 0) => {
    const token = getAccessToken();
    if (!token) {
      // Session may still be restoring; retry briefly instead of
      // flashing "Coming soon" for coins that have an address.
      if (attempt < 5) {
        setTimeout(() => loadManualDeposits(attempt + 1), 800);
      } else {
        setChannelsLoading(false);
        setChannelsError('Could not load deposit addresses. Please retry.');
      }
      return;
    }
    try {
      const res = await fetch(`${API_BASE_URL}/api/wallet/deposit/manual`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setChannels(data.channels || []);
      setDeposits(data.deposits || []);
      setChannelsError('');
      setChannelsLoading(false);
    } catch (err) {
      console.error('Failed to load manual deposits:', err);
      if (attempt < 3) {
        setTimeout(() => loadManualDeposits(attempt + 1), 1000 * (attempt + 1));
      } else {
        setChannelsLoading(false);
        setChannelsError('Could not load deposit addresses. Please retry.');
      }
    }
  };

  useEffect(() => {
    loadManualDeposits();
  }, [user?.uid]);

  const activeChannel = channels.find(
    (c) => c.asset === asset && c.network === network
  );
  const mode = activeChannel?.mode
    || (activeChannel?.address ? 'per_user_auto' : 'unavailable');
  const isShared = mode === 'shared_txid';
  const isAvailable = mode !== 'unavailable' && !!activeChannel?.address;
  const showTxid = isShared || showAdvanced;

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setMessage('');
    if (isShared && (!amount || Number(amount) <= 0)) {
      setError('Enter the amount you sent.');
      return;
    }
    if (amount && Number(amount) <= 0) {
      setError('Amount must be greater than zero, or leave it blank.');
      return;
    }
    if (!isShared && !txReference.trim()) {
      setError('Paste the transaction ID from your wallet, or just wait — deposits to your address are detected automatically.');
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
          ...(amount ? { amount } : {}),
          tx_reference: txReference.replace(/\s+/g, ''),
          proof_note: proofNote.trim(),
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.error || 'Could not submit deposit.');
      } else {
        const dep = data.deposit || {};
        if (dep.verification_status === 'admin_review') {
          setMessage('Deposit submitted. It will appear in your balance after validation.');
        } else if (dep.credited) {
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
        {channelsLoading
          ? 'Loading your deposit address…'
          : isShared
          ? 'Send funds to the address below, then tell us the amount and a reference. Your deposit will appear in your balance after validation.'
          : "Send funds to your unique deposit address below — that's it. Your deposit is detected automatically and credited after 3 confirmations, for the amount actually received. No transaction ID needed."}
      </p>

      {isAvailable ? (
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
            {isShared ? (
              <div className="text-amber-700 font-medium mt-1">
                After sending, enter the amount and reference below. Your deposit will appear in your balance after validation.
              </div>
            ) : activeChannel.auto_detect ? (
              <div className="text-emerald-700 font-medium mt-1">
                Auto-detection on: send to this address and watch Deposit History below — pending until 3 confirmations, then credited.
              </div>
            ) : (
              <div className="text-amber-700 font-medium mt-1">
                Auto-detection isn't available for {asset} yet: after sending, paste the transaction ID under “Already sent?” below.
              </div>
            )}
          </div>
        </div>
      ) : channelsLoading ? (
        <div className="mb-4 p-3 rounded-lg bg-blue-50 border border-blue-100 text-xs text-secondary font-medium">
          Loading deposit address…
        </div>
      ) : channelsError ? (
        <div className="mb-4 p-3 rounded-lg bg-red-50 border border-red-200 text-xs text-red-700 font-medium flex items-center justify-between gap-3">
          <span>{channelsError}</span>
          <button
            type="button"
            onClick={() => { setChannelsLoading(true); loadManualDeposits(); }}
            className="shrink-0 bg-primary text-white px-3 py-1.5 rounded font-semibold hover:opacity-90 transition"
          >
            Retry
          </button>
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

        {!isShared && (
          <div className="md:col-span-2">
            <button
              type="button"
              onClick={() => setShowAdvanced((v) => !v)}
              className="text-xs font-semibold text-primary underline"
            >
              {showAdvanced ? 'Hide' : 'Already sent? Paste transaction ID to speed up detection (optional)'}
            </button>
            <p className="text-xs text-secondary mt-1">
              You don't need this — deposits are detected automatically. If you use it, copy the ID from your wallet; never type it by hand.
            </p>
          </div>
        )}

        {showTxid && (
          <>
            <div className="md:col-span-2">
              <label className="block text-xs font-medium text-secondary mb-1">
                'Transaction ID (optional)'
              </label>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={txReference}
                  onChange={(e) => setTxReference(e.target.value)}
                  placeholder={isShared ? 'Paste if you have it (optional)' : 'Paste from your wallet'}
                  autoComplete="off"
                  className="flex-1 min-w-0 border border-gray-200 rounded-lg px-3 py-2 text-sm text-primary"
                />
                <button
                  type="button"
                  onClick={handlePasteTxid}
                  className="shrink-0 bg-primary text-white px-3 py-2 rounded-lg text-sm font-semibold hover:opacity-90 transition"
                >
                  Paste
                </button>
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-secondary mb-1">Amount</label>
              <input
                type="number"
                step="any"
                min="0"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                placeholder={isShared ? 'Amount you sent' : 'Optional — we read it from the blockchain'}
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm text-primary"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-secondary mb-1">
                Reference (optional)
              </label>
              <input
                type="text"
                value={proofNote}
                onChange={(e) => setProofNote(e.target.value)}
                placeholder="e.g. School, Investment, Savings"
                maxLength={120}
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm text-primary"
              />
              <div className="flex flex-wrap gap-1.5 mt-1.5">
                {['School', 'Investment', 'Savings', 'Business', 'Family'].map((label) => (
                  <button
                    key={label}
                    type="button"
                    onClick={() => setProofNote(label)}
                    className={`px-2.5 py-1 rounded-full text-xs font-medium border ${proofNote === label ? 'bg-primary text-white border-primary' : 'text-secondary border-gray-200 hover:border-primary'}`}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <p className="text-xs text-secondary mt-1">For your records — shown in your deposit history.</p>
            </div>

            <div className="md:col-span-2">
              <button
                type="submit"
                disabled={submitting || !isAvailable}
                className="bg-primary text-white px-5 py-2.5 rounded-lg text-sm font-semibold hover:opacity-90 disabled:opacity-50"
              >
                {submitting ? 'Submitting...' : !isAvailable ? 'Coming Soon' : isShared ? 'Submit deposit' : 'Check this transaction'}
              </button>
            </div>
          </>
        )}
        {error && (
          <div className="md:col-span-2 text-xs text-red-600 font-medium">{error}</div>
        )}
        {message && (
          <div className="md:col-span-2 text-xs text-emerald-700 font-medium">{message}</div>
        )}
      </form>

      {deposits.length === 0 && (
        <p className="mt-4 text-xs text-secondary">
          No deposits yet. Send to the address above{isShared ? ', then submit the amount and reference' : ''} and it will appear here as pending.
        </p>
      )}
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
                      {d.verified_amount || d.onchain_amount
                        ? Number(d.verified_amount || d.onchain_amount).toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: 8 })
                        : Number(d.amount) > 0
                          ? Number(d.amount).toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: 8 })
                          : 'detecting…'}
                    </td>
                    <td className="py-2 pr-3 text-secondary max-w-[160px]">
                      <div className="truncate font-medium text-primary" title={d.proof_note || ''}>
                        {d.proof_note && d.proof_note !== 'auto-detected' ? d.proof_note : '—'}
                      </div>
                      <div className="font-mono truncate" title={d.tx_reference}>{d.tx_reference}</div>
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
                          : d.verification_status === 'admin_review'
                            ? 'pending validation'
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

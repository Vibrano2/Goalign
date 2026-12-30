import React, { useEffect, useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { API_BASE_URL } from '../utils/api';
import { getAccessToken } from '../utils/authTokens.js';

export default function SecurityVerificationPanel({ dark = true }) {
  const [status, setStatus] = useState(null);
  const [otpInput, setOtpInput] = useState('');
  const [otpSentMsg, setOtpSentMsg] = useState('');
  const [password, setPassword] = useState('');

  const [setupData, setSetupData] = useState(null);
  const [totpCode, setTotpCode] = useState('');
  const [disableCode, setDisableCode] = useState('');

  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const authHeaders = () => ({
    'Content-Type': 'application/json',
    Authorization: `Bearer ${getAccessToken() || ''}`,
  });

  const loadStatus = async () => {
    const token = getAccessToken();
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/security`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) return;
      setStatus(await res.json());
    } catch (err) {
      console.error('Failed to load security status:', err);
    }
  };

  useEffect(() => {
    loadStatus();
  }, []);

  const handleSendOtp = async () => {
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/email/send-otp`, {
        method: 'POST',
        headers: authHeaders(),
      });
      const data = await res.json();
      if (!res.ok) {
        const retry = data.retry_after
          ? ` Try again in ${Math.ceil(data.retry_after / 60)} minute(s).`
          : '';
        setError((data.message || data.error || 'Could not send verification code.') + retry);
      } else {
        setOtpSentMsg(data.message || 'Verification code sent.');
      }
    } catch {
      setError('Network error sending code.');
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyOtp = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/email/verify-otp`, {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({ code: otpInput.trim() }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.error || 'Invalid code.');
      } else {
        setMessage(data.message || 'Email verified!');
        setStatus(data.security);
        setOtpInput('');
        setOtpSentMsg('');
      }
    } catch {
      setError('Network error verifying code.');
    } finally {
      setBusy(false);
    }
  };

  const handleSetup2FA = async () => {
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/2fa/setup`, {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({
          password,
          // Re-setup while enabled also requires a current code.
          code: disableCode.trim() || undefined,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.error || 'Could not initialize 2FA.');
      } else {
        setSetupData(data);
      }
    } catch {
      setError('Network error setting up 2FA.');
    } finally {
      setBusy(false);
    }
  };

  const handleEnable2FA = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/2fa/enable`, {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({ password, code: totpCode.trim() }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.error || 'Invalid authenticator code.');
      } else {
        setMessage(data.message || '2FA enabled!');
        setStatus(data.security);
        setSetupData(null);
        setTotpCode('');
        setPassword('');
      }
    } catch {
      setError('Network error enabling 2FA.');
    } finally {
      setBusy(false);
    }
  };

  const handleDisable2FA = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/2fa/disable`, {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({ password, code: disableCode.trim() }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.error || 'Could not disable 2FA.');
      } else {
        setMessage(data.message || '2FA disabled.');
        setStatus(data.security);
        setDisableCode('');
        setPassword('');
      }
    } catch {
      setError('Network error disabling 2FA.');
    } finally {
      setBusy(false);
    }
  };

  const cardClass = dark
    ? 'bg-[#0D152D] border border-slate-800 rounded-2xl p-6 text-white'
    : 'bg-white border border-blue-100 rounded-xl p-6 text-primary shadow-sm';
  const subText = dark ? 'text-slate-400' : 'text-secondary';
  const boxClass = dark
    ? 'bg-[#131E3D] border border-slate-700/60 rounded-xl p-4'
    : 'bg-blue-50/50 border border-blue-100 rounded-lg p-4';
  const inputClass = dark
    ? 'bg-[#0D152D] border border-slate-700 rounded-lg px-3 py-2 text-sm text-white font-mono'
    : 'bg-white border border-gray-200 rounded-lg px-3 py-2 text-sm text-primary font-mono';

  return (
    <div className={cardClass}>
      <div className="mb-4">
        <h3 className="text-lg font-bold">Account Verification &amp; 2FA</h3>
        <p className={`text-xs ${subText}`}>
          Verify your email address and protect your {status?.is_admin ? 'admin' : 'user'} account with an authenticator app.
        </p>
      </div>

      {error && (
        <div className="mb-3 text-xs font-medium text-red-400 bg-red-500/10 border border-red-500/30 rounded-lg px-3 py-2">
          {error}
        </div>
      )}
      {message && (
        <div className="mb-3 text-xs font-medium text-emerald-400 bg-emerald-500/10 border border-emerald-500/30 rounded-lg px-3 py-2">
          {message}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Email Verification */}
        <div className={boxClass}>
          <div className="flex items-center justify-between mb-2">
            <span className="font-bold text-sm">Email Verification</span>
            <span
              className={`px-2 py-0.5 rounded text-[11px] font-bold uppercase ${
                status?.email_verified
                  ? 'bg-emerald-500/20 text-emerald-400'
                  : 'bg-amber-500/20 text-amber-400'
              }`}
            >
              {status?.email_verified ? 'Verified' : 'Unverified'}
            </span>
          </div>
          <p className={`text-xs mb-3 ${subText}`}>
            {status?.email || 'Loading...'}
          </p>

          {!status?.email_verified && (
            <div className="space-y-3">
              <button
                type="button"
                disabled={busy}
                onClick={handleSendOtp}
                className="px-4 py-2 rounded-lg bg-[#00B4D8] text-slate-950 font-bold text-xs hover:opacity-90 disabled:opacity-50"
              >
                Send 6-Digit Code
              </button>
              {otpSentMsg && <div className="text-xs text-emerald-400">{otpSentMsg}</div>}
              <form onSubmit={handleVerifyOtp} className="flex gap-2">
                <input
                  type="text"
                  maxLength={6}
                  value={otpInput}
                  onChange={(e) => setOtpInput(e.target.value)}
                  placeholder="6-digit code"
                  className={`${inputClass} flex-1`}
                />
                <button
                  type="submit"
                  disabled={busy || otpInput.trim().length !== 6}
                  className="px-4 py-2 rounded-lg bg-emerald-500 text-slate-950 font-bold text-xs hover:bg-emerald-400 disabled:opacity-50"
                >
                  Verify
                </button>
              </form>
            </div>
          )}
        </div>

        {/* 2FA / TOTP */}
        <div className={boxClass}>
          <div className="flex items-center justify-between mb-2">
            <span className="font-bold text-sm">2FA Authenticator App</span>
            <span
              className={`px-2 py-0.5 rounded text-[11px] font-bold uppercase ${
                status?.totp_enabled
                  ? 'bg-emerald-500/20 text-emerald-400'
                  : 'bg-slate-500/20 text-slate-300'
              }`}
            >
              {status?.totp_enabled ? 'Enabled' : 'Disabled'}
            </span>
          </div>

          <div className="space-y-2 mb-3">
            <label className={`text-xs ${subText}`}>
              Current password (required to set up, replace, or disable 2FA)
            </label>
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Current password"
              className={`${inputClass} w-full`}
            />
          </div>

          {setupData ? (
            <div className="space-y-3">
              <div className="bg-white p-2 rounded-lg inline-block">
                <QRCodeSVG value={setupData.otpauth_uri} size={112} level="M" />
              </div>
              <div className={`text-xs font-mono break-all ${subText}`}>
                Secret: {setupData.secret}
              </div>
              <p className={`text-xs ${subText}`}>
                Scan with your authenticator app, then enter a code to enable.
                This secret is shown only now.
              </p>
              <form onSubmit={handleEnable2FA} className="flex gap-2">
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value)}
                  placeholder="6-digit app code"
                  className={`${inputClass} flex-1`}
                />
                <button
                  type="submit"
                  disabled={busy || !password || totpCode.trim().length !== 6}
                  className="px-4 py-2 rounded-lg bg-emerald-500 text-slate-950 font-bold text-xs hover:bg-emerald-400 disabled:opacity-50"
                >
                  Enable
                </button>
              </form>
            </div>
          ) : !status?.totp_enabled ? (
            <button
              type="button"
              disabled={busy || !password}
              onClick={handleSetup2FA}
              className="px-4 py-2 rounded-lg bg-[#00B4D8] text-slate-950 font-bold text-xs hover:opacity-90 disabled:opacity-50"
            >
              Set Up 2FA
            </button>
          ) : (
            <div className="space-y-3">
              <p className={`text-xs ${subText}`}>
                Enter a current 6-digit code from your authenticator app to
                disable 2FA or replace your authenticator (the current one
                stays active until the new one is enabled).
              </p>
              <div className="flex gap-2">
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={disableCode}
                  onChange={(e) => setDisableCode(e.target.value)}
                  placeholder="6-digit code"
                  className={`${inputClass} flex-1`}
                />
                <button
                  type="button"
                  disabled={busy || !password || disableCode.trim().length !== 6}
                  onClick={handleSetup2FA}
                  className="px-4 py-2 rounded-lg bg-[#00B4D8] text-slate-950 font-bold text-xs hover:opacity-90 disabled:opacity-50"
                >
                  Replace
                </button>
                <button
                  type="button"
                  disabled={busy || !password || disableCode.trim().length !== 6}
                  onClick={handleDisable2FA}
                  className="px-4 py-2 rounded-lg bg-red-500/20 text-red-300 border border-red-500/40 font-bold text-xs hover:bg-red-500/30 disabled:opacity-50"
                >
                  Disable
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

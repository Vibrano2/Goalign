import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { Eye, EyeOff } from 'lucide-react';
import { API_BASE_URL } from '../utils/api';

export default function ForgotPassword() {
  const [step, setStep] = useState(1);
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [totpCode, setTotpCode] = useState('');
  const [totpRequired, setTotpRequired] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const handleRequestCode = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/password/forgot`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: email.trim() }),
      });
      const data = await res.json();
      if (!res.ok) {
        const retry = data.retry_after
          ? ` Try again in ${Math.ceil(data.retry_after / 60)} minute(s).`
          : '';
        setError((data.message || data.error || 'Could not send reset code.') + retry);
      } else {
        setMessage(data.message || 'Reset code sent.');
        setStep(2);
      }
    } catch {
      setError('Network error sending reset code.');
    } finally {
      setBusy(false);
    }
  };

  const handleResetPassword = async (e) => {
    e.preventDefault();
    setError('');
    setMessage('');
    if (newPassword.length < 8) {
      setError('New password must be at least 8 characters.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }
    setBusy(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/password/reset`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          email: email.trim(),
          code: code.trim(),
          new_password: newPassword,
          totp_code: totpCode.trim() || undefined,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        if (data.totp_required) setTotpRequired(true);
        setError(data.error || 'Could not reset password.');
      } else {
        setMessage(data.message || 'Password reset successfully!');
        setStep(3);
      }
    } catch {
      setError('Network error resetting password.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-background flex flex-col justify-center py-12 sm:px-6 lg:px-8">
      <div className="sm:mx-auto sm:w-full sm:max-w-md">
        <h2 className="mt-6 text-center text-3xl font-extrabold text-primary">
          Reset your password
        </h2>
        <p className="mt-2 text-center text-sm text-secondary">
          Remembered it?{' '}
          <Link to="/login" className="font-medium text-secondary hover:text-opacity-80 transition">
            Back to sign in
          </Link>
        </p>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md">
        <div className="bg-white py-8 px-4 shadow sm:rounded-lg sm:px-10 border border-blue-50">
          {error && (
            <div className="mb-4 bg-red-50 border-l-4 border-red-400 p-3 text-sm text-red-700">
              {error}
            </div>
          )}
          {message && (
            <div className="mb-4 bg-emerald-50 border-l-4 border-emerald-500 p-3 text-sm text-emerald-800">
              {message}
            </div>
          )}
          {step === 1 && (
            <form onSubmit={handleRequestCode} className="space-y-5">
              <div>
                <label className="block text-sm font-medium text-secondary">
                  Email address
                </label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="mt-1 appearance-none block w-full px-3 py-2 border border-blue-100 rounded-md shadow-sm focus:outline-none focus:ring-secondary focus:border-secondary sm:text-sm"
                />
              </div>
              <button
                type="submit"
                disabled={busy}
                className="w-full flex justify-center py-2 px-4 rounded-md shadow-sm text-sm font-medium text-white bg-secondary hover:bg-opacity-90 transition disabled:opacity-50"
              >
                {busy ? 'Sending...' : 'Send 6-digit reset code'}
              </button>
            </form>
          )}

          {step === 2 && (
            <form onSubmit={handleResetPassword} className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-secondary">
                  6-digit reset code
                </label>
                <input
                  type="text"
                  maxLength={6}
                  required
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  className="mt-1 appearance-none block w-full px-3 py-2 border border-blue-100 rounded-md shadow-sm font-mono focus:outline-none focus:ring-secondary focus:border-secondary sm:text-sm"
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-secondary">
                  New password
                </label>
                <div className="mt-1 relative">
                  <input
                    type={showPassword ? 'text' : 'password'}
                    required
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    className="appearance-none block w-full px-3 py-2 pr-10 border border-blue-100 rounded-md shadow-sm focus:outline-none focus:ring-secondary focus:border-secondary sm:text-sm"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    className="absolute inset-y-0 right-0 flex items-center pr-3 text-gray-400 hover:text-primary"
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>

              <div>
                <label className="block text-sm font-medium text-secondary">
                  Confirm new password
                </label>
                <input
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="mt-1 appearance-none block w-full px-3 py-2 border border-blue-100 rounded-md shadow-sm focus:outline-none focus:ring-secondary focus:border-secondary sm:text-sm"
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-secondary">
                  Authenticator code {totpRequired ? '(required — 2FA is enabled)' : '(only if 2FA is enabled)'}
                </label>
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  required={totpRequired}
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value)}
                  placeholder="6-digit code"
                  className="mt-1 appearance-none block w-full px-3 py-2 border border-blue-100 rounded-md shadow-sm font-mono focus:outline-none focus:ring-secondary focus:border-secondary sm:text-sm"
                />
              </div>

              <button
                type="submit"
                disabled={busy}
                className="w-full flex justify-center py-2 px-4 rounded-md shadow-sm text-sm font-medium text-white bg-secondary hover:bg-opacity-90 transition disabled:opacity-50"
              >
                {busy ? 'Resetting...' : 'Reset password'}
              </button>
            </form>
          )}

          {step === 3 && (
            <div className="text-center">
              <Link
                to="/login"
                className="inline-block w-full py-2 px-4 rounded-md text-sm font-medium text-white bg-secondary hover:bg-opacity-90 transition"
              >
                Sign in with new password
              </Link>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

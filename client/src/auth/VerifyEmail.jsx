import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import useAuthStore from '../store/useAuthStore';
import { API_BASE_URL } from '../utils/api.js';
import { getAccessToken } from '../utils/authTokens.js';

const VerifyEmail = () => {
  const { user, loading: authLoading, logout, setEmailVerified } = useAuthStore();
  const navigate = useNavigate();
  const location = useLocation();
  const [code, setCode] = useState('');
  const [error, setError] = useState(location.state?.error || '');
  const [message, setMessage] = useState(
    location.state?.sent
      ? `We sent a 6-digit code to ${user?.email || 'your email'}.`
      : '');
  const [loading, setLoading] = useState(false);
  const [cooldown, setCooldown] = useState(location.state?.sent ? 60 : 0);

  useEffect(() => {
    if (cooldown <= 0) return undefined;
    const t = setInterval(() => setCooldown((c) => Math.max(0, c - 1)), 1000);
    return () => clearInterval(t);
  }, [cooldown > 0]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!authLoading && !user) navigate('/login', { replace: true });
    if (user?.email_verified) navigate('/', { replace: true });
  }, [authLoading, user, navigate]);

  const call = async (path, body) => {
    const res = await fetch(`${API_BASE_URL}${path}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${getAccessToken()}`,
      },
      body: JSON.stringify(body || {}),
    });
    const data = await res.json().catch(() => ({}));
    return { res, data };
  };

  const handleVerify = async (e) => {
    e.preventDefault();
    setError(''); setLoading(true);
    try {
      const { res, data } = await call('/api/auth/email/verify-otp', { code: code.trim() });
      if (!res.ok) {
        setError(data.error || 'Invalid or expired code. Request a new one.');
        return;
      }
      setEmailVerified();
      navigate('/', { replace: true });
    } catch {
      setError('Network error. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const handleResend = async () => {
    setError(''); setMessage(''); setLoading(true);
    try {
      const { res, data } = await call('/api/auth/email/send-otp');
      if (res.status === 429) {
        setCooldown(data.retry_after || 60);
        const retry = data.retry_after
          ? ` Try again in ${Math.ceil(data.retry_after / 60)} minute(s).`
          : '';
        setError((data.message || data.error || 'A code was sent recently. Wait a minute.') + retry);
        return;
      }
      if (!res.ok) {
        setError(data.error || 'We could not send the code. Try again.');
        return;
      }
      setCooldown(60);
      setMessage(data.message || `Code sent to ${user?.email}.`);
    } catch {
      setError('Network error. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  return (
    <div className="min-h-screen bg-background flex flex-col justify-center py-12 px-4 sm:px-6 lg:px-8">
      <div className="sm:mx-auto sm:w-full sm:max-w-md w-full max-w-md mx-auto">
        <h2 className="mt-6 text-center text-3xl font-extrabold text-primary">
          Verify your email
        </h2>
        <p className="mt-2 text-center text-sm text-secondary">
          Enter the 6-digit code sent to{' '}
          <span className="font-semibold text-primary">{user?.email}</span>.
          Check your spam folder if you do not see it.
        </p>
      </div>
      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md w-full max-w-md mx-auto">
        <div className="bg-white py-8 px-4 shadow sm:rounded-lg sm:px-10 border border-blue-50">
          <form className="space-y-6" onSubmit={handleVerify}>
            {error && (
              <div className="bg-red-50 border-l-4 border-red-400 p-4">
                <p className="text-sm text-red-700">{error}</p>
              </div>
            )}
            {message && (
              <div className="bg-emerald-50 border-l-4 border-emerald-400 p-4">
                <p className="text-sm text-emerald-700">{message}</p>
              </div>
            )}
            <div>
              <label htmlFor="otp-code" className="block text-sm font-medium text-secondary">
                Verification code
              </label>
              <input
                id="otp-code"
                type="text"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                required
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
                placeholder="123456"
                className="mt-1 block w-full border border-gray-200 rounded-lg px-3 py-3 text-center text-2xl font-mono tracking-[0.4em] text-primary"
              />
            </div>
            <button
              type="submit"
              disabled={loading || code.length !== 6}
              className="w-full bg-[#03045E] text-white py-3 rounded-lg font-bold hover:opacity-90 disabled:opacity-50"
            >
              {loading ? 'Verifying...' : 'Verify email'}
            </button>
          </form>
          <div className="mt-6 flex items-center justify-between text-sm">
            <button
              type="button"
              onClick={handleResend}
              disabled={loading || cooldown > 0}
              className="font-medium text-secondary disabled:text-secondary disabled:opacity-60"
            >
              {cooldown > 0 ? `Resend code in ${cooldown}s` : 'Resend code'}
            </button>
            <button
              type="button"
              onClick={handleLogout}
              className="font-medium text-secondary"
            >
              Log out
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

export default VerifyEmail;

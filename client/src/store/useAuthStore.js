import { create } from 'zustand';
import { API_BASE_URL } from '../utils/api.js';
import {
  clearTokens,
  getAccessToken,
  getRefreshToken,
  refreshAccessToken,
  setTokens,
} from '../utils/authTokens.js';

// Normalize the backend account payload to the shape screens already
// use (uid / dbId / displayName aliases alongside the raw fields).
function normalizeUser(account) {
  if (!account) return null;
  return {
    ...account,
    uid: String(account.id),
    dbId: account.id,
    displayName:
      account.display_name || account.email?.split('@')[0] || 'Trader',
    // Effective admin status from the backend (ADMIN/SUPERADMIN group
    // or account flag); used by the /admin route guard.
    isAdmin: Boolean(account.is_admin),
  };
}

async function authRequest(path, body, fallbackError) {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || data.detail || fallbackError);
    err.data = data;
    err.totpRequired = Boolean(data.totp_required);
    throw err;
  }
  return data;
}

const useAuthStore = create((set) => ({
  user: null,
  loading: true,
  login: async (email, password, totpCode) => {
    const body = { email, password };
    if (totpCode) body.totp_code = totpCode;
    const data = await authRequest(
      '/api/auth/login',
      body,
      'Failed to login'
    );
    setTokens(data);
    set({ user: normalizeUser(data.user), loading: false });
    return data;
  },
  register: async (email, password, displayName, referralCode) => {
    const body = { email, password, display_name: displayName };
    if (referralCode) body.referral_code = referralCode;
    const data = await authRequest(
      '/api/auth/register',
      body,
      'Failed to create an account'
    );
    setTokens(data);
    set({ user: normalizeUser(data.user), loading: false });
    return data;
  },
  setEmailVerified: () => set((state) => ({
    user: state.user ? { ...state.user, email_verified: true } : state.user,
  })),
  logout: async () => {
    try {
      const refresh = getRefreshToken();
      if (refresh) {
        // Logout needs a valid access token; mint one if it expired so
        // the refresh token actually gets blacklisted server-side.
        if (!getAccessToken()) await refreshAccessToken();
        await fetch(`${API_BASE_URL}/api/auth/logout`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ refresh: getRefreshToken() }),
        });
      }
    } catch {
      // Local sign-out proceeds regardless of network/server errors.
    } finally {
      clearTokens();
      set({ user: null, loading: false });
    }
  },
}));

// Restore the session on load. This module is imported (via App) before
// main.jsx installs the fetch interceptor, so restore must NOT rely on
// it: explicitly exchange the stored refresh token first, then call
// /api/auth/me with the fresh access token attached by hand. Relying on
// the interceptor here made every reload/direct load call /me
// unauthenticated, 401, and delete the refresh token (page-test bug).
(async () => {
  if (!getRefreshToken()) {
    // No stored session: no network calls, protected routes bounce to
    // /login via the route guard.
    useAuthStore.setState({ user: null, loading: false });
    return;
  }
  try {
    const accessToken = await refreshAccessToken();
    if (!accessToken) {
      // refreshAccessToken clears tokens only when the backend rejects
      // the refresh token (expired/invalid/blacklisted); on a network
      // error the token survives for a later retry.
      useAuthStore.setState({ user: null, loading: false });
      return;
    }
    const res = await fetch(`${API_BASE_URL}/api/auth/me`, {
      headers: { Authorization: `Bearer ${accessToken}` },
    });
    if (res.ok) {
      const account = await res.json();
      useAuthStore.setState({ user: normalizeUser(account), loading: false });
    } else if (res.status === 401 || res.status === 403) {
      clearTokens();
      useAuthStore.setState({ user: null, loading: false });
    } else {
      // Transient server error: keep the session tokens, just render
      // logged-out for this load rather than destroying the session.
      useAuthStore.setState({ user: null, loading: false });
    }
  } catch {
    useAuthStore.setState({ user: null, loading: false });
  }
})();

export default useAuthStore;

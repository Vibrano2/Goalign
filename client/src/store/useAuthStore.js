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
  register: async (email, password, displayName) => {
    const data = await authRequest(
      '/api/auth/register',
      { email, password, display_name: displayName },
      'Failed to create an account'
    );
    setTokens(data);
    set({ user: normalizeUser(data.user), loading: false });
    return data;
  },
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

// Restore the session on load: if a refresh token is stored, /api/auth/me
// succeeds via the interceptor's refresh-and-retry flow in main.jsx.
(async () => {
  if (!getRefreshToken()) {
    useAuthStore.setState({ user: null, loading: false });
    return;
  }
  try {
    const res = await fetch(`${API_BASE_URL}/api/auth/me`);
    if (res.ok) {
      const account = await res.json();
      useAuthStore.setState({ user: normalizeUser(account), loading: false });
    } else {
      clearTokens();
      useAuthStore.setState({ user: null, loading: false });
    }
  } catch {
    useAuthStore.setState({ user: null, loading: false });
  }
})();

export default useAuthStore;

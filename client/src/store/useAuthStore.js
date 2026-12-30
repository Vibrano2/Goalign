import { create } from 'zustand';
import { API_BASE_URL } from '../utils/api.js';
import {
  clearTokens,
  clearTokensIfMatches,
  getAccessToken,
  getRefreshToken,
  initAuthSync,
  isAccessTokenValid,
  onAuthSessionChange,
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
  login: async (email, password, totpCode, remember = true) => {
    const body = { email, password };
    if (totpCode) body.totp_code = totpCode;
    const data = await authRequest(
      '/api/auth/login',
      body,
      'Failed to login'
    );
    setTokens(data, { remember });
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
let restorePromise = null;

function restoreSession() {
  if (restorePromise) return restorePromise;
  restorePromise = (async () => {
    // Bounded loop: if another tab rotates/logs in mid-restore, the
    // stored token changes and we retry once with the newest one
    // instead of clearing it.
    for (let attempt = 0; attempt < 2; attempt += 1) {
      const refreshAtStart = getRefreshToken();
      if (!refreshAtStart) {
        // No stored session: no network calls, protected routes
        // bounce to /login via the route guard.
        useAuthStore.setState({ user: null, loading: false });
        return;
      }
      try {
        const accessToken = await refreshAccessToken();
        if (!accessToken) {
          // refreshAccessToken clears tokens only when the backend
          // definitively rejects the still-stored refresh token; on
          // a network error or rotation race the session survives.
          if (getRefreshToken() && getRefreshToken() !== refreshAtStart) {
            continue;
          }
          useAuthStore.setState({ user: null, loading: false });
          return;
        }
        // Token as stored after our refresh rotation; a definitive
        // /me rejection clears only if this is still the stored one.
        const sessionRefreshToken = getRefreshToken();
        const res = await fetch(`${API_BASE_URL}/api/auth/me`, {
          headers: { Authorization: `Bearer ${accessToken}` },
        });
        if (res.ok) {
          const account = await res.json();
          useAuthStore.setState({
            user: normalizeUser(account),
            loading: false,
          });
          return;
        }
        if (res.status === 401) {
          // Only clear if no newer session arrived meanwhile.
          if (!clearTokensIfMatches(sessionRefreshToken) && getRefreshToken()) {
            continue;
          }
          useAuthStore.setState({ user: null, loading: false });
          return;
        }
        // 403/429/5xx and other transient errors: keep the session
        // tokens, just render logged-out for this load rather than
        // destroying the session. Only a definitive 401 (dead
        // refresh token) ends it.
        useAuthStore.setState({ user: null, loading: false });
        return;
      } catch {
        useAuthStore.setState({ user: null, loading: false });
        return;
      }
    }
  })().finally(() => {
    restorePromise = null;
  });
  return restorePromise;
}

restoreSession();

// Cross-tab session sync (same browser): a logout in another tab
// logs this tab out; a login/rotation in another tab is adopted so
// this tab never acts on a dead or previous-account session.
initAuthSync();
onAuthSessionChange((event) => {
  if (event.type === 'external-logout') {
    useAuthStore.setState({ user: null, loading: false });
    return;
  }
  if (event.type === 'external-token' && !event.adopted) {
    // Another tab logged in (or rotated while our access token was
    // expired): restore against the adopted token.
    restoreSession();
    return;
  }
  if (event.type === 'adopted-refresh' && useAuthStore.getState().user) {
    // We refreshed with a token another tab wrote; the account may
    // have changed. Revalidate identity without clearing anything
    // on failure.
    if (!isAccessTokenValid()) return;
    fetch(`${API_BASE_URL}/api/auth/me`, {
      headers: { Authorization: `Bearer ${getAccessToken()}` },
    })
      .then(async (res) => {
        if (!res.ok) return;
        const account = await res.json();
        useAuthStore.setState({ user: normalizeUser(account) });
      })
      .catch(() => {});
  }
});

export default useAuthStore;

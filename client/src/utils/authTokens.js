// JWT token storage for the SPA.
//
// The short-lived access token (30 min) lives in memory only. The
// refresh token (7 days, rotated + blacklisted on every use) is kept in
// localStorage so sessions survive reloads. Tradeoff: localStorage is
// readable by any script running on this origin, so an XSS bug could
// steal the refresh token; rotation/blacklisting limits replay, and
// logout revokes it server-side. The alternative (httpOnly cookie)
// would need CSRF handling and same-site API hosting.
import { API_BASE_URL } from './api.js';

const REFRESH_TOKEN_KEY = 'goalign_refresh_token';

let accessToken = null;
let refreshPromise = null;

export function getAccessToken() {
  return accessToken;
}

export function getRefreshToken() {
  try {
    return window.localStorage.getItem(REFRESH_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setTokens({ access, refresh } = {}) {
  if (access) accessToken = access;
  if (refresh) {
    try {
      window.localStorage.setItem(REFRESH_TOKEN_KEY, refresh);
    } catch {
      // Storage unavailable (private mode): session lasts for this tab.
    }
  }
}

export function clearTokens() {
  accessToken = null;
  try {
    window.localStorage.removeItem(REFRESH_TOKEN_KEY);
  } catch {
    // Nothing to clear if storage is unavailable.
  }
}

/**
 * Exchange the stored refresh token for a new access token (the backend
 * rotates and blacklists the old refresh token). Concurrent callers
 * share one in-flight request. Resolves to the new access token, or
 * null if there is no usable refresh token.
 */
export function refreshAccessToken() {
  if (refreshPromise) return refreshPromise;
  const refresh = getRefreshToken();
  if (!refresh) return Promise.resolve(null);

  refreshPromise = (async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh }),
      });
      if (!res.ok) {
        // Only a definitive rejection (400/401: expired, invalid or
        // blacklisted token) destroys the session. A 429 or 5xx is
        // transient -- clearing here logged users out on rate-limit
        // or a brief backend hiccup.
        if (res.status === 400 || res.status === 401) {
          clearTokens();
        }
        return null;
      }
      const data = await res.json();
      setTokens(data);
      return data.access || null;
    } catch {
      return null;
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

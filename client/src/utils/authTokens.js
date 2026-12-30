// JWT token storage for the SPA.
//
// The short-lived access token (30 min) lives in memory only. The
// refresh token (30 days sliding, rotated + blacklisted on every use)
// is kept in localStorage when "Remember me" is checked (the default)
// so sessions survive reloads and browser restarts; unchecked it goes
// to sessionStorage and ends when the browser closes. Tradeoff:
// localStorage is
// readable by any script running on this origin, so an XSS bug could
// steal the refresh token; rotation/blacklisting limits replay, and
// logout revokes it server-side. The alternative (httpOnly cookie)
// would need CSRF handling and same-site API hosting.
//
// Same-browser multi-tab safety: rotation means two tabs refreshing at
// once with the same token race -- the first rotates and blacklists
// it, the second gets a 401. That 401 must never destroy the session:
// refreshes are serialized across tabs with the Web Locks API when
// available, the stored token is re-read inside the lock, and a
// rejection only clears storage when the rejected token is still the
// stored one. If a newer token exists (another tab rotated), we retry
// once with it instead of logging the user out.
import { API_BASE_URL } from './api.js';

const REFRESH_TOKEN_KEY = 'goalign_refresh_token';
const REFRESH_LOCK_NAME = 'goalign-refresh';
// Refresh proactively this long before the access token expires so an
// active user never hits a dead session mid-action.
const PROACTIVE_LEAD_MS = 5 * 60 * 1000;
const FALLBACK_ACCESS_LIFETIME_MS = 30 * 60 * 1000;
const TRANSIENT_RETRY_MS = 60 * 1000;

function webStorage(area) {
  return {
    get() {
      try {
        return window[area].getItem(REFRESH_TOKEN_KEY);
      } catch {
        return null;
      }
    },
    set(value) {
      try {
        window[area].setItem(REFRESH_TOKEN_KEY, value);
      } catch {
        // Storage unavailable (private mode): session lasts for this tab.
      }
    },
    remove() {
      try {
        window[area].removeItem(REFRESH_TOKEN_KEY);
      } catch {
        // Nothing to clear if storage is unavailable.
      }
    },
  };
}

function browserStorages() {
  return {
    persistent: webStorage('localStorage'),
    session: webStorage('sessionStorage'),
  };
}

/**
 * What the header should show. While the session is restoring and a
 * refresh token exists, show a neutral placeholder: flashing
 * Log In/Sign Up looks exactly like a logout to the user. With no
 * stored token there is nothing to restore, so Log In shows at once.
 */
export function resolveAuthHeaderState({ user, loading, hasStoredToken }) {
  if (user) return 'authenticated';
  if (loading && hasStoredToken) return 'restoring';
  return 'anonymous';
}

// Scheduling only: read the exp claim without verifying the signature
// (the backend verifies on every request).
function accessExpiryMs(token) {
  try {
    const payload = token.split('.')[1];
    const json = atob(payload.replace(/-/g, '+').replace(/_/g, '/'));
    const { exp } = JSON.parse(json);
    return typeof exp === 'number' ? exp * 1000 : null;
  } catch {
    return null;
  }
}

/**
 * Token manager factory. The app uses the default singleton below;
 * tests create one manager per simulated tab sharing one storage.
 *
 * deps: { storage | storages {persistent, session}, fetchFn,
 *         apiBaseUrl, locks, setTimeoutFn, clearTimeoutFn, nowFn }
 * A single `storage` dep (tests) acts as the persistent store.
 */
export function createAuthTokenManager(deps = {}) {
  const storages =
    deps.storages ||
    (deps.storage
      ? { persistent: deps.storage, session: deps.sessionStorage || null }
      : browserStorages());
  // Active store follows where the token actually lives: a token in
  // sessionStorage means this tab chose "do not remember me".
  function activeStorage() {
    if (storages.session && storages.session.get()) return storages.session;
    return storages.persistent;
  }
  const storage = {
    get: () =>
      (storages.session && storages.session.get()) ||
      storages.persistent.get(),
    set: (value) => activeStorage().set(value),
    remove: () => {
      storages.persistent.remove();
      if (storages.session) storages.session.remove();
    },
  };
  const isSessionMode = () =>
    Boolean(storages.session && storages.session.get());
  const fetchFn = deps.fetchFn || ((...args) => fetch(...args));
  const apiBaseUrl = deps.apiBaseUrl ?? API_BASE_URL;
  const locks =
    deps.locks !== undefined
      ? deps.locks
      : typeof navigator !== 'undefined'
        ? navigator.locks
        : null;
  const setTimeoutFn = deps.setTimeoutFn || setTimeout;
  const clearTimeoutFn = deps.clearTimeoutFn || clearTimeout;
  const nowFn = deps.nowFn || Date.now;

  let accessToken = null;
  let accessExpiresAt = null;
  let accessIssuedAt = 0;
  // The refresh token this tab last wrote or adopted. When storage
  // holds a different one, another tab rotated (or logged in) and our
  // access token may belong to the previous session.
  let knownRefreshToken = null;
  let refreshPromise = null;
  let proactiveTimer = null;
  const listeners = new Set();

  function emit(event) {
    for (const listener of listeners) {
      try {
        listener(event);
      } catch {
        // A broken listener must not break token handling.
      }
    }
  }

  function onSessionChange(listener) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }

  function isAccessTokenValid() {
    return Boolean(
      accessToken && accessExpiresAt && accessExpiresAt > nowFn() + 30_000
    );
  }

  function cancelProactiveRefresh() {
    if (proactiveTimer !== null) {
      clearTimeoutFn(proactiveTimer);
      proactiveTimer = null;
    }
  }

  function scheduleProactiveRefresh() {
    cancelProactiveRefresh();
    if (!storage.get()) return;
    const expiry =
      accessExpiresAt || nowFn() + FALLBACK_ACCESS_LIFETIME_MS;
    const delay = Math.max(expiry - PROACTIVE_LEAD_MS - nowFn(), 1000);
    proactiveTimer = setTimeoutFn(() => {
      proactiveTimer = null;
      refreshAccessToken().then((token) => {
        // Transient failure (offline, 429, 5xx): the stored session
        // survives, so try again shortly instead of letting the
        // access token lapse silently.
        if (!token && storage.get()) {
          proactiveTimer = setTimeoutFn(() => {
            proactiveTimer = null;
            scheduleProactiveRefresh();
            refreshAccessToken();
          }, TRANSIENT_RETRY_MS);
        }
      });
    }, delay);
  }

  // remember: true -> localStorage (survives browser restart),
  // false -> sessionStorage (this browser session only). Omitted
  // (refresh rotation, password change) keeps the current mode.
  function setTokens({ access, refresh } = {}, { remember } = {}) {
    if (access) {
      accessToken = access;
      accessExpiresAt = accessExpiryMs(access);
      accessIssuedAt = nowFn();
    }
    if (refresh) {
      knownRefreshToken = refresh;
      if (remember === false && storages.session) {
        storages.persistent.remove();
        storages.session.set(refresh);
      } else if (remember === true) {
        if (storages.session) storages.session.remove();
        storages.persistent.set(refresh);
      } else {
        storage.set(refresh);
      }
    }
    if (access || refresh) scheduleProactiveRefresh();
  }

  function clearTokens() {
    accessToken = null;
    accessExpiresAt = null;
    knownRefreshToken = null;
    cancelProactiveRefresh();
    storage.remove();
  }

  // Clear only if the stored token is still the one that was
  // rejected. If another tab already rotated, storage holds a newer
  // valid token and clearing it would log every tab out.
  function clearTokensIfMatches(rejectedToken) {
    if (storage.get() === rejectedToken) {
      clearTokens();
      return true;
    }
    return false;
  }

  async function attemptRefresh(startedAt) {
    // Initial attempt plus one bounded retry with the newest stored
    // token when a rejection turns out to be a rotation race.
    for (let attempt = 0; attempt < 2; attempt += 1) {
      // Re-read inside the lock: another tab may have rotated while
      // we waited, and its token is the only valid one now.
      const refresh = storage.get();
      if (!refresh) return null;

      // Another tab refreshed this tab (storage-event adoption) while
      // we waited for the lock: reuse that access token instead of
      // rotating again.
      if (
        accessIssuedAt > startedAt &&
        isAccessTokenValid() &&
        knownRefreshToken === refresh
      ) {
        return accessToken;
      }

      const adoptedFromOtherTab =
        knownRefreshToken !== null && knownRefreshToken !== refresh;

      let res;
      try {
        res = await fetchFn(`${apiBaseUrl}/api/auth/refresh`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ refresh }),
        });
      } catch {
        return null; // Network error: session survives for a retry.
      }

      if (!res.ok) {
        // Only a definitive rejection (400/401: expired, invalid or
        // blacklisted token) can destroy the session. A 429 or 5xx
        // is transient.
        if (res.status === 400 || res.status === 401) {
          if (clearTokensIfMatches(refresh)) return null;
          // A newer token exists: this was a rotation race, not a
          // dead session. Retry once with the newest stored token.
          continue;
        }
        return null;
      }

      const data = await res.json();
      setTokens(data);
      if (adoptedFromOtherTab) {
        // The session may now belong to a different account (login
        // in another tab); let the store revalidate the user.
        emit({ type: 'adopted-refresh' });
      }
      return data.access || null;
    }
    // Still racing after the bounded retry: keep the stored session,
    // the next refresh (proactive timer or next 401) will settle it.
    return null;
  }

  /**
   * Exchange the stored refresh token for a new access token (the
   * backend rotates and blacklists the old refresh token). Concurrent
   * callers in this tab share one in-flight request, and the Web
   * Locks API serializes refreshes across tabs of the same browser.
   * Resolves to the new access token, or null if there is no usable
   * refresh token.
   */
  function refreshAccessToken() {
    if (refreshPromise) return refreshPromise;
    if (!storage.get()) return Promise.resolve(null);
    const startedAt = nowFn();

    const run = () => attemptRefresh(startedAt);
    refreshPromise = (async () => {
      try {
        if (locks && typeof locks.request === 'function') {
          return await locks.request(REFRESH_LOCK_NAME, run);
        }
        return await run();
      } catch {
        // Lock unavailable/aborted: the stale-token guard in
        // attemptRefresh still protects the session.
        return run();
      } finally {
        refreshPromise = null;
      }
    })();
    return refreshPromise;
  }

  /**
   * React to another tab writing the refresh token (storage events
   * only fire in tabs other than the writer).
   */
  function handleStorageEvent(event) {
    if (!event || event.key !== REFRESH_TOKEN_KEY) return;
    // Session-mode tabs (remember me unchecked) are deliberately not
    // synced with other tabs: a persistent login/logout elsewhere
    // must not adopt into or kill this tab's session.
    if (isSessionMode()) return;
    const newValue = event.newValue || null;

    if (!newValue) {
      // Logged out in another tab: drop this tab's session too,
      // without touching storage (already removed).
      accessToken = null;
      accessExpiresAt = null;
      knownRefreshToken = null;
      cancelProactiveRefresh();
      emit({ type: 'external-logout' });
      return;
    }

    if (newValue === knownRefreshToken) return;
    knownRefreshToken = newValue;

    if (isAccessTokenValid()) {
      // Normal rotation by another tab. Our access token is still
      // good; adopting the new refresh token is enough. Refreshing
      // here would make tabs rotate each other's tokens forever.
      scheduleProactiveRefresh();
      emit({ type: 'external-token', adopted: true });
      return;
    }

    // No usable access token (fresh tab, expired, or a login in
    // another tab): mint one from the adopted token. The store
    // listens for this to restore/revalidate the user.
    accessToken = null;
    accessExpiresAt = null;
    emit({ type: 'external-token', adopted: false });
    refreshAccessToken();
  }

  // Refresh when the tab becomes visible/focused and the access
  // token is gone or about to expire (timers are throttled in
  // background tabs, so the proactive timer may fire late).
  function refreshIfStale() {
    if (!storage.get()) return;
    if (
      !accessToken ||
      !accessExpiresAt ||
      accessExpiresAt - nowFn() <= PROACTIVE_LEAD_MS
    ) {
      refreshAccessToken();
    }
  }

  return {
    getAccessToken: () => accessToken,
    getRefreshToken: () => storage.get(),
    hasStoredToken: () => Boolean(storage.get()),
    isSessionMode,
    isAccessTokenValid,
    setTokens,
    clearTokens,
    clearTokensIfMatches,
    refreshAccessToken,
    handleStorageEvent,
    refreshIfStale,
    onSessionChange,
    dispose: cancelProactiveRefresh,
  };
}

const defaultManager = createAuthTokenManager();

export const getAccessToken = defaultManager.getAccessToken;
export const getRefreshToken = defaultManager.getRefreshToken;
export const hasStoredToken = defaultManager.hasStoredToken;
export const isAccessTokenValid = defaultManager.isAccessTokenValid;
export const setTokens = defaultManager.setTokens;
export const clearTokens = defaultManager.clearTokens;
export const clearTokensIfMatches = defaultManager.clearTokensIfMatches;
export const refreshAccessToken = defaultManager.refreshAccessToken;
export const onAuthSessionChange = defaultManager.onSessionChange;

/**
 * Wire cross-tab sync for the app: storage events from other tabs,
 * plus a staleness check when this tab regains visibility/focus.
 * Call once at startup.
 */
export function initAuthSync() {
  if (typeof window === 'undefined') return () => {};
  const onStorage = (event) => defaultManager.handleStorageEvent(event);
  const onVisible = () => {
    if (document.visibilityState === 'visible') {
      defaultManager.refreshIfStale();
    }
  };
  const onFocus = () => defaultManager.refreshIfStale();
  window.addEventListener('storage', onStorage);
  document.addEventListener('visibilitychange', onVisible);
  window.addEventListener('focus', onFocus);
  return () => {
    window.removeEventListener('storage', onStorage);
    document.removeEventListener('visibilitychange', onVisible);
    window.removeEventListener('focus', onFocus);
  };
}

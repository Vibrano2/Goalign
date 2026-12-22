import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import { API_BASE_URL } from './utils/api.js'
import {
  clearTokens,
  getAccessToken,
  getRefreshToken,
  refreshAccessToken,
} from './utils/authTokens.js'
import useAuthStore from './store/useAuthStore.js'

// Attach the JWT access token to Goalign API requests only. The backend
// derives identity exclusively from this verified token; user IDs in
// request bodies/URLs are not trusted. The token must never be sent to
// third-party origins, so matching is by exact API base / relative /api.
// On a 401, one refresh is attempted and the original request retried
// once; if refresh fails the session is cleared and the user is sent
// to the login page.
const originalFetch = window.fetch;

function isGoalignApiRequest(resource) {
  if (typeof resource !== 'string') return false;
  return resource.startsWith(`${API_BASE_URL}/api`) || resource.startsWith('/api/');
}

// Credential endpoints never carry an access token and never trigger
// the refresh-and-retry flow (that would recurse).
function isCredentialEndpoint(resource) {
  return /\/api\/auth\/(login|register|refresh)(\/|\?|$)/.test(resource);
}

function withAccessToken(config) {
  const token = getAccessToken();
  if (!token) return config;
  const headers = new Headers((config && config.headers) || {});
  headers.set('Authorization', `Bearer ${token}`);
  return { ...(config || {}), headers };
}

async function fetchWithAuth(args, retried) {
  const [resource, config] = args;
  const isApi = isGoalignApiRequest(resource);
  const isCredential = isApi && isCredentialEndpoint(resource);

  const response = await originalFetch(
    resource,
    isApi && !isCredential ? withAccessToken(config) : config
  );

  if (
    response.status !== 401 ||
    !isApi ||
    isCredential ||
    retried ||
    !getRefreshToken()
  ) {
    return response;
  }

  const newAccessToken = await refreshAccessToken();
  if (!newAccessToken) {
    if (getRefreshToken()) {
      // Transient refresh failure (429/5xx/network): the stored
      // session is still valid, so don't clear it or bounce to
      // /login -- surface the original 401 and let a reload retry.
      return response;
    }
    clearTokens();
    useAuthStore.setState({ user: null, loading: false });
    if (!['/login', '/register'].includes(window.location.pathname)) {
      window.location.assign('/login');
    }
    return response;
  }
  return fetchWithAuth(args, true);
}

window.fetch = (...args) => fetchWithAuth(args, false);

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)

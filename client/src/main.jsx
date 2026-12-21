import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import { auth } from './firebase'
import { API_BASE_URL } from './utils/api.js'

// Attach the Firebase ID token to Goalign API requests only. The backend
// derives identity exclusively from this verified token; user IDs in
// request bodies/URLs are not trusted. The token must never be sent to
// third-party origins, so matching is by exact API base / relative /api.
const originalFetch = window.fetch;

function isGoalignApiRequest(resource) {
  if (typeof resource !== 'string') return false;
  return resource.startsWith(`${API_BASE_URL}/api`) || resource.startsWith('/api/');
}

window.fetch = async (...args) => {
  let [resource, config] = args;

  if (isGoalignApiRequest(resource) && auth.currentUser) {
    const token = await auth.currentUser.getIdToken();
    config = config || {};
    const headers = new Headers(config.headers || {});
    headers.set('Authorization', `Bearer ${token}`);
    config = { ...config, headers };
    args = [resource, config];
  }

  return originalFetch(...args);
};

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)

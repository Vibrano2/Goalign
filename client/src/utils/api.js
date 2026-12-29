// Centralized API configuration and client for Goalign.
//
// Production: set VITE_API_BASE_URL at BUILD time (e.g.
// https://api.goaling.us). Without it the bundle uses same-origin
// relative requests -- it must never silently fall back to some
// other deployment's backend (audit H10). Local dev (vite on
// localhost) defaults to the local Django server.
// Optional chaining keeps this module importable under plain Node
// (unit tests), where import.meta.env does not exist.
const configured = (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/$/, '');

export const API_BASE_URL =
  configured ||
  (typeof window !== 'undefined' &&
  (window.location.hostname === 'localhost' ||
    window.location.hostname === '127.0.0.1')
    ? 'http://localhost:8000'
    : '');

/**
 * Standardized fetch helper that prefixes relative API endpoints with the API_BASE_URL.
 *
 * @param {string} endpoint - e.g. '/api/wallet/balances/1'
 * @param {RequestInit} [options={}] - Standard fetch options
 * @returns {Promise<Response>}
 */
export async function apiFetch(endpoint, options = {}) {
  const url = endpoint.startsWith('http') ? endpoint : `${API_BASE_URL}${endpoint.startsWith('/') ? '' : '/'}${endpoint}`;
  return fetch(url, options);
}

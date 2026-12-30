// Two-tab session race tests for authTokens. Run: npm test
// (node --test, no extra dependencies).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  createAuthTokenManager,
  resolveAuthHeaderState,
} from './authTokens.js';

function makeAccessToken(expiresInSeconds = 1800) {
  const payload = Buffer.from(
    JSON.stringify({ exp: Math.floor(Date.now() / 1000) + expiresInSeconds })
  ).toString('base64url');
  return `header.${payload}.signature`;
}

// Shared localStorage stand-in: both tab managers see one store,
// exactly like two tabs of the same browser.
function makeSharedStorage(initial) {
  const map = new Map();
  if (initial) map.set('token', initial);
  return {
    get: () => map.get('token') ?? null,
    set: (value) => map.set('token', value),
    remove: () => map.delete('token'),
  };
}

// Backend stand-in with rotation + blacklist: each refresh token is
// single-use; presenting a rotated/blacklisted one is a 401.
function makeBackend(initialRefresh) {
  let currentRefresh = initialRefresh;
  let counter = 0;
  const calls = [];
  const fetchFn = async (url, options) => {
    const { refresh } = JSON.parse(options.body);
    calls.push(refresh);
    // Yield so concurrent tab refreshes genuinely interleave.
    await new Promise((resolve) => setTimeout(resolve, 5));
    if (refresh !== currentRefresh) {
      return { ok: false, status: 401, json: async () => ({}) };
    }
    counter += 1;
    currentRefresh = `refresh-${counter}`;
    return {
      ok: true,
      status: 200,
      json: async () => ({
        access: makeAccessToken(),
        refresh: currentRefresh,
      }),
    };
  };
  return { fetchFn, calls, current: () => currentRefresh };
}

// Web Locks stand-in: requests run one at a time, in order.
function makeLocks() {
  let chain = Promise.resolve();
  return {
    request(name, callback) {
      const run = chain.then(callback, callback);
      chain = run.then(
        () => {},
        () => {}
      );
      return run;
    },
  };
}

function makeTab(storage, backend, extra = {}) {
  return createAuthTokenManager({
    storage,
    fetchFn: backend.fetchFn,
    apiBaseUrl: 'https://api.example.test',
    locks: null,
    ...extra,
  });
}

test('two tabs refreshing with Web Locks both keep the session', async () => {
  const storage = makeSharedStorage('refresh-0');
  const backend = makeBackend('refresh-0');
  const locks = makeLocks();
  const tabA = makeTab(storage, backend, { locks });
  const tabB = makeTab(storage, backend, { locks });

  const [accessA, accessB] = await Promise.all([
    tabA.refreshAccessToken(),
    tabB.refreshAccessToken(),
  ]);

  assert.ok(accessA, 'tab A got an access token');
  assert.ok(accessB, 'tab B got an access token');
  assert.equal(storage.get(), backend.current());
  tabA.dispose();
  tabB.dispose();
});

test('stale tab 401 without locks does not clear the newer token', async () => {
  const storage = makeSharedStorage('refresh-0');
  const backend = makeBackend('refresh-0');
  const tabA = makeTab(storage, backend);
  const tabB = makeTab(storage, backend);

  // Both tabs read refresh-0 and refresh at the same time. One wins
  // and rotates; the other presents the blacklisted token, gets a
  // 401, and must recover with the newest stored token instead of
  // clearing it (the reported same-browser logout).
  const [accessA, accessB] = await Promise.all([
    tabA.refreshAccessToken(),
    tabB.refreshAccessToken(),
  ]);

  assert.ok(accessA, 'tab A recovered an access token');
  assert.ok(accessB, 'tab B recovered an access token');
  assert.ok(storage.get(), 'stored refresh token was not cleared');
  assert.equal(storage.get(), backend.current());
  tabA.dispose();
  tabB.dispose();
});

test('definitive rejection of the stored token clears the session', async () => {
  const storage = makeSharedStorage('refresh-dead');
  const backend = makeBackend('refresh-other');
  const tab = makeTab(storage, backend);

  const access = await tab.refreshAccessToken();

  assert.equal(access, null);
  assert.equal(storage.get(), null);
  tab.dispose();
});

test('transient 500 keeps the stored session', async () => {
  const storage = makeSharedStorage('refresh-0');
  const tab = createAuthTokenManager({
    storage,
    apiBaseUrl: 'https://api.example.test',
    locks: null,
    fetchFn: async () => ({ ok: false, status: 500, json: async () => ({}) }),
  });

  assert.equal(await tab.refreshAccessToken(), null);
  assert.equal(storage.get(), 'refresh-0');
  tab.dispose();
});

test('external logout clears this tab and notifies the store', async () => {
  const storage = makeSharedStorage('refresh-0');
  const backend = makeBackend('refresh-0');
  const tab = makeTab(storage, backend);
  tab.setTokens({ access: makeAccessToken(), refresh: 'refresh-0' });
  const events = [];
  tab.onSessionChange((event) => events.push(event.type));

  storage.remove(); // other tab logged out
  tab.handleStorageEvent({
    key: 'goalign_refresh_token',
    newValue: null,
    oldValue: 'refresh-0',
  });

  assert.equal(tab.getAccessToken(), null);
  assert.deepEqual(events, ['external-logout']);
  tab.dispose();
});

test('rotation by another tab is adopted without rotating again', async () => {
  const storage = makeSharedStorage('refresh-0');
  const backend = makeBackend('refresh-0');
  const tab = makeTab(storage, backend);
  tab.setTokens({ access: makeAccessToken(), refresh: 'refresh-0' });

  // Other tab rotated refresh-0 -> refresh-1.
  storage.set('refresh-1');
  tab.handleStorageEvent({
    key: 'goalign_refresh_token',
    newValue: 'refresh-1',
    oldValue: 'refresh-0',
  });
  await new Promise((resolve) => setTimeout(resolve, 20));

  assert.equal(backend.calls.length, 0, 'no ping-pong rotation');
  assert.ok(tab.isAccessTokenValid());
  tab.dispose();
});

test('login in another tab is adopted when this tab has no session', async () => {
  const storage = makeSharedStorage(null);
  const backend = makeBackend('refresh-0');
  const tab = makeTab(storage, backend);
  const events = [];
  tab.onSessionChange((event) => events.push(event.type));

  storage.set('refresh-0'); // other tab logged in
  tab.handleStorageEvent({
    key: 'goalign_refresh_token',
    newValue: 'refresh-0',
    oldValue: null,
  });
  await new Promise((resolve) => setTimeout(resolve, 20));

  assert.ok(tab.getAccessToken(), 'adopted session minted an access token');
  assert.equal(storage.get(), backend.current());
  assert.ok(events.includes('external-token'));
  tab.dispose();
});

test('proactive refresh is scheduled before access expiry', async () => {
  const storage = makeSharedStorage('refresh-0');
  const backend = makeBackend('refresh-0');
  const timers = [];
  const tab = makeTab(storage, backend, {
    setTimeoutFn: (fn, delay) => {
      timers.push({ fn, delay });
      return timers.length;
    },
    clearTimeoutFn: () => {},
  });

  tab.setTokens({ access: makeAccessToken(1800), refresh: 'refresh-0' });

  assert.equal(timers.length, 1);
  // 30 min lifetime minus 5 min lead, with scheduling slack.
  assert.ok(timers[0].delay > 24 * 60 * 1000);
  assert.ok(timers[0].delay <= 25 * 60 * 1000);

  await timers[0].fn();
  assert.equal(backend.calls.length, 1, 'timer fired a refresh');
  assert.ok(tab.getAccessToken());
  tab.dispose();
});

test('remember me checked stores in persistent, unchecked in session', async () => {
  const persistent = makeSharedStorage(null);
  const session = makeSharedStorage(null);
  const backend = makeBackend('refresh-0');
  const tab = createAuthTokenManager({
    storages: { persistent, session },
    fetchFn: backend.fetchFn,
    apiBaseUrl: 'https://api.example.test',
    locks: null,
  });

  tab.setTokens(
    { access: makeAccessToken(), refresh: 'refresh-0' },
    { remember: false }
  );
  assert.equal(session.get(), 'refresh-0');
  assert.equal(persistent.get(), null);
  assert.equal(tab.isSessionMode(), true);

  // Rotation keeps session mode (no remember flag on refresh).
  await tab.refreshAccessToken();
  assert.equal(session.get(), backend.current());
  assert.equal(persistent.get(), null);

  // Checking remember me next login moves it to persistent only.
  tab.setTokens(
    { access: makeAccessToken(), refresh: backend.current() },
    { remember: true }
  );
  assert.equal(persistent.get(), backend.current());
  assert.equal(session.get(), null);
  assert.equal(tab.isSessionMode(), false);

  tab.clearTokens();
  assert.equal(persistent.get(), null);
  assert.equal(session.get(), null);
  tab.dispose();
});

test('session-mode tab ignores persistent logout in another tab', async () => {
  const persistent = makeSharedStorage(null);
  const session = makeSharedStorage('refresh-0');
  const backend = makeBackend('refresh-0');
  const tab = createAuthTokenManager({
    storages: { persistent, session },
    fetchFn: backend.fetchFn,
    apiBaseUrl: 'https://api.example.test',
    locks: null,
  });
  tab.setTokens({ access: makeAccessToken(), refresh: 'refresh-0' }, { remember: false });
  const events = [];
  tab.onSessionChange((e) => events.push(e.type));

  tab.handleStorageEvent({
    key: 'goalign_refresh_token',
    newValue: null,
    oldValue: 'other-tab-token',
  });

  assert.ok(tab.getAccessToken(), 'session tab stays logged in');
  assert.deepEqual(events, []);
  tab.dispose();
});

test('transient 429 and network failure keep the stored session', async () => {
  for (const fetchFn of [
    async () => ({ ok: false, status: 429, json: async () => ({}) }),
    async () => { throw new Error('offline'); },
  ]) {
    const storage = makeSharedStorage('refresh-0');
    const tab = createAuthTokenManager({
      storage,
      fetchFn,
      apiBaseUrl: 'https://api.example.test',
      locks: null,
    });
    assert.equal(await tab.refreshAccessToken(), null);
    assert.equal(storage.get(), 'refresh-0');
    tab.dispose();
  }
});

test('header state: restoring placeholder only with stored token', () => {
  assert.equal(
    resolveAuthHeaderState({ user: null, loading: true, hasStoredToken: true }),
    'restoring'
  );
  assert.equal(
    resolveAuthHeaderState({ user: null, loading: true, hasStoredToken: false }),
    'anonymous'
  );
  assert.equal(
    resolveAuthHeaderState({ user: { id: 1 }, loading: true, hasStoredToken: true }),
    'authenticated'
  );
  assert.equal(
    resolveAuthHeaderState({ user: null, loading: false, hasStoredToken: true }),
    'anonymous'
  );
});

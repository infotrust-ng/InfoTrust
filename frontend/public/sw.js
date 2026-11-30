/*
 * infoTrust service worker.
 *
 * Guarantees:
 *  - A cached application shell is only ever paired with the fingerprinted
 *    assets it references (both are captured atomically at install time, per build).
 *  - HTML is never returned for a script/style/asset request, and HTML is never
 *    stored under a non-navigation URL (prevents "MIME type text/html" white screens).
 *  - Navigations are network-first with a timeout and fall back to the cached shell,
 *    so the app keeps working offline.
 *  - API traffic, authenticated requests and cross-origin requests are never cached.
 *  - Updates delete only caches owned by this worker; localStorage, IndexedDB and any
 *    other application data are never touched.
 *
 * The BUILD literal below is rewritten at build time by the `infotrust-sw-build`
 * Vite plugin (see vite.config.ts). The fallback keeps the file valid when unprocessed.
 */
const BUILD = /*__INFOTRUST_BUILD__*/ { id: 'dev', precache: [] } /*__INFOTRUST_BUILD_END__*/;

const CACHE_PREFIX = 'infotrust-';
const SHELL_CACHE = `${CACHE_PREFIX}shell-${BUILD.id}`;
const ASSET_CACHE = `${CACHE_PREFIX}assets-${BUILD.id}`;
const RUNTIME_CACHE = `${CACHE_PREFIX}runtime-v1`;
// Records which builds were activated, so the previous build can be retained.
const META_CACHE = `${CACHE_PREFIX}meta`;
const BUILD_HISTORY_URL = '/__infotrust_builds__';
// Current build plus the one before it. A tab whose page is still controlled by the
// previous worker (e.g. a navigation in flight during activation) keeps a complete
// shell + asset set, so it can never be left with a shell whose scripts were deleted.
const RETAINED_BUILDS = 2;
// Caches created by earlier workers of this app. Removed on activate.
const LEGACY_CACHES = ['verify-v1'];
const SHELL_URL = '/index.html';
const NAVIGATION_TIMEOUT_MS = 6000;
const RUNTIME_CACHE_MAX_ENTRIES = 40;

const isHtml = (response) => (response.headers.get('content-type') || '').includes('text/html');

const isNeverCached = (url, request) =>
  url.origin !== self.location.origin ||
  url.pathname.startsWith('/api/') ||
  url.pathname === '/metrics' ||
  url.pathname === '/sw.js' ||
  request.headers.has('authorization');

function extractShellAssets(html) {
  const found = new Set();
  const re = /(?:src|href)=["'](\/assets\/[^"'?#]+)["']/g;
  let match;
  while ((match = re.exec(html)) !== null) found.add(match[1]);
  return [...found];
}

async function fetchValidated(url, { expectHtml }) {
  const response = await fetch(new Request(url, { cache: 'reload', credentials: 'same-origin' }));
  if (!response.ok) throw new Error(`precache ${url}: HTTP ${response.status}`);
  if (expectHtml !== isHtml(response)) throw new Error(`precache ${url}: unexpected content-type`);
  return response;
}

self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      // Shell and its assets are fetched and validated together. If any piece fails
      // (e.g. a deployment happened mid-install) the install fails and the previous,
      // internally consistent worker keeps serving.
      const shellResponse = await fetchValidated(SHELL_URL, { expectHtml: true });
      const shellHtml = await shellResponse.clone().text();
      const assets = new Set([...extractShellAssets(shellHtml), ...BUILD.precache]);
      const assetResponses = await Promise.all(
        [...assets].map(async (url) => [url, await fetchValidated(url, { expectHtml: false })])
      );
      const [shellCache, assetCache] = await Promise.all([caches.open(SHELL_CACHE), caches.open(ASSET_CACHE)]);
      await Promise.all(assetResponses.map(([url, response]) => assetCache.put(url, response)));
      await shellCache.put(SHELL_URL, shellResponse);
      // No skipWaiting() here: activating at an arbitrary moment can retire the old
      // worker while it is answering a navigation, which stalls that page. The running
      // app promotes this worker at a quiet moment by posting SKIP_WAITING.
    })()
  );
});

// Only the activating worker retires old builds. A still-running older worker must never
// do this, or it would delete the caches a newer worker has just installed.
async function retireOldBuildCaches() {
  const meta = await caches.open(META_CACHE);
  const stored = await meta.match(BUILD_HISTORY_URL);
  let history = [];
  try {
    history = stored ? await stored.json() : [];
  } catch {
    history = [];
  }
  history = [...history.filter((id) => typeof id === 'string' && id !== BUILD.id), BUILD.id].slice(-RETAINED_BUILDS);
  await meta.put(BUILD_HISTORY_URL, new Response(JSON.stringify(history), { headers: { 'Content-Type': 'application/json' } }));

  const keep = new Set([RUNTIME_CACHE, META_CACHE]);
  for (const id of history) {
    keep.add(`${CACHE_PREFIX}shell-${id}`);
    keep.add(`${CACHE_PREFIX}assets-${id}`);
  }
  const keys = await caches.keys();
  await Promise.all(
    keys.filter((key) => key.startsWith(CACHE_PREFIX) && !keep.has(key)).map((key) => caches.delete(key))
  );
}

async function deleteLegacyCaches() {
  await Promise.all(LEGACY_CACHES.map((key) => caches.delete(key)));
}

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      await Promise.all([retireOldBuildCaches(), deleteLegacyCaches()]);
      await self.clients.claim();
    })()
  );
});

self.addEventListener('message', (event) => {
  if (!event.data) return;
  if (event.data.type === 'SKIP_WAITING') {
    event.waitUntil(self.skipWaiting());
  } else if (event.data.type === 'GET_BUILD_ID' && event.ports[0]) {
    event.ports[0].postMessage({ buildId: BUILD.id });
  }
});

// Reads never create caches (caches.open would silently recreate a retired cache).
async function matchIn(cacheName, request) {
  if (!(await caches.has(cacheName))) return undefined;
  return (await caches.open(cacheName)).match(request, { ignoreSearch: true });
}

async function cachedShell() {
  return matchIn(SHELL_CACHE, SHELL_URL);
}

// Fingerprinted URLs are content-addressed, so any retained build's copy is valid.
// Legacy caches are never consulted and cached HTML is never returned as an asset.
async function cachedAsset(request) {
  const own = await matchIn(ASSET_CACHE, request);
  if (own && !isHtml(own)) return own;
  const assetCaches = (await caches.keys()).filter((key) => key.startsWith(`${CACHE_PREFIX}assets-`) && key !== ASSET_CACHE);
  for (const name of assetCaches) {
    const hit = await matchIn(name, request);
    if (hit && !isHtml(hit)) return hit;
  }
  return undefined;
}

function offlineResponse() {
  const body =
    '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">' +
    '<title>infoTrust — offline</title></head><body style="font-family:system-ui,sans-serif;padding:2rem;max-width:36rem;margin:auto">' +
    '<h1>You are offline</h1><p>infoTrust could not reach the network and no offline copy is available yet. ' +
    'Check your connection and try again.</p><button onclick="location.reload()">Try again</button></body></html>';
  return new Response(body, { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' } });
}

async function handleNavigation(request) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), NAVIGATION_TIMEOUT_MS);
  try {
    const response = await fetch(request, { signal: controller.signal });
    if (response.ok || response.status < 500) return response;
    // Server error from the host: prefer the last known-good shell.
    return (await cachedShell()) || response;
  } catch {
    return (await cachedShell()) || offlineResponse();
  } finally {
    clearTimeout(timer);
  }
}

async function handleAsset(request) {
  const cached = await cachedAsset(request);
  if (cached) return cached;
  let response;
  try {
    response = await fetch(request);
  } catch {
    return Response.error();
  }
  // A missing fingerprinted asset must fail loudly, never be answered with HTML.
  if (!response.ok || isHtml(response)) {
    return new Response('', { status: 404, statusText: 'Asset not found' });
  }
  const cache = await caches.open(ASSET_CACHE);
  await cache.put(request, response.clone());
  return response;
}

async function trimCache(cache, maxEntries) {
  const keys = await cache.keys();
  await Promise.all(keys.slice(0, Math.max(0, keys.length - maxEntries)).map((key) => cache.delete(key)));
}

async function handleStatic(event) {
  const { request } = event;
  const cache = await caches.open(RUNTIME_CACHE);
  const cached = await cache.match(request);
  const network = fetch(request)
    .then(async (response) => {
      if (response.ok && response.type === 'basic' && !isHtml(response)) {
        await cache.put(request, response.clone());
        await trimCache(cache, RUNTIME_CACHE_MAX_ENTRIES);
      }
      return response;
    })
    .catch(() => undefined);
  if (cached) {
    event.waitUntil(network);
    return cached;
  }
  return (await network) || Response.error();
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (isNeverCached(url, request)) return;

  if (request.mode === 'navigate') {
    event.respondWith(handleNavigation(request));
    // The pre-versioning worker, if it still controlled another tab, can recreate its
    // cache after activation; sweep legacy caches again on each navigation.
    event.waitUntil(deleteLegacyCaches());
  } else if (url.pathname.startsWith('/assets/')) {
    event.respondWith(handleAsset(request));
  } else {
    event.respondWith(handleStatic(event));
  }
});

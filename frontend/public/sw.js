/*
 * infoTrust service worker: keeps the app shell available offline.
 *
 * - Page loads: network first, falling back to the cached app shell.
 * - Built assets (/assets/*, content-hashed by Vite): cache first.
 * - Google Fonts: cache first.
 * - Other same-origin files (images, manifest): network first, cache fallback.
 * - API requests are NOT handled here. Published feed and report data are
 *   cached in IndexedDB by the app (src/services/offlineCache.ts), so this
 *   worker never stores tokens, submissions or other private responses.
 *
 * Bump SHELL_CACHE when this file's caching rules change.
 */
const SHELL_CACHE = 'infotrust-shell-v2';
const SHELL_URLS = ['/', '/index.html', '/favicon.svg', '/icons.svg', '/manifest.json', '/hero_bg.jpg'];
const FONT_HOSTS = ['fonts.googleapis.com', 'fonts.gstatic.com'];
// Some servers send "Vary: Origin". Module scripts are requested with an
// Origin header and precached copies without one, so ignore Vary when matching.
const MATCH_OPTIONS = { ignoreVary: true };

// Cache the shell plus the hashed JS/CSS that index.html references, so the
// app works offline even if the first visit ended before those files were
// fetched through this worker.
async function precacheShell() {
  const cache = await caches.open(SHELL_CACHE);
  await cache.addAll(SHELL_URLS);
  try {
    const res = await fetch('/index.html', { cache: 'no-store' });
    const html = await res.text();
    const assets = [...new Set(html.match(/\/assets\/[^"'\s)]+/g) || [])];
    if (assets.length) await cache.addAll(assets);
  } catch {
    // Assets will be cached on first use instead.
  }
}

self.addEventListener('install', (event) => {
  event.waitUntil(precacheShell().then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== SHELL_CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

function isCacheable(response) {
  return response && response.ok && (response.type === 'basic' || response.type === 'cors');
}

async function cacheFirst(request) {
  const cached = await caches.match(request, MATCH_OPTIONS);
  if (cached) return cached;
  const response = await fetch(request);
  if (isCacheable(response)) {
    const cache = await caches.open(SHELL_CACHE);
    cache.put(request, response.clone());
  }
  return response;
}

async function networkFirst(request, fallbackUrl) {
  try {
    const response = await fetch(request);
    if (isCacheable(response)) {
      const cache = await caches.open(SHELL_CACHE);
      cache.put(request, response.clone());
    }
    return response;
  } catch (err) {
    const cached = await caches.match(request, MATCH_OPTIONS);
    if (cached) return cached;
    if (fallbackUrl) {
      const fallback = await caches.match(fallbackUrl, MATCH_OPTIONS);
      if (fallback) return fallback;
    }
    throw err;
  }
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);

  // API traffic stays live; the app handles offline fallback for public data.
  if (url.pathname.startsWith('/api/') || url.pathname === '/metrics') return;

  if (FONT_HOSTS.includes(url.hostname)) {
    event.respondWith(cacheFirst(request));
    return;
  }

  if (url.origin !== self.location.origin) return;

  // Vite dev server internals: never cache.
  if (/^\/(@vite|@react-refresh|@fs|src|node_modules)\//.test(url.pathname)) return;

  if (request.mode === 'navigate') {
    event.respondWith(networkFirst(request, '/index.html'));
    return;
  }

  if (url.pathname.startsWith('/assets/')) {
    event.respondWith(cacheFirst(request));
    return;
  }

  event.respondWith(networkFirst(request));
});

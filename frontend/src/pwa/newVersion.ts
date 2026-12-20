/**
 * Tells an open page when the site has been updated.
 *
 * A page that stays open keeps running the code it loaded. The service worker never
 * reloads it (that would lose what someone was typing), so the page asks for itself:
 * when it is shown again, comes back online, every 15 minutes, and when a new service
 * worker takes over. It fetches the live homepage and compares the script it names
 * with its own. Only a real difference counts, so a page that has just loaded the new
 * build is never told to refresh.
 */
const CHECK_INTERVAL_MS = 15 * 60 * 1000;
const MIN_GAP_MS = 60 * 1000;

/** The fingerprinted module scripts a page's HTML loads, e.g. "/assets/index-AbC123.js". */
export function moduleScripts(html: string): string[] {
  const found = new Set<string>();
  for (const tag of html.match(/<script\b[^>]*>/gi) ?? []) {
    if (!/type=["']module["']/i.test(tag)) continue;
    const src = tag.match(/src=["']([^"']+)["']/i)?.[1];
    if (src) found.add(new URL(src, 'https://infotrust.invalid').pathname);
  }
  return [...found].sort();
}

/** True only if the live page names scripts, and they are not the ones running here. */
export function isNewVersion(liveHtml: string, running: string[]): boolean {
  const live = moduleScripts(liveHtml);
  if (!live.length || !running.length) return false;
  const mine = [...new Set(running)].sort();
  return live.length !== mine.length || live.some((src, index) => src !== mine[index]);
}

function runningScripts(): string[] {
  return [...document.querySelectorAll<HTMLScriptElement>('script[type="module"][src]')].map(
    (script) => new URL(script.src).pathname
  );
}

/** Calls `onNewVersion` once when a newer build is live. Returns a function that stops watching. */
export function watchForNewVersion(onNewVersion: () => void): () => void {
  let lastCheck = Date.now();
  let found = false;
  const check = async () => {
    if (found || !navigator.onLine || Date.now() - lastCheck < MIN_GAP_MS) return;
    lastCheck = Date.now();
    try {
      // A non-navigation request: the service worker passes it to the network, never to its cached shell.
      const response = await fetch(`/?version-check=${Date.now()}`, { cache: 'no-store', credentials: 'same-origin' });
      const type = response.headers.get('content-type') || '';
      if (!response.ok || !type.includes('text/html')) return;
      if (isNewVersion(await response.text(), runningScripts()) && !found) {
        found = true;
        onNewVersion();
      }
    } catch {
      // Offline or the host is unreachable: the next check will try again.
    }
  };
  const whenShown = () => {
    if (document.visibilityState === 'visible') void check();
  };
  const now = () => {
    lastCheck = 0; // a new service worker means a deploy: check straight away
    void check();
  };
  document.addEventListener('visibilitychange', whenShown);
  window.addEventListener('online', whenShown);
  navigator.serviceWorker?.addEventListener('controllerchange', now);
  const timer = window.setInterval(() => void check(), CHECK_INTERVAL_MS);
  return () => {
    document.removeEventListener('visibilitychange', whenShown);
    window.removeEventListener('online', whenShown);
    navigator.serviceWorker?.removeEventListener('controllerchange', now);
    window.clearInterval(timer);
  };
}

/**
 * Registers the offline service worker in production builds and keeps it current for
 * long-lived and returning sessions.
 *
 * A new worker installs in the background and then waits. This page promotes it with
 * SKIP_WAITING only once the page has finished loading, i.e. when no navigation is being
 * answered by the old worker. Until then the old worker remains safe to use: navigations
 * are network-first and, offline, it serves its own shell together with its own assets.
 * No forced reload is performed, so unsaved input is never discarded.
 */
const UPDATE_CHECK_INTERVAL_MS = 15 * 60 * 1000;

function promoteWhenInstalled(registration: ServiceWorkerRegistration): void {
  const promote = (worker: ServiceWorker | null) => {
    // Only promote updates; a first install activates on its own.
    if (worker && navigator.serviceWorker.controller) worker.postMessage({ type: 'SKIP_WAITING' });
  };
  const watch = (installing: ServiceWorker | null) => {
    installing?.addEventListener('statechange', () => {
      if (installing.state === 'installed') promote(installing);
    });
  };
  // The update check starts inside register(), so an update may already be installing
  // (its updatefound event already fired) or waiting by the time this runs.
  promote(registration.waiting);
  watch(registration.installing);
  registration.addEventListener('updatefound', () => watch(registration.installing));
}

export function registerServiceWorker(): void {
  if (!import.meta.env.PROD || !('serviceWorker' in navigator)) return;

  const register = () => {
    navigator.serviceWorker
      .register('/sw.js', { scope: '/', updateViaCache: 'none' })
      .then((registration) => {
        promoteWhenInstalled(registration);
        let lastCheck = Date.now();
        const checkForUpdate = () => {
          if (!navigator.onLine || Date.now() - lastCheck < 60_000) return;
          lastCheck = Date.now();
          registration.update().catch(() => {
            // Offline or host unreachable; the next check will retry.
          });
        };
        document.addEventListener('visibilitychange', () => {
          if (document.visibilityState === 'visible') checkForUpdate();
        });
        window.addEventListener('online', checkForUpdate);
        window.setInterval(checkForUpdate, UPDATE_CHECK_INTERVAL_MS);
      })
      .catch((error: unknown) => {
        // Registration can be refused (privacy modes, unsupported contexts); the app
        // still works online without it.
        console.warn('[infoTrust] Service worker registration failed:', error instanceof Error ? error.message : 'unknown error');
      });
  };

  // Returning visitors (page already controlled, possibly by an outdated worker) check for
  // an update immediately; first-time visitors register after load to avoid competing
  // with the initial page load.
  if (navigator.serviceWorker.controller || document.readyState === 'complete') {
    register();
  } else {
    window.addEventListener('load', register, { once: true });
  }
}

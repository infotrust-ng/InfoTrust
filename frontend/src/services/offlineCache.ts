/**
 * Offline cache for published, public content.
 *
 * Stores the last successfully synced public feed, report payloads and report
 * manifests in IndexedDB so the portal keeps working for at least 30 minutes
 * without a connection (project requirement). Only public, published data is
 * stored here: never auth tokens, submissions, review data or personal data.
 *
 * Every read returns the time the data was last synced so the UI can tell
 * users how old it is. If IndexedDB is unavailable (private mode, old browser,
 * Node tests) every call degrades to a no-op and returns null.
 */

const DB_NAME = 'infotrust-offline';
const DB_VERSION = 2;
const STORES = ['feed', 'reports', 'manifests', 'meta', 'readerUpdates'] as const;
type StoreName = (typeof STORES)[number];

/** Cap on cached report payloads, oldest-synced evicted first. */
const MAX_REPORTS = 300;

export interface Cached<T> {
  data: T;
  /** ISO timestamp of the successful network sync that produced `data`. */
  syncedAt: string;
}

let dbPromise: Promise<IDBDatabase | null> | null = null;

function openDb(): Promise<IDBDatabase | null> {
  if (dbPromise) return dbPromise;
  dbPromise = new Promise((resolve) => {
    try {
      if (typeof indexedDB === 'undefined') {
        resolve(null);
        return;
      }
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = () => {
        const db = req.result;
        for (const name of STORES) {
          if (!db.objectStoreNames.contains(name)) db.createObjectStore(name);
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
      req.onblocked = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
  return dbPromise;
}

async function put<T>(store: StoreName, key: string, value: Cached<T>): Promise<void> {
  const db = await openDb();
  if (!db) return;
  await new Promise<void>((resolve) => {
    try {
      const tx = db.transaction(store, 'readwrite');
      tx.objectStore(store).put(value, key);
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
      tx.onabort = () => resolve();
    } catch {
      resolve();
    }
  });
}

async function get<T>(store: StoreName, key: string): Promise<Cached<T> | null> {
  const db = await openDb();
  if (!db) return null;
  return new Promise((resolve) => {
    try {
      const req = db.transaction(store, 'readonly').objectStore(store).get(key);
      req.onsuccess = () => resolve((req.result as Cached<T> | undefined) ?? null);
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

async function pruneReports(storeName: 'reports' | 'readerUpdates' = 'reports'): Promise<void> {
  const db = await openDb();
  if (!db) return;
  await new Promise<void>((resolve) => {
    try {
      const tx = db.transaction(storeName, 'readwrite');
      const store = tx.objectStore(storeName);
      const entries: { key: IDBValidKey; syncedAt: string }[] = [];
      const cursorReq = store.openCursor();
      cursorReq.onsuccess = () => {
        const cursor = cursorReq.result;
        if (cursor) {
          entries.push({ key: cursor.key, syncedAt: (cursor.value as Cached<unknown>).syncedAt });
          cursor.continue();
          return;
        }
        if (entries.length > MAX_REPORTS) {
          entries.sort((a, b) => a.syncedAt.localeCompare(b.syncedAt));
          for (const e of entries.slice(0, entries.length - MAX_REPORTS)) store.delete(e.key);
        }
      };
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
      tx.onabort = () => resolve();
    } catch {
      resolve();
    }
  });
}

/** Stable cache key for a feed query; the unfiltered first page is "default". */
export function feedKey(params: Record<string, unknown> = {}): string {
  const parts = Object.keys(params)
    .filter((k) => params[k] !== undefined && params[k] !== null && params[k] !== '')
    .sort()
    .map((k) => `${k}=${String(params[k])}`);
  return parts.length ? parts.join('&') : 'default';
}

const nowIso = () => new Date().toISOString();

export const offlineCache = {
  async saveFeed<T extends { items: R[] }, R extends { report_id: string }>(key: string, feed: T): Promise<string> {
    const syncedAt = nowIso();
    await put('feed', key, { data: feed, syncedAt });
    for (const item of feed.items) {
      await put('reports', item.report_id, { data: item, syncedAt });
    }
    await put('meta', 'lastSync', { data: null, syncedAt });
    await pruneReports();
    return syncedAt;
  },

  loadFeed<T>(key: string): Promise<Cached<T> | null> {
    return get<T>('feed', key);
  },

  async saveReport<T>(reportId: string, report: T): Promise<void> {
    await put('reports', reportId, { data: report, syncedAt: nowIso() });
    await pruneReports();
  },

  loadReport<T>(reportId: string): Promise<Cached<T> | null> {
    return get<T>('reports', reportId);
  },

  // Only public report lookups initiated by Read updates belong in this store.
  async saveReaderUpdate<T>(key: string, display: T): Promise<string> {
    const syncedAt = nowIso();
    await put('readerUpdates', key, { data: display, syncedAt });
    await pruneReports('readerUpdates');
    return syncedAt;
  },

  loadReaderUpdate<T>(key: string): Promise<Cached<T> | null> {
    return get<T>('readerUpdates', key);
  },

  async saveManifest<T>(reportId: string, manifest: T): Promise<void> {
    await put('manifests', reportId, { data: manifest, syncedAt: nowIso() });
  },

  loadManifest<T>(reportId: string): Promise<Cached<T> | null> {
    return get<T>('manifests', reportId);
  },

  /** ISO time of the most recent successful feed sync, or null if never synced. */
  async lastSyncedAt(): Promise<string | null> {
    const meta = await get<null>('meta', 'lastSync');
    return meta?.syncedAt ?? null;
  },
};

/**
 * True when an API failure means "we could not reach the server" (offline,
 * DNS failure, backend asleep or down), so cached data is a safe fallback.
 * Client errors such as 404 or 401 are real answers and must not be masked.
 */
export function isUnreachable(err: unknown): boolean {
  const e = err as { code?: string; statusCode?: number } | null;
  if (!e) return false;
  if (e.code === 'NETWORK_ERROR' || e.statusCode === 0) return true;
  return typeof e.statusCode === 'number' && e.statusCode >= 500;
}

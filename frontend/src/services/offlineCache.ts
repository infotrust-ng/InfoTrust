/**
 * Offline cache for published, public content.
 *
 * Stores the last successfully synced public feed, report payloads and report
 * manifests in IndexedDB so the portal keeps working for at least 30 minutes
 * without a connection (project requirement). That database holds only public,
 * published data: never auth tokens, submissions, review data or personal data.
 *
 * A second database holds the person's own questions and the answers to them
 * (see savedAnswers.ts, which decides what may be kept). It stays on this device,
 * and it is separate so that deleting it, or going back to an older version of the
 * site, never touches the published data.
 *
 * Every read returns the time the data was last synced so the UI can tell
 * users how old it is. If IndexedDB is unavailable (private mode, old browser,
 * Node tests) every call degrades to a no-op and returns null.
 */

const DB_VERSION = 1;
const DATABASES = {
  'infotrust-offline': ['feed', 'reports', 'manifests', 'meta'],
  'infotrust-answers': ['answers', 'waiting', 'common', 'recordings', 'settings'],
} as const;
type DbName = keyof typeof DATABASES;
type PublicStore = (typeof DATABASES)['infotrust-offline'][number];
/** Stores of the person's own questions and answers, and of the common answers. */
export type AnswerStore = (typeof DATABASES)['infotrust-answers'][number];
type StoreName = PublicStore | AnswerStore;

const dbOf = (store: StoreName): DbName =>
  (DATABASES['infotrust-offline'] as readonly string[]).includes(store) ? 'infotrust-offline' : 'infotrust-answers';

/** Cap on cached report payloads, oldest-synced evicted first. */
const MAX_REPORTS = 300;

export interface Cached<T> {
  data: T;
  /** ISO timestamp of the successful network sync that produced `data`. */
  syncedAt: string;
}

const opened = new Map<DbName, Promise<IDBDatabase | null>>();

function openDb(store: StoreName): Promise<IDBDatabase | null> {
  const name = dbOf(store);
  const known = opened.get(name);
  if (known) return known;
  const dbPromise = new Promise<IDBDatabase | null>((resolve) => {
    try {
      if (typeof indexedDB === 'undefined') {
        resolve(null);
        return;
      }
      const req = indexedDB.open(name, DB_VERSION);
      req.onupgradeneeded = () => {
        const db = req.result;
        for (const storeName of DATABASES[name]) {
          if (!db.objectStoreNames.contains(storeName)) db.createObjectStore(storeName);
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
      req.onblocked = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
  opened.set(name, dbPromise);
  return dbPromise;
}

/** Runs one change. False when nothing was written: storage is blocked or full. */
async function write(store: StoreName, change: (target: IDBObjectStore) => void): Promise<boolean> {
  const db = await openDb(store);
  if (!db) return false;
  return new Promise<boolean>((resolve) => {
    try {
      const tx = db.transaction(store, 'readwrite');
      tx.oncomplete = () => resolve(true);
      tx.onerror = () => resolve(false);
      tx.onabort = () => resolve(false);
      change(tx.objectStore(store));
    } catch {
      resolve(false);
    }
  });
}

const put = <T>(store: StoreName, key: string, value: Cached<T>): Promise<boolean> =>
  write(store, (target) => target.put(value, key));

async function get<T>(store: StoreName, key: string): Promise<Cached<T> | null> {
  const db = await openDb(store);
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

async function pruneReports(): Promise<void> {
  const db = await openDb('reports');
  if (!db) return;
  await new Promise<void>((resolve) => {
    try {
      const tx = db.transaction('reports', 'readwrite');
      const store = tx.objectStore('reports');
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

/** Plain access to the person's own database. What may go in is decided in savedAnswers.ts. */
export const answerStore = {
  put: <T>(store: AnswerStore, key: string, data: T) => put(store, key, { data, syncedAt: nowIso() }),
  get: async <T>(store: AnswerStore, key: string) => (await get<T>(store, key))?.data ?? null,
  remove: (store: AnswerStore, key: string) => write(store, (target) => target.delete(key)),
  clear: (store: AnswerStore) => write(store, (target) => target.clear()),
  /** Everything in the store, or null when storage cannot be read. */
  async all<T>(store: AnswerStore): Promise<T[] | null> {
    const db = await openDb(store);
    if (!db) return null;
    return new Promise((resolve) => {
      try {
        const req = db.transaction(store, 'readonly').objectStore(store).getAll();
        req.onsuccess = () => resolve((req.result as Cached<T>[]).map((entry) => entry.data));
        req.onerror = () => resolve(null);
      } catch {
        resolve(null);
      }
    });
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

/**
 * True when a question did not get through to InfoTrust: no connection, a gateway's error
 * page, or a page that is not ours (a network's log-in or "your data is finished" page).
 * An error that InfoTrust itself sends, such as "search is down", did get through.
 */
export function didNotArrive(err: unknown): boolean {
  const code = (err as { code?: string } | null)?.code ?? '';
  return ['UNEXPECTED_RESPONSE', 'MALFORMED_RESPONSE'].includes(code) || (isUnreachable(err) && ['NETWORK_ERROR', 'HTTP_ERROR'].includes(code));
}

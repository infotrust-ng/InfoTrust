import test from 'node:test';
import assert from 'node:assert';
// Node 22.18+ runs this TypeScript file directly (type stripping).
import { feedKey, isUnreachable, offlineCache } from '../src/services/offlineCache.ts';

test('feed cache keys are stable regardless of parameter order', () => {
  assert.strictEqual(feedKey(), 'default');
  assert.strictEqual(feedKey({ topic: '', cursor: null, limit: undefined }), 'default');
  assert.strictEqual(
    feedKey({ topic: 'pvc', location: 'lagos' }),
    feedKey({ location: 'lagos', topic: 'pvc' })
  );
  assert.strictEqual(feedKey({ limit: 20, topic: 'pvc' }), 'limit=20&topic=pvc');
});

test('only unreachable-server errors fall back to cached data', () => {
  assert.ok(isUnreachable({ code: 'NETWORK_ERROR', statusCode: 0 }));
  assert.ok(isUnreachable({ code: 'HTTP_ERROR', statusCode: 502 }));
  assert.ok(isUnreachable({ code: 'HTTP_ERROR', statusCode: 503 }));
  // Real answers from the server must never be masked by stale data.
  assert.ok(!isUnreachable({ code: 'API_ERROR', statusCode: 404 }));
  assert.ok(!isUnreachable({ code: 'API_ERROR', statusCode: 401 }));
  assert.ok(!isUnreachable({ code: 'API_ERROR', statusCode: 422 }));
  assert.ok(!isUnreachable(null));
});

test('cache degrades to a no-op when IndexedDB is unavailable', async () => {
  assert.strictEqual(typeof globalThis.indexedDB, 'undefined');
  await offlineCache.saveFeed('default', { items: [{ report_id: 'r1' }] });
  assert.strictEqual(await offlineCache.loadFeed('default'), null);
  assert.strictEqual(await offlineCache.lastSyncedAt(), null);
});

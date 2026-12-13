import test from 'node:test';
import assert from 'node:assert';
import { decodeJwtPayload, isTokenExpired, secondsUntilExpiry, tokenExpiresAt } from '../src/services/jwt.ts';

function token(payload) {
  const encode = (value) => Buffer.from(JSON.stringify(value)).toString('base64url');
  return `${encode({ alg: 'HS256', typ: 'JWT' })}.${encode(payload)}.signature`;
}

test('decodes the payload of a well-formed JWT', () => {
  const value = token({ sub: 'user-1', role: 'reviewer', exp: 2_000, aud: 'election-api' });
  const payload = decodeJwtPayload(value);
  assert.equal(payload?.sub, 'user-1');
  assert.equal(payload?.role, 'reviewer');
  assert.equal(payload?.aud, 'election-api');
});

test('rejects malformed tokens instead of throwing', () => {
  assert.equal(decodeJwtPayload(null), null);
  assert.equal(decodeJwtPayload(''), null);
  assert.equal(decodeJwtPayload('not-a-jwt'), null);
  assert.equal(decodeJwtPayload('a.%%%.c'), null);
  assert.equal(tokenExpiresAt('a.%%%.c'), null);
});

test('expiry helpers honour the clock and the skew window', () => {
  const now = 1_000_000;
  const live = token({ sub: 'u', exp: Math.floor(now / 1000) + 300 });
  const stale = token({ sub: 'u', exp: Math.floor(now / 1000) + 10 });
  assert.equal(isTokenExpired(live, 30, now), false);
  assert.equal(isTokenExpired(stale, 30, now), true); // within the 30s refresh window
  assert.equal(isTokenExpired(stale, 0, now), false);
  assert.equal(secondsUntilExpiry(live, now), 300);
});

test('a token without exp is left to the server to judge', () => {
  const opaque = token({ sub: 'u' });
  assert.equal(tokenExpiresAt(opaque), null);
  assert.equal(isTokenExpired(opaque), false);
});

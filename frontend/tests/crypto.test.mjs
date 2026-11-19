import test from 'node:test';
import assert from 'node:assert';
import { createHash } from 'node:crypto';

// Replicate RFC 8785 canonical stringify logic from frontend/src/services/crypto.ts
function stringifyCanonical(obj) {
  if (obj === null || typeof obj !== 'object') {
    return JSON.stringify(obj);
  }
  if (Array.isArray(obj)) {
    return '[' + obj.map(item => stringifyCanonical(item)).join(',') + ']';
  }
  const sortedKeys = Object.keys(obj).sort();
  const pairs = sortedKeys.map(key => {
    return JSON.stringify(key) + ':' + stringifyCanonical(obj[key]);
  });
  return '{' + pairs.join(',') + '}';
}

function calculateReportHash(manifest) {
  const domain = Buffer.from('ELECTION_REPORT:v1', 'utf8');
  const canonical = Buffer.from(stringifyCanonical(manifest), 'utf8');
  const input = Buffer.concat([domain, Buffer.from([0x00]), canonical]);
  const digest = createHash('sha256').update(input).digest('hex');
  return `0x${digest}`;
}

test('RFC 8785 Canonical JSON deterministic key sorting', () => {
  const obj1 = { zebra: 1, alpha: 2, beta: { delta: 4, gamma: 3 } };
  const obj2 = { alpha: 2, beta: { gamma: 3, delta: 4 }, zebra: 1 };
  
  const json1 = stringifyCanonical(obj1);
  const json2 = stringifyCanonical(obj2);

  assert.strictEqual(json1, json2);
  assert.strictEqual(json1, '{"alpha":2,"beta":{"delta":4,"gamma":3},"zebra":1}');
});

test('RFC 8785 preserves array element order without sorting', () => {
  const arrObj = { list: ['third', 'first', 'second'] };
  assert.strictEqual(stringifyCanonical(arrObj), '{"list":["third","first","second"]}');
});

test('calculateReportHash computes domain-separated SHA-256 with 0x prefix', () => {
  const manifest = {
    claim: 'Election procedures confirmed',
    label: 'SUPPORTED',
    report_id: 'rep-001',
    version: 1
  };
  const hash = calculateReportHash(manifest);
  assert.match(hash, /^0x[a-f0-9]{64}$/);
});

test('calculateReportHash is deterministic across property order variations', () => {
  const m1 = { claim: 'Test claim', version: 1, label: 'SUPPORTED' };
  const m2 = { label: 'SUPPORTED', claim: 'Test claim', version: 1 };
  assert.strictEqual(calculateReportHash(m1), calculateReportHash(m2));
});

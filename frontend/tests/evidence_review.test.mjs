import test from 'node:test';
import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  ELECTION_TYPES,
  buildApprovalBody,
  formatRecordedAt,
  orderQueue,
  rankingById,
} from '../src/services/evidenceReview.ts';

const rootDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DIGEST = 'a'.repeat(64);

const detail = (overrides = {}) => ({
  representation: {
    document_id: 'doc-1',
    series_key: 'inec-timetable',
    version_number: 3,
    jurisdiction: null,
    election_type: null,
    ...overrides,
  },
  review_digest: DIGEST,
  text_content: 'text',
  reviewed: false,
  series_versions: [],
  acquisition: null,
});

test('approval body carries exactly the displayed digest and series identity', () => {
  const res = buildApprovalBody(detail(), {
    jurisdiction: ' Nigeria ',
    electionType: 'presidential',
  });
  assert.strictEqual(res.ok, true);
  assert.deepStrictEqual(res.body, {
    expected_review_digest: DIGEST,
    scope: {
      series_key: 'inec-timetable',
      version_number: 3,
      jurisdiction: 'nigeria',
      election_type: 'presidential',
      effective_from: null,
      effective_until: null,
      replacement_only: false,
    },
  });
});

test('approval body requires scope and a valid election type', () => {
  assert.strictEqual(buildApprovalBody(detail(), { jurisdiction: '', electionType: 'general' }).ok, false);
  assert.strictEqual(buildApprovalBody(detail(), { jurisdiction: 'lagos', electionType: 'mayoral' }).ok, false);
  assert.strictEqual(
    buildApprovalBody(detail({ series_key: null }), { jurisdiction: 'lagos', electionType: 'general' }).ok,
    false
  );
  assert.strictEqual(
    buildApprovalBody({ ...detail(), review_digest: 'bad' }, { jurisdiction: 'lagos', electionType: 'general' }).ok,
    false
  );
  assert.strictEqual(ELECTION_TYPES.length, 8);
});

test('the reviewer never types a time: approval is in use from the moment it is recorded', () => {
  const res = buildApprovalBody(detail(), { jurisdiction: 'lagos', electionType: 'governorship', effectiveFrom: '2027-01-15T08:00' });
  assert.strictEqual(res.ok, true);
  assert.strictEqual(res.body.scope.effective_from, null);
  assert.strictEqual(res.body.scope.effective_until, null);
});

test('the recorded time is shown in words, and nothing when it is missing', () => {
  assert.strictEqual(formatRecordedAt('2026-12-23T10:13:00+00:00', 'en-GB', 'Africa/Lagos'), '23 Dec 2026, 11:13');
  for (const missing of [null, undefined, '', 'not a time']) assert.strictEqual(formatRecordedAt(missing), null);
});

test('ApiClient exposes evidence document review endpoints', () => {
  const api = fs.readFileSync(path.join(rootDir, 'src/services/api.ts'), 'utf-8');
  for (const m of ['getEvidenceReviewQueue', 'getReviewDocument', 'approveReviewDocument']) {
    assert.ok(api.includes(`async ${m}(`), `missing ${m}`);
  }
  const panel = fs.readFileSync(path.join(rootDir, 'src/components/endpoints/EvidenceDocumentsPanel.tsx'), 'utf-8');
  assert.ok(panel.includes('rel="noopener noreferrer"'));
  assert.ok(panel.includes('role={message.type === \'error\' ? \'alert\' : \'status\'}'));
});


const item = (document_id, score) => ({
  document_id, score, rank: 0, coverage_points: 0, quality_points: score, covers: [], checks: [], flags: [],
});

test('ranked queue: highest score first, ties and unranked pages keep the oldest-first order', () => {
  const ids = ['old', 'mid', 'new', 'unranked'];
  const byId = rankingById({ version: 'v', questions_total: 1, items: [item('old', 30), item('mid', 80), item('new', 30)] });
  assert.deepStrictEqual(orderQueue(ids, byId, 'rank'), ['mid', 'old', 'new', 'unranked']);
  assert.deepStrictEqual(orderQueue(ids, byId, 'oldest'), ids);
  assert.deepStrictEqual(ids, ['old', 'mid', 'new', 'unranked'], 'the input is not reordered in place');
});

test('a missing or malformed ranking falls back to the queue order', () => {
  for (const bad of [null, undefined, [], { items: 'x' }, { items: [{ document_id: 'a' }, null] }]) {
    const byId = rankingById(bad);
    assert.deepStrictEqual(byId, {});
    assert.deepStrictEqual(orderQueue(['a', 'b'], byId, 'rank'), ['a', 'b']);
  }
});

test('the approval form starts from the server suggestion, and says why', async () => {
  const { initialScope } = await import('../src/services/evidenceReview.ts');
  const rep = { jurisdiction: null, election_type: null };
  const hint = { jurisdiction: 'lagos', election_type: 'local_government', reason: 'Published by the Lagos commission.', version: 'v1' };
  assert.deepEqual(initialScope({ representation: rep, suggested_scope: hint }), {
    jurisdiction: 'lagos', electionType: 'local_government', suggestedBecause: 'Published by the Lagos commission.',
  });
  // A scope already on the document wins over the suggestion.
  assert.deepEqual(initialScope({ representation: { jurisdiction: 'nigeria', election_type: 'general' }, suggested_scope: hint }), {
    jurisdiction: 'nigeria', electionType: 'general', suggestedBecause: null,
  });
  // An unknown suggested type, or none (older API), leaves the choice to the reviewer.
  for (const suggested_scope of [{ ...hint, election_type: 'mayoral' }, undefined, null]) {
    assert.deepEqual(initialScope({ representation: rep, suggested_scope }), {
      jurisdiction: 'nigeria', electionType: '', suggestedBecause: null,
    });
  }
  assert.deepEqual(initialScope(null), { jurisdiction: 'nigeria', electionType: '', suggestedBecause: null });
});

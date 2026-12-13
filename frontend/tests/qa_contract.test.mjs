import test from 'node:test';
import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';

// Contract guards between the portal UI and POST /api/v1/qa/ask. The backend
// accepts the documented language field and returns statement -> source ids and
// a superseded flag; the UI must not silently drop them.
const portal = fs.readFileSync(
  path.resolve('src/components/endpoints/PublicPortalView.tsx'),
  'utf8'
);

test('qa/ask request sends the documented selected_language field', () => {
  assert.ok(/selected_language:\s*'en'/.test(portal), 'portal must send selected_language to /qa/ask');
});

test('statement source_ids are mapped to the numbered citation list', () => {
  assert.ok(/stmt\.source_ids/.test(portal), 'statements must use source_ids to reference citations');
  assert.ok(/findIndex\(/.test(portal), 'source_ids must be resolved against qaResponse.sources');
});

test('superseded and outdated evidence is visibly disclosed', () => {
  assert.ok(/src\.superseded/.test(portal), 'superseded citations must be disclosed');
  assert.ok(/stmt\.outdated/.test(portal), 'outdated statements must be disclosed');
});

test('grounded-answer state is exposed as a live status region', () => {
  assert.ok(/role="status"/.test(portal), 'the answer block must be a status region');
});

test('a 429 from /qa/ask is explained with a retry time', () => {
  assert.ok(/statusCode === 429/.test(portal), 'portal must special-case 429');
  assert.ok(/retryAfter/.test(portal), 'portal must use the Retry-After header');
});

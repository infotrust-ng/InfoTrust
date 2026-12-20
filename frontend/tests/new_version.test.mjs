import test from 'node:test';
import assert from 'node:assert';
import { isNewVersion, moduleScripts } from '../src/pwa/newVersion.ts';

const page = (src) =>
  `<!doctype html><html><head><script type="module" crossorigin src="${src}"></script>` +
  `<link rel="modulepreload" href="/assets/vendor-1.js"><script src="/legacy.js"></script></head></html>`;

test('only the module scripts a page loads are compared', () => {
  assert.deepEqual(moduleScripts(page('/assets/index-AAA.js')), ['/assets/index-AAA.js']);
  assert.deepEqual(moduleScripts(page('https://infotrust.ng/assets/index-AAA.js')), ['/assets/index-AAA.js']);
});

test('a new build is reported, the running one is not', () => {
  assert.equal(isNewVersion(page('/assets/index-BBB.js'), ['/assets/index-AAA.js']), true);
  assert.equal(isNewVersion(page('/assets/index-AAA.js'), ['/assets/index-AAA.js']), false);
});

test('a page that cannot be read never asks for a refresh', () => {
  for (const html of ['', '<html>Service unavailable</html>', '{"error":"x"}']) {
    assert.equal(isNewVersion(html, ['/assets/index-AAA.js']), false, html);
  }
  assert.equal(isNewVersion(page('/assets/index-BBB.js'), []), false);
});

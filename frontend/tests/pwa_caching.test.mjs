import test from 'node:test';
import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';

const vercel = JSON.parse(fs.readFileSync(path.resolve('vercel.json'), 'utf8'));
const toRegex = (source) => new RegExp('^' + source + '$');

test('SPA rewrite never answers asset, API, worker or manifest paths with index.html', () => {
  assert.strictEqual(vercel.rewrites.length, 1);
  const rewrite = toRegex(vercel.rewrites[0].source);
  for (const p of ['/assets/index-abc123.js', '/assets/index-abc123.css', '/api/v1/health/live', '/sw.js', '/manifest.json']) {
    assert.ok(!rewrite.test(p), `${p} must not be rewritten to index.html`);
  }
  for (const p of ['/', '/reports/123', '/submissions', '/assets-guide']) {
    assert.ok(rewrite.test(p), `${p} must fall back to index.html`);
  }
});

test('fingerprinted assets are immutable and the shell and worker always revalidate', () => {
  const headerFor = (p) => {
    const out = {};
    for (const rule of vercel.headers) if (toRegex(rule.source.replace(/\/\(\.\*\)$/, '/(.*)')).test(p)) for (const h of rule.headers) out[h.key] = h.value;
    return out;
  };
  assert.match(headerFor('/assets/index-abc123.js')['Cache-Control'], /max-age=31536000.*immutable/);
  assert.strictEqual(headerFor('/assets/index-abc123.js')['X-Content-Type-Options'], 'nosniff');
  assert.strictEqual(headerFor('/')['Cache-Control'], 'no-cache');
  assert.strictEqual(headerFor('/index.html')['Cache-Control'], 'no-cache');
  assert.match(headerFor('/sw.js')['Cache-Control'], /no-store/);
});

test('source service worker never caches API or authenticated traffic and never answers assets with HTML', () => {
  const sw = fs.readFileSync(path.resolve('public/sw.js'), 'utf8');
  assert.match(sw, /url\.pathname\.startsWith\('\/api\/'\)/);
  assert.match(sw, /request\.headers\.has\('authorization'\)/);
  assert.match(sw, /url\.origin !== self\.location\.origin/);
  assert.doesNotMatch(sw, /caches\.match\('\/'\)/, 'must not fall back to the HTML shell for arbitrary requests');
  const code = sw.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/.*$/gm, '');
  assert.doesNotMatch(code, /localStorage|indexedDB/i, 'worker must not touch user data stores');
  assert.match(sw, /\/\*__INFOTRUST_BUILD__\*\//);
});

test('built service worker is stamped with a build id and a precache list that exists in dist', () => {
  const swPath = path.resolve('dist/sw.js');
  if (!fs.existsSync(swPath)) return; // build not run in this job
  const sw = fs.readFileSync(swPath, 'utf8');
  const match = sw.match(/const BUILD = (\{.*?\});/);
  assert.ok(match, 'BUILD literal must be rewritten at build time');
  const build = JSON.parse(match[1]);
  assert.match(build.id, /^[0-9a-f]{16}$/);
  assert.notStrictEqual(build.id, 'dev');
  assert.ok(build.precache.length > 0);
  for (const asset of build.precache) {
    assert.ok(fs.existsSync(path.resolve('dist', '.' + asset)), `${asset} must exist in dist`);
  }
  const html = fs.readFileSync(path.resolve('dist/index.html'), 'utf8');
  for (const ref of html.match(/\/assets\/[^"']+\.(?:js|css)/g) ?? []) {
    assert.ok(build.precache.includes(ref), `${ref} referenced by index.html must be precached`);
  }
});

test('built shell contains the boot guard recovery panel', () => {
  const htmlPath = path.resolve('dist/index.html');
  if (!fs.existsSync(htmlPath)) return;
  const html = fs.readFileSync(htmlPath, 'utf8');
  assert.ok(html.includes('infoTrust could not start'));
  assert.ok(html.indexOf('__INFOTRUST_BOOT_FAIL__') < html.indexOf('type="module"'), 'guard must be registered before the app bundle');
});

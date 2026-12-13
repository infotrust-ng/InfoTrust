import test from 'node:test';
import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';

test('Production bundle contains zero leaked secrets or private keys', (t) => {
  const distDir = path.resolve('dist/assets');
  if (!fs.existsSync(distDir)) {
    t.skip('dist/ not built: run `npm run build` before `npm test` to check the bundle');
    return;
  }

  const files = fs.readdirSync(distDir);
  const jsFiles = files.filter(f => f.endsWith('.js'));

  assert.ok(jsFiles.length > 0, 'Production bundle must contain at least one JS asset');

  const secretPatterns = [
    /-----BEGIN (?:RSA )?PRIVATE KEY-----/,
    /AIzaSy[A-Za-z0-9_-]{33}/, // Google API key
    /sk_live_[0-9a-zA-Z]{24}/, // Stripe / service live keys
    /ghp_[0-9a-zA-Z]{36}/,     // GitHub personal access tokens
    /gho_[0-9a-zA-Z]{36}/,     // GitHub OAuth tokens
    /eyJhbGciOi[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/, // Hardcoded live JWTs with actual signatures
  ];

  for (const file of jsFiles) {
    const filePath = path.join(distDir, file);
    const content = fs.readFileSync(filePath, 'utf8');

    for (const pattern of secretPatterns) {
      const match = content.match(pattern);
      assert.strictEqual(
        match,
        null,
        `Potential leaked secret or credential found in bundle ${file}: ${match ? match[0].substring(0, 8) + '...' : ''}`
      );
    }
  }
});

test('Production bundle index.html has correct title and meta attributes', (t) => {
  const htmlPath = path.resolve('dist/index.html');
  if (!fs.existsSync(htmlPath)) {
    // Bundle checks need `npm run build` first (CI builds before testing).
    t.skip('dist/ not built: run `npm run build` before `npm test` to check the bundle');
    return;
  }

  const content = fs.readFileSync(htmlPath, 'utf8');
  assert.ok(content.includes('infoTrust'), 'HTML must feature the official infoTrust brand name');
  assert.ok(!content.includes('veriFy'), 'HTML must not contain legacy veriFy branding');
});

test('Production bundle uses InfoTrust Voice branding only (no speech-provider names)', (t) => {
  const distDir = path.resolve('dist/assets');
  if (!fs.existsSync(distDir)) {
    t.skip('dist/ not built: run `npm run build` before `npm test` to check the bundle');
    return;
  }
  const jsFiles = fs.readdirSync(distDir).filter((f) => f.endsWith('.js'));
  assert.ok(jsFiles.length > 0);
  for (const file of jsFiles) {
    const content = fs.readFileSync(path.join(distDir, file), 'utf8');
    for (const provider of ['elevenlabs', 'gemini']) {
      assert.ok(
        !content.toLowerCase().includes(provider),
        `User-facing bundle ${file} must not contain provider branding "${provider}"`
      );
    }
  }
});

test('Production bundle does not ship a zoom-disabling viewport', (t) => {
  const htmlPath = path.resolve('dist/index.html');
  if (!fs.existsSync(htmlPath)) {
    t.skip('dist/ not built: run `npm run build` before `npm test` to check the bundle');
    return;
  }
  const content = fs.readFileSync(htmlPath, 'utf8');
  assert.ok(!/user-scalable\s*=\s*no/i.test(content), 'built page must allow zoom');
  assert.ok(!/maximum-scale\s*=\s*1(\.0)?["',\s]/i.test(content), 'built page must not cap maximum-scale');
});

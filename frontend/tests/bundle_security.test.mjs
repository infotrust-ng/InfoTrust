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

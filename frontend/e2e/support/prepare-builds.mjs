// Derives the deployments used by the browser tests from the real production build in dist/:
//   A       - the current build
//   B       - a "next deployment": same app, different fingerprints and service-worker build id
//   legacy  - build A served with the service worker that is live in production today
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const dist = path.resolve(here, '../../dist');
const out = path.resolve(here, '../.builds');
if (!fs.existsSync(path.join(dist, 'sw.js'))) throw new Error('Run `npm run build` before the browser tests.');
fs.rmSync(out, { recursive: true, force: true });

const copy = (name) => { fs.cpSync(dist, path.join(out, name), { recursive: true }); return path.join(out, name); };
copy('A');

const b = copy('B');
const renames = {};
for (const f of fs.readdirSync(path.join(b, 'assets'))) {
  const ext = path.extname(f);
  const next = f.replace(ext, `-next${ext}`);
  const file = path.join(b, 'assets', f);
  fs.writeFileSync(file, fs.readFileSync(file, 'utf8') + (ext === '.css' ? '\n/* deployment B */\n' : '\n// deployment B\n'));
  fs.renameSync(file, path.join(b, 'assets', next));
  renames[`/assets/${f}`] = `/assets/${next}`;
}
for (const f of ['index.html', 'sw.js']) {
  let text = fs.readFileSync(path.join(b, f), 'utf8');
  for (const [from, to] of Object.entries(renames)) text = text.split(from).join(to);
  if (f === 'sw.js') text = text.replace(/"id":"[0-9a-f]+"/, `"id":"${crypto.randomBytes(8).toString('hex')}"`);
  fs.writeFileSync(path.join(b, f), text);
}

const legacy = copy('legacy');
fs.copyFileSync(path.resolve(here, '../fixtures/legacy-sw.js'), path.join(legacy, 'sw.js'));

fs.writeFileSync(path.join(out, 'manifest.json'), JSON.stringify({ renames }, null, 2));
console.log('Prepared e2e deployments A, B, legacy in', out);

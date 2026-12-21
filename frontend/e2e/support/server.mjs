// Static host that emulates the Vercel production behaviour relevant to caching:
// filesystem first, then the SPA rewrite, with the headers from vercel.json.
// Test-only control endpoints switch the "deployment" and the rewrite mode.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const buildsDir = path.resolve(here, '../.builds');
const vercel = JSON.parse(fs.readFileSync(path.resolve(here, '../../vercel.json'), 'utf8'));
const port = Number(process.env.E2E_PORT || 4317);

const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.svg': 'image/svg+xml', '.jpg': 'image/jpeg', '.png': 'image/png', '.wasm': 'application/wasm' };

const state = { build: 'A', rewrite: 'fixed', navigationStatus: 200 };

const toRegex = (source) => new RegExp('^' + source.replace(/\/\(\.\*\)$/, '/(.*)') + '$');
const fixedRewrite = toRegex(vercel.rewrites[0].source);
const headerRules = vercel.headers.map((rule) => ({ re: toRegex(rule.source), headers: rule.headers }));

function headersFor(pathname) {
  const out = {};
  for (const rule of headerRules) if (rule.re.test(pathname)) for (const h of rule.headers) out[h.key] = h.value;
  return out;
}

function send(res, status, file, pathname) {
  const body = fs.readFileSync(file);
  res.writeHead(status, { 'Content-Type': TYPES[path.extname(file)] || 'application/octet-stream', 'Cache-Control': 'public, max-age=0, must-revalidate', ...headersFor(pathname) });
  res.end(body);
}

http.createServer((req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`);
  if (url.pathname === '/__e2e/state') {
    if (req.method === 'POST') {
      let raw = '';
      req.on('data', (c) => (raw += c));
      req.on('end', () => { Object.assign(state, JSON.parse(raw || '{}')); res.writeHead(200, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(state)); });
      return;
    }
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(JSON.stringify(state));
  }
  const root = path.join(buildsDir, state.build);
  const pathname = decodeURIComponent(url.pathname);
  const file = path.join(root, pathname === '/' ? 'index.html' : pathname);
  if (pathname === '/' || pathname === '/index.html') {
    if (state.navigationStatus !== 200) { res.writeHead(state.navigationStatus, { 'Content-Type': 'text/plain' }); return res.end('host error'); }
  }
  if (file.startsWith(root) && fs.existsSync(file) && fs.statSync(file).isFile()) return send(res, 200, file, pathname);
  const rewriteApplies = state.rewrite === 'legacy' ? true : fixedRewrite.test(pathname);
  if (rewriteApplies) {
    if (state.navigationStatus !== 200) { res.writeHead(state.navigationStatus, { 'Content-Type': 'text/plain' }); return res.end('host error'); }
    return send(res, 200, path.join(root, 'index.html'), pathname);
  }
  res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8', ...headersFor(pathname) });
  res.end('Not found');
}).listen(port, '127.0.0.1', () => console.log(`e2e host on http://127.0.0.1:${port}`));

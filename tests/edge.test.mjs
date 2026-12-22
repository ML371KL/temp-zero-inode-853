// Край: отдача данных и посредник — без сети, на подставных fetch и caches.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const dir = mkdtempSync(join(tmpdir(), 'edge-')), load = async f => { const p = join(dir, f.replace(/\//g, '_') + '.mjs'); writeFileSync(p, readFileSync(new URL('../functions/' + f, import.meta.url))); return import(p); };
const good = JSON.stringify({ v: 1, at: '2026-12-22T23:40:00Z', panel: { rules: [{ id: 'peers' }] } });
const store = new Map(); globalThis.caches = { default: { put: async (k, r) => { store.set(k.url, await r.text()); }, match: async k => store.has(k.url) ? new Response(store.get(k.url)) : undefined } };
const ctx = (url, init) => { const w = []; return { request: new Request(url, init), waitUntil: p => w.push(p), done: () => Promise.all(w) }; };

test('данные: свежие, 304, запасная копия, мусор вместо данных', async () => {
  const { onRequest } = await load('api/data.js'), u = 'https://x.dev/api/data';
  globalThis.fetch = async () => new Response('nope', { status: 404 });
  assert.equal((await onRequest(ctx(u))).status, 503);
  globalThis.fetch = async () => new Response(good);
  const c = ctx(u), r = await onRequest(c); await c.done();
  assert.equal(r.status, 200); assert.equal(r.headers.get('last-modified'), 'Tue, 22 Dec 2026 23:40:00 GMT'); assert.equal(await r.text(), good);
  assert.equal((await onRequest(ctx(u, { headers: { 'if-none-match': 'W/' + r.headers.get('etag') } }))).status, 304);
  for (const bad of ['<html>', '{"v":1}', good.replace('"v":1', '"v":2')]) { globalThis.fetch = async () => new Response(bad); const z = await onRequest(ctx(u)); assert.equal(z.status, 200); assert.equal(z.headers.get('x-data-source'), 'last-good'); }
  globalThis.fetch = async () => { throw new Error('сеть'); };
  const h = await onRequest(ctx(u, { method: 'HEAD' })); assert.equal(h.status, 200); assert.equal(h.headers.get('last-modified'), 'Tue, 22 Dec 2026 23:40:00 GMT'); assert.equal(await h.text(), '');
  assert.equal((await onRequest(ctx(u, { method: 'POST' }))).status, 405);
});

test('посредник: без ключа молчит, чужой адрес и чужой тикер не пускает', async () => {
  const { onRequest } = await load('api/relay.js'), key = 'k'.repeat(40), seen = []; globalThis.fetch = async u => { seen.push(String(u)); return new Response('{"ok":1}'); };
  const ask = (body, k = key, env = { RELAY_KEY: key }) => onRequest({ request: new Request('https://x.dev/api/relay', { method: 'POST', headers: { 'x-relay-key': k }, body: JSON.stringify(body) }), env });
  assert.equal((await ask({ op: 'chart', symbol: 'IWM', interval: '1d', range: '5d' }, 'bad')).status, 403);
  assert.equal((await ask({ op: 'chart', symbol: 'IWM', interval: '1d', range: '5d' }, '', {})).status, 403);
  for (const b of [{ op: 'url', url: 'https://evil.example' }, { op: 'chart', symbol: '../../x', interval: '1d', range: '5d' }, { op: 'chart', symbol: 'IWM?x=', interval: '1d', range: '5d' }, { op: 'chart', symbol: 'IWM', interval: '9d', range: '5d' }, { op: 'quotes', symbols: ['A B'], crumb: 'a', cookie: 'b' }, { op: 'quotes', symbols: Array(401).fill('A'), crumb: 'a', cookie: 'b' }, { op: 'quotes', symbols: ['A'], crumb: 'a', cookie: 'b\r\nx: y' }]) assert.equal((await ask(b)).status, 400, JSON.stringify(b).slice(0, 80));
  assert.equal(seen.length, 0);
  assert.equal((await ask({ op: 'chart', symbol: '^VIX', interval: '1d', range: '5d' })).status, 200); assert.equal((await ask({ op: 'quotes', symbols: ['A', 'BRK-B'], crumb: 'a', cookie: 'b' })).status, 200);
  assert.ok(seen.every(u => u.startsWith('https://query1.finance.yahoo.com/')));
});

test('страница: ни служебных слов, ни встроенных скриптов', () => {
  for (const f of ['index.html', 'guide.html', 'app.js']) { const t = readFileSync(new URL('../web/' + f, import.meta.url), 'utf8'); for (const w of ['апостериор', 'б.п.', 'фильтр', 'payload', 'NaN']) assert.ok(!t.toLowerCase().includes(w.toLowerCase()) || f === 'app.js' && w === 'NaN', f + ': ' + w); if (f.endsWith('html')) assert.ok(!/<script(?![^>]*src=)/.test(t), f); }
});

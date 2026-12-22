/* GET/HEAD /api/data — данные страницы из ветки data этого же репозитория.
   Источник не ответил или отдал не то — последняя удачная копия из кэша края; её возраст виден по Last-Modified.
   Last-Modified ставится из поля at (время публикации): по нему сторож сервера решает, жива ли панель. */
const SRC = 'https://raw.githubusercontent.com/ML371KL/temp-zero-inode-853/data/latest.json';
const KEEP = 30 * 24 * 3600, TIMEOUT = 8000;

export async function onRequest(ctx) {
  const { request } = ctx;
  if (request.method !== 'GET' && request.method !== 'HEAD') return new Response(null, { status: 405, headers: { allow: 'GET, HEAD' } });
  const key = new Request(new URL('/__last-good/data.json', request.url).toString());
  let text = null, from = 'github', why = '';
  try {
    const r = await fetch(`${SRC}?m=${Math.floor(Date.now() / 60000)}`, { headers: { 'user-agent': 'tzi-853-edge/1.0' }, cf: { cacheEverything: true, cacheTtlByStatus: { '200-299': 60, '300-599': 0 } }, signal: AbortSignal.timeout(TIMEOUT) });
    if (r.ok) text = await r.text(); else why = `http ${r.status}`;
  } catch (e) { why = String(e && e.name || e).slice(0, 60); }
  let at = published(text);
  if (at) {
    const copy = new Response(text, { headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': `public, max-age=${KEEP}` } });
    ctx.waitUntil(caches.default.put(key, copy).catch(() => {}));
  } else {
    const c = await caches.default.match(key).catch(() => null);
    text = c ? await c.text() : null; at = published(text); from = 'last-good';
    if (!at) return new Response(JSON.stringify({ error: 'no data yet', why }), { status: 503, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } });
  }
  const etag = `"${at.getTime().toString(36)}-${text.length.toString(36)}"`;
  const headers = { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'public, max-age=60', 'last-modified': at.toUTCString(), etag, 'x-data-source': from };
  const inm = (request.headers.get('if-none-match') || '').split(',').map(t => t.trim().replace(/^W\//, ''));
  if (inm.includes(etag)) return new Response(null, { status: 304, headers });
  return new Response(request.method === 'HEAD' ? null : text, { status: 200, headers });
}

/* время публикации, если это наши данные; иначе null */
function published(text) {
  if (!text) return null;
  try {
    const x = JSON.parse(text), at = new Date(x.at);
    return x.v === 1 && x.panel && Array.isArray(x.panel.rules) && x.panel.rules.length && !Number.isNaN(at.getTime()) ? at : null;
  } catch (e) { return null; }
}

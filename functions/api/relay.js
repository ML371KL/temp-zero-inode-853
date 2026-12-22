/* POST /api/relay — посредник к котировкам Yahoo для сборщика этой панели. Без секрета (заголовок x-relay-key) не отвечает.
   Умеет ровно четыре вещи: выдать пропуск (crumb), котировки пачкой до 400 бумаг, ряд и описание одной бумаги. Чужой адрес запросить нельзя: он собирается здесь. */
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36';
const SYM = /^[\^A-Z0-9][A-Z0-9.=^-]{0,14}$/;
const INTERVAL = new Set(['1d', '60m', '30m', '1m']), RANGE = new Set(['1d', '5d', '1mo', '3mo', '6mo', '1y', '2y']);

export async function onRequest({ request, env }) {
  const no = (status, error) => new Response(JSON.stringify({ error }), { status, headers: { 'content-type': 'application/json', 'cache-control': 'no-store' } });
  if (request.method !== 'POST') return no(405, 'method');
  if (!env.RELAY_KEY || env.RELAY_KEY.length < 32 || !(await same(request.headers.get('x-relay-key') || '', env.RELAY_KEY))) return no(403, 'forbidden');
  if (Number(request.headers.get('content-length') || 0) > 20000) return no(413, 'too big');
  let b;
  try { b = await request.json(); } catch (e) { return no(400, 'json'); }
  if (b.op === 'crumb') {
    const a = await fetch('https://fc.yahoo.com/', { headers: { 'user-agent': UA }, redirect: 'manual' });
    const cookie = (a.headers.getSetCookie ? a.headers.getSetCookie() : [a.headers.get('set-cookie') || '']).map(c => c.split(';')[0]).filter(Boolean).join('; ');
    const r = await fetch('https://query2.finance.yahoo.com/v1/test/getcrumb', { headers: { 'user-agent': UA, accept: '*/*', cookie } });
    const crumb = (await r.text()).trim();
    if (!r.ok || !crumb || crumb.length > 64 || crumb.includes('<')) return no(502, `crumb ${r.status}`);
    return new Response(JSON.stringify({ crumb, cookie }), { headers: { 'content-type': 'application/json', 'cache-control': 'no-store' } });
  }
  let u, cookie = '';
  if (b.op === 'quotes' || b.op === 'profile') {
    if (b.op === 'quotes' ? !Array.isArray(b.symbols) || !b.symbols.length || b.symbols.length > 400 || !b.symbols.every(s => typeof s === 'string' && SYM.test(s)) : typeof b.symbol !== 'string' || !SYM.test(b.symbol)) return no(400, 'symbols');
    if (typeof b.crumb !== 'string' || b.crumb.length > 64 || typeof b.cookie !== 'string' || b.cookie.length > 2000 || /[\r\n]/.test(b.cookie)) return no(400, 'pass');
    u = b.op === 'quotes' ? `https://query1.finance.yahoo.com/v7/finance/quote?symbols=${encodeURIComponent(b.symbols.join(','))}&crumb=${encodeURIComponent(b.crumb)}`
      : `https://query1.finance.yahoo.com/v10/finance/quoteSummary/${encodeURIComponent(b.symbol)}?modules=assetProfile&crumb=${encodeURIComponent(b.crumb)}`;
    cookie = b.cookie;
  } else if (b.op === 'chart') {
    if (typeof b.symbol !== 'string' || !SYM.test(b.symbol) || !INTERVAL.has(b.interval) || !RANGE.has(b.range)) return no(400, 'chart');
    u = `https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(b.symbol)}?range=${b.range}&interval=${b.interval}&events=div%2Csplit${b.prepost ? '&includePrePost=true' : ''}`;
  } else return no(400, 'op');
  const r = await fetch(u, { headers: { 'user-agent': UA, accept: '*/*', ...(cookie ? { cookie } : {}) } });
  return new Response(r.body, { status: r.status, headers: { 'content-type': 'application/json', 'cache-control': 'no-store' } });
}

/* сравнение без подсказки по времени */
async function same(a, b) {
  const e = new TextEncoder(), [x, y] = await Promise.all([a, b].map(s => crypto.subtle.digest('SHA-256', e.encode(s))));
  const p = new Uint8Array(x), q = new Uint8Array(y); let z = 0;
  for (let i = 0; i < p.length; i++) z |= p[i] ^ q[i];
  return z === 0;
}

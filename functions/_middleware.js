/* Граница /api/: живут только data и relay, прочее — 404 в JSON, а не главная с кодом 200. Заголовки безопасности — на всё. */
const API = /^\/api\/(data|relay)$/;
const CSP = "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";

export async function onRequest({ request, next }) {
  const path = new URL(request.url).pathname;
  const res = path.startsWith('/api') && !API.test(path)
    ? new Response('{"error":"not found"}', { status: 404, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } })
    : await next();
  const out = new Response(res.body, res);
  out.headers.set('x-content-type-options', 'nosniff');
  out.headers.set('referrer-policy', 'no-referrer');
  out.headers.set('x-robots-tag', 'noindex, nofollow');
  out.headers.set('x-frame-options', 'DENY');
  out.headers.set('permissions-policy', 'geolocation=(), camera=(), microphone=()');
  if ((out.headers.get('content-type') || '').includes('text/html')) out.headers.set('content-security-policy', CSP);
  return out;
}

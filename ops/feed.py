"""Котировки Yahoo: главный путь — свой посредник на Cloudflare (/api/relay, секрет S853_RELAY_KEY), запасной — прямой, не больше 20 запросов за раз:
адрес сервера делит лимит с панелью 839. Снимок — файл snap/ГГГГ-ММ-ДД-ЧЧММ-метка.jsonl.gz, одна бумага — одна строка."""
import gzip, json, time, urllib.error, urllib.parse, urllib.request
from common import *
import numpy as np
from yahoo import Yahoo, YahooError, symbol, FIELDS

DIRECT_MAX = 20
RELAY = os.environ.get('S853_RELAY', 'https://tzi-853.pages.dev/api/relay')


class Relay(Yahoo):
    """то же, что Yahoo, но через посредника"""
    def __init__(self, pause=.35, timeout=60):
        super().__init__(pause=pause, timeout=timeout); self.key = os.environ.get('S853_RELAY_KEY', ''); self.pas = None
        if not self.key:
            raise YahooError('нет ключа посредника')

    def _post(self, body, tries=3):
        why = ''
        for a in range(tries):
            w = self.last + self.pause - time.time()
            if w > 0:
                time.sleep(w)
            self.last = time.time(); self.n += 1
            try:
                q = urllib.request.Request(RELAY, data=json.dumps(body).encode(), headers={'x-relay-key': self.key, 'Content-Type': 'application/json', 'User-Agent': 'tzi-853-collector/1.0'})
                return json.loads(urllib.request.urlopen(q, timeout=self.timeout).read())
            except urllib.error.HTTPError as e:
                why = f'посредник {e.code}'
                if e.code == 401:
                    self.pas = None; raise YahooError('401') from e
                if e.code in (400, 403, 404, 413, 422):
                    raise YahooError(why) from e
                time.sleep((15 if e.code == 429 else 2) * (a + 1))
            except (OSError, ValueError) as e:
                why = repr(e)[:120]; time.sleep(1.5 * (a + 1))
        raise YahooError(why)

    def quotes(self, syms, batch=400, min_share=.5):
        out = []
        for i in range(0, len(syms), batch):
            s = syms[i:i + batch]
            for a in (0, 1):
                self.pas = self.pas or self._post({'op': 'crumb'})
                try:
                    r = self._post({'op': 'quotes', 'symbols': s, **self.pas}).get('quoteResponse', {}).get('result') or []; break
                except YahooError as e:
                    if str(e) != '401' or a:
                        raise
            if len(r) < min_share * len(s) and len(s) > 20:
                raise YahooError(f'куцый ответ: {len(r)} из {len(s)}')
            out += r
        return out

    def profile(self, sym):
        """страна, сектор и отрасль бумаги"""
        self.pas = self.pas or self._post({'op': 'crumb'}); return self._post({'op': 'profile', 'symbol': sym, **self.pas})['quoteSummary']['result'][0]['assetProfile']

    def _get(self, u, tries=3):                    # chart() движка собирает адрес сам — разбираем его на поля посредника
        p = urllib.parse.urlsplit(u); q = dict(urllib.parse.parse_qsl(p.query)); r = self._post(dict(op='chart', symbol=urllib.parse.unquote(p.path.rsplit('/', 1)[1]), interval=q['interval'], range=q['range'], prepost='includePrePost' in q))
        return json.dumps(r).encode()


class Direct(Yahoo):
    """прямой путь с потолком запросов"""
    def _get(self, u, tries=3):
        if self.n >= DIRECT_MAX:
            raise YahooError(f'прямой путь: больше {DIRECT_MAX} запросов нельзя')
        return super()._get(u, tries)


def client():
    """посредник, если отвечает, иначе прямой путь; второе — имя пути для журнала"""
    try:
        r = Relay(); r.pas = r._post({'op': 'crumb'}, tries=2); return r, 'посредник'
    except YahooError as e:
        log('посредник не ответил:', e); return Direct(), 'прямой'


def universe(store_days=10):
    """живые бумаги хранилища (была цена за последние дни), стоимости активов фондов, индексы"""
    from store import Store
    D = Store(STORE, groups=()).days; S = Store(STORE, str(D[-store_days]), fields={g: ('C',) for g in ('stk', 'fnd', 'prf')}, trim=False); s = []
    for g in ('stk', 'fnd', 'prf'):
        s += [t for t, k in zip(S.g[g].t, np.isfinite(S.g[g].C).any(0)) if k]
    new = str(now().date() - dt.timedelta(30)); s += [t for t, f in zip(S.g['stk'].t, S.g['stk'].A['first']) if str(f)[:10] >= new]        # только что дописанные: цены у них ещё нет
    al = load(STATE / 'alias.json', {}); s = [al.get(t, t) for t in s] + ['X' + t + 'X' for t, k in zip(S.g['fnd'].t, S.g['fnd'].A['kind']) if k == 'cef' and len(t) <= 4]
    return sorted({symbol(t) for t in s} | {'^VIX', '^VIX3M', '^GSPC', '^SP500TR'})


def snapshot(label, syms=None):
    """снимок всего списка; возвращает (строки, путь к файлу)"""
    y, way = client(); t0 = time.time(); syms = syms or universe()
    try:
        R = y.quotes(syms)
    except YahooError as e:
        if way == 'прямой':
            raise
        log('посредник сорвался:', e, '— иду прямым путём'); y, way = Direct(), 'прямой'; R = y.quotes(syms)
    t = now(); p = SNAP / f'{t:%Y-%m-%d-%H%M}-{label}.jsonl.gz'; p.parent.mkdir(parents=True, exist_ok=True); q = p.with_name('.' + p.name)
    with gzip.open(q, 'wt') as f:
        for r in R:
            f.write(json.dumps({**{k: r.get(k) for k in FIELDS}, 'ca': r.get('corporateActions') or None}, ensure_ascii=False) + '\n')
    q.rename(p); log(f'снимок {p.name}: спросил {len(syms)}, получил {len(R)}, путь {way}, запросов {y.n}, {time.time() - t0:.0f} с')
    R = read(p); keep_schedule(R); return R, p


def read(p):
    """снимок строками; сменившие тикер бумаги видны и под прежним именем"""
    with gzip.open(p, 'rt') as f:
        R = [json.loads(x) for x in f]
    al = load(STATE / 'alias.json', {}); Q = {r['symbol']: r for r in R}
    for old, new in al.items():
        r = Q.get(symbol(new))
        if r:
            Q[symbol(old)] = {**r, 'symbol': symbol(old)}
    return list(Q.values())


def latest(label, day):
    """последний снимок дня с этой меткой"""
    f = sorted(SNAP.glob(f'{day}-*-{label}.jsonl.gz')); return f[-1] if f else None


def keep_schedule(R):
    """время отчёта, каким его называли каждый день: после отчёта Yahoo заменяет его следующим"""
    p = STATE / 'sched.json'; z = load(p, {}); d = str(now().date())
    for r in R:
        t = r.get('earningsTimestamp')
        if r.get('quoteType') == 'EQUITY' and t:
            h = z.setdefault(r['symbol'], [])
            if not h or h[-1][0] != t:
                h.append([t, d]); del h[:-6]
    dump(p, z)


def tidy(keep=45):
    """снимки старше keep дней не храним: цены дня уже в файле дня"""
    lim = str(now().date() - dt.timedelta(keep))
    for f in SNAP.glob('*.jsonl.gz'):
        if f.name[:10] < lim:
            f.unlink()

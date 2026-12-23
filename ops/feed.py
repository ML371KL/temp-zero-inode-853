"""Котировки Yahoo: главный путь — свой посредник на Cloudflare (/api/relay, секрет S853_RELAY_KEY), запасной — прямой, не больше 20 запросов за раз:
адрес сервера делит лимит с панелью 839. Снимок — файл snap/ГГГГ-ММ-ДД-ЧЧММ-метка.jsonl.gz, одна бумага — одна строка."""
import gzip, json, re, time, urllib.error, urllib.parse, urllib.request
from common import *
import numpy as np
from yahoo import Yahoo, YahooError, symbol, FIELDS

DIRECT_MAX = 20
SHUT = 3
RELAY = os.environ.get('S853_RELAY', 'https://tzi-853.pages.dev/api/relay')


class Shut(YahooError):
    """ряды по одной бумаге закрыты: SHUT отказов подряд. До конца прогона их больше не спрашиваем"""


class Patient(Yahoo):
    """ряды по одной бумаге с предохранителем: отказ источника (429, 5xx, обрыв) стоит до минуты ожидания, и ждать его на каждой из сотни бумаг нельзя"""
    bad = 0

    def chart(self, sym, **k):
        if self.bad >= SHUT:
            raise Shut(f'ряды Yahoo закрыты: {SHUT} отказа подряд')
        try:
            r = super().chart(sym, **k)
        except YahooError as e:
            self.bad = 0 if re.search(r'\b(400|404|422)\b', str(e)) else self.bad + 1       # неизвестная бумага — не отказ источника
            raise
        self.bad = 0; return r


class Relay(Patient):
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
                pause = (15 if e.code == 429 else 2) * (a + 1)
            except (OSError, ValueError) as e:
                why = repr(e)[:120]; pause = 1.5 * (a + 1)
            if a < tries - 1:                      # после последней попытки ждать нечего
                time.sleep(pause)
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

    def _get(self, u, tries=2):                    # chart() движка собирает адрес сам — разбираем его на поля посредника
        p = urllib.parse.urlsplit(u); q = dict(urllib.parse.parse_qsl(p.query)); r = self._post(dict(op='chart', symbol=urllib.parse.unquote(p.path.rsplit('/', 1)[1]), interval=q['interval'], range=q['range'], prepost='includePrePost' in q), tries)
        return json.dumps(r).encode()


class Direct(Patient):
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


def ask(t, al=None):
    """под каким именем спрашивать бумагу справочника: сменила тикер — под новым"""
    al = load(STATE / 'alias.json', {}) if al is None else al; return symbol(al.get(t) or al.get(symbol(t)) or t)


def universe(store_days=10):
    """живые бумаги хранилища (была цена за последние дни), все бумаги справочника, которые торгуются на бирже сейчас (список недели, assets.py), и индексы; стоимости активов фондов — отдельно, navs()"""
    from store import Store
    D = Store(STORE, groups=()).days; S = Store(STORE, str(D[-store_days]), fields={g: ('C',) for g in ('stk', 'fnd', 'prf')}, trim=False); s = []
    for g in ('stk', 'fnd', 'prf'):
        s += [t for t, k in zip(S.g[g].t, np.isfinite(S.g[g].C).any(0)) if k]
    new = str(now().date() - dt.timedelta(30)); s += [t for t, f in zip(S.g['stk'].t, S.g['stk'].A['first']) if str(f)[:10] >= new]        # только что дописанные: цены у них ещё нет
    al = load(STATE / 'alias.json', {}); on = {symbol(t) for t in load(STATE / 'listed.json', [])}; s += [t for t in S.g['stk'].t if ask(t, al) in on]; dead = set(load(STATE / 'retired.json', []))
    return sorted({ask(t, al) for t in s if t not in dead} | {'^VIX', '^VIX3M', '^GSPC', '^SP500TR'})


def navs(y):
    """стоимости активов закрытых фондов (тикеры X…X). Нужны одному правилу, поэтому их молчание — не сбой снимка: пустые места заполнит следующий снимок"""
    A = load(STORE / 'assets.json')['fnd']; s = ['X' + t + 'X' for t, k in zip(A['t'], A['kind']) if k == 'cef' and len(t) <= 4]
    try:
        R = y.quotes(s, min_share=0)
    except YahooError as e:
        log('стоимость активов не ответила:', e); return []
    log(f'стоимость активов: спросил {len(s)}, получил {len(R)}'); return R


def snapshot(label, syms=None):
    """снимок всего списка; возвращает (строки, путь к файлу)"""
    y, way = client(); t0 = time.time(); syms = syms or universe()
    try:
        R = y.quotes(syms)
    except YahooError as e:
        if way == 'прямой':
            raise
        log('посредник сорвался:', e, '— иду прямым путём'); y, way = Direct(), 'прямой'; R = y.quotes(syms)
    m = len(R)
    if label in ('close', 'check'):                # выходят вечером и утром, днём спрашивать нечего
        R += navs(y)
    t = now(); p = SNAP / f'{t:%Y-%m-%d-%H%M}-{label}.jsonl.gz'; p.parent.mkdir(parents=True, exist_ok=True); q = p.with_name('.' + p.name)
    with gzip.open(q, 'wt') as f:
        for r in R:
            f.write(json.dumps({**{k: r.get(k) for k in FIELDS}, 'ca': r.get('corporateActions') or None}, ensure_ascii=False) + '\n')
    q.rename(p); log(f'снимок {p.name}: спросил {len(syms)}, получил {m}, путь {way}, запросов {y.n}, {time.time() - t0:.0f} с')
    R = read(p); keep_schedule(R); return R, p


def read(p):
    """снимок строками; сменившие тикер бумаги видны и под прежним именем. Тикер умершей компании, занятый новой, достаётся только новой: у неё своя запись справочника"""
    with gzip.open(p, 'rt') as f:
        R = [json.loads(x) for x in f]
    al = load(STATE / 'alias.json', {}); Q = {r['symbol']: r for r in R}
    for old, new in al.items():
        r = Q.get(symbol(new))
        if r:
            Q[symbol(old)] = {**r, 'symbol': symbol(old)}
    for t in load(STATE / 'retired.json', []):
        Q.pop(symbol(t), None)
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


def tidy(keep=45, event=730):
    """вечерние и утренние снимки храним keep дней: их цены уже в файле дня. Снимки до открытия (pre) и до закрытия (last) — два года: этих цен больше нигде нет, по ним проверяют записи дневника и отбор правил"""
    old = lambda n: str(now().date() - dt.timedelta(n))
    for f in SNAP.glob('*.jsonl.gz'):
        if f.name[:10] < old(event if f.name.endswith(('-pre.jsonl.gz', '-last.jsonl.gz')) else keep):
            f.unlink()

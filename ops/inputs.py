"""Недневные входы расчёта: store/ext/*. Везде только дописывание: прошлые строки не меняются.
Удача входа запоминается днём, до которого он полон (inputs.json); по нему страница помечает отставшие правила."""
import csv, gzip, io, itertools, json, re, shutil, time, urllib.error, urllib.request
from common import *
import numpy as np
from feed import Shut, ask
from yahoo import YahooError, symbol

UA = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) tzi-853/1.0', 'Accept': '*/*'}


def get(u, timeout=40, tries=2):
    for a in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=timeout).read()
        except urllib.error.HTTPError:
            raise
        except OSError:
            if a == tries - 1:
                raise


def reader(name):
    p = EXT / name; return gzip.open(p, 'rt') if name.endswith('.gz') else open(p)


def rows(name, since=''):
    """строки таблицы словарями, начиная с дня since: целиком в память таблицы не берём"""
    with reader(name) as f:
        return [r for r in csv.DictReader(f) if r['date'] >= since]


def append(name, new, key):
    """дописать строки, которых ещё нет (по столбцам key), и столбцы .npz рядом, если он есть. Старые строки читаются потоком, новые приписываются в конец: память не растёт с таблицей"""
    if not new:
        return 0
    lo = min(str(r['date']) for r in new); have = set()
    with reader(name) as f:
        r = csv.reader(f); cols = next(r); ix, d = [cols.index(k) for k in key], cols.index('date')
        for x in r:
            if x[d] >= lo:
                have.add(tuple(x[i] for i in ix))
    add = [r for r in new if tuple(str(r[k]) for k in key) not in have]
    if not add:
        return 0
    b = io.StringIO(); csv.DictWriter(b, cols, restval='', extrasaction='ignore', lineterminator='\n').writerows(add); t = b.getvalue().encode(); p = EXT / name; q = p.with_name('.' + name)
    with open(p, 'rb') as f, open(q, 'wb') as g:
        shutil.copyfileobj(f, g); g.write(gzip.compress(t, 6) if name.endswith('.gz') else t); g.flush(); os.fsync(g.fileno())      # gzip из нескольких кусков читается как один
    os.chmod(q, 0o640); os.replace(q, p); follow(name)
    if name == 'hour.csv.gz':
        fresh_hours()
    return len(add)


HOUR_BASE = '2026-12-22'                         # таблица часовых баров по этот день лежит вне сервера (ops/hist.sha256)


def fresh_hours():
    """новые строки часовых баров отдельным файлом: в суточную копию сервера идёт он, а не вся таблица"""
    p = EXT / 'hour-new.csv'
    if p.exists():
        with open(p) as f:
            n = sum(1 for _ in f) - 1
    else:
        n = 0
    with reader('hour.csv.gz') as f:
        r = csv.reader(f); h = next(r); new = list(itertools.islice((x for x in r if x[1] > HOUR_BASE), n, None))
    with open(p, 'a') as f:
        csv.writer(f, lineterminator='\n').writerows(([] if n or p.stat().st_size else [h]) + new)


def follow(name):
    """догнать .npz за таблицей: прочитать только строки, которых в нём ещё нет. Те же столбцы и числа, что дал бы ext.pack, без чтения всей таблицы в память"""
    p = EXT / (name.split('.')[0] + '.npz')
    if not p.exists():
        return
    Z = dict(np.load(p)); n = len(Z['date'])
    with reader(name) as f:
        r = csv.reader(f); cols = next(r); new = list(itertools.islice(r, n, None))
    for k, v in zip(cols, zip(*new)):
        v = np.array(v) if Z[k].dtype.kind == 'U' else np.array(v, 'datetime64[D]').astype(int) if k == 'date' else np.array([float(x) if x not in ('', 'null') else np.nan for x in v], np.float32); Z[k] = np.concatenate([Z[k], v])
    b = io.BytesIO(); np.savez_compressed(b, **Z); write(p, b.getvalue())


# ---------- индексы Cboe, полная доходность S&P, вексель
def series(y, day):
    """series.npz: VIX, VIX3M, WPUT, PUT и прочие — cdn.cboe.com; S&P с дивидендами — Yahoo; трёхмесячная ставка — казначейство"""
    p = EXT / 'series.npz'; Z = dict(np.load(p)); num = lambda d: int(np.datetime64(d).astype('datetime64[D]').astype(int)); got = {}

    def add(n, pairs):
        last = Z[n + '_d'][-1]; new = sorted((num(d), v) for d, v in pairs if num(d) > last and num(d) <= num(day) and np.isfinite(v))
        if new:
            Z[n + '_d'] = np.r_[Z[n + '_d'], [a for a, _ in new]]; Z[n] = np.r_[Z[n], [b for _, b in new]]
        got[n] = str(np.datetime64(int(Z[n + '_d'][-1]), 'D'))
    for n in ('VIX', 'VIX3M', 'WPUT', 'PUT', 'BXM', 'CNDR', 'BFLY', 'PPUT', 'VIX9D'):
        try:
            t = get(f'https://cdn.cboe.com/api/global/us_indices/daily_prices/{n}_History.csv').decode().strip().splitlines()[-15:]
            add(n, [('{2}-{0}-{1}'.format(*r[0].split('/')), float(r[-1])) for r in (x.split(',') for x in t) if r[0].count('/') == 2])
        except (OSError, ValueError) as e:
            log(f'Cboe {n}:', repr(e)[:120])
    for n, s in (('SPXTR', '^SP500TR'), ('SPX', '^GSPC')):
        try:
            _, b, _, _ = y.chart(s, rng='1mo'); add(n, [(str(day_of(q[0])), q[4]) for q in b if close_time(day_of(q[0])) <= now()])
        except (YahooError, KeyError, ValueError) as e:
            log(f'Yahoo {s}:', repr(e)[:120])
    try:
        yr = dt.date.fromisoformat(str(day)).year; T = []
        for q in {yr, (dt.date.fromisoformat(str(day)) - dt.timedelta(12)).year}:
            r = list(csv.DictReader(io.StringIO(get(f'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{q}/all?type=daily_treasury_yield_curve&field_tdr_date_value={q}&_format=csv').decode())))
            T += [('{2}-{0}-{1}'.format(*x['Date'].split('/')), float(x['3 Mo'])) for x in r if x.get('3 Mo')]
        add('DGS3MO', T)
    except (OSError, ValueError, KeyError) as e:
        log('казначейство:', repr(e)[:120])
    b = io.BytesIO(); np.savez_compressed(b, **Z); write(p, b.getvalue()); log('ряды:', got)
    if all(n in got for n in ('VIX', 'VIX3M', 'WPUT', 'PUT', 'SPXTR')):
        seen('cboe', min(got[n] for n in ('VIX', 'VIX3M', 'WPUT', 'PUT', 'SPXTR')))
    return got


def vx(day):
    """расчётные цены трёх ближних фьючерсов VIX, файл на контракт"""
    a = dt.date.fromisoformat(str(day)); new, y, m = [], a.year, a.month

    def expiry(y, m):
        t = cal.third_friday(*((y + 1, 1) if m == 12 else (y, m + 1))) - dt.timedelta(30); return t if cal.is_open(t) else cal.shift(t, -1)
    old = {(r['contract'], r['date']) for r in rows('vx.csv', str(a - dt.timedelta(60)))}; n = 0
    while n < 3:
        e = expiry(y, m)
        if e >= a:
            n += 1
            try:
                t = csv.DictReader(io.StringIO(get(f'https://cdn.cboe.com/data/us/futures/market_statistics/historical_data/VX/VX_{e}.csv').decode()))
                new += [dict(contract=f'{y}-{m:02d}', date=r['Trade Date'], settle=float(r['Settle'])) for r in t if str(a - dt.timedelta(40)) <= r['Trade Date'] <= str(day) and float(r['Settle'] or 0) > 5 and (f'{y}-{m:02d}', r['Trade Date']) not in old]
            except (OSError, ValueError, KeyError) as e_:
                log(f'фьючерс VIX {e}:', repr(e_)[:120])
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    k = append('vx.csv', sorted(new, key=lambda r: (r['date'], r['contract'])), ('contract', 'date')); last = rows('vx.csv', str(a - dt.timedelta(60)))[-1]['date']; seen('vx', last); log(f'фьючерсы VIX: +{k}, до {last}')


# ---------- даты новостей
def news():
    """дописать даты позже последней известной: списки из ops/news-dates.json и график ВВП от bea.gov. Меньше двух месяцев вперёд — тревога: пора внести новый год"""
    p = EXT / 'news.json'; Z = load(p); N = {k: v for k, v in load(CODE / 'ops/news-dates.json').items() if k in Z}
    try:
        N['GDP'] = sorted(set(N['GDP']) | {x[:10] for x in json.loads(get('https://apps.bea.gov/API/signup/release_dates.json'))['Gross Domestic Product']['release_dates']})
    except (OSError, ValueError, KeyError) as e:
        log('bea.gov:', repr(e)[:120])
    k = 0
    for n, v in N.items():
        a = [d for d in v if d > Z[n][-1]]; Z[n] += a; k += len(a)
    if k:
        dump(p, Z)
    log(f'даты новостей: +{k}, известны до', {n: v[-1] for n, v in Z.items()}); short = [n for n, v in Z.items() if v[-1] < str(now().date() + dt.timedelta(60))]
    if short:
        raise Alarm(f'кончаются даты новостей {short}: внести новый год в ops/news-dates.json')


# ---------- вечер крипто-фондов
def eve(y, day):
    """часовые бары IBIT, FBTC, ETHA с вечерними торгами: последние пять дней"""
    new = []
    for t in ('IBIT', 'FBTC', 'ETHA'):
        try:
            _, b, _, _ = y.chart(t, interval='60m', rng='5d', prepost=True)
        except (YahooError, KeyError) as e:
            log(f'час {t}:', repr(e)[:120]); continue
        D = {}
        for q in b:
            z = dt.datetime.fromtimestamp(q[0], NY); D.setdefault(str(z.date()), {})[f'{z:%H:%M}'] = q
        for d, q in sorted(D.items()):
            if d <= str(day) and all(k in q for k in ('09:30', '14:30', '15:30', '16:00', '17:00')) and now() >= dt.datetime.fromisoformat(d + 'T18:05').replace(tzinfo=NY):
                new.append(dict(ticker=t, date=d, o=q['09:30'][1], p1530=q['14:30'][4], c=q['15:30'][4], e0=q['16:00'][1], x18=q['17:00'][4]))
    k = append('eve.csv', new, ('ticker', 'date')); d = max((r['date'] for r in new if r['ticker'] == 'IBIT'), default=None)
    if d:
        seen('eve', d)
    log(f'вечер фондов: +{k}, до {d}')


# ---------- первый час малых бумаг: только там, где дневной минимум дошёл до цены заявки правила
def hour(y, S, c, day, limit=250):
    """S, c — хранилище и общие ряды; берём бумаги, чей минимум дня не выше лимита правила с запасом 1 %: на прочих сделки быть не может.
    Ответили меньше 80 % — не пишем ничего: половина списка дала бы ложное наблюдение навсегда. Правило ждёт, день повторят ночной и утренний прогоны"""
    t = S.T - 1; k = c.k
    if str(S.days[t]) != str(day):
        raise ValueError(f'в хранилище нет дня {day}')
    A, V, P, L = [np.asarray(x, float) for x in (c.ADV[t - 1], c.VOL[t - 1], k.P[t], k.L[t])]
    with np.errstate(all='ignore'):
        u = np.flatnonzero((A >= 3e5) & (A < 1.5e7) & (P >= 5) & (V > .004) & (V < .06) & (L <= P * (1 - 2 * V) * 1.01))
    u = u[np.argsort(-A[u])]; m = min(len(u), limit); new, ok = [], 0; rng = '1d' if str(now().date()) == str(day) else '5d'
    for j in u[:limit]:
        try:
            _, b, _, sp = y.chart(ask(k.t[j]), interval='60m', rng=rng)
        except Shut as e:
            log(e); break
        except (YahooError, KeyError, IndexError, TypeError):
            continue
        B = [q for q in b if str(day_of(q[0])) == str(day)]; ok += bool(B); f = next((q for q in B if dt.datetime.fromtimestamp(q[0], NY).strftime('%H:%M') == '09:30'), None); r = [q for q in B if q is not f]      # пустой ответ — тоже отказ: минимум дня есть, значит, бумага торговалась
        if not f or None in f[1:6] or any(str(x) >= str(day) for x in sp):
            continue
        new.append(dict(ticker=k.t[j], date=str(day), o=round(f[1], 4), h1=round(f[2], 4), l1=round(f[3], 4), c1=round(f[4], 4), v1=round(f[5] * f[4]), l2=round(min((q[3] for q in r if q[3]), default=f[3]), 4), h2=round(max((q[2] for q in r if q[2]), default=f[2]), 4)))
    log(f'первый час {day}: подошли {m}, ответили {ok}, с первым часом {len(new)}')
    if ok < .8 * m:
        raise Alarm(f'часовые бары за {day}: ответили {ok} бумаг из {m}, «ловушки» ждут')
    append('hour.csv.gz', new, ('ticker', 'date')); seen('hour', day)


def hours(y, d=None, back=4):
    """первый час дня d или всех дней, которых ещё нет, не дальше четырёх торговых дней назад: старше часовых баров уже не отдают"""
    from store import Store
    from ctx import Ctx
    D = Store(STORE, groups=()).days; lim = str(cal.shift(last_open(), -back))
    for d in [d] if d else [str(x) for x in D[-back - 1:] if str(x) > (seen('hour') or '') and str(x) >= lim]:
        if d >= lim:
            S = Store(STORE, str(D[max(0, len(D[D <= np.datetime64(d)]) - 140)]), d, groups=('stk', 'fnd')); hour(y, S, Ctx(S), d); del S


# ---------- покупки инсайдеров: открытые данные панели 840
SITE840 = 'https://ml371kl.github.io/temp-zero-inode-840/data/'
KEEP840 = {None, 'planned', 'fund', 'sync', 'late', 'routine', 'regular'}      # прочие отметки отсева — не обыкновенная покупка на рынке: таких в таблице исследования нет
ENT = re.compile(r'\b(l\.?p\.?|llc|l\.l\.c|inc|corp|fund|partners|capital|trust|ltd|management|holdings|group|company|co|bank|advisors|foundation|n\.?a\.?|plc|s\.?a\.?|gmbh|investments?|associates|ventures)\b', re.I)


def ins_rows(feed, taken, prev, days, assets, bad=()):
    """покупки ленты 840 → строки таблицы ins.csv. taken — {день: бумаги, которые берёт бот}; prev — {бумага: день прошлой покупки}; days — торговые дни; assets — справочник акций; bad — бумаги, которые бот 840 не торгует (по прошлым годам: товарищества и иностранные эмитенты)"""
    ix = {t: i for i, t in enumerate(assets['t'])}; G = {}; prev = dict(prev)
    for x in feed:
        t = x['t'].replace('-', '.')
        if x['drop'] in KEEP840 and t in ix and x['sh'] and x['px'] and x['val']:
            f = x['fdate']; i = int(np.searchsorted(days, np.datetime64(f), side='right')) - 1; G.setdefault((str(days[i]), t), []).append(x)
    o = []
    for (d, t), v in sorted(G.items()):
        R = {x['role'] for x in v}; n = np.searchsorted(days, np.datetime64(d)); s = n - np.searchsorted(days, np.datetime64(prev[t])) if t in prev else ''; prev[t] = d; down = [min((x['sh'] / (x['own'] - x['sh'])) if x['own'] - x['sh'] >= 1 else 10., 10.) for x in v if x.get('own') and x['own'] >= x['sh']]
        o.append(dict(ticker=t, date=d, pred='NaN', taken=int(t in taken.get(d, ())), bad=int(t in bad or bool(re.search(r'\bL\.?P\.?$', assets['name'][ix[t]]))), nb=len({x['who'] for x in v}), bv=round(sum(x['val'] for x in v), 2), bsh=sum(x['sh'] for x in v),
                      down_max=round(max(down), 6) if down else '', lag_min=min((dt.date.fromisoformat(x['fdate']) - dt.date.fromisoformat(x['tdate'])).days for x in v), ceo=int('C' in R), cfo=int('F' in R), off=int(bool(R & {'C', 'F', 'O'})), dir=int(bool(R & {'C', 'D'})), ten=int(bool(R & {'T', 'X'})),
                      entity_any=int(any(ENT.search(x['who'] or '') for x in v)), plan_all=int(all(x['b5'] for x in v)), ns=0, since=s, smh_min=0, nb21=1, mn_main=''))
    return o


def sec_shut(day):
    """биржа работает, а SEC закрыта и подач не публикует: день Колумба, День ветеранов и дни из ops/sec_closed.json (их объявляют отдельно)"""
    d = dt.date.fromisoformat(str(day)); v = dt.date(d.year, 11, 11); v += dt.timedelta({5: -1, 6: 1}.get(v.weekday(), 0)); o = dt.date(d.year, 10, 1)
    return d in (v, o + dt.timedelta((0 - o.weekday()) % 7 + 7)) or str(d) in load(CODE / 'ops/sec_closed.json', [])


SEC_WAIT = 5                                     # столько торговых дней ждём список подач, которого SEC вовремя не выложила


def insiders(day):
    """подачи торгового дня day из ленты 840, когда она собрана после этого дня. Возвращает, есть ли день: от него зависит запись дневника (отметка ins_day).
    Закрытый день SEC — пустой. Рабочий день SEC без единой подачи — опоздавший список (29.12.2026): следующие дни берём, а отметка ins стоит перед ним, и наблюдения ждут; пришёл — строки допишутся. Не пришёл за SEC_WAIT торговых дней — одна тревога, и дальше без него"""
    from store import Store
    day = dt.date.fromisoformat(str(day)); have = rows('ins.csv', '2024'); full = seen('ins') or have[-1]['date']
    if full >= str(day):
        return True
    q = json.loads(get(SITE840 + 'feed.json', 90)); m = json.loads(get(SITE840 + 'morning.json')); got = {x['fdate'] for x in q}
    if m['coverage'].get('status') != 'complete' or m['pricesAsOf'] < str(day) and m['listFor'] < str(day):
        log(f'лента 840 ещё не дошла до {day}'); return False
    late = [d for d in cal.days(dt.date.fromisoformat(full) + cal.D1, day) if not sec_shut(d) and str(d) not in got]; lost = [d for d in late if len(cal.days(d, day)) > SEC_WAIT and str(d) < max(got, default='')]; late = [d for d in late if d not in lost]; ready = sec_shut(day) or str(day) in got; upto = cal.shift(late[0], -1) if late else day
    if lost and not done(day, f'нет подач SEC {lost[-1]}'):
        warn(f'вторая книга инсайдеров: подач за {", ".join(map(str, lost))} в ленте 840 нет больше {SEC_WAIT} торговых дней, считаю без них'); done(day, f'нет подач SEC {lost[-1]}', True)
    D = np.array(cal.days(dt.date(2024, 1, 2), day), 'datetime64[D]'); al = {symbol(v): k for k, v in load(STATE / 'alias.json', {}).items()}
    for x in q:
        x['t'] = al.get(symbol(x['t']), x['t'])
    taken = {z['date']: [al.get(symbol(r['t']), r['t']).replace('-', '.') for r in z['rows'] if r['main']][:3] for z in m['days']}      # бот берёт первые три строки основного списка; точных тикеров его сделок в открытых данных нет
    prev = {r['ticker']: r['date'] for r in have if '2024-01-02' <= r['date'] <= full}; A = load(STORE / 'assets.json')['stk']; bad = {r['ticker'] for r in have if r['bad'] == '1'}; new = [r for r in ins_rows([x for x in q if full < x['fdate'] <= str(day)], taken, prev, D, A, bad) if full < r['date'] <= str(day)]
    k = append('ins.csv', new, ('ticker', 'date')); upto > dt.date.fromisoformat(full) and seen('ins', upto); ready and seen('ins_day', day)
    log(f'покупки инсайдеров: +{k}, до {day}' + (f'; подач SEC за {", ".join(map(str, late))} ещё нет' if late else '')); return ready


# ---------- выплаты и отчёты: из ежедневных снимков
def divs(R, day):
    """крупные выплаты с экс-датой day: доля вчерашней цены. Объявленные вперёд — в divs_next.json, это список дневника.
    Объявляет Yahoo не все выплаты и не всегда верно: у бумаг, чьё вчерашнее закрытие разошлось с нашим, выплату называет ряд (ingest.settle, quiet.json)"""
    import collect as co
    A = {symbol(t): t for t in load(STORE / 'assets.json')['stk']['t']}; new = []; quiet = load(STATE / 'quiet.json', {}).get(str(day), {})
    for q in R:
        if q.get('quoteType') != 'EQUITY' or q['symbol'] not in A or not q.get('regularMarketPreviousClose'):
            continue
        p = q['regularMarketPreviousClose']; d, sp = co.actions(q, dt.date.fromisoformat(str(day))); f = quiet.get(A[q['symbol']], d / (p + d))
        if f > .02:
            new.append(dict(ticker=A[q['symbol']], date=str(day), frac=round(f, 5)))
    k = append('divs.csv', sorted(new, key=lambda r: r['ticker']), ('ticker', 'date')); seen('divs', day)
    dump(STATE / 'divs_next.json', [[A[t], d, round(f, 5)] for t, d, f in co.upcoming([q for q in R if q.get('quoteType') == 'EQUITY']) if t in A and f > .02 and d > str(day)]); log(f'выплаты: +{k}, из них без объявления у Yahoo: {sum(f > .02 for f in quiet.values())} {sorted(quiet)[:5]}')


def reaction(ts):
    """время отчёта → (день реакции, 1 — отчёт после закрытия, 0 — до открытия или днём)"""
    z = dt.datetime.fromtimestamp(ts, NY); d = z.date()
    if z.hour >= 16 or not cal.is_open(d):
        return (cal.nxt(d) if z.hour >= 16 or not cal.is_open(d) else d), 1
    return d, 0


def earn(day):
    """отчёты с днём реакции day: по времени отчёта, которое Yahoo называл до самого отчёта"""
    A = {symbol(t): t for t in load(STORE / 'assets.json')['stk']['t']}; new = []; prev = {}
    for r in rows('earn.csv', str(dt.date.fromisoformat(str(day)) - dt.timedelta(60))):
        prev[r['ticker']] = r['date']
    for s, h in load(STATE / 'sched.json', {}).items():
        for ts, said in h:
            if s not in A:
                continue
            d, a = reaction(ts)
            if str(d) == str(day) and said <= str(day) and (s not in A or not prev.get(A[s]) or (d - dt.date.fromisoformat(prev[A[s]])).days >= 25):
                new.append(dict(ticker=A[s], date=str(d), h=a, p=1)); break
    k = append('earn.csv', sorted(new, key=lambda r: r['ticker']), ('ticker', 'date')); seen('earn', day); log(f'отчёты: +{k}')


# ---------- поправки к размещениям (S-1/A, F-1/A): списки подач SEC
SEC, FORMS = 'https://www.sec.gov/', ('S-1/A', 'F-1/A')
SEC_LINE = re.compile(r'^(S-1/A|F-1/A)\s.*?\s(\d{1,10})\s+(\d{4}-\d\d-\d\d)\s+edgar/data/\S+\s*$')      # строка квартального списка: форма, компания, CIK, день, файл
SEC_DAYS = 5                                     # пропущено больше будних дней — берём не дневные списки, а квартальный: один запрос


def sec(path):
    """файл SEC или None, если его нет: праздник или ещё не вышел (хранилище SEC отвечает на это 403 AccessDenied). Правила SEC: в заголовке имя и почта (SEC_UA в env, её вписывает владелец), не больше 10 запросов в секунду; у нас один-два в сутки"""
    ua = os.environ['SEC_UA'].strip()
    if not (ua.isascii() and ua.isprintable() and '@' in ua):      # иначе urllib приводит заголовок целиком в тексте своей ошибки, и почта уходит в журнал и в тревогу
        raise Alarm('SEC_UA в env: нужны имя латиницей и почта, одной строкой')
    try:
        with urllib.request.urlopen(urllib.request.Request(SEC + path, headers={'User-Agent': ua, 'Accept-Encoding': 'gzip'}), timeout=60) as r:
            b = r.read(); return gzip.decompress(b) if r.headers.get('Content-Encoding') == 'gzip' else b
    except urllib.error.HTTPError as e:
        if e.code == 404 or e.code == 403 and b'AccessDenied' in e.read(4000):
            return None
        raise OSError(f'SEC отказал: HTTP {e.code}') from None


def sec_day(b):
    """дневной список (index.ГГГГММДД.json) → [(форма, CIK, день)]. Строк мало (в рабочий день их от 2,7 тыс.) или половина не того вида — SEC сменила файл или не довыложила: лучше ошибка, чем тихий пустой день"""
    R = json.loads(b); g = [r for r in R if isinstance(r, dict) and isinstance(r.get('formType'), str) and str(r.get('cik', '')).strip().isdigit() and re.fullmatch(r'\d{8}|\d{4}-\d\d-\d\d', str(r.get('dateFiled', '')).strip())] if isinstance(R, list) else []
    if len(g) < max(1000, .5 * len(R)):
        raise ValueError(f'дневной список SEC не того вида: годных строк {len(g)} из {len(R)}')
    return [(r['formType'].strip(), int(r['cik']), str(dt.date.fromisoformat(str(r['dateFiled']).strip()))) for r in g if r['formType'].strip() in FORMS]


def sec_quarter(b):
    """квартальный список (form.gz) → ([(форма, CIK, день)], последний день, за который он полон — «Last Data Received» из шапки)"""
    o, end, n, k = [], None, 0, 0
    with gzip.open(io.BytesIO(b), 'rt', encoding='latin-1') if b[:2] == b'\x1f\x8b' else io.TextIOWrapper(io.BytesIO(b), 'latin-1') as f:
        for i, l in enumerate(f):
            if i < 20 and l.startswith('Last Data Received:'):
                m, *x = l.split(':', 1)[1].split(); end = str(dt.datetime.strptime(' '.join([m[:3], *x]), '%b %d, %Y').date())      # в дневных списках месяц сокращён
            n += ' edgar/data/' in l; k += l.startswith(FORMS); m = SEC_LINE.match(l)
            if m:
                o.append((m[1], int(m[2]), m[3]))
    if not end or not n or k != len(o):           # поправок в первые дни квартала может ещё не быть, а неразобранной строки нашей формы быть не может
        raise ValueError(f'квартальный список SEC не того вида: шапка {end}, строк {n}, наших {k}, разобрано {len(o)}')
    return o, end


def forms(day):
    """поправки к размещениям по торговый день day — в forms.csv, по всем тикерам компании, как в истории. Будний день без списка, за которым вышел следующий, — праздник SEC или закрытый файл: решает квартальный список"""
    last, day = seen('forms') or rows('forms.csv')[-1]['date'], str(day)
    if last >= day:
        return
    if not os.environ.get('SEC_UA'):
        log('формы SEC: в env нет SEC_UA'); return
    a = dt.date.fromisoformat(last); W = [d for d in (a + dt.timedelta(i) for i in range(1, (dt.date.fromisoformat(day) - a).days + 1)) if d.weekday() < 5]; Q = lambda d: f'{d.year}/QTR{(d.month + 2) // 3}'; K = load(STORE / 'assets.json')['stk']; C, F, end, hole = {}, [], None, []
    for t, c in zip(K['t'], K['cik']):
        if c:
            C.setdefault(int(c), []).append(t)
    big = len(W) > SEC_DAYS
    if not big:
        for d in W:
            b = sec(f'Archives/edgar/daily-index/{Q(d)}/index.{d:%Y%m%d}.json')
            if b:
                F += sec_day(b); end = str(d)
            else:
                hole.append(str(d))
            time.sleep(.5)
        big = bool(end) and any(d < end for d in hole)      # файла нет, а следующий вышел: праздник или SEC закрыла файл рабочего дня (так было 08–09.12.2026). Решает квартальный список
    if big:
        F, end = [], None
        for q, z in sorted({(Q(d), str(dt.date(d.year + (d.month > 9), (d.month + 2) // 3 * 3 % 12 + 1, 1) - dt.timedelta(1))) for d in W}):
            b = sec(f'Archives/edgar/full-index/{q}/form.gz')
            if not b:
                break                             # без старого квартала новый не берём: дни старого пропали бы навсегда
            f, e = sec_quarter(b); F += f; end = min(e, day); lo = f'{q[:4]}-{3 * int(q[-1]) - 2:02d}-01'; old = {(r['ticker'], r['date']) for r in rows('forms.csv', lo) if r['date'] <= last}; got = {(t, d) for _, c, d in f for t in C.get(c, ())}
            log(f'квартальный список SEC {q}: поправок {len(f)}, полон по {e}; из {len(old)} прежних строк нашлось {len(old & got)}')
            if len(old - got) > max(2, .1 * len(old)) or old and not old & got:
                raise ValueError(f'квартальный список SEC {q} не сходится с историей: из {len(old)} строк нашлось {len(old & got)}')
            if e < z and (dt.date.fromisoformat(day) - dt.date.fromisoformat(z)).days <= SEC_DAYS:
                break                         # квартал ещё не доведён до конца. Прошло больше пяти дней — уже не доведут: в последний его день SEC была закрыта или список не вышел (так будет 31.12.2027), берём следующий
    if not end or end <= last:
        n = len(cal.days(a, dt.date.fromisoformat(day))) - 1; log(f'формы SEC: списка после {last} ещё нет')
        if n > 3:
            raise Alarm(daily(f'списков SEC нет с {last}, «Перед размещением» стоит'))
        return
    k = append('forms.csv', list({(t, d): dict(ticker=t, date=d, form=f) for f, c, d in sorted(F, key=lambda x: (x[2], x[1])) for t in C.get(c, ()) if last < d <= end}.values()), ('ticker', 'date')); seen('forms', end); log(f'формы SEC: +{k}, до {end}')


# ---------- ставки займа IBKR: копим впрок, правилам пока не нужны
def borrow(day):
    import ftplib
    b = io.BytesIO(); f = ftplib.FTP('ftp2.interactivebrokers.com', timeout=40)
    try:
        f.login('shortstock', ''); f.retrbinary('RETR usa.txt', b.write)
    finally:
        f.close()
    t = b.getvalue()
    if t.count(b'\n') < 5000:
        raise ValueError(f'куцый файл ставок: {len(t)} байт')
    write(STATE / f'borrow/{day}.txt.gz', gzip.compress(t, 9)); log(f'ставки займа: {t.count(10)} строк, {len(t) // 1024} КБ')

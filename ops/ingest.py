"""Файл дня: снимок после закрытия → store/live/ГГГГ-ММ-ДД.npz. Записанные цены не меняются никогда; позже дописывается только пустая стоимость активов фондов (она выходит вечером или утром)."""
import json, re
from common import *
import numpy as np
import collect as co
from store import Store
from yahoo import YahooError, symbol

GR = ('stk', 'fnd', 'prf')


def nav_day(ts):
    """к какому торговому дню относится стоимость активов: вечерняя — к сегодняшнему, утренняя (до 15:00) — к вчерашнему"""
    z = dt.datetime.fromtimestamp(ts, NY); d = z.date(); return cal.shift(d, -1) if z.hour < 15 or not cal.is_open(d) else d


def prev_close(day):
    S = Store(STORE, str(day - dt.timedelta(12)), str(day - cal.D1), fields={g: ('C',) for g in GR}, trim=False); return {g: S.g[g].C[-1] for g in GR}, S.days[-1].astype(object)


def day_file(R, day, client=None):
    """записать день. Мало цен, чужая дата или дыра перед днём — тревога, день не записан"""
    p = STORE / f'live/{day}.npz'
    if p.exists():
        log(f'день {day} уже записан'); return False
    for t in STORE.glob('live/*.tmp.npz'):          # обрывок прошлого сбоя: хранилище его не прочтёт
        t.unlink()
    Q = {q['symbol']: q for q in R}; w = Q.get('IWM', {})
    if day_of(w.get('regularMarketTime') or 0) != day:
        raise Alarm(f'котировки не за {day}: последняя сделка IWM — {day_of(w.get("regularMarketTime") or 0)}')
    pc, last = prev_close(day)
    if last != cal.shift(day, -1):
        raise Alarm(f'перед {day} пропущен день: в хранилище последний {last}')
    A = load(STORE / 'assets.json'); X, W = co.day(R, A, day, pc); X['fnd_N'][:] = np.nan
    far = differ(R, A, pc, day); n = int(np.isfinite(X['stk_C']).sum()); bad = check_open(X, A, pc, client) if client else []
    STORE.joinpath('live').mkdir(exist_ok=True)
    try:
        co.write(STORE, str(day), X, A, pc)
    except ValueError as e:
        raise Alarm(str(e)) from e
    fill_nav(R); gone(R, A, pc, X, day); log(f'день {day} записан: акций {n}, вчерашнее закрытие разошлось у {len(far)} {far[:8]}, открытий выброшено {len(bad)} {bad[:8]}')
    if len(far) > .01 * n and (STORE / f'live/{last}.npz').exists():        # первый день после истории: у истории другой источник закрытий и цены до осенних сплитов, расхождения ожидаемы
        warn(f'вчерашнее закрытие разошлось у {len(far)} бумаг из {n}')
    return True


def late_file(R, day):
    """снимок за двадцать минут до закрытия → store/late/ДЕНЬ.npz: цена, размах и оборот к этому часу. По нему расчёт отбирает бумаги правил со входом на закрытии — ровно те, что стоят в записи дневника.
    Снимка нет или он куцый — файла нет: такой день расчёт возьмёт по закрытию с поправкой (rules.LATE)"""
    p = STORE / f'late/{day}.npz'
    if p.exists():
        return False
    if not R:
        warn(f'снимка до закрытия за {day} нет: ночные правила посчитаны по закрытию с поправкой'); return False
    from lists import close_row
    Q = {q['symbol']: q for q in R}; A = load(STORE / 'assets.json'); X = {}
    for g in GR:
        z = np.array([(close_row(Q[symbol(t)], day) if symbol(t) in Q else None) or (np.nan,) * 6 for t in A[g]['t']], np.float32); X.update({f'{g}_{f}': z[:, i] for f, i in (('P', 3), ('H', 1), ('L', 2), ('V', 4))})
    n, m = int(np.isfinite(X['stk_P']).sum()), int(np.isfinite(np.load(STORE / f'live/{day}.npz')['stk_C']).sum())
    if n < co.MIN_SHARE * m:
        warn(f'снимок до закрытия за {day} куцый: {n} бумаг из {m}'); return False
    p.parent.mkdir(exist_ok=True); t = STATE / f'late-{day}.npz'; np.savez_compressed(t, **X); os.replace(t, p); log(f'снимок до закрытия за {day}: акций {n} из {m}'); return True


def differ(R, A, pc, day):
    """у каких акций вчерашнее закрытие по Yahoo не наше: выплату и сплит (отношение больше полутора раз) за расхождение не считаем"""
    Q = {q['symbol']: q for q in R}; o = []
    for t, c in zip(A['stk']['t'], pc['stk']):
        q = Q.get(symbol(t)) if np.isfinite(c) else None; p = q and q.get('regularMarketPreviousClose')
        if p and q.get('regularMarketTime') and day_of(q['regularMarketTime']) == day:
            dv, sp = co.actions(q, day); r = (c / sp - dv) / p
            if abs(r - 1) > .002 and 1 / 1.5 < r < 1.5:
                o.append(t)
    return o


def check_open(X, A, pc, y, limit=40):
    """подозрительное открытие: разрыв больше 12 % и больше чем на 1 % мимо первой минуты торгов — открытие дня выбрасываем"""
    with np.errstate(all='ignore'):
        g = np.abs(X['stk_O'] / X['stk_P'] - 1); dv = X['stk_C'] * X['stk_V']
    u = np.flatnonzero((g > .12) & (dv > 3e6)); u = u[np.argsort(-dv[u])][:limit]; bad = []
    for j in u:
        t = A['stk']['t'][j]
        try:
            _, b, _, _ = y.chart(symbol(t), interval='1m', rng='1d')
        except (YahooError, KeyError, IndexError, TypeError):
            continue
        f = next((q for q in b if dt.datetime.fromtimestamp(q[0], NY).strftime('%H:%M') >= '09:30'), None)
        if f and f[1] and dt.datetime.fromtimestamp(f[0], NY).strftime('%H:%M') <= '09:35' and abs(X['stk_O'][j] / f[1] - 1) > .01:
            X['stk_O'][j] = np.nan; bad.append(t)
    return bad


def fill_nav(R):
    """стоимость активов фондов: пустое место в файле её дня заполняется, записанное не трогается"""
    A = load(STORE / 'assets.json')['fnd']; ix = {'X' + t + 'X': i for i, t in enumerate(A['t'])}; D = {}
    for q in R:
        i = ix.get(q['symbol'])
        if i is not None and A['kind'][i] == 'cef' and q.get('regularMarketPrice') and q.get('regularMarketTime') and (now().timestamp() - q['regularMarketTime']) < 5 * 86400:
            D.setdefault(nav_day(q['regularMarketTime']), []).append((i, q['regularMarketPrice']))
    for d, v in sorted(D.items()):
        p = STORE / f'live/{d}.npz'
        if not p.exists():
            continue
        z = dict(np.load(p)); N = z['fnd_N']; k = 0
        for i, x in v:
            if i < len(N) and not np.isfinite(N[i]):
                N[i] = x; k += 1
        if k:
            t = STATE / f'nav-{d}.npz'; np.savez_compressed(t, **z); os.replace(t, p)
        m = int(np.isfinite(N).sum()); log(f'стоимость активов за {d}: +{k}, всего {m}')
        if m > 150:
            seen('nav', d)


def gone(R, A, pc, X, day):
    """бумага была вчера, а сегодня нет: ушла с биржи (последняя цена окончательная), сменила тикер или просто не торговалась"""
    Q = {q['symbol']: q for q in R}; al = load(STATE / 'alias.json', {}); z = load(STATE / 'gone.json', {}); T = A['stk']['t']; known = {symbol(t) for g in GR for t in A[g]['t']}
    for q in R:
        for a in q.get('ca') or []:
            m = a.get('meta') or {}
            if m.get('eventType') == 'TICKER_CHANGE' and m.get('newTicker') and dt.datetime.fromtimestamp(m['dateEpochMs'] / 1000, NY).date() <= day + cal.D1 and q['symbol'] in known and re.fullmatch(r'[A-Z][A-Z0-9.-]{0,9}', m['newTicker']) and symbol(m['newTicker']) not in known:
                al[q['symbol']] = m['newTicker']
    for i in np.flatnonzero(np.isfinite(pc['stk']) & ~np.isfinite(X['stk_C'])):
        q = Q.get(symbol(T[i]), {}); ev = [a['meta']['eventType'] for a in q.get('ca') or [] if a.get('meta')]; z.setdefault(T[i], dict(since=str(day), why='ушла с биржи' if 'DELISTING' in ev else 'сменила тикер' if 'TICKER_CHANGE' in ev else 'без события'))
    for t in [t for t in z if np.isfinite(X['stk_C'][T.index(t)])]:
        del z[t]
    dump(STATE / 'alias.json', al); dump(STATE / 'gone.json', z); log(f'без цены сегодня, хотя были вчера: {sum(v["since"] == str(day) for v in z.values())}; ждут события больше 5 дней: {sum(v["why"] == "без события" and len(cal.days(dt.date.fromisoformat(v["since"]), day)) > 5 for v in z.values())}')


def verify(R, day):
    """утренняя сверка: закрытие дня day в хранилище против того, что котировка называет сейчас; расхождение больше 0,2 % у 1 % бумаг — тревога"""
    S = Store(STORE, str(day), str(day), fields={g: ('C',) for g in GR}, trim=False); Q = {q['symbol']: q for q in R}; n = b = 0; w = []
    for i, t in enumerate(S.g['stk'].t):
        c = S.g['stk'].C[-1, i]; q = Q.get(symbol(t)); p = q.get('regularMarketPrice') if q else None
        if np.isfinite(c) and p and q.get('regularMarketTime') and day_of(q['regularMarketTime']) == day:
            n += 1
            if abs(p / c - 1) > .002:
                b += 1; w.append((t, round(float(c), 4), p))
    log(f'сверка закрытий {day}: бумаг {n}, разошлись больше 0,2 %: {b} {w[:6]}')
    if n < 2000 or b > .01 * n:
        raise Alarm(f'сверка закрытий {day}: сверено {n}, разошлись {b}')


def etalon(y, day, k=200):
    """выборочная сверка файла дня с рядом Yahoo по одной бумаге: открытие и закрытие, б.п."""
    S = Store(STORE, str(day), str(day), fields={g: ('O', 'C') for g in GR}, trim=False); G = S.g['stk']; u = np.flatnonzero(np.isfinite(G.C[-1])); rg = np.random.default_rng(int(str(day).replace('-', ''))); o = []
    for i in rg.choice(u, min(k, len(u)), replace=False):
        try:
            _, b, _, _ = y.chart(symbol(G.t[i]), rng='5d')
        except (YahooError, KeyError, IndexError, TypeError):
            continue
        q = next((x for x in b if day_of(x[0]) == day), None)
        if q and q[4]:
            o.append((G.t[i], round((float(G.C[-1, i]) / q[4] - 1) * 1e4, 1), round((float(G.O[-1, i]) / q[1] - 1) * 1e4, 1) if q[1] and np.isfinite(G.O[-1, i]) else None))
    c = np.abs([x[1] for x in o]); p = STATE / 'etalon.json'; z = load(p, {}); w = dt.datetime.fromtimestamp((STORE / f'live/{day}.npz').stat().st_mtime, NY); z.setdefault(str(day), {}); z[str(day)] = dict(written=z[str(day)].get('written') or f'{w:%Y-%m-%d %H:%M}', n=len(o), close1=round(float((c <= 1).mean()), 4), open1=round(float(np.mean([abs(x[2]) <= 1 for x in o if x[2] is not None])), 4), worst=sorted(o, key=lambda x: -abs(x[1]))[:5]); dump(p, z); log('сверка с рядами по одной бумаге:', z[str(day)]); return z[str(day)]

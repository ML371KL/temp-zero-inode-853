"""Дни, которые не записали вовремя: собрать файлы дня из дневных рядов Yahoo по одной бумаге. Около 5 500 запросов, 40–50 минут, поэтому по частям:
сделанное лежит в rebuild.jsonl, ночной прогон и выходные продолжают с того же места. Один обход закрывает все дни, потерянные к его началу: ряд отдаёт месяц.
Прежде чем дописать день в хранилище, требуем то же, что от снимка: цены у 90 % бумаг, торговавшихся накануне."""
import json, time
from common import *
import numpy as np
import collect as co, ingest
from feed import Shut, ask, latest, read
from store import Store
from yahoo import YahooError

GR, PART = ingest.GR, STATE / 'rebuild.jsonl'


def row(day, bars, divs, sp):
    """бар дня и вчерашнее закрытие в ценах того дня: ряд Yahoo пересчитан на все сплиты позже дня, а вчерашнее закрытие хранилища уже без выплаты и со сплитом. Седьмое число — выплата"""
    i = next((i for i, b in enumerate(bars) if day_of(b[0]) == day), None)
    if not i:                                      # в этот день не торговалась или ряд с него начинается
        return None
    _, o, h, l, c, v = bars[i][:6]; k = float(np.prod([x for d, x in sp.items() if d > day] or [1.])); dv = sum(x for d, x in divs.items() if d == day); f = lambda x: None if x is None else round(x * k, 6)
    return [f(o) if o and h and l and l * .999 <= o <= h * 1.001 else None, f(h or c), f(l or c), f(c), round((v or 0) / k), f(bars[i - 1][4] - dv), f(dv)]


def todo(day):
    """[(группа, номер, что спросить)]: сначала фонды — их мало, а правил на них много, — потом акции и префы по обороту"""
    A = load(STORE / 'assets.json'); al = load(STATE / 'alias.json', {}); D = Store(STORE, groups=()).days; a = [str(x) for x in D if x < np.datetime64(day)][-10:]; S = Store(STORE, a[0], fields={g: ('C', 'V') for g in GR}, trim=False); o = {}
    for g in GR:
        m = np.nan_to_num(S.g[g].C * S.g[g].V, nan=-1).max(0); o[g] = [(g, int(i), ask(A[g]['t'][i], al)) for i in np.argsort(-m, kind='stable') if m[i] >= 0]
    return o['fnd'] + [('nav', i, 'X' + A['fnd']['t'][i] + 'X') for _, i, _ in o['fnd'] if A['fnd']['kind'][i] == 'cef' and len(A['fnd']['t'][i]) <= 4] + o['stk'] + o['prf']


def collect(y, days, minutes):
    """спросить, сколько успеем; возвращает дни этого обхода, если спрошены все, иначе пусто"""
    if not PART.exists():
        PART.write_text(json.dumps(list(map(str, days))) + '\n')
    L = PART.read_text().splitlines(); days = [dt.date.fromisoformat(d) for d in json.loads(L[0])]; have = {(x[0], x[1]) for x in map(json.loads, L[1:])}; T = [x for x in todo(days[0]) if x[:2] not in have]; end = time.time() + minutes * 60; n = 0
    with open(PART, 'a') as f:
        for g, i, s in T:
            if time.time() > end:
                break
            try:
                _, b, dv, sp = y.chart(s, rng='1mo')
            except Shut as e:
                log(e); break
            except YahooError:
                if y.bad:                          # отказ источника: спросим в следующий раз
                    continue
                b, dv, sp = [], {}, {}             # такой бумаги у него нет: больше не спрашиваем
            except (KeyError, IndexError, TypeError):
                b, dv, sp = [], {}, {}
            f.write(json.dumps([g, i, *(next((q[4] for q in b if day_of(q[0]) == d), None) if g == 'nav' else row(d, b, dv, sp) for d in days)]) + '\n'); n += 1
    log(f'сборка дней {", ".join(map(str, days))}: спрошено {n}, осталось {len(T) - n}'); return days if n == len(T) else []


def write(days):
    """собранное → файлы дней и крупные выплаты"""
    import inputs
    A = load(STORE / 'assets.json'); L = [json.loads(x) for x in PART.read_text().splitlines()[1:]]
    for q, day in enumerate(days):
        if (STORE / f'live/{day}.npz').exists():
            continue
        X = {f'{g}_{f}': np.full(len(A[g]['t']), np.nan, np.float32) for g in GR for f in 'OHLCVP'}; X['fnd_N'] = np.full(len(A['fnd']['t']), np.nan, np.float32); big = []
        for g, i, *r in L:
            r = r[q]
            if r is None:
                continue
            if g == 'nav':
                X['fnd_N'][i] = r; continue
            for f, v in zip('OHLCVP', r):
                X[f'{g}_{f}'][i] = np.nan if v is None else v
            if g == 'stk' and r[6] / (r[5] + r[6]) > .02:
                big.append(dict(ticker=A['stk']['t'][i], date=str(day), frac=round(r[6] / (r[5] + r[6]), 5)))
        try:
            n = co.write(STORE, str(day), X, A, ingest.prev_close(day)[0])
        except ValueError as e:
            PART.unlink(); raise Alarm(daily(f'сборка дня {day}: {e}')) from e
        inputs.append('divs.csv', sorted(big, key=lambda r: r['ticker']), ('ticker', 'date')); log(f'день {day} собран из рядов: акций {n}')
    PART.unlink()


def shut(y, day):
    """биржа в этот день не открывалась: у трёх главных фондов нет бара, хотя позже бары есть"""
    n = 0
    for t in ('SPY', 'IWM', 'QQQ'):
        try:
            D = {day_of(b[0]) for b in y.chart(t, rng='1mo')[1]}
        except (YahooError, KeyError, IndexError, TypeError):
            return False
        n += day not in D and max(D, default=day) > day
    return n == 3


def step(y, minutes=25):
    """собрать потерянные дни; истина — хранилище изменилось. Последний закрытый день не трогаем: вечером и ночью его закрытия в рядах ещё пусты, а котировки за него живы до утра"""
    import inputs
    H = [h for h in holes() if last_open() - dt.timedelta(27) < h < last_open()]
    for h in [h for h in H if not PART.exists() and shut(y, h)]:
        closures(h); H.remove(h); warn(f'{h} биржа была закрыта: день вычеркнут из календаря панели. Внести дату в ops/closures.json')
    days = collect(y, H, minutes) if H or PART.exists() else []
    if not days:
        return False
    write(days)
    for d in days:
        q = latest('last', d)
        for name, f, *a in (('снимок 15:40', ingest.late_file, read(q) if q else None, d), ('отчёты', inputs.earn, d), ('первый час', inputs.hours, y, str(d))):
            try:
                f(*a)
            except Exception as e:                 # день уже собран: без этих входов два правила его пропустят
                log(f'{name} за {d}: {e!r}'[:200])
    return True

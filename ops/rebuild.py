"""Дни, которые не записали вовремя: собрать файлы дня из дневных рядов Yahoo по одной бумаге. Около 5 500 запросов, 40–50 минут, поэтому по частям:
сделанное лежит в rebuild.jsonl, ночной прогон и выходные продолжают с того же места. Один обход закрывает все дни, потерянные к его началу: ряд отдаёт месяц.
Прежде чем дописать день в хранилище, требуем то же, что от снимка: цены у 90 % бумаг, торговавшихся накануне.
Отсюда же берутся открытия дня, за который верного снимка не было (opens)."""
import json, time
from common import *
import numpy as np
import collect as co, ingest
from feed import SHUT, Shut, ask, latest, read
from store import Store
from yahoo import YahooError

GR, PART, OPART = ingest.GR, STATE / 'rebuild.jsonl', STATE / 'opens.jsonl'
NIGHTS = 3                                       # столько ночей подряд одна и та же бумага отвечает ошибкой, а остальные нет — дальше считаем её пустой
MAIN = ingest.MAIN                               # без этих дня не бывает: пустыми не считаем никогда


def alive(y):
    """источник отвечает, а ошибки — у самих бумаг: SPY спрашивается мимо предохранителя «три отказа подряд»"""
    y.bad = 0
    try:
        y.chart(MAIN[0], rng='5d'); return True
    except (YahooError, KeyError, IndexError, TypeError):
        y.bad = SHUT; return False


def row(day, bars, divs, sp):
    """бар дня и вчерашнее закрытие в ценах того дня: ряд Yahoo пересчитан на все сплиты позже дня, а вчерашнее закрытие хранилища уже без выплаты и со сплитом. Седьмое число — выплата"""
    i = next((i for i, b in enumerate(bars) if day_of(b[0]) == day), None)
    if not i:                                      # в этот день не торговалась или ряд с него начинается
        return None
    _, o, h, l, c, v = bars[i][:6]; k = float(np.prod([x for d, x in sp.items() if d > day] or [1.])); dv = sum(x for d, x in divs.items() if d == day); f = lambda x: None if x is None else round(x * k, 6)
    o, h, l = co.span(o, h, l, c); return [f(o), f(h), f(l), f(c), round((v or 0) / k), f(bars[i - 1][4] - dv), f(dv)]


def todo(day):
    """[(группа, номер, что спросить)]: сначала фонды — их мало, а правил на них много, — потом акции и префы по обороту"""
    A = load(STORE / 'assets.json'); al = load(STATE / 'alias.json', {}); D = Store(STORE, groups=()).days; a = [str(x) for x in D if x < np.datetime64(day)][-10:]; S = Store(STORE, a[0], fields={g: ('C', 'V') for g in GR}, trim=False); o = {}
    for g in GR:
        m = np.nan_to_num(S.g[g].C * S.g[g].V, nan=-1).max(0); o[g] = [(g, int(i), ask(A[g]['t'][i], al)) for i in np.argsort(-m, kind='stable') if m[i] >= 0]
    return o['fnd'] + [('nav', i, 'X' + A['fnd']['t'][i] + 'X') for _, i, _ in o['fnd'] if A['fnd']['kind'][i] == 'cef' and len(A['fnd']['t'][i]) <= 4] + o['stk'] + o['prf']


def collect(y, days, minutes, part=PART, todo=todo):
    """спросить, сколько успеем; возвращает дни этого обхода, если спрошены все, иначе пусто.
    Бумагу с ошибкой спросим следующей ночью; та же ошибка NIGHTS ночей подряд при живом источнике — бумага пустая: одна не должна держать весь день"""
    fail = part.with_suffix('.fail')
    if not part.exists():
        part.write_text(json.dumps(list(map(str, days))) + '\n'); fail.unlink(missing_ok=True)
    L = part.read_text().splitlines(); days = [dt.date.fromisoformat(d) for d in json.loads(L[0])]; have = {(x[0], x[1]) for x in map(json.loads, L[1:])}; T = [x for x in todo(days[0]) if x[:2] not in have]; end = time.time() + minutes * 60; n = 0; Z = load(fail, {}); night = str(now().date()); miss = []; empty = []
    with open(part, 'a') as f:
        def blame():
            """ошибки были у самих бумаг: ночь засчитана каждой, у кого их набралось NIGHTS — в пустые"""
            for g, i, s in miss:
                k = f'{g}|{i}'; Z[k] = sorted({*Z.get(k, []), night})
                if len(Z[k]) >= NIGHTS and s not in MAIN:
                    f.write(json.dumps([g, i, *[None] * len(days)]) + '\n'); empty.append(s)
            miss.clear()
        for g, i, s in T:
            if time.time() > end:
                break
            try:
                _, b, dv, sp = y.chart(s, rng='1mo')
            except Shut as e:
                log(e); break
            except YahooError:
                if y.bad:                          # отказ источника или этой бумаги? Скажут соседние ответы, а после SHUT отказов подряд — SPY
                    miss.append((g, i, s))
                    if y.bad >= SHUT and alive(y):
                        blame()
                    continue
                b, dv, sp = [], {}, {}             # такой бумаги у него нет: больше не спрашиваем
            except (KeyError, IndexError, TypeError):
                b, dv, sp = [], {}, {}
            f.write(json.dumps([g, i, *(next((q[4] for q in b if day_of(q[0]) == d), None) if g == 'nav' else row(d, b, dv, sp) for d in days)]) + '\n'); n += 1; blame()
        if miss and y.bad < SHUT and alive(y):
            blame()
    dump(fail, Z); m = len(T) - n - len(empty); log(f'ряды за {", ".join(map(str, days))}: спрошено {n}, осталось {m}')
    if empty:
        log(f'{NIGHTS} ночи подряд отвечают ошибкой, считаю пустыми и собираю без них: {", ".join(empty[:20])}, всего {len(empty)}')
    return [] if m else days


def write(days):
    """собранное → файлы дней и крупные выплаты; возвращает записанные дни"""
    import inputs
    o = []; A = load(STORE / 'assets.json'); L = [json.loads(x) for x in PART.read_text().splitlines()[1:]]
    for q, day in enumerate(days):
        if (STORE / f'live/{day}.npz').exists() or not awaited(day):       # срок вышел, пока собирали: позже дня уже записаны наблюдения с пропуском, задним числом их не меняем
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
        ingest.headless(day) or sure(day, 'ряды Yahoo'); inputs.append('divs.csv', sorted(big, key=lambda r: r['ticker']), ('ticker', 'date')); log(f'день {day} собран из рядов: акций {n}'); o.append(day)
    PART.unlink(); return o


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
    H = [h for h in holes() if awaited(h) and h < last_open()]
    for h in [h for h in H if not PART.exists() and shut(y, h)]:
        closures(h); H.remove(h); warn(f'{h} биржа была закрыта: день вычеркнут из календаря панели. Внести дату в ops/closures.json')
    if PART.exists() and not any(awaited(dt.date.fromisoformat(d)) for d in json.loads(PART.open().readline())):
        PART.unlink()
    days = collect(y, H, minutes) if H or PART.exists() else []
    if not days:
        return False
    days = write(days)
    for d in days:
        q = latest('last', d)
        for name, f, *a in (('снимок 15:40', ingest.late_file, read(q) if q else None, d), ('отчёты', inputs.earn, d), ('первый час', inputs.hours, y, str(d))):
            try:
                f(*a)
            except Exception as e:                 # день уже собран: без этих входов два правила его пропустят
                log(f'{name} за {d}: {e!r}'[:200])
    return bool(days)


def nasdaq(day):
    """чьё открытие проверять рядом: только у NASDAQ дневное бывает неверным. Акции с оборотом дня от $0,5 млн — мельче правила «от открытия» почти не берут. И три главных фонда: без их открытия день не подтверждается"""
    A = load(STORE / 'assets.json'); al = load(STATE / 'alias.json', {}); Z = np.load(STORE / f'live/{day}.npz'); v = np.nan_to_num(Z['stk_C'] * Z['stk_V']); return [('fnd', A['fnd']['t'].index(t), t) for t in MAIN] + [('stk', int(i), ask(A['stk']['t'][i], al)) for i in np.argsort(-v, kind='stable') if v[i] >= 5e5 and A['stk']['ex'][i] == 'NASDAQ']


def opens(y, minutes=25):
    """открытия дней, за которые верного снимка не было: около 1 900 запросов, 15 минут, не успели — продолжит следующая ночь. Ряд заполняется к середине следующего торгового дня: пока у QQQ на месте дня пусто, остальных не спрашиваем.
    Подтверждаем день, если открытие пришло у 90 % бумаг; закрытие ряда обязано совпасть с нашим. Истина — файлы дней изменились"""
    W = [d for d in unsure() if now() > close_time(d) + dt.timedelta(hours=20)]
    if W and not OPART.exists():
        try:
            B = {day_of(b[0]) for b in y.chart('QQQ', rng='1mo')[1]}
        except (YahooError, KeyError, IndexError, TypeError) as e:
            log('открытия из рядов:', repr(e)[:120]); B = set()
        W = [d for d in W if d in B]
    days = collect(y, W, minutes, OPART, nasdaq) if W or OPART.exists() else []; L = [json.loads(x) for x in OPART.read_text().splitlines()[1:]] if days else []; done = False
    for q, day in enumerate(days):
        Z = np.load(STORE / f'live/{day}.npz'); O, H, L_ = ({g: Z[f'{g}_{f}'].copy() for g in ('stk', 'fnd')} for f in 'OHL'); m = n = big = 0
        for g, i, *r in L:
            c, p, r = Z[f'{g}_C'][i], Z[f'{g}_P'][i], r[q]
            if not np.isfinite(c):
                continue
            m += 1
            if r and r[0] and abs(r[3] / c - 1) < .002:
                n += 1; old = O[g][i]
                if np.isfinite(old) or abs(r[0] / p - 1) <= .12:       # выброшенное подозрительное открытие с тем же разрывом не возвращаем
                    big += not abs(old / r[0] - 1) <= .002; O[g][i] = r[0]; H[g][i], L_[g][i] = max(H[g][i], r[0]), min(L_[g][i], r[0])
        log(f'открытия {day} из рядов: пришли у {n} бумаг из {m}, поправлено больше чем на 0,2 % — {big}')
        if n >= .9 * m:
            ingest.amend(day, lambda X: X.update({f'{g}_{f}': v for f, W_ in zip('OHL', (O, H, L_)) for g, v in W_.items()})); lack = ingest.headless(day)
            if lack:
                log(f'открытия {day} из рядов: нет {", ".join(lack)}, день не подтверждён'); continue
            sure(day, 'ряды Yahoo'); done = True
    if days:
        OPART.unlink()
    return done

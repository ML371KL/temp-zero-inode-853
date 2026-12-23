"""Точка входа всех прогонов. run.py morning | closing | close | night | check | weekly | monthly
Коды выхода: 0 — всё сделано; 8 — сделано, но нужен человек (последняя строка «ТРЕВОГА (код 8): …»); прочее — упал.

morning  09:15  снимок, запасные списки; 09:24 — второй снимок и записи дневника (срок 09:28)
closing  15:40  снимок и записи на закрытие (в сокращённый день 12:40)
close    18:30  снимок закрытия → файл дня → входы → расчёт → итоги → страница; в последний день недели — письма
night    22:40  поздние входы (Cboe), догоняющий расчёт, пропуски, цепочка дневника, открытая копия
check    08:30  сверка вчерашних закрытий и стоимости активов, покупки инсайдеров, запись второй книги
weekly   суббота и воскресенье  новые бумаги биржи, дневник целиком, уборка
monthly  первое воскресенье  последние 250 дней наблюдений заново против дневника"""
import fcntl, json, shutil, sys, time, traceback
from common import *
import numpy as np
import feed, ingest, inputs, journal, lists, notify, publish
from yahoo import YahooError


def soft(name, f, *a):
    """вход не ответил — его правила пропустят день, остальные считаются"""
    try:
        return f(*a)
    except Exception as e:
        warn(f'{name}: {e if isinstance(e, Alarm) else repr(e)}'[:200]); return None


def trading(d, what):
    if cal.is_open(d):
        return True
    log(f'{d}: биржа закрыта, {what} не нужен'); return False


# ---------------------------------------------------------------- до открытия
def morning():
    d = now().date()
    if not trading(d, 'снимок'):
        return
    limit = dt.datetime.combine(d, dt.time(9, 27, 20), NY)
    if now() > limit:
        raise RuntimeError('прогон начался после срока записи 09:28')
    spare = path = None
    try:
        R, path = feed.snapshot('pre'); spare = lists.morning(d, R); log('запасные списки 09:15:', {k: len(v) for k, v in spare.items()}); del R
    except Exception as e:
        log(f'!! запасной круг: {e!r}'[:300])
    w = dt.datetime.combine(d, dt.time(9, 24), NY)
    while now() < w:
        time.sleep(min(10, max(.2, (w - now()).total_seconds())))
    note = 'цены до открытия, снимок 09:24'
    try:
        R, p2 = feed.snapshot('pre'); L = lists.morning(d, R); path = p2
        if now() > limit and spare:
            raise TimeoutError('второй круг не успел')
    except Exception as e:
        if not spare:
            raise
        log(f'!! второй круг: {e!r} — беру списки 09:15'[:300]); L, note = spare, 'цены до открытия, снимок 09:15'
    late_ins = seen('ins') is None or seen('ins') < str(cal.shift(d, -1))
    if late_ins:                                  # покупки вчерашнего дня ещё не пришли: список был бы пустым не по делу
        L.pop('ins', None)
    journal.record('morning', d, L, {k: d for k in L}, path, note)
    if late_ins:
        warn('вторая книга инсайдеров: лента 840 не пришла до срока')


# ---------------------------------------------------------------- перед закрытием
def closing():
    d = now().date()
    if not trading(d, 'снимок'):
        return
    left = (close_time(d) - now()).total_seconds() / 60          # будильника два, 12:40 и 15:40: работает тот, что за 20 минут до закрытия
    if not 0 < left < 60:
        log(f'до закрытия {left:.0f} мин — это не мой день'); return
    if left < 11:
        raise RuntimeError('прогон начался после срока записи')
    R, p = feed.snapshot('last'); L, ex = lists.closing(d, R); journal.record('closing', d, L, ex, p, f'цены {now():%H:%M}, за {round((close_time(d) - now()).total_seconds() / 60)} мин до закрытия')


def last_history():
    from store import Store
    return Store(STORE, groups=()).days[-1].astype(object)


# ---------------------------------------------------------------- расчёт
SPAN = dict(turn=3, bonds=4, rebal=5, flow=5, exdiv=6, prefs=10, s1a=10, vix=10)       # сколько торговых дней длится сделка; у прочих — один


def wait_for(H, f):
    """дыра в ценах портит не только свой день: назавтра правило отбирает бумаги по позавчерашним ценам, а долгая сделка теряет ход потерянного дня.
    Такие наблюдения не пишем: дневник не правится задним числом. Соберут день — допишутся сами. f — build.add_obs"""
    def add(out, k, D, z, al):
        bad = {str(d) for h in H for d in D[D > np.datetime64(h)][:SPAN.get(k, 1)]}; m = np.array([str(D[t]) not in bad for t in z['t']], bool); return f(out, k, D, {**z, **{q: z[q][m] for q in 'tyn'}}, al)
    return add


def calc():
    """ежедневный расчёт по всему, что есть в хранилище; правила без сегодняшнего входа показывают прежнее и догонят потом"""
    import build
    from store import Store
    D = Store(STORE, groups=()).days; a = str(D[-1]); b = str(D[-2]); s = lambda i: seen(i) or ''
    hold = [k for k, bad in (('weekend', s('cboe') < a), ('gaps', s('cboe') < b), ('news', s('cboe') < b), ('ibit', s('eve') < b), ('vix', s('vx') < b or s('cboe') < b), ('ins', s('ins') < b), ('traps', s('hour') < a)) if bad]
    if hold:
        log('ждут своего входа:', hold)
    H = holes(build.TAIL); rep = {}; old = build.add_obs
    if H:
        log('дни без цен:', [str(h) for h in H]); build.add_obs = wait_for(H, old)
    try:
        P = build.main(STORE, OUT, daily=True, hold=hold, report=rep)
    finally:
        build.add_obs = old
    ch = {k: v[1] for k, v in rep.items() if v[1]}; log('дописано наблюдений:', {k: v[0] for k, v in rep.items() if v[0]})
    if ch:
        warn(f'прошлые наблюдения вышли бы другими: {ch}')
    return P


def show():
    diary = soft('строки дневника', journal.page) or dict(rows=[], count={}); o = publish.data(diary); log('опубликовано', o['at'], 'данные за', o['panel']['asof']); return o


def close():
    d = last_open()
    if d != now().date():
        log(f'{now().date()}: биржа закрыта'); return
    day_done(d)


def day_done(d):
    """всё, что делается один раз после закрытия дня d. Не вышло в 18:30 — повторит ночной прогон, не вышло ночью — утренний: до открытия котировки ещё за вчера"""
    y, _ = feed.client(); R, _ = feed.snapshot('close'); ingest.day_file(R, d, y)
    soft('выплаты', inputs.divs, R, d); soft('отчёты', inputs.earn, d); soft('ряды Cboe', inputs.series, y, d); soft('фьючерсы VIX', inputs.vx, d); soft('вечер фондов', inputs.eve, y, d)
    soft('первый час', inputs.hours, y)
    P = calc(); soft('итоги', journal.results)
    if cal.nxt(d).isocalendar()[:2] != d.isocalendar()[:2]:
        publish.no_data(P); soft('письма', notify.changes, P)        # «мало данных» из-за молчащего входа — не повод для письма
    show(); soft('списки на открытие', evening, d); soft('сверка с рядами', ingest.etalon, y, d); feed.tidy(); show()         # второй раз — с вечерними записями и сверкой


def evening(d):
    L, ex = lists.evening(d); journal.record('evening', cal.nxt(d), L, ex, None, 'решено закрытием предыдущего дня')


# ---------------------------------------------------------------- ночь и утро
def late_inputs(d):
    y, _ = feed.client(); soft('ряды Cboe', inputs.series, y, d); soft('фьючерсы VIX', inputs.vx, d); soft('вечер фондов', inputs.eve, y, d); soft('первый час', inputs.hours, y)


def night():
    d = last_open()
    if d == now().date():
        if not (STORE / f'live/{d}.npz').exists():
            log('день в 18:30 не записан — делаю сейчас'); day_done(d)
        late_inputs(d); soft('ставки займа', inputs.borrow, d); calc(); soft('итоги', journal.results)
        journal.restamp(); journal.missed(d)
    journal.publish(); show()


def check():
    d = last_open(); t = now().date(); y, _ = feed.client(); R, _ = feed.snapshot('check'); ingest.fill_nav(R)
    if (STORE / f'live/{d}.npz').exists():
        soft('сверка закрытий', ingest.verify, R, d)
    elif d > last_history():
        log('вчерашний день не записан — делаю сейчас'); day_done(d)
    late_inputs(d); ok = soft('покупки инсайдеров', inputs.insiders, d); calc(); soft('итоги', journal.results)
    if ok and cal.is_open(t) and now() < dt.datetime.combine(t, dt.time(9, 10), NY):
        journal.record('morning', t, {k: v for k, v in lists.morning(t, R, ('ins',)).items() if v}, {'ins': t}, None, 'покупки прошлого дня из ленты панели 840')
    journal.publish(); show()
    h = holes()
    if h:                                         # каждое утро, пока день не собран
        warn(daily(f'нет цен за {", ".join(map(str, h[:5]))} — считаю с пропуском'))


def weekly():
    import assets
    y, _ = feed.client(); soft('новые бумаги', assets.new, y); soft('даты новостей', inputs.news); journal.check(); journal.restamp(); journal.publish(); show()


def monthly():
    """последние 250 дней наблюдений пересчитать заново на том же окне памяти и сверить с дневником: разошлось — данные правили задним числом"""
    import csv
    import build
    from store import Store
    T = STATE / 'monthly'; shutil.rmtree(T, ignore_errors=True); (T / 'obs').mkdir(parents=True); D = Store(STORE, groups=()).days; cut = str(D[-250]); old = build.TAIL; build.TAIL = 260; bad = {}
    try:
        for f in (OUT / 'obs').glob('*.csv'):
            R = list(csv.reader(open(f))); csv.writer(open(T / 'obs' / f.name, 'w')).writerows([R[0]] + [r for r in R[1:] if r[0] < cut])
        P = build.main(STORE, T, daily=True)
    finally:
        build.TAIL = old
    Q = load(OUT / 'panel.json')
    for a, b in zip(P['rules'], Q['rules']):
        x, z = [{r['date']: float(r['y']) for r in csv.DictReader(open(p / f"obs/{a['id']}.csv")) if r['date'] >= cut} for p in (T, OUT)]
        n = [d for d in set(x) ^ set(z) if a['id'] not in build.OPEN] + [d for d in set(x) & set(z) if abs(x[d] - z[d]) > 2e-5 + 2e-2 * abs(x[d])]
        if n or abs(a['s'] - b['s']) > 1:
            bad[a['id']] = (a['s'], b['s'], sorted(n)[:4])
    shutil.rmtree(T); log('месячная сверка: расхождений нет' if not bad else f'месячная сверка: {bad}')
    if bad:
        raise Alarm(f'пересчёт за 250 дней не совпал с дневником: {bad}'[:300])


def main(name):
    STATE.mkdir(exist_ok=True); L = open(STATE / 'lock', 'w'); fcntl.flock(L, fcntl.LOCK_EX); t0 = time.time(); why = None        # прогоны не пересекаются
    try:
        sweep(); globals()[name](); code = 0
    except Alarm as e:
        code, why = 8, str(e); log(f'!! {e}')
    except Exception as e:
        traceback.print_exc(); code, why = 1, f'{type(e).__name__}: {e}'[:200]
    if code == 1:
        log(f'ПРОВАЛ на шаге «{name}» ({DAYS[now().weekday()]}): {why}')          # по этой строке мост отличает новую беду от прежней: день недели не даёт ему промолчать назавтра
    if code and name in ('morning', 'closing'):
        z = load(STATE / 'fail.json', {}); z[f'{now().date()}|{name}'] = why; dump(STATE / 'fail.json', dict(sorted(z.items())[-60:]))
    if not code and WARN:
        code, why = 8, '; '.join(WARN)
    log(f'{name}: {time.time() - t0:.0f} с, код {code}')
    if code == 8:
        log(f'ТРЕВОГА (код 8): {why}')
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))

"""Точка входа всех прогонов. run.py morning | closing | opens | close | night | check | weekly | monthly | mend
Коды выхода: 0 — всё сделано; 8 — сделано, но нужен человек (последняя строка «ТРЕВОГА (код 8): …»); прочее — упал.

morning  09:15 и 09:24  снимки до открытия, записи дневника (срок 09:28)
closing  15:40  снимок и записи на закрытие (в сокращённый день 12:40)
opens    вскоре после закрытия  снимок окончательных открытий: днём и вечером у NASDAQ Yahoo показывает другие. Час — в strategy853-opens.timer
close    18:30  снимок закрытия → файл дня с открытиями из снимка opens → входы → расчёт → списки на открытие → страница; в последний день недели — письма
night    22:40  пропуски, всё недоделанное за день, поздние входы (Cboe), ставки займа, дневник, страница, сборка потерянных дней
check    08:30  то же недоделанное, стоимость активов, сверка, итоги сделок, покупки инсайдеров, запись второй книги
weekly   суббота и воскресенье  новые бумаги биржи, дневник целиком, уборка
monthly  первое воскресенье  последние 250 дней наблюдений заново против дневника
mend     по команде  собрать из рядов Yahoo потерянные дни и неподтверждённые открытия; сама зовётся из night и weekly

День делают три прогона — вечерний, ночной и утренний: каждый зовёт gather и think, сделанное не повторяется, несделанное догоняется."""
import fcntl, shutil, sys, time, traceback
from common import *
import numpy as np
import feed, ingest, inputs, journal, lists, notify, publish

RED = []                                         # данные не сошлись сами с собой: прогон идёт до конца, но выходит с кодом 1
ENOUGH = .9                                      # меньше этой доли котировок список сделок неполон


def soft(name, f, *a):
    """шаг не вышел — его правила пропустят день, остальное делается дальше"""
    try:
        return f(*a)
    except Broken as e:
        log(f'!! {name}: {e}'); RED.append(f'{name}: {e}'); return None
    except Exception as e:
        warn(f'{name}: {e if isinstance(e, Alarm) else repr(e)}'[:200]); return None


def idle(text):
    """прогон, которому сегодня нечего делать. Отметка нужна мосту тревог: холостой прогон не доказывает, что вчерашняя беда прошла"""
    log(text); write(STATE / 'idle', os.environ.get('INVOCATION_ID', ''))


def filed(d):
    return (STORE / f'live/{d}.npz').exists()


# ---------------------------------------------------------------- до события
def few(q):
    """пометка записи, сделанной по неполному снимку, и тревога о ней"""
    if q >= ENOUGH:
        return ''
    warn(f'списки сделок по неполному снимку: котировок {q:.0%}'); return f'; {journal.FEW}: котировок {q:.0%}'


def morning():
    d = now().date()
    if not cal.is_open(d):
        return idle(f'{d}: биржа закрыта, снимок не нужен')
    limit = dt.datetime.combine(d, dt.time(9, 27, 20), NY); best = err = None
    if now() > limit:
        raise RuntimeError('прогон начался после срока записи 09:28')
    for m in (15, 24):                             # второй снимок ближе к открытию; первый — запасной
        w = dt.datetime.combine(d, dt.time(9, m), NY)
        while now() < w:
            time.sleep(min(10, max(.2, (w - now()).total_seconds())))
        try:
            R, p = feed.snapshot('pre'); q = lists.share(d, R, lists.pre_row); L = lists.morning(d, R); log(f'списки 09:{m}, котировок {q:.1%}:', {k: len(v) for k, v in L.items()})
            if best and (now() > limit or q < min(best[0], ENOUGH)):
                log('!! второй снимок хуже или опоздал — беру списки 09:15'); break
            best = q, L, p, m
        except Exception as e:
            err = e; log(f'!! снимок 09:{m}: {e!r}'[:300])
    if not best:
        raise err
    q, L, p, m = best; late_ins = (seen('ins') or '') < str(cal.shift(d, -1))
    if late_ins:                                  # покупки вчерашнего дня ещё не пришли: список был бы пустым не по делу
        L.pop('ins', None)
    journal.record('morning', d, L, {k: d for k in L}, p, f'цены до открытия, снимок 09:{m}' + few(q))
    if late_ins:
        journal.because(d, 'ins', 'лента панели 840 не пришла до срока'); warn('вторая книга инсайдеров: лента 840 не пришла до срока')


def closing():
    d = now().date()
    if not cal.is_open(d):
        return idle(f'{d}: биржа закрыта, снимок не нужен')
    left = lambda: (close_time(d) - now()).total_seconds() / 60          # будильника два, 12:40 и 15:40: работает тот, что за 20 минут до закрытия
    if not 0 < left() < 60:
        return idle(f'до закрытия {left():.0f} мин — это не мой день')
    if left() < 11:
        raise RuntimeError('прогон начался после срока записи')
    R, p = feed.snapshot('last'); q = lists.share(d, R, lists.close_row)
    if q < ENOUGH and left() > 15:
        log(f'!! котировок {q:.0%} — через минуту спрошу ещё раз'); time.sleep(60)
        try:
            R2, p2 = feed.snapshot('last'); q2 = lists.share(d, R2, lists.close_row); R, p, q = (R2, p2, q2) if q2 > q else (R, p, q)
        except Exception as e:
            log(f'!! второй снимок: {e!r}'[:200])
    L, ex = lists.closing(d, R); log(f'списки на закрытие, котировок {q:.1%}'); journal.record('closing', d, L, ex, p, f'цены {now():%H:%M}, за {round(left())} мин до закрытия' + few(q))


AGAIN = 10                                       # минут до второй попытки, если Yahoo ещё показывает дневные открытия


def unconfirmed(d, why):
    """сказать о неподтверждённых открытиях один раз за день"""
    if not done(d, 'об открытиях сказано'):
        warn(f'открытия {d} не подтверждены: {why}. Наблюдения и итоги дня ждут, открытия NASDAQ возьмёт из рядов следующий ночной прогон'); done(d, 'об открытиях сказано', True)


def opens():
    d = now().date(); past = (now() - close_time(d)).total_seconds() / 60          # будильник звонит и в 13, и в 16 часов: работает тот, что вскоре после закрытия
    if not cal.is_open(d) or not 0 < past < 60:
        return idle(f'{d}: сейчас не час после закрытия, снимок не нужен')
    for n in (0, 1):
        if n:
            time.sleep(AGAIN * 60)
        try:
            why = ingest.doubt(feed.snapshot('open')[0], d)
        except Exception as e:
            why = f'снимок не вышел, {e!r}'[:120]
        if not why:
            return
        log(f'!! открытия, попытка {n + 1}: {why}')
    unconfirmed(d, why)


# ---------------------------------------------------------------- расчёт
SPAN = dict(turn=3, bonds=4, rebal=5, flow=5, exdiv=6, prefs=10, s1a=10, vix=10)       # сколько торговых дней длится сделка; у прочих — один
ENDS = ('bonds', 'rebal', 'exdiv')              # выходят в последний день месяца или накануне экс-даты: потерян этот день — выходом станет день раньше, и такое наблюдение неверно
PAST = dict(adr=2, hot_n=1, hot_s=1)             # столько следующих дней отбирают и по ходу от прошлых открытий


def wait_for(H, V, f, W=()):
    """дыра в ценах портит не только свой день: назавтра правило отбирает бумаги по позавчерашним ценам, а долгая сделка теряет ход потерянного дня.
    Такие наблюдения не пишем: дневник не правится задним числом. Соберут день — допишутся сами.
    H — дни без цен, V — дни без стоимости активов: ею «дешёвые фонды» выбирают через день, W — дни с неподтверждёнными открытиями. f — build.add_obs"""
    late = lambda k, D: {str(d) for h in W for d in D[D >= np.datetime64(h)][:SPAN.get(k, 1) + PAST.get(k, 0)]} if journal.MODE[k] in journal.OPENS else set()

    def add(out, k, D, z, al):
        bad = {str(d) for h in H for d in D[D > np.datetime64(h)][:SPAN.get(k, 1)]} | ({str(d) for h in V for d in D[D > np.datetime64(h)][1:2]} if k == 'cef' else set()) | ({str(d) for h in H for d in D[D < np.datetime64(h)][-1:]} if k in ENDS else set()) | late(k, D); m = np.array([str(D[t]) not in bad for t in z['t']], bool); w = {**z, **{q: z[q][m] for q in 'tyn'}}; r = f(out, k, D, w, al); z['open'] = w['open']; return r       # open — предварительные наблюдения последнего дня: их показывает страница
    return add


def main_with_holes(out, **k):
    """ежедневный расчёт движка; есть дни без цен или с неподтверждёнными открытиями — наблюдения, которым они нужны, не пишутся"""
    import build
    from store import Store
    H, V = holes(build.TAIL), ingest.nav_holes(build.TAIL); a = str(Store(STORE, groups=()).days[-1]); W = [d for d in unsure(build.TAIL) if str(d) != a]; old = build.add_obs       # последний день — забота calc: его показываем
    if H or V or W:
        log('дни без цен:', [str(h) for h in H], 'без стоимости активов:', [str(h) for h in V], 'с неподтверждёнными открытиями:', [str(h) for h in W]); build.add_obs = wait_for(H, V, old, W)
    try:
        return build.main(STORE, out, daily=True, **k)
    finally:
        build.add_obs = old


def calc():
    """ежедневный расчёт по всему, что есть в хранилище; правила без сегодняшнего входа показывают прежнее и догонят потом.
    Пока открытия последнего дня не подтверждены, его наблюдения показываем, но в дневник не пишем"""
    import build, rules as ru
    from store import Store
    D = Store(STORE, groups=()).days; a = str(D[-1]); b = str(D[-2]); s = lambda i: seen(i) or ''
    hold = [k for k, bad in (('weekend', s('cboe') < a), ('gaps', s('cboe') < b), ('news', s('cboe') < b), ('ibit', s('eve') < b), ('vix', s('vx') < b or s('cboe') < b), ('ins', s('ins') < b), ('traps', s('hour') < a)) if bad]
    if hold:
        log('ждут своего входа:', hold)
    rep = {}; old = build.OPEN
    if a in map(str, unsure()):
        build.OPEN = tuple(ru.IDS)
    try:
        P = main_with_holes(OUT, hold=hold, report=rep)
    finally:
        build.OPEN = old
    ch = {k: v[1] for k, v in rep.items() if v[1]}; log('дописано наблюдений:', {k: v[0] for k, v in rep.items() if v[0]})
    if ch:
        warn(f'прошлые наблюдения вышли бы другими: {ch}')
    return P


def show():
    diary = soft('строки дневника', journal.page) or dict(rows=[], count={}); o = publish.data(diary); log('опубликовано', o['at'], 'данные за', o['panel']['asof']); return o


def finish():
    soft('дневник', journal.publish); soft('страница', show)


# ---------------------------------------------------------------- закрытый день
def gather(d, y, R=None):
    """файл дня d и всё, что приходит вместе с ним и позже него. R — снимок, если он уже есть: до открытия котировки ещё за вчера"""
    if not filed(d):
        R = R or feed.snapshot('close')[0]; ingest.day_file(R, d, y)
    if str(d) not in sure():
        why = soft('открытия', ingest.opens, d, R)
        if why:
            unconfirmed(d, why)
    if not done(d, 'снимок 15:40'):               # по нему расчёт отбирает бумаги правил со входом на закрытии
        p = feed.latest('last', d); soft('снимок до закрытия', ingest.late_file, feed.read(p) if p else None, d); done(d, 'снимок 15:40', True)
    if (seen('divs') or '') < str(d):
        p = feed.latest('close', d); Q = R or (feed.read(p) if p else None)
        if Q:
            soft('выплаты', inputs.divs, Q, d)
    if (seen('earn') or '') < str(d):
        soft('отчёты', inputs.earn, d)
    soft('ряды Cboe', inputs.series, y, d); soft('фьючерсы VIX', inputs.vx, d); soft('вечер фондов', inputs.eve, y, d); soft('первый час', inputs.hours, y)


def letters(P):
    publish.no_data(P); return notify.changes(P)      # «мало данных» из-за молчащего входа — не повод для письма


def think(d):
    """расчёт, итоги сделок, письма недели и списки на следующее открытие. Списки — до публикации: молчание GitHub не должно стоить записи"""
    P = soft('расчёт', calc); soft('итоги', journal.results); n = cal.nxt(d)
    if P and P['asof'] == str(d) and n.isocalendar()[:2] != d.isocalendar()[:2] and not done(d, 'письма'):
        if soft('письма', letters, P) is not None:
            done(d, 'письма', True)
    if filed(d) and now() < dt.datetime.combine(n, dt.time(9, 26), NY) and not any((DIARY / f'{n}/{k}.json').exists() for k in ('empty-evening', *lists.EVENING)):
        try:
            L, ex = lists.evening(d); journal.record('evening', n, L, ex, None, 'решено закрытием предыдущего дня')
        except Exception as e:
            journal.because(n, 'evening', repr(e)); warn(f'списки на открытие: {e!r}'[:200])


def close():
    d = last_open()
    if d != now().date():
        return idle(f'{now().date()}: биржа закрыта')
    y, _ = feed.client()
    try:
        gather(d, y)
    except Exception as e:
        journal.because(cal.nxt(d), 'evening', f'день {d} не записан: {e}'); raise
    think(d); soft('страница', show); feed.tidy()


# ---------------------------------------------------------------- ночь и утро
def night():
    d = last_open(); soft('пропуски', journal.missed, d)
    if d == now().date():
        y, _ = feed.client(); soft('день', gather, d, y); soft('стоимость активов', ingest.nav_charts, y); think(d); soft('ставки займа', inputs.borrow, d); soft('отметки времени', journal.restamp)
    finish(); mend()


def mend(minutes=25):
    """есть потерянный день или день с неподтверждёнными открытиями — собрать из рядов по одной бумаге. Не успели за раз — продолжит следующий ночной прогон или выходной"""
    if not holes() and not unsure():
        return
    import rebuild
    y, _ = feed.client(); end = time.time() + minutes * 60; a = soft('сборка дня', rebuild.step, y, minutes) if holes() else None; b = soft('открытия из рядов', rebuild.opens, y, (end - time.time()) / 60)
    if a or b:
        soft('расчёт', calc); soft('итоги', journal.results); finish()


def lost():
    """каждое утро и в выходные, пока день не собран"""
    h = holes()
    if h:
        warn(daily(f'нет цен за {", ".join(map(str, h[:5]))} — считаю с пропуском'))
    w = [d for d in unsure() if d < last_open()]       # за последний день уже сказано, ряды возьмёт ближайшая ночь
    if w:
        warn(daily(f'открытия не подтверждены за {", ".join(map(str, w[:5]))} — наблюдения этих дней ждут'))


def check():
    d, t = last_open(), now().date(); soft('пропуски', journal.missed, d); y, _ = feed.client(); q = soft('снимок', feed.snapshot, 'check'); R = q and q[0]
    if R or filed(d):
        soft('день', gather, d, y, R)
    if R and filed(d):
        soft('стоимость активов', ingest.fill_nav, R); soft('сверка закрытий', ingest.verify, R, d)
    ok = soft('покупки инсайдеров', inputs.insiders, d); think(d)
    if R and ok and cal.is_open(t) and now() < dt.datetime.combine(t, dt.time(9, 10), NY):
        journal.record('morning', t, {k: v for k, v in lists.morning(t, R, ('ins',)).items() if v}, {'ins': t}, None, 'покупки прошлого дня из ленты панели 840')
    finish(); p = cal.shift(d, -1)               # места вчерашнего дня в рядах утром ещё пусты: сверяем позавчерашний
    if filed(p) and str(p) in sure() and str(p) not in load(STATE / 'etalon.json', {}) and now() < dt.datetime.combine(t, dt.time(9, 10), NY):
        soft('сверка с рядами', ingest.etalon, y, p)
    lost()


def weekly():
    import assets
    y, _ = feed.client(); soft('новые бумаги', assets.new, y); soft('даты новостей', inputs.news); soft('дневник целиком', journal.check, True); soft('отметки времени', journal.restamp); finish(); mend(); lost()


def monthly():
    """последние 250 дней наблюдений пересчитать заново на том же окне памяти и сверить с дневником: разошлось — данные правили задним числом"""
    import csv
    import build
    from store import Store
    T = STATE / 'monthly'; shutil.rmtree(T, ignore_errors=True); (T / 'obs').mkdir(parents=True); D = Store(STORE, groups=()).days; cut = str(D[-250]); old = build.TAIL; build.TAIL = 260; bad = {}
    try:
        for f in (OUT / 'obs').glob('*.csv'):
            R = list(csv.reader(open(f))); csv.writer(open(T / 'obs' / f.name, 'w')).writerows([R[0]] + [r for r in R[1:] if r[0] < cut])
        P = main_with_holes(T)
    finally:
        build.TAIL = old
    Q = load(OUT / 'panel.json'); top = str(D[-2]) if str(D[-1]) in map(str, unsure()) else str(D[-1])        # наблюдения последнего дня пишутся, когда подтверждены его открытия
    for a, b in zip(P['rules'], Q['rules']):
        x, z = [{r['date']: float(r['y']) for r in csv.DictReader(open(p / f"obs/{a['id']}.csv")) if cut <= r['date'] <= top} for p in (T, OUT)]
        n = [d for d in set(x) ^ set(z) if a['id'] not in build.OPEN] + [d for d in set(x) & set(z) if abs(x[d] - z[d]) > 2e-5 + 2e-2 * abs(x[d])]
        if n or a['state'] != b['state'] or not a['dash'] and abs(a['s'] - b['s']) > 1:
            bad[a['id']] = (a['s'], b['s'], sorted(n)[:4])
    shutil.rmtree(T); log('месячная сверка: расхождений нет' if not bad else f'месячная сверка: {bad}')
    if bad:
        raise Alarm(f'пересчёт за 250 дней не совпал с дневником: {bad}'[:300])


def main(name):
    STATE.mkdir(exist_ok=True); L = open(STATE / 'lock', 'w'); fcntl.flock(L, fcntl.LOCK_EX); t0 = time.time(); why = None; RED.clear()        # прогоны не пересекаются
    try:
        sweep(); globals()[name](); code = 0
    except Alarm as e:
        code, why = 8, str(e); log(f'!! {e}')
    except Exception as e:
        traceback.print_exc(); code, why = 1, f'{type(e).__name__}: {e}'[:200]
    if code and name in ('morning', 'closing'):
        journal.because(now().date(), name, why)
    stuck = [f.name for f in (STATE / 'outbox').glob('*') if time.time() - f.stat().st_mtime > 3600]
    if stuck:                                     # письма уходят сразу после прогона; лежит дольше часа — владелец его не получил
        warn(f'письма владельцу не ушли: {stuck[:3]}')
    if RED:
        code, why = 1, '; '.join(RED)
    elif not code and WARN:
        code, why = 8, '; '.join(WARN)
    if code == 1:
        log(f'ПРОВАЛ на шаге «{name}» ({DAYS[now().weekday()]}): {why}')          # по этой строке мост отличает новую беду от прежней: день недели не даёт ему промолчать назавтра
    log(f'{name}: {time.time() - t0:.0f} с, код {code}')
    if code == 8:
        log(f'ТРЕВОГА (код 8): {why}')
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))

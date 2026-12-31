"""Файл дня: снимок после закрытия → store/live/ГГГГ-ММ-ДД.npz. Записанные цены не меняются, кроме двух мест: открытия берутся из отдельного снимка вскоре после закрытия (final_open),
подозрительные выбрасываются — и то и другое до расчёта; пустая стоимость активов фондов дописывается позже (она выходит вечером или утром)."""
import re
from common import *
import numpy as np
import collect as co, feed
from store import Store
from feed import Shut, ask
from yahoo import YahooError, symbol

GR = ('stk', 'fnd', 'prf')


MAIN = ('SPY', 'QQQ', 'IWM')                     # против них меряется ход правил: без их открытия день не подтверждён
LIQUID = 3e5                                     # оборот прошлого дня, $: у бумаг мельче Yahoo назавтра часто называет неверное вчерашнее закрытие (29.12.2026 — 104 из 119 расхождений; наше совпало с Massive у 100 из 100), правила их не берут


def liquid(day):
    """акции, у которых в день day был оборот от LIQUID"""
    S = Store(STORE, str(day), str(day), groups=('stk',), fields={'stk': ('C', 'V')}, trim=False)
    if not S.T:
        return set()
    G = S.g['stk']
    with np.errstate(all='ignore'):
        return {t for t, k in zip(G.t, G.C[-1].astype(float) * G.V[-1] >= LIQUID) if k}


def headless(day):
    """у каких из MAIN в файле дня нет открытия. Расчёт счёл бы, что рынок не двигался, а итог в дневнике вышел бы NaN"""
    T = load(STORE / 'assets.json')['fnd']['t']; O = np.load(STORE / f'live/{day}.npz')['fnd_O']; return [t for t in MAIN if not np.isfinite(O[T.index(t)])]


def nav_day(ts):
    """к какому торговому дню относится стоимость активов: вечерняя — к сегодняшнему, утренняя (до 15:00) — к вчерашнему.
    С 15:00 до 18:45 — ни к какому: у части фондов под сегодняшней отметкой ещё вчерашнее число (24.12.2026, отметка 18:09, — у 62 из 284); с отметкой 18:49 и позже верны все"""
    z = dt.datetime.fromtimestamp(ts, NY); d = z.date()
    if cal.is_open(d) and (15, 0) <= (z.hour, z.minute) < (18, 45):
        return None
    return cal.shift(d, -1) if z.hour < 15 or not cal.is_open(d) else d


def prev_close(day):
    """закрытия последнего записанного дня перед day и сам этот день"""
    D = Store(STORE, end=str(day - cal.D1), groups=()).days; S = Store(STORE, str(D[-1]), str(D[-1]), fields={g: ('C',) for g in GR}, trim=False); return {g: S.g[g].C[-1] for g in GR}, D[-1].astype(object)


def amend(day, f):
    """поправить записанный файл дня целиком и разом: f получает столбцы и меняет их на месте"""
    p = STORE / f'live/{day}.npz'; X = dict(np.load(p)); f(X); t = STATE / f'nav-{day}.npz'; np.savez_compressed(t, **X); os.replace(t, p)


def day_file(R, day, client=None):
    """записать день. Мало цен или чужая дата — тревога, день не записан. Перед днём дыра — тоже тревога, но день пишется: ход дня считается внутри его файла, вчерашнее закрытие называет сама котировка"""
    p = STORE / f'live/{day}.npz'
    if p.exists():
        log(f'день {day} уже записан'); return False
    Q = {q['symbol']: q for q in R}; w = Q.get('IWM', {})
    if day_of(w.get('regularMarketTime') or 0) != day:
        raise Alarm(daily(f'день {day} не записан: котировки не за него, последняя сделка IWM — {day_of(w.get("regularMarketTime") or 0)}'))
    pc, last = prev_close(day); gap = cal.days(last + cal.D1, day - cal.D1)
    A = load(STORE / 'assets.json'); X, W = co.day(R, A, day, pc); X['fnd_N'][:] = np.nan; liq = liquid(last); far = [] if gap else differ(R, A, pc, day, liq); n = int(np.isfinite(X['stk_C']).sum())
    STORE.joinpath('live').mkdir(exist_ok=True)
    try:
        co.write(STORE, str(day), X, A, pc)
    except ValueError as e:
        raise Alarm(daily(str(e))) from e
    log(f'день {day} записан: акций {n}, вчерашнее закрытие разошлось у {len(far)} из {len(liq)} бумаг с оборотом {far[:8]}'); fill_nav(R); gone(R, A, pc, X, day)
    if gap:
        warn(f'перед {day} пропущено дней: {len(gap)} ({", ".join(map(str, gap[:5]))}), наблюдения после ждут, пока их не соберут')
    if client:
        try:                                       # день уже на диске: из-за битого снимка вечер не останавливаем, о неподтверждённых открытиях скажет gather
            opens(day, R)
        except Exception as e:
            log(f'открытия {day}: {e!r}'[:200])
        check_open(day, dict(np.load(p)), A, client)
        if not gap and (STORE / f'live/{last}.npz').exists():
            try:
                settle(R, A, pc, day, client)
            except Exception as e:                 # день уже на диске: останется цена Yahoo, как было
                log(f'вчерашние закрытия {day}: {e!r}'[:200])
    if len(far) > .01 * max(len(liq), 1000) and (STORE / f'live/{last}.npz').exists():        # первый день после истории: у истории другой источник закрытий и цены до осенних сплитов, расхождения ожидаемы
        warn(daily(f'вчерашнее закрытие разошлось у {len(far)} бумаг из {len(liq)}'))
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


def settle(R, A, pc, day, y, limit=60):
    """вчерашнее закрытие, которое Yahoo называет не так, как мы. Наше верно, а у Yahoo — либо выплата, о которой он не объявил, либо ошибка. Решает ряд бумаги за год: есть в нём выплата этого дня, которая объясняет цену, — остаётся цена Yahoo. Нет, но цена снижена, а бумага за год платила, — тоже выплата: в ряд она попадает лишь через несколько часов (BBD 30.12.2026: в 21:29 ещё нет, в 21:44 есть). Иначе — своё закрытие с учётом объявленного.
    Только акции с оборотом: у фондов и префов в рядах есть не все выплаты, а ложных цен у них не видно. Ряд не ответил — всё остаётся как было. Найденные выплаты — в quiet.json, оттуда их берёт inputs.divs"""
    Q = {q['symbol']: q for q in R}; T = A['stk']['t']; C = dict(zip(T, pc['stk'])); far = sorted(set(differ(R, A, pc, day, liquid(prev_close(day)[1])))); P, paid, mute = {}, {}, []
    for t in far[:limit]:
        q = Q[symbol(t)]; dv, sp = co.actions(q, day); p, own = q['regularMarketPreviousClose'], float(C[t]) / sp
        try:
            _, _, dd, _ = y.chart(ask(t), rng='1y')
        except Shut as e:
            log(e); mute += far[far.index(t):]; break
        except (YahooError, KeyError, IndexError, TypeError):
            mute.append(t); continue
        d = dd.get(day)
        if d and abs(p / (own - d) - 1) <= .002:
            paid[t] = round(d / own, 5)
        elif not d and dd and .85 < p / own < .998:      # и когда выплата объявлена, но другой суммой: у CM 29.12.2026 — в канадских долларах
            paid[t] = round(1 - p / own, 5)
        else:
            P[T.index(t)] = own - (d or dv)
            if d:                                  # выплата в ряде есть, а вчерашнюю цену Yahoo на неё не уменьшил
                paid[t] = round(d / own, 5)
    if P:
        amend(day, lambda X: X['stk_P'].__setitem__(list(P), list(P.values())))
    z = load(STATE / 'quiet.json', {}); z[str(day)] = paid; dump(STATE / 'quiet.json', dict(sorted(z.items())[-20:]))
    log(f'вчерашнее закрытие Yahoo: выплаты без объявления {sorted(paid)}, ошибка — взято своё {[T[i] for i in P][:12]}, ряд не ответил {mute}'); return P, paid


def differ(R, A, pc, day, only=None):
    """у каких акций вчерашнее закрытие по Yahoo не наше: выплату и сплит (отношение больше полутора раз) за расхождение не считаем. only — смотреть только эти бумаги (liquid)"""
    Q = {q['symbol']: q for q in R}; o = []
    for t, c in zip(A['stk']['t'], pc['stk']):
        q = Q.get(symbol(t)) if np.isfinite(c) and (only is None or t in only) else None; p = q and q.get('regularMarketPreviousClose')
        if p and q.get('regularMarketTime') and day_of(q['regularMarketTime']) == day:
            dv, sp = co.actions(q, day); r = (c / sp - dv) / p
            if abs(r - 1) > .002 and 1 / 1.5 < r < 1.5:
                o.append(t)
    return o


def check_open(day, X, A, y, limit=40):
    """подозрительное открытие: разрыв больше 12 % и больше чем на 1 % мимо первой минуты торгов — открытие дня выбрасываем. Файл дня к этому часу уже записан: отказ рядов его не задержит.
    Открытие NASDAQ из годного снимка не проверяем: это цена биржи, и от первой сделки она законно отличается (28–30.12.2026 так выбросило 11 верных из 11)"""
    real = sure().get(str(day), '').startswith('снимок'); nq = np.array([x == 'NASDAQ' for x in A['stk']['ex']])[:len(X['stk_O'])]
    with np.errstate(all='ignore'):
        g = np.abs(X['stk_O'] / X['stk_P'] - 1); dv = X['stk_C'] * X['stk_V']
    u = np.flatnonzero((g > .12) & (dv > 3e6) & ~(nq & real)); u = u[np.argsort(-dv[u])]; bad, n = [], 0
    for j in u[:limit]:
        try:
            _, b, _, _ = y.chart(ask(A['stk']['t'][j]), interval='1m', rng='1d')
        except Shut as e:
            log(e); break
        except (YahooError, KeyError, IndexError, TypeError):
            continue
        f = next((q for q in b if dt.datetime.fromtimestamp(q[0], NY).strftime('%H:%M') >= '09:30'), None); n += 1
        if f and f[1] and dt.datetime.fromtimestamp(f[0], NY).strftime('%H:%M') <= '09:35' and abs(X['stk_O'][j] / f[1] - 1) > .01:
            bad.append(j)
    if bad:
        amend(day, lambda Z: Z['stk_O'].__setitem__(bad, np.nan))
    log(f'подозрительных открытий {len(u)}, проверено {n}, выброшено {len(bad)} {[A["stk"]["t"][j] for j in bad[:8]]}'); return [A['stk']['t'][j] for j in bad]


# ---------- окончательные открытия. Всё, что подбирают по снимкам, — здесь и только здесь: через сколько минут после закрытия первый снимок, через сколько следующие, сколько их, у какой доли бумаг NASDAQ открытие обязано отличаться от дневного (не меньше и не больше).
# Окно верных цен короткое. 23.12.2026 сменилось: в 16:05 — 0 %, 16:20 — 15,8 %, 16:35 и 16:50 — 0,9 %, 17:10 — 7,3 %, с 17:30 — 0 %; 22.12 в 16:20 — 16,7 %. У прочих бирж открытия не меняются.
# Будильник звонит раньше и ждёт AFTER: сдвигая минуты, таймер не трогают, пока AFTER не меньше его минуты
# 24.12.2026, короткий день, минут после закрытия: 5, 8 и 12 — 0 %, 16 — 19,9 %, 20 — 15,0 %, 24 — 8,8 %, 28 — 3,2 %, с 32 — 1,1 %. Окно идёт за закрытием и гаснет минут за десять, поэтому снимки частые и ранние
AFTER, EVERY, SHOTS, MOVED = 14, 2, 5, (.10, .5)
NQ = ('NMS', 'NGM', 'NCM')                       # биржа NASDAQ у Yahoo


def judge(R, day):
    """(почему снимку нельзя верить как окончательным открытиям дня — пусто, если можно; у какой доли бумаг NASDAQ открытие сменилось). Днём и поздним вечером Yahoo показывает у NASDAQ первую сделку, вскоре после закрытия — открытие биржи, без всякой пометки.
    Узнаём по самим ценам: верный снимок расходится с дневным (15:40, а нет его — с файлом дня) у заметной доли бумаг, подменённый — ни у одной"""
    f = lambda Q: {q['symbol']: q['regularMarketOpen'] for q in Q if q.get('regularMarketOpen') and day_of(q.get('regularMarketTime') or 0) == day}
    p, z = feed.latest('last', day), STORE / f'live/{day}.npz'; new = f(R)
    if p:
        L = feed.read(p); nq = {q['symbol'] for q in L if q.get('exchange') in NQ}; old = {s: o for s, o in f(L).items() if s in nq}
    elif z.exists():
        A = load(STORE / 'assets.json')['stk']; old = {symbol(t): float(o) for t, x, o in zip(A['t'], A['ex'], np.load(z)['stk_O']) if x == 'NASDAQ' and np.isfinite(o)}
    else:
        log('сверить открытия пока не с чем: ни снимка до закрытия, ни файла дня'); return '', 0.
    both = [s for s in old if s in new]; m = len(old); k = float(np.mean([abs(new[s] / old[s] - 1) > 1e-4 for s in both])) if both else 0.
    log(f'открытия NASDAQ {day}: бумаг {len(both)} из {m}, отличаются от дневных у {k:.1%}')
    return (f'снимок неполный, бумаг NASDAQ {len(both)} из {m}' if len(both) < max(.9 * m, 1) else 'Yahoo показывает дневные открытия' if k < .01 else f'открытия сменились только у {k:.0%} бумаг NASDAQ, а должны — не меньше чем у {MOVED[0]:.0%}' if k < MOVED[0] else f'открытия сменились у {k:.0%} бумаг' if k > MOVED[1] else ''), k


def doubt(R, day):
    return judge(R, day)[0]


def final_open(R, day, how='снимок'):
    """окончательные открытия дня из снимка R — в файл дня. До этой поправки наблюдения и итоги дня в дневник не пишутся. Возвращает, почему снимок не годится, или пусто.
    Выброшенное открытие возвращается, только если разрыв перестал быть подозрительным"""
    why = doubt(R, day)
    if why:
        log(f'открытия {day}, {how}: {why}'); return why
    A = load(STORE / 'assets.json'); Q = {q['symbol']: q for q in R}; Z = dict(np.load(STORE / f'live/{day}.npz')); n = big = 0; w = []
    for g in GR:
        O, H, L, P = [Z[f'{g}_{f}'] for f in 'OHLP']
        for i, t in enumerate(A[g]['t'][:len(O)]):
            q = Q.get(symbol(t)); o = q and q.get('regularMarketOpen')
            if not o or not np.isfinite(H[i]) or day_of(q.get('regularMarketTime') or 0) != day or not L[i] * (1 - co.EDGE) <= o <= H[i] * (1 + co.EDGE) or np.float32(o) == O[i] or not np.isfinite(O[i]) and abs(o / P[i] - 1) > .12:
                continue
            d = abs(o / O[i] - 1) if np.isfinite(O[i]) else 1.; O[i], H[i], L[i] = o, max(H[i], o), min(L[i], o); n += 1; big += d > .002
            if d > .002 and g == 'stk':
                w.append(t)
    if n:
        amend(day, lambda X: X.update({f'{g}_{f}': Z[f'{g}_{f}'] for g in GR for f in 'OHL'}))
    log(f'открытия {day}, {how}: поправлено {n}, из них больше чем на 0,2 % — {big} {w[:8]}'); lack = headless(day)
    if lack:
        why = f'нет открытия {", ".join(lack)}'; log(f'открытия {day}, {how}: {why}'); return why
    sure(day, how); return ''


def edge(day):
    """до 31.12.2026 верное открытие за краем размаха выбрасывалось. Вернуть их в записанный день из вечернего снимка: у бирж, кроме NASDAQ, открытие вечером то же; у NASDAQ — из того снимка, что дал открытия дня: там на месте выброшенного стоит первая сделка, её и заменяем. Разрыв больше 12 % у прочих бирж не трогаем: его выбросил check_open"""
    p = STORE / f'live/{day}.npz'; f = feed.latest('close', day)
    if not p.exists() or not f:
        return None
    Q = {q['symbol']: q for q in feed.read(f)}; how = sure().get(str(day), ''); s = SNAP / f'{day}-{how[-5:].replace(":", "")}-open.jsonl.gz'; N = {q['symbol']: q for q in feed.read(s)} if s.exists() else {}; A = load(STORE / 'assets.json'); Z = dict(np.load(p)); n = 0
    for g in GR:
        O, H, L, P = [Z[f'{g}_{k}'] for k in 'OHLP']
        for i in np.flatnonzero(np.isfinite(H)):
            t = symbol(A[g]['t'][i]); nq = Q.get(t, {}).get('exchange') in NQ; q = (N if nq else Q).get(t) or {}; o = q.get('regularMarketOpen')
            if not o or np.isfinite(O[i]) and not (nq and (o < L[i] * .999 or o > H[i] * 1.001)):      # записанное меняем только там, где верное было отвергнуто
                continue
            if day_of(q.get('regularMarketTime') or 0) == day and L[i] * (1 - co.EDGE) <= o <= H[i] * (1 + co.EDGE) and (nq or np.isfinite(O[i]) or abs(o / P[i] - 1) <= .12):
                O[i], H[i], L[i] = o, max(H[i], o), min(L[i], o); n += 1
    if n:
        amend(day, lambda X: X.update({f'{g}_{k}': Z[f'{g}_{k}'] for g in GR for k in 'OHL'}))
    log(f'открытия за краем размаха {day}: возвращено {n}'); return n


def opens(day, R=None):
    """подтвердить открытия дня: из годных снимков вскоре после закрытия берётся тот, где сменилось больше, а не годится ни один — снимок этого прогона (вдруг Yahoo показал верные позже). Пусто — подтверждены, иначе — почему нет"""
    Z, torn = [], None
    for p in sorted(SNAP.glob(f'{day}-*-open.jsonl.gz')):
        try:
            Q = feed.read(p); why, k = judge(Q, day); Z.append((not why, k, f'снимок {p.name[11:13]}:{p.name[13:15]}', Q, why))
        except (OSError, EOFError, ValueError) as e:                    # битый снимок другому не мешает
            log(f'{p.name}: {e!r}'[:200]); torn = e
    ok, _, how, Q, why = max(Z, key=lambda z: z[:2], default=(False, 0., '', None, 'снимка вскоре после закрытия нет'))
    if ok:
        return final_open(Q, day, how)
    log(f'открытия {day}: {why}')
    if R and not final_open(R, day, f'снимок {now():%H:%M}'):
        return ''
    if torn:
        raise torn
    return why


def fill_nav(R):
    """стоимость активов фондов: пустое место в файле её дня заполняется, записанное не трогается"""
    A = load(STORE / 'assets.json')['fnd']; ix = {'X' + t + 'X': i for i, t in enumerate(A['t'])}; D = {}
    for q in R:
        i = ix.get(q['symbol'])
        if i is not None and A['kind'][i] == 'cef' and q.get('regularMarketPrice') and q.get('regularMarketTime') and (now().timestamp() - q['regularMarketTime']) < 5 * 86400:
            d = nav_day(q['regularMarketTime'])
            if d:
                D.setdefault(d, []).append((i, q['regularMarketPrice']))
    for d, v in sorted(D.items()):
        p = STORE / f'live/{d}.npz'
        if not p.exists():
            continue
        z = dict(np.load(p)); N = z['fnd_N']; k = 0
        for i, x in v:
            if i < len(N) and not np.isfinite(N[i]):
                N[i] = x; k += 1
        if k:
            amend(d, lambda Z: Z.update(fnd_N=N))
        m = int(np.isfinite(N).sum()); log(f'стоимость активов за {d}: +{k}, всего {m}')
        if m > 150:
            seen('nav', d)


def nav_holes(n=20):
    """дни, за которые стоимость активов есть меньше чем у 90 % обычного числа фондов; последний день не в счёт — она дойдёт утром"""
    D = Store(STORE, groups=()).days[-max(n, 20):]; N = np.isfinite(Store(STORE, str(D[0]), groups=('fnd',), fields={'fnd': ('N',)}, trim=False).g['fnd'].N).sum(1); return [d.astype(object) for d, k in zip(D[:-1], N[:-1]) if k < .9 * np.median(N)]


def nav_charts(y):
    """стоимость активов не пришла ни вечером, ни утром: взять её из рядов по одному фонду, пока она не понадобилась правилу (через день)"""
    H = [h for h in nav_holes() if awaited(h)]
    if not H:
        return
    A = load(STORE / 'assets.json')['fnd']; got = {h: {} for h in H}; S = Store(STORE, str(cal.shift(H[0], -5)), groups=('fnd',), fields={'fnd': ('N',)}, trim=False); N = np.isfinite(S.g['fnd'].N); lack = N.any(0) & ~N[[S.idx(str(h)) for h in H]].all(0)      # у кого в эти дни пусто, а рядом есть
    for i, t in enumerate(A['t']):
        if A['kind'][i] == 'cef' and len(t) <= 4 and lack[i]:
            try:
                _, b, _, _ = y.chart(f'X{t}X', rng='1mo')
            except Shut as e:
                log(e); break
            except (YahooError, KeyError, IndexError, TypeError):
                continue
            for q in b:
                if day_of(q[0]) in got:
                    got[day_of(q[0])][i] = q[4]
    for h, v in got.items():
        def put(X):
            for i, x in v.items():
                if i < len(X['fnd_N']) and not np.isfinite(X['fnd_N'][i]):
                    X['fnd_N'][i] = x
        if v:
            amend(h, put)
        log(f'стоимость активов за {h} из рядов: {len(v)}')
        if len(v) > 150:
            seen('nav', h)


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
    """утренняя сверка: закрытие дня day в хранилище против того, что котировка называет сейчас; расхождение больше 0,2 % у 1 % бумаг с оборотом — тревога"""
    liq = liquid(day); S = Store(STORE, str(day), str(day), fields={g: ('C',) for g in GR}, trim=False); Q = {q['symbol']: q for q in R}; n = b = 0; w = []
    for i, t in enumerate(S.g['stk'].t):
        c = S.g['stk'].C[-1, i]; q = Q.get(symbol(t)); p = q.get('regularMarketPrice') if q else None
        if np.isfinite(c) and t in liq and p and q.get('regularMarketTime') and day_of(q['regularMarketTime']) == day:
            n += 1
            if abs(p / c - 1) > .002:
                b += 1; w.append((t, round(float(c), 4), p))
    log(f'сверка закрытий {day}: бумаг {n}, разошлись больше 0,2 %: {b} {w[:6]}')
    if n < 2000 or b > .01 * n:
        raise Alarm(f'сверка закрытий {day}: сверено {n}, разошлись {b}')


NEAR = .91                                       # у такой доли бумаг NASDAQ открытие файла дня обязано быть ближе 0,2 % к ряду: у верного снимка таких 95–98 % (24, 28 и 29.12.2026, по 115–130 бумаг), у подменённого — около 86 %. Прочие биржи совпадают всегда и только прячут беду


def etalon(y, day, k=250):
    """сверка файла дня с рядами Yahoo по одной бумаге. Делается через утро: вечером ряд и котировка — один и тот же ответ, а назавтра до полудня места этого дня в рядах ещё пусты.
    Берутся бумаги с оборотом от LIQUID; бумага со сплитом после этого дня пропускается: ряд уже пересчитан.
    Тревога — закрытие ближе 0,2 % меньше чем у 95 % бумаг или до 0,01 % меньше чем у 85 % (снято до конца аукциона: 23.12.2026 в 16:05 — 93 и 63 %) или открытие NASDAQ — меньше чем у NEAR. Точнее 0,2 % закрытия не мерить: у мелких бумаг котировка и ряд Yahoo дают чуть разные закрытия, до 0,01 % сходятся лишь 94 % (22 и 23.12.2026, 419 бумаг), ближе 0,2 % — 99 %. Что делать — run.redo и ops/README.md"""
    S = Store(STORE, str(day), str(day), fields={g: ('O', 'C') for g in GR}, trim=False); G = S.g['stk']; liq = liquid(day); u = np.flatnonzero([bool(np.isfinite(c)) and t in liq for t, c in zip(G.t, G.C[-1])]); rg = np.random.default_rng(int(str(day).replace('-', ''))); o = []; nq = {}
    far = np.array([G.A['ex'][i] == 'NASDAQ' for i in u]); a = rg.permutation(u[far])[:round(k * .7)]; pick = [*a, *rg.permutation(u[~far])[:k - len(a)]]      # открытия расходятся только у NASDAQ: таких бумаг — семь из десяти
    for i in pick:
        try:
            _, b, _, sp = y.chart(ask(G.t[i]), rng='5d')
        except Shut:
            break
        except (YahooError, KeyError, IndexError, TypeError):
            continue
        q = next((x for x in b if day_of(x[0]) == day), None)
        if q and q[4] and not any(d > day for d in sp or ()):
            nq[G.t[i]] = G.A['ex'][i] == 'NASDAQ'; o.append((G.t[i], round((float(G.C[-1, i]) / q[4] - 1) * 1e4, 1), round((float(G.O[-1, i]) / q[1] - 1) * 1e4, 1) if q[1] and np.isfinite(G.O[-1, i]) else None))
    if len(o) < 40:
        raise Alarm(f'сверка файла дня с рядами не состоялась: ответили {len(o)} бумаг из {k}')
    ok = lambda j, d=1: round(float(np.mean([abs(x[j]) <= d for x in o if x[j] is not None and (j == 1 or nq[x[0]])] or [1.])), 4); p = STATE / 'etalon.json'; z = load(p, {}); w = dt.datetime.fromtimestamp((STORE / f'live/{day}.npz').stat().st_mtime, NY)
    z[str(day)] = dict(written=f'{w:%Y-%m-%d %H:%M}', n=len(o), close1=ok(1), close20=ok(1, 20), open1=ok(2), open20=ok(2, 20), opens=sure().get(str(day)), worst=sorted(o, key=lambda x: -max(abs(x[1]), abs(x[2] or 0)))[:5]); dump(p, dict(sorted(z.items())[-250:])); log('сверка с рядами по одной бумаге:', z[str(day)])
    if ok(1, 20) < .95 or ok(1) < .85 or ok(2, 20) < NEAR:
        raise Alarm(f'файл дня {day} разошёлся с рядами: ближе 0,2 % закрытий {ok(1, 20):.0%} (до 0,01 % — {ok(1):.0%}), открытий NASDAQ {ok(2, 20):.0%}')

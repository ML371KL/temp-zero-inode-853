"""Списки сделок до события. Те же функции правил, что и в расчёте: к хранилищу добавляется строка сегодняшнего дня из снимка и несколько пустых дней вперёд
(цена не меняется), чтобы правило увидело вход. Берём книгу правила — сделки с деньгами, а не широкий срез.
Запись: [бумага, сторона, сумма $ или доля счёта, ожидаемый ход]."""
import types
from common import *
import numpy as np
import collect as co, plan, rules as ru, sig_adr as sa, sig_day as sd, sig_evt as se, sig_fund as sf, sig_hot as sh, sig_ins as si
from ctx import Ctx, clv, rmean, rsd
from ext import Ext
from store import Store, F6
from yahoo import symbol

WIN = 800
MORNING = ('peers', 'ins', 'report', 'ssr', 'gaps', 'traps')                      # срок 09:28
CLOSING = ('adr', 'hot_n', 'cef', 'funds', 'ibit', 'turn', 'rebal', 'bonds', 'prefs', 'news', 'weekend', 'exdiv')   # срок — за десять минут до закрытия
EVENING = ('hot_s', 'flow', 'vix')                                                # решает закрытие, вход на следующем открытии


FRESH = 10                                        # минут к моменту снимка: сделка старше — уже не цена. Разрыв от 3 % к открытию исчезал у 3 % бумаг со сделкой не старше десяти минут, у 16 % — старше, у 46 % — старше получаса (57 дней, 689 бумаг)


def moment(R, day):
    """момент снимка до открытия — самая свежая сделка в нём: у ходовых бумаг они идут каждую секунду. 0 — сделок сегодня не было"""
    return max((q['preMarketTime'] for q in R if q.get('preMarketTime') and day_of(q['preMarketTime']) == day), default=0)


def pre_row(q, day, at=None):
    """строка до открытия: вчерашнее закрытие с учётом сегодняшних выплаты и сплита; открытие — сделка не старше FRESH минут к моменту снимка at, иначе середина двусторонней котировки, иначе вчерашняя цена.
    Свежей сделке верим и одной, и вдали от котировки: котировка Yahoo до открытия врёт чаще (23.12.2026 при споре сделка была ближе к открытию у 27 бумаг из 29).
    Слабое место — разрыв от 3 %, который за последние девять минут создала одна сделка: таких 2 % и подтверждается половина. Отсев снял бы поровну ложных и настоящих (10 и 10), поэтому его нет"""
    p, t = q.get('regularMarketPrice'), q.get('regularMarketTime')
    if not p or not t or day_of(t) >= day or (day - day_of(t)).days > 7:
        return None
    dv, sp = co.actions(q, day); P = (p - dv) / sp if sp else p - dv; b, a = q.get('bid'), q.get('ask'); m = q.get('preMarketPrice'); mt = q.get('preMarketTime')
    if q.get('marketState') == 'REGULAR' and q.get('regularMarketOpen'):
        return None
    O = m if m and mt and day_of(mt) == day and (at or now().timestamp()) - mt <= FRESH * 60 else (a + b) / 2 if a and b and 0 < a - b < .01 * a and abs((a + b) / 2 / P - 1) < .5 else P
    if min(abs(O / P * k - 1) for k in (2, 3, 4, 5, 8, 10, 15, 20, 25, 30, 40, 50, .5, 1 / 3, .25, .2, .1)) < .03 and not 1 / 1.45 < O / P < 1.45:
        return None                                # похоже на сплит, о котором котировка ещё не сказала: такая ночь — не движение цены
    return O, O, O, O, 0., P


def close_row(q, day):
    """строка перед закрытием: открытие и размах настоящие, вместо закрытия — последняя цена"""
    c, t, p = q.get('regularMarketPrice'), q.get('regularMarketTime'), q.get('regularMarketPreviousClose')
    if not c or not t or not p or day_of(t) != day:
        return None
    o, h, l = q.get('regularMarketOpen'), q.get('regularMarketDayHigh') or c, q.get('regularMarketDayLow') or c
    return (o if o and l * .999 <= o <= h * 1.001 else np.nan), h, l, c, q.get('regularMarketVolume') or 0, p


def shadow(day, R=None, row=None, ahead=11):
    """хранилище на WIN дней, строка дня day из снимка (если day ещё не записан) и ahead пустых дней вперёд; второе — номер дня day"""
    D = Store(STORE, groups=()).days; end = day - cal.D1 if R is not None else day; D = D[D <= np.datetime64(end)]; S = Store(STORE, str(D[-WIN]), str(end), fields={'prf': ('C', 'V', 'P')}); days = list(S.days); add = {}
    if R is None and days[-1].astype(object) != day:
        raise ValueError(f'в хранилище последний день {days[-1]}, а нужен {day}')
    if R is not None and days[-1].astype(object) < cal.shift(day, -10):
        raise ValueError(f'в хранилище последний день {days[-1]}: по таким ценам списки не составить')
    if R is not None:
        Q = {q['symbol']: q for q in R}; days.append(np.datetime64(day)); add = {g: np.array([(row(Q[symbol(t)], day) if symbol(t) in Q else None) or (np.nan,) * 6 for t in S.g[g].t], np.float32) for g in S.g}
    m = int(bool(add)); n = S.T + m
    for i in range(ahead):
        days.append(np.datetime64(cal.nxt(days[-1].astype(object))))
    for g, G in S.g.items():
        last = add[g][:, 3] if add else G.X['C'][-1].copy()
        for f in G.X:
            new = np.full((m + ahead, G.X[f].shape[1]), np.nan, np.float32)
            if f != 'N':
                new[m:] = 0 if f == 'V' else last
                if m:
                    new[0] = add[g][:, F6.index(f)]
            G.X[f] = np.vstack([G.X[f], new])
    if m and row is close_row:                     # правила со входом на закрытии берут сегодняшний день из снимка тем же путём, что и расчёт (Store.late)
        S.snap[n - 1] = {}
        for g in S.g:
            for f, i in (('P', 3), ('H', 1), ('L', 2), ('V', 4)):
                a = np.full(int(S.w[g].max()) + 1, np.nan); a[S.w[g]] = add[g][:, i]; S.snap[n - 1][f'{g}_{f}'] = a
    S.days = np.array(days, 'datetime64[D]'); S.T = len(days); S.year = S.days.astype('datetime64[Y]').astype(int) + 1970; S.month = S.days.astype('datetime64[M]').astype(int)
    return S, n - 1


def share(day, R, row):
    """у какой доли акций, торговавшихся в последний записанный день, снимок даёт пригодную котировку"""
    D = Store(STORE, end=str(day - cal.D1), groups=()).days; G = Store(STORE, str(D[-1]), str(D[-1]), groups=('stk',), fields={'stk': ('C',)}).g['stk']; Q = {q['symbol']: q for q in R}; T = [symbol(t) for t in G.t]; return sum(t in Q and row(Q[t], day) is not None for t in T) / max(len(T), 1)


def _book(c, E, on, t, n=40):
    """сделки книги с входом t0 (on='t0') или днём выхода t (on='t')"""
    j = np.flatnonzero((E[on] == t) & (E['q'] > 0)); j = j[np.argsort(-E['q'][j], kind='stable')][:n]
    return [[c.k.t[int(E['a'][i])], int(E['sd'][i]), round(float(E['q'][i])), round(float(abs(E['e'][i])), 5) or None] for i in j]


def _plain(L):
    """у горячих правило отдаёт признак среза, а не ожидаемый ход: в запись его не кладём"""
    return [[a, b, q, None] for a, b, q, _ in L]


def morning(day, R, only=MORNING):
    """списки на открытие дня day по ценам до открытия"""
    at = moment(R, day); S, T = shadow(day, R, lambda q, d: pre_row(q, d, at), 1); c = Ctx(S); X = Ext(STORE); o = {}; A = {symbol(t): t for t in c.k.t}
    if 'peers' in only:
        o['peers'] = _book(c, sd.peers(c, t0=T), 't', T)
    if 'ssr' in only:
        o['ssr'] = _book(c, sd.ssr(c, t0=T), 't', T)
    if 'gaps' in only:
        o['gaps'] = _book(c, sd.gaps(c, sf.series(c, X.series(), 'VIX'), t0=T), 't', T)
    if 'report' in only:
        import inputs as ip
        e = X.earn(); had = {}
        for t, d, _ in e:
            had[t] = max(had.get(t, ''), d)
        for s, h in load(STATE / 'sched.json', {}).items():
            for ts, said in h:
                d, a = ip.reaction(ts)
                if s in A and d == day and (day - dt.date.fromisoformat(had.get(A[s], '2000-01-01'))).days >= 25:
                    e.append((A[s], str(day), a)); break
        o['report'] = _book(c, se.report(c, e), 't', T)
    if 'traps' in only:
        n = c.N; O = np.asarray(c.k.C[T], float); V = np.nan_to_num(np.asarray(c.VOL[T - 1], float)); lim = np.asarray(c.k.P[T], float) * (1 - 2 * V); keep = np.isfinite(O)
        fake = dict(ticker=np.array(c.k.t)[keep], date=np.full(keep.sum(), np.datetime64(day)), o=O[keep], l1=(lim * .9)[keep], c1=O[keep], v1=np.full(keep.sum(), 1e6)); L = c.k.L[T].copy(); c.k.L[T] = lim * .9
        z = se.traps(c, fake); c.k.L[T] = L; o['traps'] = [[c.k.t[int(z['a'][i])], 1, 3000, round(float(lim[int(z['a'][i])]), 2)] for i in np.flatnonzero(z['t'] == T)]      # заявок много: правило берёт первые 20 исполненных, а кто исполнится — до открытия неизвестно. Последнее число — цена заявки
    if 'ins' in only:
        Z = si.build(c, X.ins()); o['ins'] = _book(c, si.ins(c, Z, si.pred(c, Z, json.load(open(ru.M / 'ins.json')))), 't', T)
    return o


def by_open(days):
    """«Соседи»: какими вышли бы списки прошедших дней по самим ценам открытия. С ними сверяются утренние записи: утром этих цен ещё нет"""
    S, _ = shadow(max(days), ahead=0); c = Ctx(S); T = {d: S.idx(str(d)) for d in days}; E = sd.peers(c, t0=min(T.values())); return {d: _book(c, E, 't', t) for d, t in T.items()}


def closing(day, R):
    """списки на закрытие дня day по снимку за 20 минут до него; второе — выход каждого правила"""
    S, T = shadow(day, R, close_row); Q = {q['symbol']: q for q in R}; c = Ctx(S); X = Ext(STORE); s = X.series(); o, ex = {}, {}; nxt = cal.nxt(day); prev = cal.shift(day, -1); vx, v3 = [(Q.get(k) or {}).get('regularMarketPrice') for k in ('^VIX', '^VIX3M')]
    N = plan.nexts(prev, X.news(), vx or 20, v3 or 21, False)
    o['adr'] = _book(c, sa.adr(c, json.load(open(ru.M / 'adr.json'))), 't0', T); o['hot_n'] = _plain(_book(c, sh.hot(c, np.load(ru.M / 'hot.npz'), t0=T)[0], 't0', T)); o['exdiv'] = _exdiv(c, T, ex)
    f = types.SimpleNamespace(T=T + 2, f=types.SimpleNamespace(A=c.f.A, t=c.f.t, **{k: c.f.X[k][:T + 2] for k in ('C', 'V', 'P', 'N')})); L = sf.cef(f)['now']; o['cef'] = [[t, 1, .5 / 20, None] for t in L[0]] + [[t, -1, .5 / 20, None] for t in L[1]] if L else []
    o['funds'] = _funds(c, T); at = lambda k: N[k][0] == day
    o['turn'] = [[t, 1, .2, None] for t in ('PCEF', 'YYY', 'XMPT', 'FCEF', 'CEFS')] if at('turn') else []; ex['turn'] = N['turn'][1]
    o['bonds'] = [[t, 1, round(1 / 3, 4), None] for t in ('SHY', 'IEI', 'IEF')] if at('bonds') else []; ex['bonds'] = N['bonds'][1]
    e = cal.last_of_month(day.year, day.month); w = cal.shift(e, -5); o['rebal'] = _rebal(c, s, T) if w <= day < e else []
    o['news'] = [[t, 1, round(float(np.clip(16 / (vx or 20), .3, 1.5)) / 3, 4), None] for t in ('SPY', 'QQQ', 'IWM')] if at('news') else []; ex['news'] = N['news'][1]
    o['weekend'] = [['WPUT', 1, .5, None], ['PUT', 1, .5, None]] if (nxt - day).days >= 3 and vx and v3 and vx < v3 else []
    o['prefs'] = _prefs(c, T) if day == e else []; ex['prefs'] = cal.shift(day, 10); o['ibit'] = _ibit(X, Q.get('IBIT') or {}, day); ex['ibit'] = day
    return o, {k: str(ex.get(k) or nxt) for k in o}


def evening(day):
    """списки на открытие следующего дня: всё решено закрытием дня day, он уже в хранилище"""
    S, T = shadow(day); c = Ctx(S); X = Ext(STORE); o, ex = {}, {}; nxt = cal.nxt(day); o['hot_s'] = _plain(_book(c, sh.hot(c, np.load(ru.M / 'hot.npz'), t0=T)[1], 't0', T + 1)); o['flow'] = _flow(c, T); ex['flow'] = cal.shift(day, 5); o['vix'] = _vix(c, X, T)
    return o, {k: str(ex.get(k) or nxt) for k in o}


# --- отбор правил, которые наружу отдают только итог события: та же формула, что в engine/sig_*.py
def _exdiv(c, T, ex):
    z = [(t, d, f) for t, d, f in load(STATE / 'divs_next.json', []) if d == str(cal.shift(c.D[T].astype(object), 6))]; ex['exdiv'] = cal.shift(c.D[T].astype(object), 5); return _book(c, se.exdiv(c, z), 't0', T) if z else []


def _funds(c, T):
    j = np.array([c.f.ix[t] for t in ('SPY', 'QQQ', 'IWM')]); b = clv(c, c.f, j); return [[t, 1, round(1 / 3, 4), None] for i, t in enumerate(('SPY', 'QQQ', 'IWM')) if sf.held(b[T - 119:T + 1, i])[-1]]


def _rebal(c, s, T):
    r = sf.rf(c, s); X = c.f.one('SPY')['cc'] - r; I = c.f.one('IEF')['cc'] - r; cum = 0.
    for i in range(1, T + 1):
        cum = (cum if c.M[i] == c.M[i - 1] else 0) + np.nan_to_num(X[i] - I[i])
    v = rsd(X, 63, 31)[T]; w = -np.sign(cum) * float(np.nan_to_num(np.clip(.008 / v, 0, 1.2))); return [['SPY', int(np.sign(w)), round(abs(w), 4), None]] if w else []


def _prefs(c, T):
    from ctx import rmed, rstd
    g = c.S.g['prf']; C, V, P = [np.asarray(x[:T + 1], float) for x in (g.C, g.V, g.P)]
    with np.errstate(all='ignore'):
        r = np.clip(C / P - 1, -.5, .5)
    r[~(C > 5)] = np.nan; s = np.asarray(rstd(r[-140:], 63, 30), float)[-2]; a = np.asarray(rmed((C * V)[-140:]), float)[-2]; x = r[T] - np.nanmedian(r[T]); u = np.flatnonzero((a >= 1e5) & (s > .002) & (x <= -.01) & (x <= -1.5 * s)); return [[g.t[i], 1, round(min(3000, 90000 / len(u))), None] for i in u]


def _flow(c, T, K=20):
    d = c.D[T].astype(object); q = cal.third_friday(d.year, d.month); q = q if cal.is_open(q) else cal.shift(q, -1)
    if not (d == cal.last_of_month(d.year, d.month) or (d.month % 3 == 0 and d == q)):
        return []
    k = c.k; com = np.array(['Common' in x for x in k.A['cat']]); a, C, h, l, v = [np.asarray(z, float) for z in (c.ADV[T - 1], k.C[T], k.H[T], k.L[T], c.VOL[T])]; u = np.flatnonzero(com & (a >= 2e7) & (C >= 5) & (h > l) & (v > .004)); x = (C[u] - l[u]) / (h[u] - l[u]); o = np.lexsort((-a[u], x)); L = []
    for sd_, z in ((1, u[o[:K]]), (-1, u[o[-K:]])):
        w = 1 / np.clip(v[z], .008, .08); w /= w.sum(); L += [[k.t[i], sd_, round(5e4 * q), None] for i, q in zip(z, w)]
    return L


def _vix(c, X, T):
    p = _cut(c, T); pr = sf.vix(p, X.series(), X.vx())[2][T]; A, B = p.f.one('VIXY')['cc'], p.f.one('SPY')['cc']; m = lambda z: rmean(z, 126, 100)[T]; be = float(np.clip((m(A * B) - m(A) * m(B)) / (m(B ** 2) - m(B) ** 2), -5, 0)); v = sf.series(p, X.series(), 'VIX')[T]; g = .2 * (1 if pr < 0 else -1 if pr > .1 and v < 40 else 0) if np.isfinite(pr) and np.isfinite(be) else 0
    return [['VIXY', int(np.sign(g)), .2, None], ['SPY', int(np.sign(g)), round(abs(be * g), 4), None]] if g else []


def _cut(c, T):
    """общие ряды, обрезанные днём T"""
    G = types.SimpleNamespace(ix=c.f.ix, one=lambda t: {k: (v[:T + 1] if isinstance(v, np.ndarray) else v) for k, v in c.f.one(t).items()}); return types.SimpleNamespace(T=T + 1, D=c.D[:T + 1], M=c.M[:T + 1], f=G)


def _ibit(X, q, day):
    if cal.half(day):
        return []                                  # в короткий день вечерних торгов до 18:00 нет, и в истории правила таких дней тоже нет
    o, p = q.get('regularMarketOpen'), q.get('regularMarketPrice'); e = X.eve(); g = e['ticker'] == 'IBIT'; s = e['c'][g] / e['o'][g] - 1; sg = rsd(s, 42, 42)[-1]
    return [['IBIT', 1, 1., None]] if o and p and day_of(q['regularMarketTime']) == day and np.isfinite(sg) and p / o - 1 < -.25 * sg else []

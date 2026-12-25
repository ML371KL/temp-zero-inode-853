"""Выдуманный рынок для проверок в CI: цены настоящего хранилища перепубликовывать нельзя. Форма файлов — как у настоящего, числа — из генератора с постоянным зерном.
fake_store.py <куда> [последний день] [сколько дней]"""
import csv, datetime as dt, gzip, json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import cal

FUNDS = ['SPY', 'QQQ', 'IWM', 'IEF', 'IEI', 'SHY', 'HYG', 'PCEF', 'YYY', 'XMPT', 'FCEF', 'CEFS', 'VIXY', 'IBIT']


def days(last, n):
    d = [dt.date.fromisoformat(str(last))]
    while len(d) < n:
        d.append(cal.shift(d[-1], -1))
    return d[::-1]


def prices(rg, T, N, vol, mk, start=None, jump=.01, groups=1):
    """аукционные цены: ночь и день — рынок, отрасль и своё; изредка скачок"""
    g = rg.standard_t(5, (2, T, groups))[:, :, np.arange(N) % groups] * vol * (.8 if groups > 1 else 0)
    n = rg.standard_t(5, (T, N)) * vol * .45 + mk[:, :1] + (rg.random((T, N)) < jump) * rg.normal(0, .09, (T, N)) + g[0] * .3; o = rg.standard_t(5, (T, N)) * vol * .5 + mk[:, 1:] + g[1]; n, o = np.clip(n, -.45, .6), np.clip(o, -.45, .6)
    C = (start if start is not None else np.exp(rg.normal(3.4, .6, N))) * np.exp(np.cumsum(np.log1p(n) + np.log1p(o) - .5 * vol ** 2, 0)); C = np.clip(C, 1.2, 5e3); P = np.vstack([C[:1], C[:-1]]); O = P * (1 + n); C = O * (1 + o)
    for t in range(1, T):                          # закрытие и завтрашнее «вчера» — одно число
        P[t] = C[t - 1]; O[t] = P[t] * (1 + n[t]); C[t] = np.clip(O[t] * (1 + o[t]), 1.2, 5e3)
    w = np.abs(rg.normal(0, .5, (2, T, N))) * vol; return O, np.maximum(O, C) * (1 + w[0]), np.minimum(O, C) * (1 - np.minimum(w[1], .5)), C, P


def make(root, last='2026-12-21', n=1060, stocks=420, seed=853):
    root = Path(root); (root / 'hist').mkdir(parents=True, exist_ok=True); (root / 'live').mkdir(exist_ok=True); (root / 'late').mkdir(exist_ok=True); (root / 'ext').mkdir(exist_ok=True); rg = np.random.default_rng(seed); D = days(last, n); T = len(D); mk = rg.normal(0, [.004, .007], (T, 2))
    ind = [f'Отрасль {i % 14}' for i in range(stocks)]; adr = [i % 7 == 0 for i in range(stocks)]; loc = [('China', 'Japan', 'United Kingdom')[i // 7 % 3] if a else 'United States' for i, a in enumerate(adr)]
    A = dict(stk=dict(t=[f'S{i:03d}' for i in range(stocks)], ex=['NASDAQ' if i % 2 else 'NYSE' for i in range(stocks)], cat=['ADR Common Stock' if a else 'Domestic Common Stock' for a in adr], sec=[''] * stocks, ind=ind, loc=loc, cik=[0] * stocks, name=[f'STOCK {i}' for i in range(stocks)], first=['2020-01-01'] * stocks))
    etf = FUNDS + [f'E{i:02d}' for i in range(40)]; cef = [f'C{i:02d}' for i in range(60)]; A['fnd'] = dict(t=etf + cef, name=etf + [('Muni fund ' if i % 2 else 'Income fund ') + str(i) for i in range(60)], kind=['etf'] * len(etf) + ['cef'] * 60, lev=[False] * (len(etf) + 60), big=[True] * len(etf) + [False] * 60); A['prf'] = dict(t=[f'P{i:02d}-PA' for i in range(70)], name=[f'Pref {i}' for i in range(70)])
    vol = np.exp(rg.normal(np.log(.026), .45, stocks)).clip(.008, .09); adv = np.exp(rg.normal(17.2, 1.3, stocks)) * np.where(np.arange(stocks) % 4, 6, 1); X = {}          # простое правило «соседей» молчит, пока бумаг с оборотом от $20 млн меньше трёхсот

    def put(g, p, V, r=None):
        for f, x in zip('OHLCP', p):
            X[f'{g}_{f}'] = x.astype(np.float32)
        X[f'{g}_V'] = V.astype(np.float32)
    p = prices(rg, T, stocks, vol, mk, groups=14); put('stk', p, adv * np.exp(rg.normal(0, .5, (T, stocks))) * (1 + 3 * (np.abs(p[3] / p[4] - 1) > 2 * vol)) / p[3])
    m = len(etf) + 60; fv = np.where(np.arange(m) < len(etf), .009, .007); p = prices(rg, T, m, fv, mk * .8, np.full(m, 30.), 0.); put('fnd', p, np.where(np.arange(m) < len(etf), 4e8, 3e6) * np.exp(rg.normal(0, .3, (T, m))) / p[3]); N = np.full((T, m), np.nan, np.float32); g = np.zeros((T, 60))
    for t in range(1, T):
        g[t] = .97 * g[t - 1] + rg.normal(0, .01, 60)
    N[:, len(etf):] = p[3][:, len(etf):] / np.exp(g - .04); X['fnd_N'] = N
    p = prices(rg, T, 70, np.full(70, .012), mk * .1, np.full(70, 22.), .004); put('prf', p, 4e5 * np.exp(rg.normal(0, .5, (T, 70))) / p[3])
    dd = np.array(D, 'datetime64[D]'); y = dd.astype('datetime64[Y]').astype(int) + 1970; json.dump(A, open(root / 'assets.json', 'w'))
    for q in np.unique(y):
        np.savez_compressed(root / f'hist/{q}.npz', days=dd[y == q].astype(int), **{k: v[y == q] for k, v in X.items()})
    late(root / 'late', np.random.default_rng(seed + 1), D, X); ext(root / 'ext', rg, D, X, A, mk)


def late(e, rg, D, X, n=60):
    """снимки за двадцать минут до закрытия за последние n дней: цена ещё не дошла до закрытия, оборот и размах неполные, но открытие в размахе уже есть"""
    for t in range(len(D) - n, len(D)):
        Z = {}
        for g, s in (('stk', .006), ('fnd', .002), ('prf', .003)):
            O, C, H, L, V = [X[f'{g}_{f}'][t] for f in 'OCHLV']; P = (C * np.exp(rg.normal(0, s, len(C)))).astype(np.float32); Z.update({f'{g}_P': P, f'{g}_H': np.maximum(np.maximum(np.minimum(H, H * (1 + rg.normal(0, s / 3, len(C)))), P), O).astype(np.float32), f'{g}_L': np.minimum(np.minimum(np.maximum(L, L * (1 + rg.normal(0, s / 3, len(C)))), P), O).astype(np.float32), f'{g}_V': (V * rg.uniform(.6, .85, len(C))).astype(np.float32)})
        np.savez_compressed(e / f'{D[t]}.npz', **Z)


def ext(e, rg, D, X, A, mk):
    L = days(D[-1], len(D) + 1500); n = len(L); i = np.array(L, 'datetime64[D]').astype(int); v = np.zeros(n)
    for t in range(1, n):
        v[t] = .96 * v[t - 1] + rg.normal(0, .07)
    vix = 18 * np.exp(v); spx = 100 * np.exp(np.cumsum(np.r_[rg.normal(3e-4, .008, 1500), mk.sum(1)])); Z = {}
    for k, x in dict(VIX=vix, VIX3M=vix ** .7 * 20 ** .3 * 1.06, SPXTR=spx, SPX=spx, DGS3MO=np.full(n, 4.), **{k: 100 * np.exp(np.cumsum(.4 * np.r_[0, np.diff(np.log(spx))] + rg.normal(2e-4, .0015, n))) for k in ('WPUT', 'PUT', 'BXM', 'CNDR', 'BFLY', 'PPUT', 'VIX9D')}).items():
        Z[k + '_d'], Z[k] = i, x
    np.savez_compressed(e / 'series.npz', **Z)

    def table(name, cols, rows):
        with (gzip.open(e / name, 'wt') if name.endswith('.gz') else open(e / name, 'w')) as f:
            w = csv.writer(f, lineterminator='\n'); w.writerow(cols); w.writerows(rows)
    S, T = A['stk']['t'], len(D); C, O, P, Lo = [X[f'stk_{k}'] for k in 'COPL']; cal_ = {k: [str(D[t]) for t in range(s, T, q)] for k, s, q in (('FOMC', 11, 30), ('NFP', 4, 21), ('CPI', 8, 21), ('GDP', 18, 21))}
    for k in cal_:
        cal_[k] += [str(cal.shift(D[-1], 5 + j)) for j in (1, 40)]
    json.dump(cal_, open(e / 'news.json', 'w')); vx = []
    for t in range(T):
        d = D[t]
        for j in range(3):
            y, m = d.year + (d.month + j - 1) // 12, (d.month + j - 1) % 12 + 1; vx.append((f'{y}-{m:02d}', str(d), round(float(vix[1500 + t] * (1 + .02 * j) * np.exp(rg.normal(0, .04))), 2)))
    table('vx.csv', ['contract', 'date', 'settle'], vx); table('forms.csv', ['ticker', 'date', 'form'], sorted((S[rg.integers(len(S))], str(D[t]), 'S-1/A') for t in rg.integers(140, T - 12, 500))); table('divs.csv', ['ticker', 'date', 'frac'], sorted(((S[rg.integers(len(S))], str(D[t]), round(float(rg.uniform(.05, .2)), 4)) for t in rg.integers(150, T, 300)), key=lambda r: r[1]))
    er = [(s, str(D[t]), int(j % 4 != 0), .9) for j, s in enumerate(S) for t in range(75 + j % 60, T, 63)]; table('earn.csv', ['ticker', 'date', 'h', 'p'], sorted(er, key=lambda r: (r[1], r[0]))); hr = []
    for t in range(80, T):
        for s in rg.choice(len(S), 60, replace=False):
            o = float(O[t, s]); c = float(o * (1 + rg.normal(0, .01))); hr.append((S[s], str(D[t]), round(o, 4), round(max(o, c) * 1.004, 4), round(float(Lo[t, s]), 4), round(c, 4), 200000, round(min(o, c), 4), round(max(o, c), 4)))
    table('hour.csv.gz', ['ticker', 'date', 'o', 'h1', 'l1', 'c1', 'v1', 'l2', 'h2'], hr); j = A['fnd']['t'].index('IBIT'); ev = []
    for t in range(T):
        o, c = float(X['fnd_O'][t, j]), float(X['fnd_C'][t, j]); ev.append(('IBIT', str(D[t]), round(o, 4), round(c, 4), round(c, 4), round(c, 4), round(c * (1 + rg.normal(.001, .006)), 4)))
    table('eve.csv', ['ticker', 'date', 'o', 'p1530', 'c', 'e0', 'x18'], ev); ins = []
    for t in range(260, T):
        for s in sorted(rg.choice(len(S), 14, replace=False)):
            b = float(np.exp(rg.normal(11.5, 1.4))); ins.append((S[s], str(D[t]), 'NaN', int(rg.random() < .1), int(rg.random() < .02), int(rg.integers(1, 4)), round(b, 1), round(b / 20), round(float(rg.uniform(0, 2)), 4), int(rg.integers(0, 4)), *[int(rg.random() < q) for q in (.2, .1, .4, .5, .15, .1, .05)], 0, int(rg.integers(1, 300)), 0, 1, ''))
    table('ins.csv', 'ticker,date,pred,taken,bad,nb,bv,bsh,down_max,lag_min,ceo,cfo,off,dir,ten,entity_any,plan_all,ns,since,smh_min,nb21,mn_main'.split(','), ins)


if __name__ == '__main__':
    a = sys.argv; make(a[1], *(a[2:3] or ['2026-12-21']), *(int(x) for x in a[3:4]))

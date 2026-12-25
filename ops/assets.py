"""Новые бумаги биржи: списки nasdaqtrader.com → справочник акций. Номер бумаги постоянный: новая дописывается в конец, прежние не двигаются.
Тикер, который раньше принадлежал ушедшей компании, заводится новой записью (ANT.2): старая история остаётся старой компании."""
import csv, io, json, re
from common import *
import numpy as np
import inputs
from yahoo import YahooError, symbol

DIR = 'https://www.nasdaqtrader.com/dynamic/SymDir/'
EX = {'N': 'NYSE', 'A': 'NYSEMKT', 'P': 'NYSEARCA', 'Z': 'BATS', 'V': 'IEX'}
SKIP = ('warrant', ' right', ' unit', 'preferred', 'depositary shares each', 'notes due', 'debenture', ' etn', 'subordinate', '% ', 'acquisition corp')
FUND = re.compile(r'fund|trust|term|benef|income|dividend|gold and precious|robostrategy', re.I)


def listed():
    """{тикер: (биржа, название)} — обыкновенные акции и расписки, без фондов, варрантов, префов и пустышек"""
    o = {}
    for f, k in (('nasdaqlisted.txt', 'Symbol'), ('otherlisted.txt', 'ACT Symbol')):
        for r in csv.DictReader(io.StringIO(inputs.get(DIR + f).decode()), delimiter='|'):
            t, n = r.get(k) or '', r.get('Security Name') or ''
            if t.startswith('File Creation') or r.get('ETF') == 'Y' or r.get('Test Issue') == 'Y' or '$' in t or not t or any(s in n.lower() for s in SKIP):
                continue
            o[t] = ('NASDAQ' if f[0] == 'n' else EX.get(r.get('Exchange'), 'NYSE'), n.split(' - ')[0].strip())
    return o


def reused(L, K):
    """тикеры биржи, под которыми в справочнике записана другая, давно ушедшая компания: цены у записи нет больше года (или не было вовсе). Живой компании нужна своя запись"""
    from store import Store
    S = Store(STORE, str(now().date() - dt.timedelta(400)), fields={'stk': ('C',)}, groups=('stk',), trim=False); fresh = np.isfinite(S.g['stk'].C).any(0); lim = str(now().date() - dt.timedelta(400)); taken = set(load(STATE / 'retired.json', [])); al = {symbol(v) for v in load(STATE / 'alias.json', {}).values()}
    return [t for i, t in enumerate(K['t']) if t in L and t not in taken and symbol(t) not in al and not fresh[i] and str(K['first'][i])[:10] < lim]


def new(y, limit=500):
    L = listed()
    if len(L) < 4000:
        raise ValueError(f'куцый список биржи: {len(L)}')
    dump(STATE / 'listed.json', sorted(L))        # по нему снимок спрашивает и те старые записи, что давно без цены (feed.universe)
    A = load(STORE / 'assets.json'); K = A['stk']; have = {symbol(t) for g in A for t in A[g]['t']} | {symbol(v) for v in load(STATE / 'alias.json', {}).values()}; again = reused(L, K); N = again + [t for t in sorted(L) if symbol(t) not in have]; log(f'на бирже {len(L)}, новых для справочника {len(N)}, из них под тикером ушедшей компании {len(again)} {again[:8]}'); n = f = 0; own = {}
    for t in N[:limit]:
        try:
            p = y.profile(symbol(t))
        except (YahooError, KeyError, IndexError, TypeError) as e:
            log('нет описания', t, repr(e)[:80]); continue
        if not p.get('industry') or p['industry'] == 'Asset Management' and FUND.search(L[t][1]):       # закрытые фонды и товарные трасты — не акции
            f += 1; continue
        us = p.get('country') in (None, 'United States'); ex, nm = L[t]; name = next(x for x in (f'{t}.{i}' for i in range(2, 99)) if symbol(x) not in have) if t in again else t; own.update({t: name} if t in again else {})
        for k, v in dict(t=name, ex=ex, cat='Domestic Common Stock' if us else 'Canadian Common Stock' if p.get('country') == 'Canada' else 'ADR Common Stock', sec=p.get('sector') or '', ind=p.get('industry') or '', loc=p.get('country') or '', cik=0, name=nm.upper()[:60], first=str(now().date())).items():
            K[k].append(v)
        n += 1
    m = {k: len(v) for k, v in K.items()}
    if len(set(m.values())) != 1:
        raise RuntimeError(f'столбцы справочника разной длины: {m}')
    if n:
        dump(STORE / 'assets.json', A)
    if own:                                       # прежняя запись больше не спрашивается, котировка тикера идёт новой
        dump(STATE / 'alias.json', {**load(STATE / 'alias.json', {}), **{v: k for k, v in own.items()}}); dump(STATE / 'retired.json', sorted({*load(STATE / 'retired.json', []), *own}))
    log(f'дописано бумаг: {n}, фондов пропущено: {f}')


def ciks():
    """номер компании в SEC (CIK) бумагам, у которых его нет: новых справочник заводит без него, а по нему ищутся поправки к размещениям (inputs.forms). Один запрос, и только если такие бумаги есть"""
    import feed, inputs
    A = load(STORE / 'assets.json'); K = A['stk']; u = [i for i, c in enumerate(K['cik']) if not c]
    if not u or not os.environ.get('SEC_UA'):
        return
    M = {x['ticker'].upper(): int(x['cik_str']) for x in json.loads(inputs.sec('files/company_tickers.json') or b'{}').values()}; al = load(STATE / 'alias.json', {}); n = 0
    if len(M) < 5000:
        raise ValueError(f'куцый список компаний SEC: {len(M)}')
    for i in u:
        K['cik'][i] = M.get(feed.ask(K['t'][i], al).upper(), 0); n += bool(K['cik'][i])
    if n:
        dump(STORE / 'assets.json', A)
    log(f'номера компаний: не было у {len(u)}, найдено {n}')

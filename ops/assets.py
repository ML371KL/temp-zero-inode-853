"""Новые бумаги биржи: списки nasdaqtrader.com → справочник акций. Номер бумаги постоянный: новая дописывается в конец, прежние не двигаются."""
import csv, io, json, re
from common import *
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


def new(y, limit=500):
    A = load(STORE / 'assets.json'); K = A['stk']; have = {symbol(t) for g in A for t in A[g]['t']} | {symbol(v) for v in load(STATE / 'alias.json', {}).values()}; L = listed()
    if len(L) < 4000:
        raise ValueError(f'куцый список биржи: {len(L)}')
    N = [t for t in sorted(L) if symbol(t) not in have]; log(f'на бирже {len(L)}, новых для справочника {len(N)}'); n = f = 0
    for t in N[:limit]:
        try:
            p = y.profile(symbol(t))
        except (YahooError, KeyError, IndexError, TypeError) as e:
            log('нет описания', t, repr(e)[:80]); continue
        if not p.get('industry') or p['industry'] == 'Asset Management' and FUND.search(L[t][1]):       # закрытые фонды и товарные трасты — не акции
            f += 1; continue
        us = p.get('country') in (None, 'United States'); ex, nm = L[t]
        for k, v in dict(t=t, ex=ex, cat='Domestic Common Stock' if us else 'Canadian Common Stock' if p.get('country') == 'Canada' else 'ADR Common Stock', sec=p.get('sector') or '', ind=p.get('industry') or '', loc=p.get('country') or '', cik=0, name=nm.upper()[:60], first=str(now().date())).items():
            K[k].append(v)
        n += 1
    m = {k: len(v) for k, v in K.items()}
    if len(set(m.values())) != 1:
        raise RuntimeError(f'столбцы справочника разной длины: {m}')
    if n:
        dump(STORE / 'assets.json', A)
    log(f'дописано бумаг: {n}, фондов пропущено: {f}')

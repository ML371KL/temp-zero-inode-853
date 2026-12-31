"""Ежедневный сбор (образец): снимок котировок Yahoo пачками → неизменяемый файл дня live/ГГГГ-ММ-ДД.npz.
Берём из снимка после закрытия: открытие, максимум, минимум, последнюю цену (она же аукцион закрытия), объём, вчерашнее закрытие и объявленные дивиденды и сплиты с экс-датами.
collect.py day <хранилище> <снимок.jsonl.gz> <ГГГГ-ММ-ДД>"""
import sys,json,gzip,datetime as dt; from pathlib import Path; import numpy as np
from yahoo import symbol
MIN_SHARE=.9        # меньше этой доли живых вчера бумаг с ценой сегодня — день не пишем, тревога
def read(p):
    with gzip.open(p,'rt') as f: return [json.loads(x) for x in f]
def actions(q,day):
    """дивиденд и сплит с экс-датой day: (сумма, во сколько раз акций стало больше)"""
    dv,sp=0.,1.
    for a in q.get('ca') or []:
        m=a.get('meta') or {}; t=m.get('dateEpochMs')
        if t is None or (dt.datetime.fromtimestamp(t/1000,dt.timezone.utc)-dt.timedelta(hours=4)).date()!=day: continue
        if m.get('eventType')=='DIVIDEND': dv+=float(m.get('amount') or 0)
        elif m.get('eventType')=='SPLIT':
            r=str(m.get('splitRatio') or ''); n=[float(x) for x in r.replace('-',':').replace('/',':').split(':') if x.replace('.','',1).isdigit()]; sp*=n[0]/n[1] if len(n)==2 and n[1] else 1.
    return dv,sp
EDGE=.03            # размах дня у Yahoo не включает аукцион открытия NYSE: 22–24.12.2026 за край вышли 387 открытий, все верны (Massive); дальше 3 % — 5 из 773, это уже ошибка
def span(o,h,l,c):
    """открытие, максимум и минимум дня: открытие за краем размаха остаётся, а размах, как в истории, расширяется до него"""
    if not(o and h and l and l*(1-EDGE)<=o<=h*(1+EDGE)): return None,h or c,l or c
    return o,max(h,o),min(l,o)
def upcoming(R):
    """объявленные выплаты вперёд — вход правила «перед крупной выплатой»: (бумага, экс-дата, доля цены)"""
    o=[]
    for q in R:
        for a in q.get('ca') or []:
            m=a.get('meta') or {}; p=q.get('regularMarketPrice')
            if m.get('eventType')=='DIVIDEND' and p: o.append((q['symbol'],str((dt.datetime.fromtimestamp(m['dateEpochMs']/1000,dt.timezone.utc)-dt.timedelta(hours=4)).date()),float(m.get('amount') or 0)/p))
    return sorted(o,key=lambda x:(x[1],-x[2]))
def day(R,assets,when,prevC=None):
    """снимок → столбцы дня по группам и список замечаний. prevC — вчерашние закрытия из хранилища: сверка с тем, что называет вчерашним Yahoo"""
    Q={q['symbol']:q for q in R}; X={}; W=[]
    for g in('stk','fnd','prf'):
        T=assets[g]['t']; Z={f:np.full(len(T),np.nan,np.float32) for f in 'OHLCVP'}; N=np.full(len(T),np.nan,np.float32)
        for i,t in enumerate(T):
            q=Q.get(symbol(t))
            if g=='fnd': n=Q.get('X'+t+'X'); N[i]=n['regularMarketPrice'] if n and n.get('regularMarketPrice') else np.nan
            if not q or not q.get('regularMarketPrice') or not q.get('regularMarketTime'): continue
            if (dt.datetime.fromtimestamp(q['regularMarketTime'],dt.timezone.utc)-dt.timedelta(hours=4)).date()!=when: continue      # сегодня не торговалась
            o,h,l,c,v,p=[q.get(k) for k in('regularMarketOpen','regularMarketDayHigh','regularMarketDayLow','regularMarketPrice','regularMarketVolume','regularMarketPreviousClose')]; dv,sp=actions(q,when)
            if not p: continue
            pc=float(prevC[g][i]) if prevC is not None and i<len(prevC[g]) else np.nan
            if np.isfinite(pc) and abs(p/pc-1)>.002:                                              # Yahoo уже поправил вчерашнее закрытие (сплит) или данные разошлись
                k=pc/p; W.append((t,'сплит' if min(abs(k-r) for r in(2,3,4,5,8,10,15,20,25,30,50,.5,1/3,.25,.2,.1))<.02*k or sp!=1 else 'вчерашнее закрытие расходится',round(k,4)))
            o,h,l=span(o,h,l,c); Z['O'][i]=np.nan if o is None else o; Z['H'][i],Z['L'][i],Z['C'][i],Z['V'][i]=h,l,c,v or 0; Z['P'][i]=p        # Yahoo уже вычел сегодняшний дивиденд и учёл сплит: проверено 22.12.2026 на 14 бумагах с экс-датой
        X.update({f'{g}_{f}':v for f,v in Z.items()}); X.update({'fnd_N':N} if g=='fnd' else {})
    return X,W
def write(root,when,X,assets,prevC=None):
    root=Path(root); p=root/f'live/{when}.npz'
    if p.exists(): raise FileExistsError(f'{p}: день уже записан и не переписывается')
    n=np.isfinite(X['stk_C']).sum(); m=np.isfinite(prevC['stk']).sum() if prevC is not None else 0
    if m and n<MIN_SHARE*m: raise ValueError(f'мало цен: {n} из {m} — день не записан')
    t=root/f'{when}.tmp.npz'; np.savez_compressed(t,**X); t.rename(p); return int(n)        # черновик лежит рядом с live/, а не внутри: обрывок не мешает читать хранилище
if __name__=='__main__':
    root,snap,d=Path(sys.argv[2]),sys.argv[3],dt.date.fromisoformat(sys.argv[4]); A=json.loads((root/'assets.json').read_text()); from store import Store; S=Store(root,str(d-dt.timedelta(10)),str(d-dt.timedelta(1)),fields={g:('C',) for g in('stk','fnd','prf')},trim=False); pc={g:S.g[g].C[-1] for g in S.g}; R=read(snap); X,W=day(R,A,d,pc); print('записано бумаг',write(root,d,X,A,pc),'замечаний',len(W),W[:12])

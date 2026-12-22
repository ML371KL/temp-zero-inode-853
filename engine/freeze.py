"""Заморозка версии: постоянные правил по данным 2015 — 14.08.2026 (закрытые месяцы не участвуют) → rules.json. Запускается один раз на версию; поменять число здесь — выпустить новую версию.
freeze.py <хранилище>"""
import sys,json,hashlib,datetime as dt; from pathlib import Path; import numpy as np
from store import Store; from ctx import Ctx; from ext import Ext; import rules as ru,measure as ms,strength as sg
A,B='2015-01-01','2026-08-17'
def main(root,out=None):
    S=Store(root); c=Ctx(S); X=Ext(root); i0,i1=S.idx(A),S.idx(B); O={}
    for k in ru.IDS:
        z=ru.FN[k](c,X); t,y,n=z['t'],z['y'],z['n']; h=(t>=i0)&(t<i1); q={}
        if z['s2'] is not None: q['sw'],q['sb']=ms.fit_var(y[h],n[h],z['s2'][h]); w=ms.weight(n,q['sw'],q['sb'])
        else: w=np.ones(len(t))
        a=max(i0,int(t[0])); q.update(sg.calibrate(t,y,w,a,i1)); yrs=(i1-a)/252; g,co=z['g'][a:i1].sum()*1e5/yrs,z['c'][a:i1].sum()*1e5/yrs; q.update(first=str(S.days[a]),usd=round(float(g)),usd_cost=None if not np.isfinite(co) else round(float(co))); O[k]=q
    J=dict(version=ru.VERSION,frozen='2026-12-23',window=[A,'2026-08-14'],filter=dict(HZ=sg.ft.HZ,M0=sg.ft.M0,SD=sg.ft.SD,P0=sg.ft.P0,CL=sg.ft.CL,HL=sg.HL,N0=sg.N0),states=sg.st.T,rules=O); H=Path(__file__).resolve().parent; h=hashlib.sha256()
    for p in sorted(H.glob('*.py'))+sorted((H/'models').glob('*')): h.update(p.name.encode()+p.read_bytes()) if p.name not in('build.py','diary.py','collect.py','yahoo.py') else None
    J['code_sha256']=h.hexdigest(); (out or H/'rules.json').write_text(json.dumps(J,ensure_ascii=False,indent=1)); return J
if __name__=='__main__':
    J=main(sys.argv[1])
    for k,q in J['rules'].items(): be=q['usd_cost']/q['usd'] if q['usd_cost'] is not None and q['usd'] else float('nan'); print(f"{k:8s} опора {q['ref']*1e4:7.1f} ± {q['se']*1e4:5.1f} б.п.; сведений в год {q['info']:.2f}; наблюдений в год {q['per_year']:.0f}; книга до издержек ${q['usd']:,} , издержки ${q['usd_cost']}, окупается при силе {be:.2f}; с {q['first']}")

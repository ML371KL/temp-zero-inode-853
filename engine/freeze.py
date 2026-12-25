"""Заморозка версии: постоянные правил по данным 2015 — 14.08.2026 (закрытые месяцы не участвуют) → rules.json. Запускается один раз на версию; поменять число здесь — выпустить новую версию.
freeze.py <хранилище>"""
import sys,json,hashlib,datetime as dt; from pathlib import Path; import numpy as np
from store import Store; from ctx import Ctx; from ext import Ext; import rules as ru,measure as ms,strength as sg
A,B='2015-01-01','2026-08-17'; SKIP=('build.py','diary.py','collect.py','yahoo.py')
def one(k,z,D,i0,i1):
    """постоянные одного правила: опора и шум меры; книга — ход, издержки и вложенные деньги, $ в год на счёт $100 тыс."""
    t,y,n=z['t'],z['y'],z['n']; h=(t>=i0)&(t<i1); q={}
    if z['s2'] is not None: q['sw'],q['sb']=ms.fit_var(y[h],n[h],z['s2'][h]); w=ms.weight(n,q['sw'],q['sb'])
    else: w=np.ones(len(t))
    a=max(i0,int(t[0])); q.update(sg.calibrate(t,y,w,a,i1)); yrs=(i1-a)/252; f=lambda x: float(x[a:i1].sum()*1e5/yrs); r=lambda x: round(x) if np.isfinite(x) else None; q.update(first=str(D[a]),usd=r(f(z['g'])),usd_cost=r(f(z['c'])),usd_in=r(f(z['q'])))
    if k in ru.OWN: E=z['ev']; t,y,n=ms.own(z['g'],z['q'],ru.OWN[k]); h=(t>=i0)&(t<i1); sw,sb=ms.fit_var(y[h],n[h],ms.day(E['t'],E['x'],E['v'])[3][h]); q['own']=dict(lot=ru.OWN[k],sw=sw,sb=sb,**sg.calibrate(t,y,ms.weight(n,sw,sb),a,i1))      # второй ключ: те же постоянные для самих сделок книги
    if k in ru.LATE and 'loc' in ru.LATE[k]: m=ru.LATE[k]['loc']; q['loc']=dict(usd=r(f(z['g0'])*m[0]),usd_cost=r(f(z['c0'])*m[1]))
    return q
def main(root,out=None):
    S=Store(root); c=Ctx(S); X=Ext(root); i0,i1=S.idx(A),S.idx(B); O={k:one(k,ru.FN[k](c,X),S.days,i0,i1) for k in ru.IDS}
    J=dict(version=ru.VERSION,frozen='2026-12-23',window=[A,'2026-08-14'],filter=dict(HZ=sg.ft.HZ,M0=sg.ft.M0,SD=sg.ft.SD,P0=sg.ft.P0,CL=sg.ft.CL,HL=sg.HL,N0=sg.N0),states=sg.st.T,late=ru.LATE,rules=O,code_sha256=code()); (out or Path(__file__).resolve().parent/'rules.json').write_text(json.dumps(J,ensure_ascii=False,indent=1)); return J
def code():
    """отпечаток кода правил и моделей"""
    H=Path(__file__).resolve().parent; h=hashlib.sha256(); [h.update(p.name.encode()+p.read_bytes()) for p in sorted(H.glob('*.py'))+sorted((H/'models').glob('*')) if p.name not in SKIP]; return h.hexdigest()
if __name__=='__main__':
    J=main(sys.argv[1])
    for k,q in J['rules'].items(): be=q['usd_cost']/q['usd'] if q['usd_cost'] is not None and q['usd'] else float('nan'); print(f"{k:8s} опора {q['ref']*1e4:7.1f} ± {q['se']*1e4:5.1f} б.п.; сведений в год {q['info']:.2f}; наблюдений в год {q['per_year']:.0f}; книга до издержек ${q['usd']:,}, издержки ${q['usd_cost']}, вложено ${q['usd_in']:,}, окупается при силе {be:.2f}; с {q['first']}")

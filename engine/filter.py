"""Фильтр силы: вероятности на сетке уровней. Сила 1 — обычный ход правила (опорный уровень из rules.json).
Между наблюдениями сила стоит на месте, но с частотой HZ в год может скачком стать другой: ноль с вероятностью P0, иначе из N(M0; SD²). Наблюдение: ход/опора = сила + шум с дисперсией v.
Выброс: ход дальше CL шумов от обычного засчитывается как CL шумов — ограниченно, но всегда в свою сторону (в 1.0.0 такой день не влиял вовсе, и крупный убыток не снижал силу). Опора и шум считают выбросы так же (strength.py).
Ничего не забывает по календарю сверх этого: данных нет — вероятности медленно возвращаются к исходным."""
import numpy as np
G=np.round(np.arange(-.75,3.01,.125),3); HZ=.5; M0=.7; SD=.45; P0=.1; CL=2.5
def prior(m0=M0,sd=SD,p0=P0):
    g=np.exp(-.5*((G-m0)/sd)**2); g=g/g.sum()*(1-p0); g[np.abs(G)<1e-9]+=p0; return g
PR=prior()
def trim(z,s,cl=CL):
    """ход, урезанный до обычного (1) ± cl шумов"""
    return np.minimum(np.maximum(z,1-cl*s),1+cl*s)
def step(p,dt,z=None,v=None,hz=HZ,pr=PR):
    """один шаг: прошло dt лет, пришло наблюдение z (в долях опоры) с дисперсией v"""
    h=1-np.exp(-hz*dt); p=(1-h)*p+h*pr
    if z is not None and np.isfinite(z) and v>0: e=(trim(z,v**.5)-G)/v**.5; w=np.exp(-.5*(e*e-(e*e).min())); p=p*w; p=p/p.sum()
    return p
def run(t,z,v,days,hz=HZ,pr=PR,p0=None):
    """прогон по всем наблюдениям: t — номера дней, days — дни (datetime64). Возвращает матрицу вероятностей после каждого наблюдения"""
    p=(pr if p0 is None else p0).copy(); o=np.empty((len(t),len(G))); d=days[t].astype('datetime64[D]').astype(int); last=d[0] if len(t) else 0
    for i in range(len(t)): p=step(p,(d[i]-last)/365.25,z[i],v[i],hz,pr); last=d[i]; o[i]=p
    return o
def stats(P,cut=0.,be=None):
    """среднее, 10-й и 90-й процентили, вероятность «силы нет» (≤ cut), вероятность окупаемости (≥ be)"""
    P=np.atleast_2d(P); c=np.cumsum(P,1); q=lambda a: np.array([np.interp(a,np.r_[0,c[i]],np.r_[G[0]-.125/2,G+.125/2]) for i in range(len(P))]); r=dict(m=P@G,lo=q(.1),hi=q(.9),dead=P[:,G<=cut+1e-9].sum(1)); r['pay']=P[:,G>=be-1e-9].sum(1) if be is not None else np.full(len(P),np.nan); return r

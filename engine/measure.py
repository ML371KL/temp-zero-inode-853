"""Мера силы: наблюдения (день или событие), ход в долях на вложенный доллар до издержек и вес наблюдения.
Для правил с многими бумагами в день: ход каждой сделки обрезан на ±4 ско бумаги за срок сделки, внутри дня среднее, вес дня 1/(σб² + σв²/n) — день с сотней сделок не весит как сто дней."""
import numpy as np
CLIP=4.
def day(t,x,v,clip=CLIP,hold=1):
    """средний ход дня: (дни, среднее, число сделок). hold — дней в сделке: у десятидневной сделки разброс в √10 раз шире дневного, и граница обрезки тоже (в 1.0.0 была дневная и срезала каждую шестую сделку S-1/A)"""
    v=np.where(np.isfinite(v)&(v>0),v,.05)*hold**.5; y=np.clip(x,-clip*v,clip*v); u,i=np.unique(t,return_inverse=True); n=np.bincount(i); m=np.bincount(i,y)/n; return u,m,n,(np.bincount(i,(y-m[i])**2)/np.maximum(n-1,1))
def fit_var(m,n,s2,minn=3):
    """дисперсия сделки внутри дня и дисперсия общего хода дня (метод моментов)"""
    h=n>minn; sw=float(np.median(s2[h])) if h.sum()>30 else float(np.var(m)); return sw,float(max(np.var(m)-sw*np.mean(1/n),0))
def own(g,q,lot):
    """сделки книги сами по себе — из её денег по дням: (день, средний ход, число сделок). g — ход до издержек, q — вложено, lot — доля счёта на одну сделку"""
    t=np.flatnonzero(q>0); return t,g[t]/q[t],np.maximum(np.rint(q[t]/lot),1)
def weight(n,sw,sb): return 1/(sb+sw/np.maximum(n,1))

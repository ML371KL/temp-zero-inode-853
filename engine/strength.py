"""От наблюдений к силе и состоянию. Вход: дни, ход, вес наблюдений и замороженные постоянные правила (опора ref, дисперсия s2, поправка на рынок уже внесена в ход).
Шум каждого наблюдения берётся по прошлым остаткам (полураспад 20 наблюдений): в бурные месяцы фильтр доверяет данным меньше.
Выброс везде считается одинаково: в фильтре, в опоре и в шуме ход урезан до CL шумов дня (filter.trim)."""
import numpy as np, filter as ft, states as st
HL,N0,LO,HI=20,10,.3,6.
def noise(y,w,ref,s2,hl=HL,n0=N0,cl=ft.CL):
    """дисперсия каждого наблюдения в единицах хода, известная до него"""
    l=.5**(1/hl); a=b=0.; o=np.empty(len(y))
    for i in range(len(y)): k=min(max((a+n0)/(b+n0),LO),HI); o[i]=s2/w[i]*k; r=min(w[i]*(y[i]-ref)**2/s2,cl*cl); a=l*a+r; b=l*b+1
    return o
def calibrate(t,y,w,i0,i1,cl=ft.CL):
    """замороженные постоянные: s2 и ref по наблюдениям с i0 до i1. ref — среднее с весом 1/шум от урезанных ходов, s2 — средний квадрат урезанного остатка: ровно то, что видит фильтр. Решается подстановкой.
    ref0 — то же среднее без урезания: «обычное» для последних месяцев самих по себе (alone)"""
    g=(t>=i0)&(t<i1); t,y,w=t[g],y[g],w[g]; ref=(w*y).sum()/w.sum(); s2=(w*(y-ref)**2).mean()
    for _ in range(60):
        r0=ref; u=w*(y-ref)**2
        for _ in range(25): s2=s2*np.minimum(u/s2,cl*cl).mean()
        v=noise(y,w,ref,s2,cl=cl); x=ref*ft.trim(y/ref,v**.5/abs(ref),cl); ref=(x/v).sum()/(1/v).sum()
        if abs(ref-r0)<1e-10: break
    yrs=(i1-max(t[0],i0))/252; return dict(ref=float(ref),ref0=float((y/v).sum()/(1/v).sum()),s2=float(s2),info=float(abs(ref)*((1/v).sum()/yrs)**.5),se=float((1/v).sum()**-.5),n=int(len(y)),per_year=float(len(y)/yrs))
def weeks(days):
    """номера последних торговых дней каждой недели; последний день ряда — тоже, если это конец недели или последний доступный день"""
    d=days.astype('datetime64[D]').astype(int); w=(d+3)//7; e=np.flatnonzero(np.r_[w[1:]!=w[:-1],True]); return e
def alone(y,v,ref0):
    """наблюдения сами по себе — без памяти фильтра и без урезания: (среднее, 10-й, 90-й процентили) в долях обычного. Разброс — больший из ожидаемого по шуму и того, что видно по самим наблюдениям"""
    q=1/v; m=(q*y).sum()/q.sum(); e=1.2816*max(q.sum()**-.5,((q*(y-m))**2).sum()**.5/q.sum()); return float(m/ref0),float((m-e)/ref0),float((m+e)/ref0)
def run(t,y,w,K,days,i0,be=None,T=None,own=None):
    """недельные ряды силы и состояния с дня i0 до конца. K — постоянные правила. Строка: день, сила, 10 %, 90 %, P(нет), P(≤ половины), P(окупается), точность за 24 месяца, слово.
    own — P(нет) у самих сделок книги на конец недели {день: число}: слово судит по большей из двух, поэтому не бывает лучше, чем у сделок, которыми торгуют"""
    T=len(days) if T is None else T; g=(t>=i0)&(t<T); t,y,w=t[g],y[g],w[g]; v=noise(y,w,K['ref'],K['s2'])/K['ref']**2; z=y/K['ref']; W=weeks(days[:T]); W=W[W>=i0]; d=days.astype('datetime64[D]').astype(int); p=ft.PR.copy(); last=d[i0]; s=st.new(); R=[]; j=0; J=[]
    for e in W:
        while j<len(t) and t[j]<=e: p=ft.step(p,(d[t[j]]-last)/365.25,z[j],v[j]); last=d[t[j]]; J.append((d[t[j]],1/v[j])); j+=1
        q=ft.step(p,(d[e]-last)/365.25); a=ft.stats(q,be=be); jj=sum(x for u,x in J if u>d[e]-730); h=float(q[ft.G<=.5+1e-9].sum()); d0=max(float(a['dead'][0]),(own or {}).get(int(e),0.)); s=st.step(s,d0,h,jj); R.append((int(e),float(a['m'][0]),float(a['lo'][0]),float(a['hi'][0]),d0,h,float(a['pay'][0]),jj,s['st']))
    return R,p,(z,v,t)

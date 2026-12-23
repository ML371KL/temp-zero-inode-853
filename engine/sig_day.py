"""Правила внутри дня (открытие → закрытие) на дневных ценах: соседи, утро после отчёта, запрет шорта, откат разрывов в дни паники."""
import numpy as np
from ctx import *
def near(c,t0=250,gm=.02,zm=1.5,lo=1e7,min_corr=.3):
    """«Соседи», мера силы: все отставшие соседи всех заметных скачков, 70 бумаг в день. Источник: ночь против IWM не меньше gm и zm своих ско. Сосед: та же отрасль, своя ночь меньше 1,5 ско, связь остатков к IWM за 120 дней ≥ min_corr.
    Ждём, что сосед доберёт «связь × ночь источника в ско × своя ско»; событие — недобрал больше одной ско. Ход — день против IWM по стороне ожидания. Денег здесь нет: торгует peers"""
    E=Ev(); R,ON,OC,A,V,C=c.R,c.ON,c.OC,c.ADV,c.VOL,c.k.C
    for t in range(max(t0,130),c.T):
        a,v,g,y,p=[np.asarray(z,float) for z in(A[t-1],V[t-1],ON[t]-c.ion[t],OC[t]-c.ioc[t],C[t-1])]; ok=np.isfinite(g)&np.isfinite(v)&(a>=lo)&(p>=5)&~c.badind&(v>.004); s=np.flatnonzero(ok&(np.abs(g)>=gm)&(np.abs(g)>=zm*v)&(np.abs(g)<.6))
        if not len(s): continue
        U=np.flatnonzero(ok&np.isfinite(y)&(np.abs(g)<1.5*v)); iu=c.ind[U]; mk=np.clip(c.icc[t-120:t],-.1,.1); mk=mk-mk.mean(); mm=mk@mk; B=[]
        for q in np.unique(c.ind[s]):
            js=s[c.ind[s]==q]; n=U[iu==q]
            if not len(n): continue
            j=np.r_[js,n]; X=np.clip(np.nan_to_num(R[t-120:t][:,j].astype(float)),-.2,.2); X-=X.mean(0); X-=np.outer(mk,(mk@X)/mm); X/=np.sqrt((X**2).sum(0))+1e-9; K=X[:,:len(js)].T@X[:,len(js):]; z=K*(g[js]/v[js])[:,None]; b=np.abs(z).argmax(0); i=np.arange(len(n)); B.append(np.c_[n,K[b,i],z[b,i]*v[n]-g[n],z[b,i]])
        if not B: continue
        B=np.vstack(B); n=B[:,0].astype(int); rs=B[:,2]; w=(B[:,1]>=min_corr)&(np.abs(rs)>v[n])&(np.sign(rs)==np.sign(B[:,3])); n,rs=n[w],rs[w]
        if len(n): sd=np.sign(rs); E.add(t,t,n,sd,sd*np.clip(y[n],-.4,.4),np.abs(rs),v=v[n])
    return E.done()
W1=252      # C1: за сколько дней считается связь бумаг
def excess(c,t,X):
    """ход дня t сверх среднего по бумагам той же волатильности (10 ступеней) и того же оборота (3): по строке на каждую матрицу из X"""
    a,p,v=[np.asarray(z[t-1],np.float32) for z in(c.ADV,c.k.C,c.VOL)]; q=np.flatnonzero((a>=1e6)&(p>=2)&np.isfinite(v)); o=np.full((len(X),c.N),np.nan,np.float32)
    if len(q)<200: return o
    rk=lambda z,k: np.argsort(np.argsort(z,kind='stable'),kind='stable')*k//len(z); u=rk(v[q],10)*3+rk(a[q],3)
    for i,x in enumerate(X): r=np.asarray(x[t],float)[q]; g=np.isfinite(r); z=np.clip(r[g],-.5,.5); n=np.bincount(u[g],minlength=30); b=np.bincount(u[g],z,30)/np.maximum(n,1); o[i,q]=r-np.where(n>=8,b,z.mean() if len(z) else 0.)[u]
    return o
def peers(c,t0=W1,top=10,size=5000.):
    """«Соседи», книга: простое правило C1 (search2/agents/earnings/rule_C1.py), ровно оно и пойдёт в дело. Ночь и день каждой бумаги — сверх среднего по бумагам той же волатильности и оборота.
    Источник: ночь больше 3 % и 1,5 ско, оборот от $30 млн, первые 150 по обороту. Приёмник — любая другая бумага с оборотом от $50 млн и ценой от $5, у которой «связь за 252 дня (от 0,15) × ночь источника в ско» больше 1,5; из нескольких источников берётся сильнейший.
    До top бумаг в день с наибольшим ожидаемым ходом, по $5 тыс., открытие → закрытие, остаток против SPY. Издержки — его же: комиссия, удар аукционов (NYSE 8, прочие 20, закрытие 2 б.п. при 0,02 % оборота) и 1 б.п. от остатка."""
    E=Ev(); H=np.zeros((W1,c.N),np.float32); spy=np.nan_to_num(c.spy['oc']); far=~np.isin(c.k.A['ex'],('NYSE','NYSEMKT','NYSEARCA')); cut=lambda z: np.nan_to_num(np.clip(z,-.15,.15))
    for t in range(max(t0-W1,1),c.T):
        g,d=excess(c,t,(c.ON,c.OC))
        if t>=t0:
            a,p,v=[np.asarray(z[t-1],np.float32) for z in(c.ADV,c.k.C,c.VOL)]; L=np.flatnonzero((a>=2e7)&(p>=5)&np.isfinite(v)&np.isfinite(g)); z=g[L]/np.maximum(v[L],.008); s=L[(np.abs(z)>1.5)&(np.abs(g[L])>.03)&(np.abs(g[L])<.5)&(a[L]>=3e7)]
            if len(L)>=300 and len(s):
                s=s[np.argsort(-a[s],kind='stable')[:150]]; J=np.searchsorted(L,s); i=np.arange(len(L)); X=H[(np.arange(W1)+t)%W1][:,L]; X=X-X.mean(0); e=X.std(0)+1e-6; K=X[:,J].T@X/W1/(e[J][:,None]*e); K[np.arange(len(J)),J]=0; S=np.where(K>.15,K,0)*np.clip(g[s]/np.maximum(v[s],.008),-6,6)[:,None]; x=S[np.abs(S).argmax(0),i]; x[J]=0; n=np.flatnonzero((np.abs(x)>1.5)&(a[L]>=5e7)); n=n[np.argsort(-np.abs(x[n]),kind='stable')[:top]]; x,n=x[n],L[n]; y=c.OC[t,n].astype(float); k=np.isfinite(y); n=n[k]; x,y,A,P=[np.asarray(z,float) for z in(x[k],y[k],a[n],p[n])]
                if len(n): sd=np.sign(x); q=np.minimum(size,.001*A); E.add(t,t,n,sd,sd*(y-spy[t]),np.abs(x)*v[n],2*(.0054/P+.3e-4)+auction(q,A,far[n])+abs(sd@q)/q.sum()*1e-4,q,v[n])
        H[t%W1]=cut(g)+cut(d)
    return E.done()
def ssr(c,t0=150,lo=-.15,hi=-.10):
    """«Запрет шорта». Вчера бумага внутри дня падала на 10–15 % от прошлого закрытия (биржа включила запрет шорта по биду до конца сегодняшнего дня), сегодня открылась хотя бы на 1 % выше: шорт от открытия до закрытия против IWM."""
    E=Ev(); k=c.k
    for t in range(t0,c.T):
        with np.errstate(all='ignore'): d=k.L[t-1]/k.P[t-1]-1; g=c.ON[t]
        a=c.ADV[t-1]; p=k.C[t-1]; u=np.flatnonzero((a>=1e7)&(p>=5)&(g>=.01)&(g<=.3)&(d<=hi)&(d>lo)&np.isfinite(c.OC[t])&(c.VOL[t-2]<=.08)&~((np.abs(g)>.12)&(np.abs(c.R[t])<.2*np.abs(g))))
        if not len(u): continue
        a,p=a[u].astype(float),p[u].astype(float); q=np.minimum(6000.,np.minimum(150000/len(u),.001*a)); E.add(t,t,u,-1,-(np.clip(c.OC[t,u],-.6,1)-c.ioc[t]),0.,fee(p,q)+auction(q,a,c.nas[u]),q,c.VOL[t-2,u])
    return E.done()
def gaps(c,vix,t0=300,calm=False):
    """«Откат разрывов в дни паники». День платный, если вчера VIX не ниже 25 или на 1,5 ско выше своего года. Разрыв вниз ≥ 2 (в долях 0,7 ско бумаги, против IWM) — купить на открытии, вверх — шорт; выход на закрытии."""
    E=Ev(); v0=np.r_[np.nan,vix[:-1]]; m,s=rmean(vix,252,200),rsd(vix,252,200); z=np.r_[np.nan,((vix-m)/s)[:-1]]; pay=(v0>=25)|(z>=1.5); k=c.k
    for t in range(t0,c.T):
        if pay[t]==calm or not np.isfinite(c.iw['on'][t]): continue
        a,p,v,g,y=[np.asarray(x,float) for x in(c.ADV[t-1],k.C[t-1],c.VOL[t-1],c.ON[t]-c.ion[t],c.OC[t])]
        with np.errstate(all='ignore'): w=g/(.7*v); d=k.L[t-1]/k.P[t-1]-1<=-.1
        u=np.flatnonzero((a>=2e7)&(p>=5)&(v>.004)&(np.abs(w)>=2)&(np.abs(g)<=.15)&np.isfinite(y)&((w<0)|((p>=10)&(v<=.1)&~d))&~((np.abs(c.ON[t])>.12)&(np.abs(c.R[t])<.2*np.abs(c.ON[t]))))
        if not len(u): continue
        sd=-np.sign(w[u]); q=np.minimum(3000.,.0006*a[u]); bk=np.zeros(len(u))
        for h in(1,-1): i=np.flatnonzero(sd==h); bk[i[np.argsort(-np.abs(w[u[i]]))[:30]]]=1
        E.add(t,t,u,sd,sd*(np.clip(y[u],-.5,.5)-c.ioc[t]),.0,fee(p[u],q)+auction(q,a[u],c.nas[u]),q*bk,v[u])
    return E.done()

"""Правила внутри дня (открытие → закрытие) на дневных ценах: соседи, утро после отчёта, запрет шорта, откат разрывов в дни паники."""
import numpy as np
from ctx import *
def peers(c,t0=250,wide=1.,min_corr=.3,full=False,sane=True,gm=.05,zm=2.5,lo=2e7):
    """«Соседи». Источник: ночь против IWM не меньше gm и zm своих ско (книга — 5 % и 2,5; мера силы — 2 % и 1,5: сведений в год в полтора раза больше, research/r33). Сосед: та же отрасль, своя ночь меньше 1,5 ско, связь остатков к IWM за 120 дней ≥ min_corr.
    Ждём, что сосед доберёт «связь × ночь источника в ско × своя ско»; событие — недобрал больше wide ско. Ход — день против IWM по стороне ожидания. Книга: 20 с наибольшим недобором, $5 тыс., не больше 0,1 % оборота.
    full=True — все пары без порогов связи и недобора (для поиска лучшей меры)."""
    E=Ev(); R,ON,OC,A,V,C=c.R,c.ON,c.OC,c.ADV,c.VOL,c.k.C
    for t in range(max(t0,130),c.T):
        a,v,g,y,p=[np.asarray(z,float) for z in(A[t-1],V[t-1],ON[t]-c.ion[t],OC[t]-c.ioc[t],C[t-1])]; ok=np.isfinite(g)&np.isfinite(v)&(a>=lo)&(p>=5)&~c.badind&(v>.004)
        if sane: ok&=~((np.abs(ON[t])>.12)&(np.abs(R[t])<.2*np.abs(ON[t])))
        s=np.flatnonzero(ok&(np.abs(g)>=gm)&(np.abs(g)>=zm*v)&(np.abs(g)<.6))
        if not len(s): continue
        U=np.flatnonzero(ok&np.isfinite(y)&(np.abs(g)<1.5*v)); iu=c.ind[U]; mk=np.clip(c.icc[t-120:t],-.1,.1); mk=mk-mk.mean(); mm=mk@mk; B=[]
        for q in np.unique(c.ind[s]):
            js=s[c.ind[s]==q]; n=U[iu==q]
            if not len(n): continue
            j=np.r_[js,n]; X=np.clip(np.nan_to_num(R[t-120:t][:,j].astype(float)),-.2,.2); X-=X.mean(0); X-=np.outer(mk,(mk@X)/mm); X/=np.sqrt((X**2).sum(0))+1e-9; K=X[:,:len(js)].T@X[:,len(js):]; z=K*(g[js]/v[js])[:,None]; b=np.abs(z).argmax(0); i=np.arange(len(n)); B.append(np.c_[n,K[b,i],z[b,i]*v[n]-g[n],z[b,i]*v[n],js[b]])
        if not B: continue
        B=np.vstack(B); n=B[:,0].astype(int); k=B[:,1]; rs=B[:,2]; w=(k>=min_corr)&(np.abs(rs)>wide*v[n])&(np.sign(rs)==np.sign(B[:,3])) if not full else np.ones(len(n),bool); n,k,rs,sr=n[w],k[w],rs[w],B[w,4]
        if not len(n): continue
        sd=np.sign(rs); q=np.minimum(5000,.001*a[n]); co=fee(p[n],q)+auction(q,a[n],c.nas[n]); o=np.argsort(-np.abs(rs)/v[n]); bk=np.zeros(len(n)); bk[o[:20]]=1; E.add(t,t,n,sd,sd*np.clip(y[n],-.4,.4),np.abs(rs),co,q*bk,v[n])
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

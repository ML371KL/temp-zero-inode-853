"""Правила по событиям: разворот после дней потоков, шорт после S-1/A, акции перед крупной выплатой, утро после отчёта, ловушки первого часа, вечер биткоин-фонда."""
import numpy as np
from ctx import *
def third_friday(y,m):
    d=np.datetime64(f'{y}-{m:02d}-01'); w=(int(d.astype(int))+3)%7; return d+np.timedelta64((4-w)%7+14,'D')
def flow(c,K=20,lo=2e7,cap=5e4,hold=5):
    """«Разворот после дней потоков»: последний день месяца и квартальная пятница. На следующем открытии купить 20 акций, закрывшихся у самого низа дня, продать в шорт 20 у самого верха; выход на закрытии пятого дня. Одно наблюдение — одно событие (доход пары сторон, на $100 одной стороны)."""
    k=c.k; F=set(np.flatnonzero(c.last).tolist())
    for y in np.unique(c.Y):
        for m in(3,6,9,12):
            d=third_friday(y,m); i=c.S.idx(d)
            if i<c.T: F.add(i if c.D[i]==d else i-1)
    com=np.array(['Common' in x for x in k.A['cat']]); R=[]
    for i in sorted(F):
        if i<130 or i+hold>=c.T: continue
        a,C,h,l,v=[np.asarray(z,float) for z in(c.ADV[i-1],k.C[i],k.H[i],k.L[i],c.VOL[i])]; u=np.flatnonzero(com&(a>=lo)&(C>=5)&(h>l)&(v>.004)&np.isfinite(c.OC[i+1]))
        if len(u)<200: continue
        x=(C[u]-l[u])/(h[u]-l[u]); o=np.lexsort((-a[u],x)); s=[u[o[:K]],u[o[-K:]]]; g=n=0.
        for sd,z in zip((1,-1),s):
            w=1/np.clip(v[z],.008,.08); w/=w.sum(); r=(1+np.clip(np.nan_to_num(c.OC[i+1,z].astype(float)),-.9,3))*np.prod(1+np.clip(np.nan_to_num(c.R[i+2:i+hold+1,z].astype(float)),-.9,3),0)-1; q=cap*w; ct=fee(C[z],q)+auction(q,a[z],c.nas[z]); g+=sd*(w@r); n+=sd*(w@r)-w@ct-(sd<0)*.02*hold/252
        R.append((i,i+hold,g,n*cap/1e5,2*K))
    return np.array(R)
def s1a(c,forms,hold=10,vmin=.06,amin=3e5,borrow=1.):
    """«Шорт после S-1/A»: торгуемая бумага с волатильностью от 6 % в день подала поправку к размещению. Шорт на закрытии следующего дня, 10 дней, выход раньше при убытке 40 %. Ход против IWM; издержки — полный спред и заём 100 % в год."""
    E=Ev(); k=c.k; last={}
    for d,t_ in sorted({(d,t) for t,d in forms}):
        s=k.ix.get(t_); t=c.S.idx(d); a=t+1
        if s is None or t<130 or a+hold>=c.T or a-last.get(s,-99)<hold: continue
        v,A,p=float(c.VOL[t-1,s]),float(c.ADV[t-1,s]),float(k.C[a,s])
        if not(v>=vmin and A>=amin and p>0): continue
        r=np.clip(np.nan_to_num(c.R[a+1:a+hold+1,s].astype(float)),-.95,5); path=np.cumprod(1+r); h=np.flatnonzero(path>=1.4); e=int(h[0]) if len(h) else hold-1; w=np.cumprod(1+c.icc[a+1:a+hold+1]); last[s]=a; sp=max(18e-4*(15e6/A)**.42*min(max(v/.025,.5),4)**.7,.01/p); E.add(a,a+hold,np.array([s]),-1,-(path[-1]-w[-1]),0.,sp+.007/p+borrow*(e+1)/252,min(2500,.03*A),v); E.b[-1]=np.c_[E.b[-1],-(path[e]-w[e])]
    z=np.vstack(E.b) if E.b else np.zeros((0,10)); o={n:(z[:,i].astype(int) if n in('t0','t','a','sd') else z[:,i]) for i,n in enumerate(E.C)}; o['xb']=z[:,9]; return o       # xb — ход с учётом выхода по стопу: он и идёт в книгу
def exdiv(c,divs,days=6):
    """«Перед крупной выплатой»: за шесть дней до экс-даты выплаты 5–60 % цены купить на закрытии, продать на закрытии накануне экс-даты. Ход против IWM."""
    E=Ev(); k=c.k
    for t_,d,fr in divs:
        s=k.ix.get(t_); t=c.S.idx(d)
        if s is None or t<=140 or t>=c.T or not .05<=fr<.6: continue
        i,j=t-days,t-1; A,p,v=float(c.ADV[i-1,s]),float(k.C[i-1,s]),float(c.VOL[i-1,s])
        if not(A>=3e5 and p>=2 and v>0 and np.isfinite(k.C[i,s])): continue
        r=np.prod(1+np.clip(np.nan_to_num(c.R[i+1:j+1,s].astype(float)),-.9,3))-1; w=np.prod(1+c.icc[i+1:j+1])-1; q=min(max(8000*.03/max(v,.012),500),15000,.02*A); sp=max(18e-4*(15e6/A)**.42*min(max(v/.025,.5),4)**.7,.01/p); E.add(i,j,np.array([s]),1,r-w,0.,sp+.007/p+1e-4,q,v)
    return E.done()
def report(c,earn,win=250,hi=.8,lo=.2):
    """«Утро после отчёта». Отчёт вышел после закрытия; средняя ночь четырёх прошлых отчётов этой бумаги (против IWM, в её ско): верхние 20 % среди отчётов последних 250 дней — шорт с открытия до закрытия, нижние 20 % — покупка. Ход против IWM.
    earn: (бумага, день реакции, была ли ночь перед днём реакции (1) или реакция в тот же день (0))."""
    E=Ev(); k=c.k; P=[]; H={}
    for d,t_,h in sorted((d,t,h) for t,d,h in earn):
        s=k.ix.get(t_); t=c.S.idx(d)
        if s is None or t<70 or t>=c.T or c.D[t]!=np.datetime64(d): continue
        P.append((t,s,h))
    Q=[]
    for t,s,h in P:
        z=H.setdefault(s,[]); v=float(c.VOL[t-2,s]); n=(float(c.ON[t,s])-c.ion[t])/v if v>0 else np.nan
        if len(z)>=4 and np.mean([x[0] for x in z[-6:]])>=.6:
            p=[x[1] for x in z[-4:]]
            if np.isfinite(p).all(): Q.append((t,s,np.mean(np.clip(p,-8,8)),v))
        z.append((h==1,n))
    if not Q: return E.done()
    Q=np.array(Q); T,S_=Q[:,0].astype(int),Q[:,1].astype(int); a=c.ADV[T-1,S_].astype(float); p=k.C[T-1,S_].astype(float); y=c.OC[T,S_].astype(float)-c.ioc[T]; ok=(a>=1e7)&(p>=5)&np.isfinite(y)
    for d in np.unique(T[ok]):
        i,j=np.searchsorted(T,d-win),np.searchsorted(T,d); w=Q[i:j,2][ok[i:j]]
        if len(w)<100: continue
        n=np.flatnonzero(ok&(T==d)); r=np.array([(w<q).mean() for q in Q[n,2]]); sd=np.where(r>=hi,-1,np.where(r<=lo,1,0)); g=sd!=0; n,sd=n[g],sd[g]
        if len(n): q=np.minimum(1e4,.001*a[n]); q*=min(1,1e5/q.sum()); E.add(d,d,S_[n],sd,sd*np.clip(y[n],-.4,.4),0.,fee(p[n],q)+auction(q,a[n],c.nas[S_[n]])+1e-4,q,Q[n,3])
    return E.done()
def traps(c,hour,z=2.):
    """«Ловушки в малых акциях»: лимит на две свои ско ниже вчерашнего закрытия, первый час, исполнение только насквозь; продажа на закрытии. Оборот $0,3–15 млн. Ход против IWM от открытия до закрытия; q — $3 тыс. на бумагу, первые 20 по близости открытия к лимиту."""
    E=Ev(); k=c.k; J=np.array([k.ix.get(t,-1) for t in hour['ticker']]); T=np.searchsorted(c.D,hour['date']); g=(J>=0)&(T<c.T)&(T>70); g[g]&=c.D[T[g]]==hour['date'][g]; J,T=J[g],T[g]; o,l1,c1,v1=[hour[x][g] for x in('o','l1','c1','v1')]
    pc,C,L,A,V=[np.asarray(x,float) for x in(k.P[T,J],k.C[T,J],k.L[T,J],c.ADV[T-1,J],c.VOL[T-1,J])]; a=C/np.where(hour['hc'][g]>0,hour['hc'][g],np.nan) if 'hc' in hour else 1.
    with np.errstate(all='ignore'): sp=np.maximum(18e-4*(15e6/np.maximum(A,1e5))**.42*np.clip(V/.025,.5,4)**.7,.01/np.maximum(pc,1)); lim=pc*(1-z*V); th=lim*(1-.001-sp/2); ok=(A>=3e5)&(A<1.5e7)&(pc>=5)&(V>.004)&(V<.06)&np.isfinite(C)&(np.abs(o/pc-1)<.3)&(o>lim)&(v1>=6e4)&(l1<=th)&(L<=th*1.001)
    for t in np.unique(T[ok]):
        i=np.flatnonzero(ok&(T==t)); near=o[i]/lim[i]; b=np.zeros(len(i)); b[np.argsort(near)[:20]]=1; ct=.007/pc[i]+.5e-4+5e-4*np.sqrt(3000/np.maximum(A[i],1e5)/2e-4)+sp[i]/2; E.add(t,t,J[i],1,C[i]/lim[i]-1-c.ioc[t],0.,ct,3000*b,V[i])
    return E.done()
def evening(c,eve,t='IBIT',win=42,k=.25,cost=6.2e-4):
    """«Вечер биткоин-фонда»: фонд закрылся ниже своего открытия больше чем на четверть дневного разброса — купить сразу после 16:00, продать в 18:00."""
    g=eve['ticker']==t; d,o,cl,e0,x=[eve[n][g] for n in('date','o','c','e0','x18')]; s=cl/o-1; sg=np.r_[np.nan,rsd(s,win,win)[:-1]]; w=np.flatnonzero(s<-k*sg); T=np.searchsorted(c.D,d); w=w[(T[w]<c.T)]; w=w[c.D[T[w]]==d[w]]; r=x[w]/e0[w]-1; return np.c_[T[w],T[w],r,r-cost,np.ones(len(w))]

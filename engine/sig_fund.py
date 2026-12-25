"""Правила на фондах и по календарю: дешёвые закрытые фонды против дорогих, стык месяцев, перебалансировка, казначейские в конце месяца, ночи перед новостями, возврат фондов, префы в конце месяца, фьючерс VIX, опционы через выходные."""
import numpy as np,json
from ctx import *
MUNI=('muni','tax-','tax ','california','new york','penns','new jersey','ohio','michigan')
def cef(c,t0=260,top=20,hold=.4,cost=17e-4,fee3=.03,part=.2):
    """«Дешёвые закрытые фонды против дорогих». Скидка к стоимости активов (вчерашняя цена и вчерашний NAV) против своей средней за год плюс четверть самой скидки; сравнение внутри муниципальных и внутри прочих.
    Широкий срез: каждый день самые дешёвые 20 % минус самые дорогие 20 %, доход следующего дня, на $100 одной стороны пары. Книга: по 20 бумаг с удержанием, $50 тыс. на сторону, 17 б.п. на сделку, заём 3 % в год."""
    f=c.f; j=np.array([i for i,k in enumerate(f.A['kind']) if k=='cef']); n=len(j); mu=np.array([any(z in f.A['name'][i].lower() for z in MUNI) for i in j]); C,V,P,N=[np.asarray(x[:,j],float) for x in(f.C,f.V,f.P,f.N)]
    with np.errstate(all='ignore'):
        r=C/P-1; r[np.abs(r)>.3]=np.nan; adv=np.asarray(rmed(C*V),float); adv=np.vstack([adv[:1]*np.nan,adv[:-1]]); d=np.vstack([C[:1]*np.nan,(C/N-1)[:-1]]); d[np.abs(d)>.6]=np.nan
    g=np.isfinite(d); s=np.cumsum(np.where(g,d,0),0); k=np.cumsum(g,0); m=np.full_like(d,np.nan); m[252:]=(s[252:]-s[:-252])/np.maximum(k[252:]-k[:-252],1); m[252:][(k[252:]-k[:-252])<150]=np.nan; sc=(d-m)+.25*d; ok=np.isfinite(sc)&(adv>=3e5)&(P>3)&np.isfinite(C); x=np.full(c.T,np.nan); cnt=np.zeros(c.T); pos=np.zeros(n); pg=np.zeros(c.T); pc=np.zeros(c.T); pq=np.zeros(c.T); LS=[]
    for t in range(t0,c.T-1):
        rk=np.full(n,np.nan)
        for h in(mu,~mu):
            i=np.flatnonzero(ok[t]&h)
            if len(i)>=10: rk[i]=(np.argsort(np.argsort(sc[t,i]))+.5)/len(i)
        y=r[t+1]; a,b=(rk<part)&np.isfinite(y),(rk>1-part)&np.isfinite(y)
        if a.sum()>=5 and b.sum()>=5: x[t+1]=y[a].mean()-y[b].mean(); cnt[t+1]=a.sum()+b.sum()
        kL,kS=(pos>0)&(rk<hold),(pos<0)&(rk>1-hold); o=np.argsort(np.where(np.isfinite(rk),rk,9)); ad=[i for i in o if rk[i]<.12 and not kL[i]][:max(top-int(kL.sum()),0)]; o2=np.argsort(-np.where(np.isfinite(rk),rk,-9)); a2=[i for i in o2 if rk[i]>.88 and not kS[i]][:max(top-int(kS.sum()),0)]; new=np.zeros(n); new[kL]=1; new[ad]=1; new[kS]=-1; new[a2]=-1; ch=np.abs(new-pos).sum()/top; pos=new; y=np.nan_to_num(y); pg[t+1]=.5*((y[pos>0].sum()-y[pos<0].sum())/top); pc[t+1]+=.5*fee3/252; pc[t]+=.5*ch*cost; pq[t]=.25*ch
        if t==c.T-2: LS=[[f.t[j[i]] for i in np.flatnonzero(pos>0)],[f.t[j[i]] for i in np.flatnonzero(pos<0)]]
    return dict(x=x,n=cnt,pg=pg,pc=pc,pq=pq,now=LS)       # pq — новые позиции дня, доля счёта (половина оборота)
def month_windows(c,a,b,full=True):
    """пары (вход, выход) вокруг последнего торгового дня месяца: закрытие дня e+a → закрытие дня e+b"""
    return [(e+a,e+b) for e in np.flatnonzero(c.last) if e+a>=1 and e+b<c.T]
def cumret(f,t,i,j):
    r=f.one(t)['cc'][i+1:j+1]; return np.prod(1+np.nan_to_num(r))-1 if np.isfinite(f.one(t)['C'][i]) and np.isfinite(f.one(t)['C'][j]) else np.nan
def turn(c,cost=12e-4,F=('PCEF','YYY','XMPT','FCEF','CEFS')):
    """«Стык месяцев»: фонды закрытых фондов поровну, закрытие за два дня до последнего дня месяца → закрытие первого дня. Ход за вычетом 0,35 SPY и 0,35 HYG."""
    f=c.f; R=[]
    for i,j in month_windows(c,-2,1):
        r=[z for z in(cumret(f,t,i,j) for t in F) if np.isfinite(z)]; h=cumret(f,'HYG',i,j)
        if r: q=np.mean(r); R.append((i,j,q-.35*cumret(f,'SPY',i,j)-.35*np.nan_to_num(h),q-cost,len(r)))
    return np.array(R)
def rf(c,s):
    """ставка векселя на день, доля"""
    d,v=s['DGS3MO_d'],s['DGS3MO']; i=np.searchsorted(d,c.D.astype('datetime64[D]').astype(int),side='right')-1; r=v[np.clip(i,0,len(v)-1)]/25200; return np.r_[0,r[:-1]]
def lead(c,s):
    """кто с начала месяца впереди, S&P или казначейские, — что видно в час решения каждого дня: в дни со снимком — по ценам 15:40 (из 175 дней 2024–2026 знак сменился бы один раз)"""
    r=rf(c,s); X=c.f.one('SPY')['cc']-r; I=c.f.one('IEF')['cc']-r; cum=np.zeros(c.T)
    for i in range(1,c.T): cum[i]=(cum[i-1] if c.M[i]==c.M[i-1] else 0)+np.nan_to_num(X[i]-I[i])
    see=cum.copy(); a,b=c.f.ix['SPY'],c.f.ix['IEF']
    for t in c.S.snap:
        q=c.S.late(t,'fnd')['P']; x=q[a]/c.f.P[t,a]-q[b]/c.f.P[t,b]; see[t]=(cum[t-1] if t and c.M[t]==c.M[t-1] else 0)+x if np.isfinite(x) else cum[t]
    return see
def rebal(c,s):
    """«Перебалансировка»: последние пять дней месяца против того, что с начала месяца обогнало, — S&P или 7–10-летние казначейские; размер — 0,8 % риска в день, не больше 1,2 счёта."""
    r=rf(c,s); X=c.f.one('SPY')['cc']-r; see=lead(c,s)
    v=rsd(X,63,31); v=np.r_[np.nan,v[:-1]]; full=c.M<c.M[-1]; w=np.where((c.doe>=-5)&full,-np.sign(np.r_[0,see[:-1]]),0)*np.nan_to_num(np.clip(.008/v,0,1.2)); g=w*np.nan_to_num(X); return months(c,g,w,.5e-4,-5)
def bonds(c,s):
    """«Казначейские в конце месяца»: последние четыре дня, SHY, IEI, IEF равного риска."""
    r=rf(c,s); G=np.zeros(c.T); W=np.zeros(c.T); full=c.M<c.M[-1]; K=np.zeros(c.T)
    for t,cs,cap in(('SHY',.3e-4,18),('IEI',.5e-4,10),('IEF',.85e-4,6)):
        X=c.f.one(t)['cc']-r; v=rsd(X,63,31); v=np.r_[np.nan,v[:-1]]; w=np.where((c.doe>=-4)&full,1.,0.); z=np.nan_to_num(np.minimum(.008/v,cap))
        for i in range(1,c.T):
            if w[i] and w[i-1]: z[i]=z[i-1]
        w=w*z; G+=np.nan_to_num(w*X)/3; K+=np.abs(np.diff(np.r_[0,w]))*cs/3; W+=(w!=0)
    return months(c,G,W,0.,-4,K)
def months(c,g,w,cs,a,K=None):
    """сумма по месяцу: (вход, выход, ход до издержек, после издержек, 1)"""
    k=K if K is not None else np.abs(np.diff(np.r_[0,w]))*cs; R=[]
    for e in np.flatnonzero(c.last):
        i=e+a
        if i>=1 and np.any(w[i:e+1]!=0): R.append((i,e,g[i:e+1].sum(),g[i:e+1].sum()-k[i:min(e+2,c.T)].sum(),1))
    return np.array(R)
def news(c,s,cal,cost=2e-4):
    """«Ночи перед новостями»: SPY, QQQ, IWM поровну, закрытие накануне → открытие в день решения ФРС, занятости, CPI, ВВП и первого дня месяца. Ход против средней обычной ночи прошлого года; деньги — размер 16/VIX."""
    ev=np.zeros(c.T,bool); S=set(str(d) for d in c.D)
    for k in('FOMC','NFP','CPI','GDP'):
        for d in cal[k]:
            i=c.S.idx(d)
            if i<c.T and str(c.D[i])==d: ev[i]=True
    ev|=(c.dom==0)&(np.arange(c.T)>0); on=np.mean([np.nan_to_num(c.f.one(t)['on']) for t in('SPY','QQQ','IWM')],0); b=rmean(np.where(ev,np.nan,on),252,100); b=np.r_[np.nan,b[:-1]]; vx=series(c,s,'VIX'); z=np.clip(16/np.r_[20,vx[:-1]],.3,1.5); t=np.flatnonzero(ev&np.isfinite(b)); return np.c_[t-1,t,on[t]-b[t],z[t]*(on[t]-cost-.03/252),np.ones(len(t))]
def series(c,s,n):
    """индекс, приведённый к дням биржи; пропуск — последнее известное"""
    d,v=s[n+'_d'],s[n]; i=np.searchsorted(d,c.D.astype('datetime64[D]').astype(int),side='right')-1; o=v[np.clip(i,0,len(v)-1)].astype(float); o[i<0]=np.nan; return o
def held(b,lo=.2,hi=.5):
    """удержание фонда: купили, когда закрылся ниже lo своего размаха, держим, пока не закроется выше hi. b — место в размахе по дням"""
    o=np.zeros(len(b)); p=0
    for t,x in enumerate(b): p=1 if x<lo else 0 if x>hi else p; o[t]=p
    return o
def funds(c,t0=300,lo=.2,hi=.5):
    """«Возврат фондов»: фонд закрылся в нижней пятой своего дня — купить на закрытии, продать, когда закроется выше середины. Широкий срез: все ликвидные фонды без плеча, следующий день после слабого закрытия минус средний фонд в тот же день.
    Место в размахе — по снимку 15:40, где он есть; оборот — по вчерашний день."""
    f=c.f; j=np.array([i for i,b in enumerate(f.A['big']) if b and f.A['kind'][i]=='etf' and not f.A['lev'][i]]); C,V,P=[np.asarray(x[:,j],float) for x in(f.C,f.V,f.P)]; b=clv(c,f,j)
    with np.errstate(all='ignore'): r=C/P-1; r[np.abs(r)>.35]=np.nan
    a=np.asarray(rmed(C*V),float); x=np.full(c.T,np.nan); n=np.zeros(c.T)
    for t in range(t0,c.T-1):
        u=(a[t-1]>=5e7)&np.isfinite(b[t])&np.isfinite(r[t+1]); w=u&(b[t]<lo)
        if u.sum()>=30 and w.sum()>=3: x[t+1]=r[t+1,w].mean()-r[t+1,u].mean(); n[t+1]=w.sum()
    pg,pc,pq=np.zeros(c.T),np.zeros(c.T),np.zeros(c.T); K=('SPY','QQQ','IWM')
    for k in K:
        q=f.ix[k]; h=np.searchsorted(j,q)
        if h>=len(j) or j[h]!=q: continue
        p=held(b[t0:c.T-1,h],lo,hi); d=np.diff(np.r_[0,p]); pg[t0+1:]+=p*np.nan_to_num(r[t0+1:,h])/3; pc[t0:-1]+=np.abs(d)*1.2e-4/3; pq[t0:-1]+=np.maximum(d,0)/3
    return dict(x=x,n=n,pg=pg,pc=pc,pq=pq)
def prefs(c,hold=10):
    """«Префы в конце месяца»: в последний день месяца преф или биржевая облигация упала на 1,5 своих ско и на 1 % сильнее группы — купить на закрытии. Ход за 10 дней против медианы группы.
    Падение дня — по снимку 15:40, где он есть: половина продаж фондов приходится на сам аукцион закрытия, и к 15:40 таких бумаг вдвое меньше. Порог цены $5 и середина группы в такие дни — тоже по снимку."""
    g=c.S.g['prf']; C,V,P=[np.asarray(x,float) for x in(g.C,g.V,g.P)]
    with np.errstate(all='ignore'): r=np.clip(C/P-1,-.5,.5)
    r[~(C>5)]=np.nan; s=np.asarray(rstd(r,63,30),float); a=np.asarray(rmed(C*V),float); lr=np.cumsum(np.log1p(np.nan_to_num(r)),0); R=[]
    for e in np.flatnonzero(c.last):
        if e<70 or e+hold>=c.T: continue
        q=c.S.late(e,'prf')
        with np.errstate(all='ignore'): rl=r[e] if q is None else np.where((q['P']>5)&np.isfinite(C[e]),np.clip(q['P']/P[e]-1,-.5,.5),np.nan)      # от закрытия нужно лишь то, что сделка в этот день была
        m=np.nanmedian(rl); x=rl-m; u=np.flatnonzero((a[e-1]>=1e5)&(s[e-1]>.002)&(x<=-.01)&(x<=-1.5*s[e-1])&np.isfinite(C[e+hold])); al=np.isfinite(rl)&np.isfinite(C[e+hold])
        if len(u): y=np.exp(lr[e+hold]-lr[e])-1; md=np.median(y[al]); z=y[u]-md; R.append((e,e+hold,z.mean(),(np.clip(z,-.3,.3)-60e-4).sum()*min(3000,90000/len(u))/1e5,len(u)))
    return np.array(R)
def vix(c,s,vx,lo=0.,hi=.10):
    """«Фьючерс VIX»: ближний фьючерс (от 10 дней) дешевле статистического прогноза VIX — купить VIXY на 20 % счёта и SPY на бету; дороже на 10 % — продать оба. Сигнал на закрытии, сделка на следующем открытии. Одно наблюдение — одна сделка."""
    import datetime as dt
    d,v=s['VIX_d'],np.log(s['VIX']); m=rmean(v,63,63); n=len(v); HZ=[5,10,15,21,30,42]; F={}
    for h in HZ:
        y=np.r_[v[h:],np.full(h,np.nan)]; X=np.c_[np.ones(n),v,m]; o=np.full(n,np.nan)
        for i in range(1200,n,63): k=np.arange(70,i-h); b=np.linalg.lstsq(X[k],y[k],rcond=None)[0]; j=np.arange(i,min(i+63,n)); o[j]=X[j]@b+np.var(y[k]-X[k]@b)/2
        F[h]=o
    def fri(y,q): z=dt.date(y,q,1); return z+dt.timedelta((4-z.weekday())%7+14)
    def ex(k): y,q=int(k[:4]),int(k[5:7]); return fri(*((y+1,1) if q==12 else (y,q+1)))-dt.timedelta(30)
    best={}
    for k,q,p in vx:
        w=(ex(k)-dt.date.fromisoformat(q)).days
        if 10<=w<=60 and (q not in best or w<best[q][0]): best[q]=(w,p)
    vi={int(z):i for i,z in enumerate(d)}; pr=np.full(c.T,np.nan)
    for t in range(c.T):
        b=best.get(str(c.D[t])); i=vi.get(int(c.D[t].astype(int)))
        if b and i is not None: pr[t]=np.log(b[1])-np.interp(b[0]*252/365,HZ,[F[h][i] for h in HZ])
    A,X=c.f.one('VIXY'),c.f.one('SPY'); B=c.f.one('VXX1') if 'VXX1' in c.f.ix else A; vc,vo,vd=[np.where(np.isfinite(A[k]),A[k],B[k]) for k in('cc','on','oc')]; w=126; mm=lambda z: rmean(z,w,100); cov=mm(vc*X['cc'])-mm(vc)*mm(X['cc']); be=np.clip(cov/(mm(X['cc']**2)-mm(X['cc'])**2),-5,0); vl=series(c,s,'VIX'); g=np.where(pr<lo,1.,np.where((pr>hi)&(vl<40),-1.,0.)); g=np.where(np.isfinite(pr)&np.isfinite(be),g,0)*.2; h=np.nan_to_num(-be*g); W=np.r_[0,g[:-1]]; Q=np.r_[0,h[:-1]]; W0,Q0=np.r_[0,W[:-1]],np.r_[0,Q[:-1]]; gr=np.nan_to_num(W0*vo+W*vd+Q0*X['on']+Q*X['oc']); pn=gr-(np.abs(W-W0)*8e-4+np.abs(Q-Q0)*1.5e-4)-np.maximum(-W0,0)*.05/252-(np.maximum(W0,0)+np.maximum(Q0,0))*.02/252; sg=np.sign(W); R=[]; i=0
    while i<c.T:
        if sg[i]!=0:
            j=i
            while j+1<c.T and sg[j+1]==sg[i]: j+=1
            R.append((i-1,min(j+1,c.T-1),gr[i:j+2].sum(),pn[i:j+2].sum(),sg[i])); i=j+1
        else: i+=1
    return np.array(R),pn,pr
def weekend(c,s,names=('WPUT','PUT','CNDR','BFLY')):
    """«Опционы через выходные»: сколько индексы продажи опционов Cboe зарабатывают за выходные сверх буднего дня при том же ходе S&P, когда VIX < VIX3M. Ход S&P снимается регрессией на 500 прошлых днях. Середины котировок — не цена сделки."""
    o=[]; D=c.D.astype('datetime64[D]').astype(int); gp=np.r_[1,np.diff(D)]; we=(gp>=3)&(gp<=5); sp=series(c,s,'SPXTR'); m=np.r_[np.nan,sp[1:]/sp[:-1]-1]*100; calm=np.r_[False,(series(c,s,'VIX')<series(c,s,'VIX3M'))[:-1]]; m5=np.r_[np.full(6,np.nan),(sp[5:-1]/sp[:-6]-1)*100]
    for n in names:
        q=series(c,s,n); r=np.r_[np.nan,q[1:]/q[:-1]-1]*1e4; r[np.abs(r)>1500]=np.nan; X=np.c_[np.ones(c.T),m,m**2,m*(m<0),m*m5]; e=np.full(c.T,np.nan); g=np.isfinite(r)&np.isfinite(X).all(1)&calm
        for i in [q for q in range(260,c.T) if c.dom[q]==0]:       # пересчёт в первый день месяца: не зависит от начала окна в памяти
            k=np.arange(max(0,i-500),i); k=k[g[k]&~we[k]]
            if len(k)<120: continue
            b=np.linalg.lstsq(X[k],r[k],rcond=None)[0]; j=np.arange(i,c.T); j=j[c.M[j]==c.M[i]]; e[j]=np.where(g[j],r[j]-X[j]@b,np.nan)
        o.append(e)
    O=np.array(o); t=np.flatnonzero(we&calm); R=[(i-1,i,np.nanmean(O[:,i])/1e4,0.,np.isfinite(O[:,i]).sum()) for i in t if np.isfinite(O[:,i]).any()]; return np.array(R),O

"""«Вторая книга инсайдеров»: покупки по форме 4, поданные в день D0 и не взятые ботом 840; открытие → закрытие следующего дня против IWM.
Прогноз — гребневая регрессия на 20 признаках (models/ins.json, коэффициенты на каждый год по прошлым годам). Широкий срез — все не взятые покупки с оборотом от $1 млн; мера силы — наклон хода по прогнозу. Книга — прогноз выше издержек на 0,2 %, до 10 бумаг, до $10 тыс."""
import numpy as np
from ctx import *
NAMES=('сумма к обороту','сумма','покупателей','гендир или финдир','служащий','директор','держатель 10 %','всё по плану','не человек','прирост доли','задержка','давность прошлой','волатильность','ниже максимума года','день','5 дней','21 день','126 дней','оборот','сумма к обороту × волатильность','волатильность × просадка','покупателей × волатильность')
def impact(q,a,nas,mult=1.):
    """удар аукциона по модели бота 840: при заявке 1 % дневного оборота, б.п.; открытие и закрытие"""
    b=np.where(a>=6e7,0,np.where(a>=2e7,1,2)); o=np.where(nas,np.array((66,114,159))[b],np.array((13,17,33))[b]); k=np.where(nas,np.array((10.2,12.5,44.7))[b],np.array((4.5,7.4,18.2))[b]); return (o+k)*np.sqrt(np.maximum(q/a,0)/.01)*1e-4*mult
def cost(q,p,a,nas): return impact(q,a,nas)+2*(np.maximum(.0035*q/p,.35)/q+.0020/p+.3e-4)+.7e-4
def build(c,x):
    """события и признаки на закрытие D0. x — таблица покупок (ext/ins.csv)"""
    k=c.k; s=np.array([k.ix.get(t,-1) for t in x['ticker']]); d=np.searchsorted(c.D,x['date']); g=(s>=0)&(d<c.T)&(d>=260); g[g]&=c.D[d[g]]==x['date'][g]; s,d=s[g],d[g]; z=lambda n,f=0.: np.nan_to_num(x[n][g],nan=f); a,p,v=[np.asarray(m[d,s],float) for m in(c.ADV,k.C,c.VOL)]; Q=np.zeros((len(d),5)); us=np.unique(s)          # ходы за 1, 5, 21, 126 дней и просадка от максимума года, по 800 бумаг за раз
    for i in range(0,len(us),800):
        u=us[i:i+800]; w=np.flatnonzero(np.isin(s,u)); e,f=d[w],np.searchsorted(u,s[w]); cs=np.cumsum(np.log1p(np.nan_to_num(np.clip(c.R[:,u],-.95,9))),0,dtype=np.float64)
        for a_,n in enumerate((1,5,21,126)): Q[w,a_]=np.expm1(cs[e,f]-cs[e-n,f])
        Q[w,4]=np.expm1(cs[e,f]-np.max([cs[e-j,f] for j in range(0,252,7)],0))
    r=lambda n: Q[:,(1,5,21,126).index(n)]; dd=Q[:,4]; l=lambda q: np.clip(np.log(np.maximum(q,1e-9)),-12,14); va=l(z('bv')/np.maximum(a,1)); vv=np.clip(v,0,.12)*100; nb=np.minimum(z('nb'),6); X=np.stack([va,l(z('bv')),nb,np.maximum(z('ceo'),z('cfo')),z('off'),z('dir'),z('ten'),z('plan_all'),z('entity_any'),np.clip(z('down_max'),-1,1),np.minimum(z('lag_min'),60),np.log1p(np.minimum(np.nan_to_num(x['since'][g],nan=2000.),2000)),vv,np.clip(dd,-.95,0),np.clip(r(1),-.3,.3),np.clip(r(5),-.5,.5),np.clip(r(21),-.6,1),np.clip(r(126),-.8,2),l(a),va*vv,vv*np.clip(dd,-.95,0),nb*vv],1); y=np.full(len(d),np.nan); n=d+1<c.T; y[n]=c.OC[d[n]+1,s[n]]-c.ioc[d[n]+1]; gap=np.full(len(d),np.nan); gap[n]=c.ON[d[n]+1,s[n]]
    return dict(d=d,s=s,a=a,p=p,v=v,X=np.nan_to_num(X),y=y,gap=gap,taken=x['taken'][g]>0,bad=x['bad'][g]>0,pred0=x['pred'][g])
def train(c,Z,y0=2010,lam=300.):
    B={}; q=c.Y[Z['d']]; ok=(Z['a']>=1e6)&(Z['p']>=2)&np.isfinite(Z['y'])
    for y in range(y0,int(c.Y[-1])+2):
        t=ok&(q<y); mu,sd=Z['X'][t].mean(0),Z['X'][t].std(0)+1e-9; A=np.c_[np.ones(t.sum()),(Z['X'][t]-mu)/sd]; b=np.linalg.solve(A.T@A+lam*np.diag(np.r_[0,np.ones(A.shape[1]-1)]),A.T@np.clip(Z['y'][t],-.12,.12)); B[str(y)]=dict(b=b.tolist(),mu=mu.tolist(),sd=sd.tolist())
    return B
def pred(c,Z,B):
    ys=sorted(map(int,B)); P=np.full(len(Z['d']),np.nan)
    for y in np.unique(c.Y[Z['d']]):
        if y<ys[0]: continue
        k=c.Y[Z['d']]==y; m=B[str(min(y,ys[-1]))]; P[k]=np.c_[np.ones(k.sum()),(Z['X'][k]-np.array(m['mu']))/np.array(m['sd'])]@np.array(m['b'])
    return P
def ins(c,Z,P,edge=.002,cap=1e4,room=.5):
    d,s,a,p,y=[Z[k] for k in('d','s','a','p','y')]; nas=c.nas[s]; base=(a>=1e6)&(p>=2)&np.isfinite(y)&~Z['taken']&~Z['bad']&np.isfinite(P); q=np.minimum(np.where(nas,.02,.05)*.008*a,cap); ct=cost(np.maximum(q,1),np.maximum(p,.5),np.maximum(a,1),nas); ok=base&(P-ct>edge)&(q>=1000)&~(Z['gap']>.10); o=np.flatnonzero(ok); o=o[np.lexsort((-((P-ct)*q)[o],d[o]))]; w=np.zeros(len(d)); u,k={},{}
    for j in o:
        t=d[j]; h=min(q[j]/1e5,room-u.get(t,0))
        if k.get(t,0)>=10 or h<.01: continue
        w[j]=h*1e5; u[t]=u.get(t,0)+h; k[t]=k.get(t,0)+1
    i=np.flatnonzero(base&~(Z['gap']>.10)); ct=cost(np.maximum(np.where(w>0,w,q),1),np.maximum(p,.5),np.maximum(a,1),nas); E=Ev(); E.add(d[i],d[i]+1,s[i],1,np.clip(y[i],-.6,1),P[i],ct[i],w[i],Z['v'][i]); return E.done()

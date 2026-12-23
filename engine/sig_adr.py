"""«Ночь АДР»: иностранные акции с закрытым домом, сдвинутые к закрытию США, ночью возвращаются. Закрытие t → открытие t+1.
Прогноз — девять признаков относительно своего региона и замороженные коэффициенты (models/adr.json, обучены только на прошлых годах).
Отбор — по снимку 15:40 (store.late), вход — аукцион закрытия. Дни до 22.12.2026, где снимка нет, посчитаны по закрытию; разницу вычитает rules._asof."""
import numpy as np,json; from pathlib import Path
from ctx import *
RG={'ch':('china','hong kong'),'as':('japan','korea','taiwan','india','singapore','indonesia','philippin','australia','new zealand'),'eu':('united kingdom','ireland','france','german','netherland','switzerland','sweden','spain','italy','denmark','norway','finland','belgium','luxembourg','israel','austria','portugal','russia','turkey','south africa')}
def region(A):
    """номер региона с закрытым домом (1 Китай, 2 Азия, 3 Европа), 0 — не подходит"""
    return np.array([next((i+1 for i,k in enumerate(RG) if any(z in l.lower() for z in RG[k])),0) if 'ADR' in k_ else 0 for l,k_ in zip(A['loc'],A['cat'])])
def today(c,t,j,q):
    """признаки дня t по снимку до закрытия: цена, размах и оборот — из снимка, остальное известно раньше. Те же формулы, что ниже в feats: (признаки, ско, цена, годится ли)"""
    k=c.k; P,H,L,V=[q[f][j] for f in 'PHLV']; g=lambda x,m=0: np.asarray(x[t-m,j],float); pc,a0,on=g(k.P),g(c.ADV,1),g(c.ON); cl=lambda x: np.clip(np.nan_to_num(x),-4,4)
    with np.errstate(all='ignore'):
        r=P/pc-1; w=np.asarray(c.R[max(0,t-62):t][:,j],float); w=np.clip(np.vstack([w,r[None]]),-.5,.5); n=np.isfinite(w).sum(0); m=np.nansum(w,0)/np.maximum(n,1); v=np.where(n>=38,np.sqrt(np.maximum(np.nansum(w*w,0)/np.maximum(n,1)-m*m,0)),np.nan); o=P/(pc*(1+on))-1; u=np.where(H>L,(P-L)/np.where(H>L,H-L,1),.5)-.5; X=np.empty((len(j),9)); X[:,0]=cl(o/v); X[:,1]=u; X[:,2]=cl(on/v); X[:,3]=cl(g(c.OC,1)/v); X[:,4]=cl(g(c.ON,1)/v); X[:,5]=cl(np.expm1(np.log1p(np.nan_to_num(np.asarray(c.R[t-4:t][:,j],float))).sum(0)+np.log1p(np.nan_to_num(r)))/v/2.2); X[:,6]=cl(np.log(np.maximum(np.nan_to_num(P*V/LATE_V),1)/np.maximum(np.nan_to_num(a0),1))); X[:,7]=cl((H-L)/P/v)*np.sign(u); X[:,8]=X[:,0]*np.maximum(X[:,6],0); return np.nan_to_num(X),v,P,(a0>=1e7)&(P>=5)&(H>L)&np.isfinite(o)&np.isfinite(on)&(v>.004)
def feats(c,reg):
    j=np.flatnonzero((reg>0)&(np.nan_to_num(c.ADV)>=1e7).any(0)); g=reg[j]; k=c.k; h,l,C,o,n,v,dv,A,R=[np.asarray(x[:,j],np.float32) for x in(k.H,k.L,k.C,c.OC,c.ON,c.VOL,c.DV,c.ADV,c.R)]; a0=np.vstack([A[:1]*np.nan,A[:-1]]); el=(a0>=1e7)&(C>=5)&(h>l)&np.isfinite(o)&np.isfinite(n)&(v>.004)
    X=np.empty((*C.shape,9),np.float32)
    with np.errstate(all='ignore'):
        p=lambda x,m: np.vstack([x[:m]*np.nan,x[:-m]]); cl=lambda x: np.clip(np.nan_to_num(x),-4,4); clv=np.where(h>l,(C-l)/np.where(h>l,h-l,1),.5)-.5; X[:,:,1]=clv; X[:,:,7]=cl((h-l)/C/v)*np.sign(clv); del h,l,clv; X[:,:,0]=cl(o/v); X[:,:,2]=cl(n/v); X[:,:,3]=cl(p(o,1)/v); X[:,:,4]=cl(p(n,1)/v); del o,n; X[:,:,6]=cl(np.log(np.maximum(np.nan_to_num(dv),1)/np.maximum(np.nan_to_num(a0),1))); del dv,A; cs=np.cumsum(np.log1p(np.nan_to_num(R)),0,dtype=np.float64); del R; X[:,:,5]=cl(np.expm1(cs-np.vstack([np.zeros((5,len(j))),cs[:-5]]))/v/2.2); del cs; X[:,:,8]=X[:,:,0]*np.maximum(X[:,:,6],0)
    for t in c.S.snap:
        if t>=130: X[t],v[t],C[t],el[t]=today(c,t,j,c.S.late(t,'stk'))
    for q in np.unique(g):
        w=np.flatnonzero(g==q); e=el[:,w][:,:,None]; X[:,w]-=np.where(e,X[:,w],0).sum(1,keepdims=True)/np.maximum(e.sum(1,keepdims=True),1)
    return j,g,X,el,v,C,a0
def nights(c,j):
    """ночь после дня t, той же строкой; подозрительная ночь (больше 12 %, к закрытию исчезла) — пусто"""
    n=np.asarray(c.ON[1:][:,j],float); r=np.asarray(c.R[1:][:,j],float); b=(np.abs(n)>.12)&(np.abs(r)<.2*np.abs(n)); n=np.where(b,np.nan,n); return np.vstack([n,np.full((1,len(j)),np.nan)])
def train(c,y0=2008,half=2.):
    """коэффициенты на каждый год: только прошлые годы, вес вдвое меньше за каждые half лет"""
    reg=region(c.k.A); j,g,X,el,v,C,a=feats(c,reg); nx=np.clip(nights(c,j),-.3,.3)/v; Y=nx.copy()
    for q in np.unique(g):
        w=np.flatnonzero(g==q); z=np.where(el[:,w]&np.isfinite(Y[:,w]),Y[:,w],np.nan)
        with np.errstate(all='ignore'):
            import warnings; warnings.simplefilter('ignore'); Y[:,w]-=np.nanmean(z,1,keepdims=True)
    B={}
    for y in range(y0,int(c.Y[-1])+1):
        ok=el&np.isfinite(Y)&(c.Y<y)[:,None]; t=np.nonzero(ok)[0]; w=.5**((np.flatnonzero(c.Y<y)[-1]-t)/252/half); A=X[ok]; B[str(y)]=np.linalg.solve((A*w[:,None]).T@A+50*np.eye(A.shape[1]),(A*w[:,None]).T@Y[ok]).tolist()
    return B
def adr(c,B,thr=5e-4,part=.2):
    """события: широкий срез — крайние 20 % по прогнозу (в ско) с каждой стороны, ход к средней ночи всех бумаг; книга — где прогноз выше издержек на 5 б.п., по $3 тыс."""
    reg=region(c.k.A); j,g,X,el,v,C,a=feats(c,reg); nx=np.clip(nights(c,j),-.5,.5); E=Ev(); ys=sorted(map(int,B)); mu=np.full(el.shape,np.nan)
    for y in np.unique(c.Y): k=c.Y==y; mu[k]=X[k]@np.array(B[str(min(max(y,ys[0]),ys[-1]))])
    mu=np.where(el,mu*v,np.nan); co=fee(C,3000.)+auction(3000.,np.where(a>0,a,1e7),c.nas[j]); H=[]
    for t in range(60,c.T-1):
        z=np.flatnonzero(np.isfinite(mu[t])&np.isfinite(nx[t]))
        if len(z)<10: continue
        b=nx[t,z].mean(); s=np.sign(mu[t,z]); r=np.argsort(mu[t,z]/v[t,z]); m=max(2,int(len(z)*part)); wd=np.zeros(len(z),bool); wd[r[:m]]=wd[r[-m:]]=True; bk=np.abs(mu[t,z])>co[t,z]+thr; k=wd|bk; E.add(t,t+1,j[z[k]],s[k],s[k]*(nx[t,z[k]]-b),np.where(wd[k],np.abs(mu[t,z[k]]),-np.abs(mu[t,z[k]])),co[t,z[k]]+.01/252*(s[k]<0),np.where(bk[k],3000.,0),v[t,z[k]])
    return E.done()      # e<0 — событие только книги, в широкий срез не входит

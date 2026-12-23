"""«Ночь горячих» и «шорт дня горячих»: бумаги с резким ходом, оборотом или прошлыми ночами. Прогноз — замороженные деревья (models/hot.npz): у каждого года своя модель, обученная на шести прошлых годах.
Ночь: закрытие t → открытие t+1, до 10 бумаг, где прогноз выше издержек на 0,2 %. Шорт: открытие → закрытие t+1, порог 0,4 %. Широкий срез — верхняя пятая часть дня по прогнозу против средней горячей бумаги.
Ночь отбирают до закрытия — по снимку 15:40 (store.late); шорт решается после закрытия, ему хватает цен закрытия."""
import numpy as np
from ctx import *
NF=19
def rows(c,t0=200):
    """признаки горячих бумаг по дням: (t, номера бумаг, матрица признаков, оборот, медианный оборот, цена, минимум дня к прошлому закрытию, для чего строка: 0 — ночь и шорт, 1 — только ночь, по снимку до закрытия, 2 — только шорт)"""
    k=c.k; S=np.zeros(c.N); Q=[]
    for t in range(t0-25,c.T):
        n0=np.clip(np.nan_to_num(c.ON[t].astype(float)),-.3,.3); Q.append(n0); S+=n0
        if len(Q)>21: S-=Q.pop(0)
        if t<t0: continue
        g=lambda x,m=0: np.asarray(x[t-m],np.float64); late=c.S.late(t,'stk'); pc=g(k.P)
        for w in((1,2) if late else (0,)):
            if w==1:
                C,H,L,dv=late['P'],late['H'],late['L'],late['P']*late['V']/LATE_V
                with np.errstate(all='ignore'): r=C/pc-1; oc=C/(pc*(1+g(c.ON)))-1
            else: C,H,L,dv,r,oc=g(k.C),g(k.H),g(k.L),g(c.DV),g(c.R),g(c.OC)
            z=day_rows(c,t,C,H,L,dv,r,oc,S/len(Q),pc)
            if z is not None: yield (t,*z,w)
def day_rows(c,t,C,H,L,dv,r,oc,nn,pc):
    """горячие бумаги дня t и их признаки; C, H, L, dv, r, oc — цены на час отбора"""
    g=lambda x,m=0: np.asarray(x[t-m],np.float64); a,v=g(c.ADV,1),g(c.VOL,1)
    with np.errstate(all='ignore'): u=np.flatnonzero(((np.abs(r)>=.04)|(nn>=.003)|(v>=.045)|(dv>=3*a))&(C>=1.5)&(dv>=1e7)&(a>=1e6)&np.isfinite(r)&(np.abs(r)<.6)&(v>.004))
    if len(u)<20: return None
    h,l,P=H[u],L[u],pc[u]; q=np.clip(c.R[t-125:t+1][:,u].astype(float),-.95,9); q[-1]=np.clip(r[u],-.95,9); lr=np.log1p(np.nan_to_num(q)); m=lambda n: np.expm1(lr[-n:].sum(0)); cl=np.where(h>l,(C[u]-l)/np.where(h>l,h-l,1),.5); X=np.nan_to_num(np.stack([r[u],r[u]/v[u],cl,oc[u],g(c.ON)[u],nn[u],v[u],np.log(dv[u]/a[u]),np.log(dv[u]),np.log(C[u]),m(5),m(21),m(126),(h-l)/C[u]/v[u]],1)); rk=(np.argsort(np.argsort(X,0,kind='stable'),0,kind='stable')+.5)/len(u)-.5; return u,np.c_[rk,v[u],np.log(dv[u]),np.log(C[u]),dv[u]/np.maximum(a[u],1),l/P-1].astype(np.float32),dv[u],a[u],C[u],l/P-1
def predict(M,Z):
    """сумма листьев деревьев глубины D; пусто — вправо"""
    fe,th,lf,b=M; o=np.full(len(Z),b,np.float64); D=int(np.log2(lf.shape[1])); i=np.arange(len(Z)); Z=Z.ravel(); w=i*NF
    for t in range(len(fe)):
        k=np.zeros(len(i),np.int64)
        for d in range(D): q=(1<<d)-1+k; f=fe[t][q]; k=2*k+((f>=0)&~(Z[w+np.maximum(f,0)]<=th[t][q]))
        o+=lf[t][k]
    return o
def model(z,kind,y): ys=sorted({int(k.split('_')[1]) for k in z.files if k.startswith(kind+'_')}); y=min(max(y,ys[0]),ys[-1]); return z[f'{kind}_{y}_fe'],z[f'{kind}_{y}_th'],z[f'{kind}_{y}_lf'],float(z[f'{kind}_{y}_b'])
def hot(c,z,t0=200,part=.2):
    """события ночи и дневного шорта. e=1 — бумага из верхней пятой (широкий срез), −1 — только книга; v — ход средней горячей бумаги того же дня (вычитается из меры)"""
    N,B=Ev(),Ev(); buf=[]; yr=None
    def flush():
        if not buf: return
        Z=np.vstack([b[2] for b in buf]); gn,gs=predict(model(z,'n',yr),Z),predict(model(z,'s',yr),Z); i=0
        for t,u,Q,dv,a,C,lo,w in buf: n=len(u); day(t,u,dv,a,C,lo,gn[i:i+n],gs[i:i+n],w); i+=n
        buf.clear()
    def day(t,u,dv,a,C,lo,gn,gs,w0):
        if t+1>=c.T: return
        q=np.minimum(5000.,.002*dv); liq=np.minimum(np.maximum(a,dv/5),dv); co=.0054/C*1.3+.7/q+.6e-4+(2+np.where(c.nas[u],20,8))*1e-4*np.sqrt(q/liq/2e-4); on,oc=c.ON[t+1,u].astype(float),c.OC[t+1,u].astype(float); bad=(np.abs(on)>.12)&(np.abs(c.R[t+1,u])<.2*np.abs(on)); fin=np.isfinite(on)&np.isfinite(oc)&~bad
        for E,p,y,sd,thr,ok in((N,gn,on-c.ion[t+1],1,.002,fin),(B,gs,oc-c.ioc[t+1],-1,.004,fin&(C>=2)&(dv>=2e7)&(a>=5e6)&(lo>-.10))):
            if w0==(2 if sd>0 else 1): continue
            i=np.flatnonzero(ok)
            if len(i)<15: continue
            s=sd*p[i]; w=np.zeros(len(i),bool); w[np.argsort(-s)[:max(3,int(len(i)*part))]]=True; e=s-co[i]; bk=np.zeros(len(i),bool); bk[[j for j in np.argsort(-e)[:10] if e[j]>thr]]=True; g=w|bk; x=sd*np.clip(y[i],-.6,1.); E.add(t if sd>0 else t+1,t+1,u[i[g]],sd,x[g],np.where(w[g],1.,-1.),co[i[g]],q[i[g]]*bk[g],x.mean())
    for r in rows(c,t0):
        y=int(c.Y[r[0]])
        if y!=yr: flush(); yr=y
        buf.append(r)
    flush(); return N.done(),B.done()

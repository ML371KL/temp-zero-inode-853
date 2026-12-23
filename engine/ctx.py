"""Общие ряды для правил: доходности, медианный оборот, волатильность, ряды фондов, календарь. Всё считается из Store один раз."""
import numpy as np
from store import Store
def rmed(x,n=20,minn=10):
    """медиана последних n строк, включая текущую (не меньше minn чисел и сегодня есть число)"""
    T,N=x.shape; o=np.full((T,N),np.nan,np.float32); b=np.full((n,N),np.inf,np.float32)
    for i in range(T):
        r=x[i]; b[i%n]=np.where(np.isfinite(r),r,np.inf); s=np.sort(b,0); k=np.isfinite(b).sum(0); u=np.flatnonzero((k>=minn)&np.isfinite(r)); q=k[u]; o[i,u]=(s[(q-1)//2,u]+s[q//2,u])/2
    return o
def rstd(x,n=63,minn=38,clip=.5):
    """стандартное отклонение последних n строк; доходности сверх ±clip приведены к границе"""
    T,N=x.shape; o=np.full((T,N),np.nan,np.float32); s=np.zeros(N); q=np.zeros(N); k=np.zeros(N,np.int32); g=np.isfinite(x)
    for i in range(T):
        v=np.where(g[i],np.clip(x[i],-clip,clip),0).astype(np.float64); s+=v; q+=v*v; k+=g[i]
        if i>=n: v=np.where(g[i-n],np.clip(x[i-n],-clip,clip),0).astype(np.float64); s-=v; q-=v*v; k-=g[i-n]
        w=k>=minn; a=s[w]/k[w]; o[i,w]=np.sqrt(np.maximum(q[w]/k[w]-a*a,0))
    return o
def rmean(x,n,minn):
    """среднее последних n чисел одного ряда"""
    x=np.asarray(x,float); g=np.isfinite(x); s=np.r_[0,np.cumsum(np.where(g,x,0))]; k=np.r_[0,np.cumsum(g)]; i=np.arange(1,len(x)+1); a=np.maximum(i-n,0); c=k[i]-k[a]; return np.where(c>=minn,(s[i]-s[a])/np.maximum(c,1),np.nan)
def rsd(x,n,minn):
    """ско последних n чисел одного ряда"""
    m=rmean(x,n,minn); q=rmean(np.asarray(x,float)**2,n,minn); return np.sqrt(np.maximum(q-m*m,0))
class Ctx:
    def __init__(s,S:Store):
        s.S=S; s.T=S.T; s.D=S.days; s.Y=S.year; s.M=S.month; k=S.g['stk']; s.k=k; s.N=k.n
        with np.errstate(all='ignore'):
            s.R=k.C/k.P-1; s.ON=k.O/k.P-1; s.OC=k.C/k.O-1; s.DV=k.C*k.V
            for a in(s.R,s.ON): a[np.abs(a)>9]=np.nan
        k.X.pop('O',None); k.X.pop('V',None)          # дальше не нужны: освобождаем память
        s.ADV=rmed(s.DV); s.VOL=rstd(s.R); s.f=S.g['fnd']; s.iw=s.f.one('IWM'); s.spy=s.f.one('SPY'); z=lambda x:np.nan_to_num(x); s.ion,s.ioc,s.icc=z(s.iw['on']),z(s.iw['oc']),z(s.iw['cc'])
        s.nas=np.array([e=='NASDAQ' for e in k.A['ex']]); ind=np.array(k.A['ind']); s.uind,s.ind=np.unique(ind,return_inverse=True); s.badind=np.isin(ind,['','Shell Companies']); me=np.zeros(s.T,bool); me[:-1]=s.M[1:]!=s.M[:-1]; s.last=me                 # последний торговый день месяца; у незавершённого месяца — нет
        n=np.zeros(s.T,int); 
        for i in range(1,s.T): n[i]=0 if s.M[i]!=s.M[i-1] else n[i-1]+1
        s.dom=n; e=np.zeros(s.T,int); e[-1]=-1
        for i in range(s.T-2,-1,-1): e[i]=-1 if s.M[i+1]!=s.M[i] else e[i+1]-1
        s.doe=e                     # −1 — последний торговый день месяца, −2 — предпоследний…
LATE_V=.73      # какая доля дневного оборота прошла к 15:40 у бумаг ночных правил (медиана 2024–2026: АДР 0,74, бумаги с ходом от 4 % — 0,72): оборот снимка делим на неё
def clv(c,g,j):
    """место цены в размахе дня (0 — у минимума, 1 — у максимума) на час отбора: в дни со снимком до закрытия — по снимку, иначе по закрытию"""
    C,H,L=[np.asarray(g.X[k][:,j],float) for k in('C','H','L')]
    for t in c.S.snap: q=c.S.late(t,g.name); C[t],H[t],L[t]=q['P'][j],q['H'][j],q['L'][j]
    with np.errstate(all='ignore'): return np.where(H>L,(C-L)/np.where(H>L,H-L,1),np.nan)
def fee(px,q): 
    """комиссия и сборы туда и обратно, доля от суммы сделки"""
    return .0054/px+.7/np.maximum(q,1)+.6e-4
def auction(q,a,nas,op=(8.,20.),cl=2.):
    """удар на открытии (NYSE, Nasdaq) и закрытии при заявке 0,02 % дневного оборота; растёт как корень"""
    return (cl+np.where(nas,op[1],op[0]))*1e-4*np.sqrt(np.maximum(q/a,1e-7)/2e-4)
class Ev:
    """накопитель событий правила: столбцы одинаковой длины"""
    C=('t0','t','a','sd','x','e','c','q','v')     # вход, выход, бумага, сторона, ход по стороне до издержек, ожидаемый ход, издержки, деньги в книге, волатильность бумаги
    def __init__(s): s.b=[]
    def add(s,t0,t,a,sd,x,e=0.,c=0.,q=0.,v=np.nan):
        n=len(a)
        if n: s.b.append(np.stack([np.broadcast_to(np.asarray(z,float),(n,)) for z in(t0,t,a,sd,x,e,c,q,v)],1))
    def done(s):
        z=np.vstack(s.b) if s.b else np.zeros((0,9)); return {n:(z[:,i].astype(int) if n in('t0','t','a','sd') else z[:,i]) for i,n in enumerate(s.C)}

"""Хранилище цен: неизменяемые файлы, один на день (live/ГГГГ-ММ-ДД.npz) и один на год истории (hist/ГГГГ.npz).
В файле для каждой группы бумаг (stk — акции, fnd — фонды, prf — префы и биржевые облигации) шесть строк float32 в настоящих ценах того дня:
O H L C — аукционные цены дня без поправок, V — объём в штуках, P — вчерашнее закрытие, приведённое к сегодняшней цене (сплит и дивиденд уже учтены).
Отсюда всё остальное: ночь O/P−1, день C/O−1, сутки C/P−1. Задним числом ничего не пересчитывается, поэтому сплиты прошлое не двигают.
Номер бумаги в группе постоянный (assets.json только дописывается). nav — стоимость активов закрытых фондов — лежит в той же группе fnd отдельной строкой N.
late/ГГГГ-ММ-ДД.npz — снимок за двадцать минут до закрытия (с 22.12.2026): цена P, максимум H, минимум L и оборот в штуках V к этому часу. По нему отбирают правила, которые входят на закрытии: сама цена закрытия в этот час ещё неизвестна."""
import json,numpy as np; from pathlib import Path
F6=('O','H','L','C','V','P'); GR=('stk','fnd','prf')
class Store:
    def __init__(self,root,start='2014-01-01',end='2100-01-01',groups=GR,fields=None,trim=True):
        self.root=Path(root); self.assets=json.loads((self.root/'assets.json').read_text()); s,e=np.datetime64(start),np.datetime64(end); P=[]
        for p in sorted((self.root/'hist').glob('*.npz'))+sorted((self.root/'live').glob('*.npz')):
            if len(p.stem)==4:
                if int(p.stem)<int(start[:4]) or int(p.stem)>int(end[:4]): continue
                z=np.load(p); d=z['days'].astype('datetime64[D]')
            else:
                d=np.array([p.stem],dtype='datetime64[D]')
                if d[0]<s or d[0]>e: continue
                z=np.load(p)
            k=(d>=s)&(d<=e)
            if k.any(): P.append((d,k,z))
        self.days=np.concatenate([d[k] for d,k,_ in P]) if P else np.zeros(0,'datetime64[D]')
        if (np.diff(self.days).astype(int)<=0).any(): raise ValueError('дни в хранилище повторяются или идут не по порядку')
        self.T=len(self.days); self.g={}; self.w={}; ix={str(d):i for i,d in enumerate(self.days)}; self.snap={ix[q.stem]:q for q in sorted((self.root/'late').glob('????-??-??.npz')) if q.stem in ix}; y=self.days.astype('datetime64[Y]').astype(int)+1970; self.year=y; self.month=self.days.astype('datetime64[M]').astype(int)
        for g in groups:
            A=self.assets[g]; n=len(A['t']); fs=(fields or {}).get(g) or (F6+(('N',) if g=='fnd' else ())); q=np.ones(n,bool)
            if trim:                                   # бумаги без единой цены за срок в память не берём; номера в памяти свои, в файлах — постоянные
                q[:]=False
                for d,k,z in P: a=z[f'{g}_C']; a=a[None] if a.ndim==1 else a[k]; q[:a.shape[1]]|=np.isfinite(a).any(0)
            w=np.flatnonzero(q); self.w[g]=w; X={}
            for f in fs:
                x=np.full((self.T,len(w)),np.nan,np.float32); i=0
                for d,k,z in P:
                    m=int(k.sum()); nm=f'{g}_{f}'
                    if nm in z.files: a=z[nm]; a=a[None] if a.ndim==1 else a[k]; h=w<a.shape[1]; x[i:i+m,h]=a[:,w[h]]
                    i+=m
                X[f]=x
            self.g[g]=Group(g,{a:[b[j] for j in w] for a,b in A.items()} if not q.all() else A,X)
    def late(self,t,g):
        """снимок до закрытия дня t по бумагам группы g: {P, H, L, V} или None. snap[t] — путь к файлу либо готовый словарь (списки до закрытия кладут туда сегодняшний снимок)"""
        q=self.snap.get(t)
        if q is None: return None
        z=q if isinstance(q,dict) else np.load(q); w=self.w[g]; o={}
        for f in 'PHLV': a=z[f'{g}_{f}']; o[f]=np.where(w<len(a),a[np.minimum(w,len(a)-1)],np.nan).astype(float)
        o['H'],o['L']=np.fmax(o['H'],o['P']),np.fmin(o['L'],o['P']); return o
    def idx(self,date):
        """номер первого дня не раньше date"""
        return int(np.searchsorted(self.days,np.datetime64(date)))
class Group:
    def __init__(self,name,A,X): self.name,self.A,self.X=name,A,X; self.t=A['t']; self.n=len(self.t); self.ix={t:i for i,t in enumerate(self.t)}
    def __getattr__(self,f):
        X=self.__dict__.get('X') or {}
        if f in X: return X[f]
        raise AttributeError(f)
    def one(self,t):
        """ночь, день, сутки, закрытие одной бумаги рядами по дням"""
        if t not in self.ix:                          # бумаги нет в загруженном окне: пустой ряд, а не падение всего расчёта
            z=np.full(len(self.X['C']),np.nan); return dict(on=z,oc=z,cc=z,C=z,O=z,P=z,j=None)
        j=self.ix[t]; O,C,P=[self.X[k][:,j].astype(float) for k in('O','C','P')]; return dict(on=O/P-1,oc=C/O-1,cc=C/P-1,C=C,O=O,P=P,j=j)

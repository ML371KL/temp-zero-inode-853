"""Сборка: хранилище → сила, состояния, деньги, события → JSON для страницы.
build.py <хранилище> <куда> [--start 2014-01-01]. Полный пересчёт с 2015 года; наблюдения каждого правила сохраняются в <куда>/obs/<id>.csv — ежедневный прогон дописывает только новые дни (см. daily)."""
import sys,json,time,datetime as dt,csv; from pathlib import Path; import numpy as np
from store import Store; from ctx import Ctx; from ext import Ext; import rules as ru,measure as ms,strength as sg,filter as ft,states as st,plan,cal
H=Path(__file__).resolve().parent; A='2015-01-01'
def r_(x,n=0): return None if x is None or not np.isfinite(x) else round(float(x),n) if n else int(round(float(x)))
def weight(K,n): return ms.weight(n,K['sw'],K['sb']) if 'sw' in K else np.ones(len(n))
def eta(p,v,per,J0,true,s0,goal,hz=ft.HZ,weeks=260,n=400,seed=0):
    """сколько недель до состояния goal, если настоящая сила с сегодняшнего дня равна true: медиана и 80-й процентиль в месяцах; None — не раньше чем через пять лет"""
    rg=np.random.default_rng(seed); G=ft.G; k=per/52; P=np.tile(p,(n,1)); h=1-np.exp(-hz/52); W=k/v; S=[dict(s0) for _ in range(n)]; o=np.full(n,np.inf); j=np.array([J0*max(0,1-i/104)+W*min(i,104) for i in range(1,weeks+1)]); sd=(v/k)**.5; z=true+sd*rg.standard_t(5,(n,weeks))/(5/3)**.5
    if j.max()<st.T['need']: return None
    for i in range(weeks):
        P=(1-h)*P+h*ft.PR; e=np.clip((z[:,[i]]-G)/sd,-ft.CL,ft.CL); P=P*np.exp(-.5*e*e); P/=P.sum(1,keepdims=True); d=P[:,G<=1e-9].sum(1); q=P[:,G<=.5+1e-9].sum(1)
        for a in range(n): S[a]=st.step(S[a],d[a],q[a],j[i]); o[a]=min(o[a],i+1) if S[a]['st'] in goal else o[a]
        if np.isfinite(o).mean()>.85: break
    m=np.quantile(o,[.5,.8],method='higher')*12/52; return [r_(m[0]) if np.isfinite(m[0]) else None,r_(m[1]) if np.isfinite(m[1]) else None]
def rule(k,c,X,K,i0,ex=None):
    q=K['rules'][k]; z=ru.FN[k](c,X); w=weight(q,z['n']); return finish(k,q,z['t'],z['y'],z['n'],w,z,c.D,c.T,i0,ex)
def week_only(R,D):
    """слово состояния меняется только после последнего торгового дня недели: если неделя не закончена, у последней точки остаётся слово прошлой"""
    e=D[R[-1][0]].astype(object); n=cal.nxt(e)
    if len(R)>1 and n.isocalendar()[:2]==e.isocalendar()[:2]: R=R[:-1]+[R[-1][:-1]+(R[-2][-1],)]
    return R,R[-1][-1]
def finish(k,q,t,y,n,w,z,D,T,i0,ex):
    """всё, что нужно странице по одному правилу"""
    meta=next(r for r in ru.R if r[0]==k); a=max(i0,int(t[0])); cost=ex.get('usd_cost',q['usd_cost']) if ex else q['usd_cost']; be=cost/q['usd'] if cost is not None and q['usd'] else None; R,p,(zz,v,tt)=sg.run(t,y,w,q,D,a,be); last=R[-1]; s,lo,hi,dead,half,pay,J,state=last[1:]; R,state=week_only(R,D); ds=lambda i:str(D[i]); ch=[(ds(R[i][0]),R[i-1][-1],R[i][-1]) for i in range(1,len(R)) if R[i][-1]!=R[i-1][-1]]; g=t>=a; t,y,n,w=t[g],y[g],n[g],w[g]
    m=D[t].astype('datetime64[M]').astype(int); Q=[]
    for u in np.unique(m//3): i=m//3==u; V=1/(1/v[i]); mu=np.average(y[i],weights=1/v[i]); Q.append([f'{1970+u//4}-{u%4+1}',r_(mu*1e4,1),r_((1/v[i]).sum()**-.5*q['ref']*1e4,1),int(n[i].sum())])
    c=np.nan_to_num(z['c'])                      # издержки по дням: расчётные; есть замер — приводим к нему, а у правила без расчётных кладём поровну на каждую сделку
    if ex and 'usd_cost' in ex:
        if q['usd_cost']: c=c*cost/q['usd_cost']
        else: c=np.zeros(len(c)); c[t]=cost/q['per_year']/1e5
    net=(z['g']-c)*1e5; mm=D.astype('datetime64[M]').astype(int); M=[[str(np.datetime64(int(u),'M')),r_(net[(mm==u)&(np.arange(T)>=a)].sum())] for u in np.unique(mm[a:T])]; yr=net[max(a,T-252):T].sum() if cost is not None else None; S0=dict(st=state,last=next((x for x in reversed([r[-1] for r in R]) if x!=st.LOW),st.LOW),age=0); vn=float(np.median(v[-min(60,len(v)):])); per=q['per_year']; slow=q['info']<1.77
    ev=[[ds(t[i]),r_(y[i]*100,2),int(n[i])] for i in range(max(0,len(t)-12),len(t))][::-1]; e=z.get('ev'); tr=[]
    if e is not None and 'a' in e and len(e['t']):
        j=np.flatnonzero(e['q']>0); L=e['t'][j].max() if len(j) else -1; j=j[e['t'][j]==L]; tr=[[str(D[L+z.get('off',0)]),z['names'][int(e['a'][i])],int(e['sd'][i]),r_(e['x'][i]*100,2)] for i in j[np.argsort(-np.abs(e['x'][j]))][:10]] if 'names' in z else []
    return dict(id=k,grp=meta[2],name=meta[3],what=meta[4],hold=meta[5],unit=meta[6],state=state,since=ch[-1][0] if ch else ds(R[0][0]),prev=ch[-1][1] if ch else None,s=r_(s*100),lo=r_(lo*100),hi=r_(hi*100),dead=r_(dead,3),be=r_(be*100) if be is not None else None,pay=r_(pay,2),ref=r_(q['ref']*1e4,1),eff=r_(s*q['ref']*1e4,1),cost=ex['round_bps'] if ex and 'round_bps' in ex else r_(be*q['ref']*1e4,1) if be is not None else None,cost_src='замер' if ex and 'usd_cost' in ex else 'расчёт',cost_text=ex.get('text') if ex else None,note=ex.get('note') if ex else None,usd=[r_((x-be)*q['usd'],-2) if be is not None else None for x in(s,lo,hi)],usd12=r_(yr,-2) if yr is not None else None,info=r_(q['info'],2),per_year=r_(per),slow=slow,need_years=r_(6.25/q['info']**2,1),eta_gone=None if slow or state==st.DEAD else eta(p,vn,per,J,0.,S0,(st.DEAD,)),eta_back=None if slow or state!=st.DEAD else eta(p,vn,per,J,.8,S0,(st.BACK,st.OK)),weekly=dict(d=[ds(r[0]) for r in R],s=[r_(r[1]*100) for r in R],lo=[r_(r[2]*100) for r in R],hi=[r_(r[3]*100) for r in R]),states=[[ds(R[0][0]),R[0][-1]]]+[[d,b] for d,_,b in ch],quarters=Q,months=M,last=ev,trades=tr,first=ds(a),upto=ds(int(t[-1])))
WIN=1000     # торговых дней в памяти у ежедневного прогона: хватает самому длинному правилу (утро после отчёта — шесть прошлых отчётов и год сравнения)
def save_obs(out,k,D,z,i0,after=None):
    """дневник наблюдений правила: только дописывание. after — дописать дни строго позже этой даты"""
    f=out/f'obs/{k}.csv'; g=out/f'obs/{k}.money.csv'; new=lambda d: after is None or d>after; m='w' if after is None else 'a'
    with open(f,m) as h: W=csv.writer(h); (W.writerow(['date','y','n']) if after is None else None); W.writerows([str(D[t]),f'{y:.8f}',int(n)] for t,y,n in zip(z['t'],z['y'],z['n']) if t>=i0 and new(str(D[t])) and not(k in OPEN and t==len(D)-1))
    with open(g,m) as h: W=csv.writer(h); (W.writerow(['date','gross','cost']) if after is None else None); W.writerows([str(D[t]),f"{z['g'][t]:.8f}",f"{z['c'][t]:.8f}"] for t in range(i0,len(D)) if new(str(D[t])))
def load_obs(out,k,D):
    """наблюдения и деньги из дневника, приведённые к календарю D. Файлы только дописываются; у денег строка с той же датой ниже по файлу — уточнение, побеждает последняя"""
    a=sorted({r['date']:r for r in csv.DictReader(open(out/f'obs/{k}.csv'))}.items()); b=list(csv.DictReader(open(out/f'obs/{k}.money.csv'))); ix={str(d):i for i,d in enumerate(D)}; g,c=np.zeros(len(D)),np.zeros(len(D))
    for r in b: i=ix[r['date']]; g[i],c[i]=float(r['gross']),float(r['cost'])
    return dict(t=np.array([ix[d] for d,_ in a],int),y=np.array([float(r['y']) for _,r in a]),n=np.array([float(r['n']) for _,r in a]),g=g,c=c)
TAIL=60      # столько последних дней ежедневный прогон сверяет с дневником: итог месяца, сделка перед отсечкой и часовые бары становятся известны позже своего дня
OPEN=('vix',) # последняя сделка может быть не закончена: наблюдение последнего дня показываем, но в дневник не пишем
def add_obs(out,k,D,z,al):
    """ежедневный прогон: дописать недостающие наблюдения хвоста и уточнить деньги; записанное не меняем. Возвращает (сколько дописано, сколько прежних наблюдений вышло бы другими)"""
    f,g=out/f'obs/{k}.csv',out/f'obs/{k}.money.csv'; F={r['date']:float(r['y']) for r in csv.DictReader(open(f))}; G={r['date']:(float(r['gross']),float(r['cost'])) for r in csv.DictReader(open(g))}; lo=str(D[max(0,len(D)-TAIL)]); z['open']=[]; add=[]; ch=0
    for t,y,n in zip(z['t'],z['y'],z['n']):
        d=str(D[t])
        if d<lo: continue
        if d in F: ch+=abs(F[d]-y)>2e-5+2e-2*abs(y); continue
        (z['open'] if k in OPEN and t==len(D)-1 else add).append((d,y,n))
    with open(f,'a') as h: csv.writer(h).writerows([d,f'{y:.8f}',int(n)] for d,y,n in add)
    with open(g,'a') as h: csv.writer(h).writerows([d,f"{z['g'][t]:.8f}",f"{z['c'][t]:.8f}"] for t,d in enumerate(map(str,D)) if d>=lo and (d not in G or max(abs(np.nan_to_num(G[d][0]-z['g'][t])),abs(np.nan_to_num(G[d][1]-z['c'][t])))>1.5e-8))
    return len(add),ch
def main(root,out,start='2014-01-01',only=None,asof=None,daily=False,hold=(),report=None):
    """полный пересчёт или ежедневный прогон (daily): в памяти WIN последних дней, прошлое — из дневника наблюдений.
    hold — правила, у которых сегодня нет входа: показываем прежние наблюдения, новых не пишем (догонят, когда вход придёт). report — словарь, куда сложить счётчики дневника"""
    ru.hots.__defaults__[0].clear()             # память «горячих» привязана к адресу хранилища: у второго расчёта в том же процессе адрес мог совпасть
    t0=time.time(); out=Path(out); (out/'sig').mkdir(parents=True,exist_ok=True); (out/'obs').mkdir(exist_ok=True); K=json.loads((H/'rules.json').read_text()); end=asof or '2100-01-01'; FL={'prf':('C','V','P')}
    if daily: al=Store(root,'2014-01-01',end,groups=()).days; S=Store(root,str(al[max(0,len(al)-WIN)]),end,fields=FL)
    else: S=Store(root,start,end,fields=FL); al=S.days
    c=Ctx(S); X=Ext(root); i0=int(np.searchsorted(al,np.datetime64(A))); off=len(al)-S.T; ex=json.loads((H/'execution.json').read_text()) if (H/'execution.json').exists() else {}; O=[]; print(f'хранилище: {S.T} дней, {c.N} акций, до {c.D[-1]}; {time.time()-t0:.0f} с',flush=True)
    for k in ru.IDS:
        if only and k not in only: continue
        q=K['rules'][k]; names=c.k.t; z=dict(ev=None) if daily and k in hold else ru.FN[k](c,X)
        if daily:
            if k not in hold: r_k=add_obs(out,k,c.D,z,al); report.__setitem__(k,r_k) if report is not None else None
            y=load_obs(out,k,al)
            for d,v,n in z.get('open',[]): y['t'],y['y'],y['n']=np.r_[y['t'],len(al)-1],np.r_[y['y'],v],np.r_[y['n'],n]
            y.update(ev=z['ev'],now=z.get('now')); z=y
        else: save_obs(out,k,c.D,z,max(i0-off,0))
        z['names']=names; z['off']=off if daily else 0; r=finish(k,q,z['t'],z['y'],z['n'],weight(q,z['n']),z,al,len(al),i0,ex.get(k)); O.append(r); json.dump(r,open(out/f'sig/{k}.json','w'),ensure_ascii=False,separators=(',',':'))
    s=X.series(); import sig_fund as sf; vx,v3=sf.series(c,s,'VIX'),sf.series(c,s,'VIX3M'); from ctx import rmean,rsd; zv=(vx[-1]-rmean(vx,252,200)[-1])/rsd(vx,252,200)[-1]; now=c.D[-1].astype(object); N=plan.nexts(now,X.news(),vx[-1],v3[-1],bool(vx[-1]>=25 or zv>=1.5))
    for r in O: a,b,w=N[r['id']]; r['next']=[str(a) if a else None,str(b) if b else None,w]
    short=lambda r:{k:v for k,v in r.items() if k not in('weekly','quarters','months','last','trades','states')}|dict(spark=r['weekly']['s'][-104::2]); cut=str(c.D[-1]-np.timedelta64(120,'D')); chg=sorted([[d,r['id'],r['name'],r['states'][i-1][1],b] for r in O for i,(d,b) in enumerate(r['states']) if i and d>=cut],reverse=True); P=dict(version=K['version'],code=K['code_sha256'][:12],asof=str(c.D[-1]),built=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),rules=[short(r) for r in O],changes=chg,vix=[r_(vx[-1],2),r_(v3[-1],2),r_(zv,2)]); json.dump(P,open(out/'panel.json','w'),ensure_ascii=False,separators=(',',':')); print(f'готово: {len(O)} правил, {time.time()-t0:.0f} с'); return P
if __name__=='__main__': a=sys.argv; main(a[1],a[2],daily='daily' in a[3:])

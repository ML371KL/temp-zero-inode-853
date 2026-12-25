"""Проверки движка. Запуск: python -m unittest discover -s engine/tests (хранилище — переменная STORE, готовый полный прогон для сверки — OUT).
Главные: (1) без подглядывания — обрезанные по дате данные дают те же наблюдения, а отбор на закрытии не видит цены закрытия; (2) ежедневный прогон на 1000 днях даёт то же, что полный пересчёт; (3) крупный убыток снижает силу."""
import copy,csv,os,sys,unittest,datetime as dt; from pathlib import Path; H=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(H)); import numpy as np
import cal,ctx,filter as ft,states as st,strength as sg,measure as ms,rules as ru,sig_adr as sa,sig_day as sd,sig_evt as se,sig_fund as sf,sig_hot as sh,build; from store import Store; from ctx import Ctx,rmed,rstd; from ext import Ext
ROOT=Path(os.environ.get('STORE',H.parent/'research/data/store')); W=lambda f:__import__('warnings').simplefilter('ignore')
class Math(unittest.TestCase):
    def test_calendar(self):
        D=[x.astype(object) for x in Store(ROOT,'2014-01-01',groups=()).days]; self.assertEqual(D,cal.days(D[0],D[-1])); self.assertTrue(cal.half(dt.date(2026,12,24))); self.assertEqual(str(cal.shift(dt.date(2026,12,31),-2)),'2026-12-29')
    def test_rolling(self):
        r=np.random.default_rng(0); x=r.normal(size=(90,7)).astype(np.float32); x[r.random(x.shape)<.2]=np.nan; a=rmed(x,20,10); b=rstd(x*.05,63,38)
        for i in(30,70,89):
            for j in range(7):
                w=x[max(0,i-19):i+1,j]; w=w[np.isfinite(w)]; e=np.median(w) if len(w)>=10 and np.isfinite(x[i,j]) else np.nan; np.testing.assert_allclose(a[i,j],e,rtol=1e-5); u=x[max(0,i-62):i+1,j]*.05; u=u[np.isfinite(u)]; np.testing.assert_allclose(b[i,j],np.std(u) if len(u)>=38 else np.nan,rtol=1e-3)
    def test_filter_bayes(self):
        self.assertAlmostEqual(ft.PR.sum(),1); p=ft.PR.copy(); z,v=.8,.04; q=ft.step(p,1/252,z,v); h=1-np.exp(-ft.HZ/252); m=((1-h)*p+h*ft.PR)*np.exp(-.5*((z-ft.G)/v**.5)**2); np.testing.assert_allclose(q,m/m.sum()); s=ft.stats(q,be=.5); self.assertTrue(s['lo'][0]<s['m'][0]<s['hi'][0]); q=ft.step(q,60.); np.testing.assert_allclose(q,ft.PR,atol=1e-9)
    def test_filter_finds_zero_and_one(self):
        r=np.random.default_rng(1)
        for tr,f in((0.,lambda s:s['dead'][0]>.5),(1.,lambda s:s['dead'][0]<.02)):
            p=ft.PR.copy()
            for x in r.normal(tr,3.,1500): p=ft.step(p,1/252,x,9.)
            self.assertTrue(f(ft.stats(p)),tr)
    def test_outlier_moves_to_its_side(self):
        """выброс двигает силу в свою сторону при любой нынешней вере и любом шуме, какой бывает у правил; дальше CL шумов — уже не сильнее"""
        r=np.random.default_rng(3); m=lambda p:float(p@ft.G)
        for sd in(.8,1.4,2.2,4.,8.):
            for c in(0.,.3,.7,1.,1.5):
                p=np.exp(-.5*((ft.G-c)/.3)**2); p/=p.sum()
                for z in(4,8,40): a,b=ft.step(p,1e-9,1-z*sd,sd**2),ft.step(p,1e-9,1+z*sd,sd**2); self.assertLess(m(a),m(p)-1e-4); self.assertGreater(m(b),m(p)+1e-4)
                np.testing.assert_allclose(ft.step(p,1e-9,1-ft.CL*sd,sd**2),ft.step(p,1e-9,1-50*sd,sd**2)); self.assertLess(m(ft.step(p,1e-9,1-2*sd,sd**2)),m(ft.step(p,1e-9,1-1*sd,sd**2)))
    def test_reference_counts_outliers_like_filter(self):
        """опора — то же урезанное среднее: выброс в опоре весит ровно столько, сколько в фильтре, и сила при обычных днях — 100 %"""
        r=np.random.default_rng(4); y=r.normal(.001,.01,2000); y[500]=-.5; y[900]=.3; w=np.ones(2000); t=np.arange(2000); K=sg.calibrate(t,y,w,0,2000); v=sg.noise(y,w,K['ref'],K['s2']); x=K['ref']*ft.trim(y/K['ref'],v**.5/K['ref']); self.assertAlmostEqual(K['ref'],(x/v).sum()/(1/v).sum(),9); self.assertLess(abs(x[500]-K['ref']),2.51*v[500]**.5)
        z=y.copy(); z[500]=-5.; self.assertAlmostEqual(sg.calibrate(t,z,w,0,2000)['ref'],K['ref'],9); z[500]=.001; self.assertGreater(sg.calibrate(t,z,w,0,2000)['ref'],K['ref'])
    def test_noise_is_causal(self):
        r=np.random.default_rng(2); y=r.normal(.001,.01,300); w=np.ones(300); a=sg.noise(y,w,.001,1e-4); y2=y.copy(); y2[200:]*=9; b=sg.noise(y2,w,.001,1e-4); np.testing.assert_array_equal(a[:201],b[:201])
    def test_alone_has_no_memory(self):
        r=np.random.default_rng(5); y=r.normal(.002,.01,63); v=np.full(63,1e-4); m,lo,hi=sg.alone(y,v,.002); self.assertAlmostEqual(m,y.mean()/.002); self.assertAlmostEqual((hi-lo)/2,1.2816*max(1e-2,y.std())/63**.5/.002,6)
class States(unittest.TestCase):
    def go(self,*q,s=None):
        s=s or st.new(); return [(s.update(st.step(s,*x)),s['st'])[1] for x in q]
    def test_path(self):
        self.assertEqual(self.go((.05,.3,9),(.2,.3,9),(.3,.5,9),(.3,.5,9),(.3,.5,9),(.2,.4,9),(.08,.4,9),(.2,.85,9),(.2,.6,9),(.55,.9,9),(.4,.8,9),(.2,.6,9),(.09,.4,9),(.04,.3,9)),['жив','жив','жив','жив','под вопросом','под вопросом','жив','слабеет','слабеет','не виден','не виден','под вопросом','под вопросом','вернулся']); s=st.new(st.DEAD,st.DEAD); self.assertEqual(self.go(*[(.04,.3,9)]*28,s=s)[-1],'жив')
    def test_low_only_when_data_is_few(self):
        """«мало данных» зависит только от числа данных: при достаточных данных этого слова нет ни при какой вероятности"""
        r=np.random.default_rng(0)
        for J,few in((3.,True),(9.,False)):
            w=set(self.go(*[(d,min(1,d+u),J) for d,u in zip(r.random(500),r.random(500)*.5)])); self.assertEqual(w=={'мало'},few); self.assertEqual('мало' in w,few)
        self.assertEqual(self.go((.05,.3,7),(.05,.3,5.5),(.05,.3,4.9),(.05,.3,5.5),(.05,.3,6.3)),['жив','жив','мало','мало','жив'])
    def test_ask_does_not_flicker(self):
        """вероятность болтается вокруг порога: слово не прыгает туда-сюда; неделя-другая сомнения слова не меняет"""
        r=np.random.default_rng(1); w=self.go(*[(d,.5,20.) for d in .25+r.normal(0,.05,520)]); self.assertLessEqual(sum(a!=b for a,b in zip(w,w[1:])),2); self.assertEqual(set(self.go((.05,.3,9),*[(.3,.5,9),(.3,.5,9),(.2,.5,9)]*20)),{'жив'})
        x=0.; d=[]
        for e in r.normal(0,.35,5200): x=.97*x+e; d.append(1/(1+np.exp(1.6-x)))
        w=self.go(*[(p,min(1,p+.35),20.) for p in d]); back=sum(w[i]=='под вопросом' and w[i-1]=='жив' and 'жив' in w[i:i+4] for i in range(1,len(w)-4)); ask=sum(w[i]=='под вопросом' and w[i-1]!='под вопросом' for i in range(1,len(w))); self.assertGreater(ask,20); self.assertLess(back,.1*ask)
class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(k):
        W(0); np.seterr(all='ignore'); k.X=Ext(ROOT); D=Store(ROOT,'2014-01-01',groups=()).days; k.D=D; k.full=Ctx(Store(ROOT,str(D[-1000]))); k.cut=Ctx(Store(ROOT,str(D[-1000]),'2026-08-14')); k.Z={i:ru.FN[i](k.full,k.X) for i in ru.IDS}
    def test_no_lookahead(self):
        """то, что посчитано по данным до 14.08.2026, не меняется, когда данные продолжились; последние 11 дней у долгих сделок ещё не закрыты"""
        n=self.cut.T
        for i in ru.IDS:
            a,b=self.Z[i],ru.FN[i](self.cut,self.X); f=lambda z:{int(t):(y,m) for t,y,m in zip(z['t'],z['y'],z['n']) if t<n-1}; p,q=f(a),f(b); self.assertEqual(sorted(p),sorted(q),i); np.testing.assert_allclose([p[t][0] for t in p],[q[t][0] for t in p],rtol=1e-4,atol=1e-9,err_msg=i)
    def test_short_window_equals_full(self):
        """последние 120 дней на окне 1000 дней совпадают с полным пересчётом из дневника наблюдений (переменная OUT)"""
        o=Path(os.environ.get('OUT','-'))/'obs'
        if not o.exists(): self.skipTest('нет полного прогона')
        for i in ru.IDS:
            r={x['date']:float(x['y']) for x in csv.DictReader(open(o/f'{i}.csv')) if x['date']>=str(self.D[-120])}; z=self.Z[i]; q={str(self.full.D[t]):y for t,y in zip(z['t'],z['y']) if t>=1000-120}; self.assertEqual(sorted(r),sorted(q),i); np.testing.assert_allclose([r[d] for d in sorted(r)],[q[d] for d in sorted(r)],atol=2e-5,rtol=2e-2,err_msg=i)
    def test_signs(self):
        for i in ru.IDS: z=self.Z[i]; self.assertTrue((np.nan_to_num(z['c'])>=-1e-12).all(),i); self.assertTrue((z['q']>=-1e-12).all(),i); self.assertTrue(np.isfinite(z['y']).all(),i); self.assertTrue((np.abs(z['y'])<1.5).all(),i)
class Neighbours(unittest.TestCase):
    """«Соседи»: книга — ровно простое правило C1; слово не лучше, чем у самих сделок C1"""
    @classmethod
    def setUpClass(k):
        W(0); np.seterr(all='ignore'); D=Store(ROOT,'2014-01-01',groups=()).days; k.c=Ctx(Store(ROOT,str(D[-420]))); k.E=sd.peers(k.c); k.cut=Ctx(Store(ROOT,str(D[-420]),str(D[-30])))
    @staticmethod
    def plain(c,t):
        """C1, записанное в лоб по исходному тексту (search2/agents/earnings/rule_C1.py, rule_C2.py), без матриц и кольца: {бумага: ожидаемый ход в ско}"""
        def cells(d):
            a,p,v=[np.asarray(z[d-1],float) for z in(c.ADV,c.k.C,c.VOL)]; q=[s for s in range(c.N) if a[s]>=1e6 and p[s]>=2 and np.isfinite(v[s])]
            if len(q)<200: return {}
            place=lambda z,k: {s:i*k//len(q) for i,s in enumerate(sorted(q,key=lambda s:(z[s],s)))}; b,g=place(v,10),place(a,3); return {s:(b[s],g[s]) for s in q}
        def over(m,d,Q):
            r={s:float(m[d,s]) for s in Q if np.isfinite(m[d,s])}; cl=lambda x: min(max(x,-.5),.5); al=np.mean([cl(x) for x in r.values()]) if r else 0.; G={}
            for s,x in r.items(): G.setdefault(Q[s],[]).append(cl(x))
            return {s:x-(np.mean(G[Q[s]]) if len(G[Q[s]])>=8 else al) for s,x in r.items()}
        H=np.zeros((252,c.N)); cl=lambda x: min(max(x,-.15),.15)
        for i,d in enumerate(range(t-252,t)):
            Q=cells(d)
            for m in(c.ON,c.OC):
                for s,x in over(m,d,Q).items(): H[i,s]+=cl(x)
        a,p,v=[np.asarray(z[t-1],float) for z in(c.ADV,c.k.C,c.VOL)]; g=over(c.ON,t,cells(t)); L=[s for s in g if a[s]>=2e7 and p[s]>=5]; Z={s:g[s]/max(v[s],.008) for s in L}; src=sorted((s for s in L if abs(Z[s])>1.5 and .03<abs(g[s])<.5 and a[s]>=3e7),key=lambda s:-a[s])[:150]; o={}
        if len(L)<300: return o
        for s in L:
            if s in src or a[s]<5e7: continue
            K={j:np.corrcoef(H[:,j],H[:,s])[0,1] for j in src}; b=max((K[j]*min(max(Z[j],-6),6) for j in src if K[j]>.15),key=abs,default=0.)
            if abs(b)>1.5: o[s]=b
        return dict(sorted(o.items(),key=lambda x:-abs(x[1]))[:10])
    def test_book_is_the_plain_rule(self):
        E,c=self.E,self.c; T=np.unique(E['t']); self.assertGreater(len(T),40)
        for t in(T[3],T[len(T)//2],T[-1]):
            P=self.plain(c,int(t)); j=np.flatnonzero(E['t']==t); y={int(E['a'][i]):float(E['e'][i]*E['sd'][i]/c.VOL[t-1,E['a'][i]]) for i in j}; P={s:x for s,x in P.items() if np.isfinite(c.OC[t,s])}; self.assertEqual(set(P),set(y)); [self.assertLess(abs(y[s]/P[s]-1),1e-3) for s in P]
    def test_book_money(self):
        """до десяти бумаг по $5 тыс.; деньги дня — ход сделок минус остаток против SPY, комиссия, удар и хедж"""
        E,c=self.E,self.c; self.assertLessEqual(np.bincount(E['t']).max(),10); self.assertTrue((E['q']==5000).all()); z=ru.FN['peers'](c,None); t=int(E['t'][-1]); j=E['t']==t; a,s,p,A=E['a'][j],E['sd'][j],np.asarray(c.k.C[t-1],float)[E['a'][j]],np.asarray(c.ADV[t-1],float)[E['a'][j]]; big=np.isin(np.array(c.k.A['ex'])[a],['NYSE','NYSEMKT','NYSEARCA'])
        self.assertAlmostEqual(z['g'][t]*1e5,float((5000*s*np.asarray(c.OC[t],float)[a]).sum()-5000*s.sum()*c.spy['oc'][t]),6); self.assertAlmostEqual(z['c'][t]*1e5,float((5000*(2*(.0054/p+.3e-4)+(np.where(big,8,20)+2)*1e-4*np.sqrt(5000/A/2e-4))).sum()+abs(5000*s.sum())*1e-4),6); self.assertEqual(int(round(z['q'][t]/ru.OWN['peers'])),int(j.sum()))
    def test_book_has_no_lookahead(self):
        f=lambda E,n: {(int(t),int(a)):(round(float(x),6),round(float(e),6)) for t,a,x,e in zip(E['t'],E['a'],E['x'],E['e']) if t<n}; n=self.cut.T; P,Q=f(self.E,n),f(sd.peers(self.cut),n); self.assertTrue(P); nm=lambda c,D: {(t,c.k.t[a]):v for (t,a),v in D.items()}; self.assertEqual(nm(self.c,P),nm(self.cut,Q))
    def test_word_is_not_better_than_the_trades(self):
        """сделки книги «не видны» — не видно и правило, как бы ни был жив широкий срез; сделки в порядке — слово прежнее; сила и полоса — всегда по срезу"""
        r=np.random.default_rng(6); n=1300; D=np.busday_offset('2020-01-01',np.arange(n),roll='forward'); t=np.arange(n); y=r.normal(.001,.004,n); w=np.ones(n); K=sg.calibrate(t,y,w,0,n); go=lambda own=None: sg.run(t,y,w,K,D,0,own=own)[0]; A=go(); e=[x[0] for x in A]; bad=go({i:.05 if i<900 else .9 for i in e}); good=go({i:.01 for i in e}); self.assertEqual([x[1:4] for x in A],[x[1:4] for x in bad]); self.assertEqual([x[-1] for x in A],[x[-1] for x in good]); self.assertEqual({x[-1] for x in bad if x[0]>930},{st.DEAD}); self.assertEqual({x[-1] for x in A if x[0]>930},{st.OK})
    def test_trades_from_money(self):
        """второй ключ читает сделки книги из денег дня: тот же ход и то же число, что в самих сделках, и после записи в файл"""
        z=ru.FN['peers'](self.c,None); g,q=[np.array([float(f'{x:.8f}') for x in z[k]]) for k in 'gq']; t,y,n=ms.own(g,q,ru.OWN['peers']); u,i=np.unique(self.E['t'],return_inverse=True); np.testing.assert_array_equal(t,u); np.testing.assert_array_equal(n,np.bincount(i)); np.testing.assert_allclose(y,np.bincount(i,self.E['x'])/np.bincount(i),atol=1e-6)
class Closing(unittest.TestCase):
    """правила со входом на закрытии: бумаги выбирает снимок 15:40, а не цена, по которой входим"""
    @classmethod
    def setUpClass(k):
        W(0); np.seterr(all='ignore'); k.X=Ext(ROOT); D=Store(ROOT,'2014-01-01',groups=()).days; k.start=str(D[-700]); S=Store(ROOT,k.start); S.snap={}; e=[t for t in range(S.T-60,S.T-15) if S.month[t+1]!=S.month[t]]; k.days=[S.T-9,e[-1]]; k.base=k.snaps(S,k.days); k.A=k.play({},())
    @classmethod
    def snaps(k,S,days,noise=0.,seed=0):
        """снимок, равный закрытию (noise=0) или отстоящий от него: словари в постоянной нумерации бумаг"""
        r=np.random.default_rng(seed); o={}
        for t in days:
            o[t]={}
            for g in S.g:
                x={f:np.asarray(S.g[g].X[f][t],float) for f in 'CHLV'}; P=x['C']*np.exp(noise*r.normal(size=len(x['C']))); z=dict(P=P,H=np.fmax(x['H'],P),L=np.fmin(x['L'],P),V=x['V']*ctx.LATE_V)
                for f in 'PHLV': a=np.full(int(S.w[g].max())+1,np.nan); a[S.w[g]]=z[f]; o[t][f'{g}_{f}']=a
        return o
    @classmethod
    def play(k,snap,shift,seed=0):
        """сделки правил; snap — снимки, shift — дни, у которых испорчены официальные закрытие, размах и оборот (вчерашнее закрытие следующего дня в файле своё, поэтому ход сделки прежний)"""
        S=Store(ROOT,k.start); S.snap=snap; r=np.random.default_rng(seed)
        for t in shift:
            for g in S.g:
                X=S.g[g].X; m=np.exp(.03*r.normal(size=X['C'].shape[1])).astype(np.float32); X['C'][t]*=m; X['H'][t]=np.fmax(X['H'][t],X['C'][t]); X['L'][t]=np.fmin(X['L'][t],X['C'][t]); X['V'][t]*=np.exp(.5*r.normal(size=len(m))).astype(np.float32)
        c=Ctx(S); E=ru.FN['adr'](c,k.X)['ev']; N=sh.hot(c,np.load(ru.M/'hot.npz'),t0=S.T-70)[0]; ev=lambda E:{(int(a),int(b),int(s)) for a,b,s in zip(E['t0'],E['a'],E['sd'])}; f=c.f; j=np.array([f.ix[t] for t in('SPY','QQQ','IWM')]); return dict(adr=ev(E),hot=ev(N),funds={(t,i,int(b<.2)) for i in range(3) for t,b in enumerate(ctx.clv(c,f,j)[:,i])},prefs={(int(q[0]),int(q[4]),round(float(q[2]),7)) for q in sf.prefs(c)},T=S.T)
    def at(self,Z,k,t): return {x for x in Z[k] if x[0]==t}
    def test_snapshot_equal_to_close_changes_nothing(self):
        Z=self.play(self.base,()); d,e=self.days
        for k in('adr','hot'): self.assertTrue(self.at(self.A,k,d),k); self.assertEqual(self.at(Z,k,d),self.at(self.A,k,d),k)
        self.assertEqual(self.at(Z,'funds',d),self.at(self.A,'funds',d)); self.assertEqual(self.at(Z,'prefs',e),self.at(self.A,'prefs',e))
    def test_selection_does_not_see_the_close(self):
        """портим закрытие, размах и оборот дня решения: со снимком выбор прежний, без снимка — другой (проверка не пустая)"""
        S=Store(ROOT,self.start); n=self.snaps(S,self.days,.01,7); d,e=self.days; a,b,q=self.play(n,()),self.play(n,(d,)),self.play({},(d,))      # портим только день, который проверяем: на следующий день его закрытие уже известно и влиять обязано
        for k in('adr','hot','funds'): self.assertTrue(self.at(a,k,d),k); self.assertEqual(self.at(a,k,d),self.at(b,k,d),k)
        for k in('adr','hot'): self.assertNotEqual(self.at(q,k,d),self.at(self.A,k,d),k)
        self.assertEqual({x[1] for x in self.at(a,'prefs',e)},{x[1] for x in self.at(self.play(n,(e,)),'prefs',e)})
    @classmethod
    def picks(k,snap,day=None,seed=0,force=.03):
        """выбор каждого правила в день day: {правило: что выбрано и с каким исходом}. seed, force — порча официальных закрытия, размаха и оборота этого дня: мелкий шум, крупный шум или скачок втрое, который переносит бумагу через любые пороги цены"""
        S=Store(ROOT,k.start); S.snap=snap; r=np.random.default_rng(seed)
        if seed:
            for g in S.g:
                X=S.g[g].X; n=X['C'].shape[1]; m=(r.choice([.3,1.,3.],n) if force is None else np.exp(force*r.normal(size=n))).astype(np.float32); X['C'][day]*=m; X['H'][day]=np.fmax(X['H'][day],X['C'][day]); X['L'][day]=np.fmin(X['L'][day],X['C'][day]); X['V'][day]*=np.exp(1.*r.normal(size=n)).astype(np.float32)
        c=Ctx(S); ev=lambda E:sorted((int(a),int(s),bool(q>0),bool(e>0),round(float(x),6)) for t,a,s,q,e,x in zip(E['t0'],E['a'],E['sd'],E['q'],E['e'],E['x']) if t==day); row=lambda z:[(int(z['n'][day+1]),round(float(z['x'][day+1]),6),round(float(z['pg'][day+1]),7))]; o=dict(adr=ev(ru.FN['adr'](c,k.X)['ev']),hot_n=ev(sh.hot(c,np.load(ru.M/'hot.npz'),t0=S.T-90)[0]),exdiv=ev(se.exdiv(c,k.X.divs())),funds=row(sf.funds(c)),cef=row(sf.cef(c)),prefs=[(int(q[4]),round(float(q[2]),6)) for q in sf.prefs(c) if q[0]==day],rebal=[float(np.sign(sf.lead(c,k.X.series())[day]))]); return o
    def test_no_rule_sees_the_close_it_enters_at(self):
        """все правила со входом на закрытии, три дня решения и три конца месяца, на каждый — три порчи закрытия: при снимке 15:40 выбор и исход прежние. Календарным правилам (стык месяцев, казначейские, новости, опционы) бумаг выбирать не надо"""
        S=Store(ROOT,self.start); S.snap={}; e=[t for t in range(S.T-90,S.T-15) if S.month[t+1]!=S.month[t]][-3:]; D=sorted({S.T-9,S.T-25,S.T-41,*e}); n=self.snaps(S,D,.01,7); full={}
        for d in D:
            snap={d:n[d]}; a=self.picks(snap,d)
            for s,f in((1,.03),(2,.3),(3,None)):
                b=self.picks(snap,d,s,f)
                for r in a: self.assertEqual(a[r],b[r],(r,str(S.days[d]),s))
            for r in a: full[r]=full.get(r,0)+len(a[r])
        for r in('adr','hot_n','funds','cef','prefs','rebal'): self.assertTrue(full[r],r)      # проверка не пустая
    def test_correction_only_without_snapshot(self):
        """поправка на отбор вычитается ровно там, где снимка нет"""
        T=self.A['T']; c=type('C',(),{})(); c.T=T; c.D=Store(ROOT,self.start,groups=()).days; c.S=type('S',(),{'snap':{T-9:1}})(); t=np.arange(1,T); o=ru._asof(c,'adr',dict(t=t,y=np.zeros(T-1),g=np.ones(T),c=np.ones(T),q=np.ones(T))); L=ru.LATE['adr']; Z=np.load(ru.M/'late.npz')['adr']; D=c.D.astype(int); self.assertEqual(o['y'][T-9],0.); self.assertEqual(o['g'][T-8],1.); i=int(np.flatnonzero(~np.isin(D,Z[:,0]))[1]); self.assertAlmostEqual(o['y'][i-1],-L['y']); self.assertAlmostEqual(o['g'][i],L['g']); known=np.flatnonzero(np.isin(D,Z[:,0])); known=known[(known!=T-8)&(known>0)]
        if len(known): j=int(known[0]); self.assertAlmostEqual(o['y'][j-1],-Z[Z[:,0]==D[j],1][0])
class Page(unittest.TestCase):
    def test_word_about_money(self): self.assertEqual([build.pays(*x) for x in((.7,.5,.9,.4),(.6,.3,.9,.4),(.4,.3,.9,.4),(.39,.3,.9,.4),(.2,.1,.3,.4),(.2,.1,.3,None))],['окупается','на грани','на грани','скорее не окупается','не окупается','издержки не измерены'])
if __name__=='__main__': unittest.main()

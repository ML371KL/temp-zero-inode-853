"""Проверки движка. Запуск: python -m unittest discover -s engine/tests (хранилище — переменная STORE, по умолчанию research/data/store).
Главные: (1) без подглядывания — обрезанные по дате данные дают те же наблюдения; (2) ежедневный прогон на 1000 днях даёт то же, что полный пересчёт."""
import os,sys,json,unittest,tempfile,shutil,datetime as dt; from pathlib import Path; H=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(H)); import numpy as np
import cal,filter as ft,states as st,strength as sg,measure as ms,rules as ru; from store import Store; from ctx import Ctx,rmed,rstd; from ext import Ext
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
        self.assertAlmostEqual(ft.PR.sum(),1); p=ft.PR.copy(); z,v=.8,.04; q=ft.step(p,1/252,z,v); h=1-np.exp(-ft.HZ/252); m=((1-h)*p+h*ft.PR)*np.exp(-.5*np.clip((z-ft.G)/v**.5,-ft.CL,ft.CL)**2); np.testing.assert_allclose(q,m/m.sum()); s=ft.stats(q,be=.5); self.assertTrue(s['lo'][0]<s['m'][0]<s['hi'][0]); q=ft.step(q,60.); np.testing.assert_allclose(q,ft.PR,atol=1e-9)
    def test_filter_finds_zero_and_one(self):
        r=np.random.default_rng(1)
        for tr,f in((0.,lambda s:s['dead'][0]>.5),(1.,lambda s:s['dead'][0]<.02)):
            p=ft.PR.copy()
            for x in r.normal(tr,3.,1500): p=ft.step(p,1/252,x,9.)
            self.assertTrue(f(ft.stats(p)),tr)
    def test_states(self):
        s=dict(st=st.LOW,last=st.LOW,age=0); go=lambda *q:[(s.update(st.step(s,*x)),s['st'])[1] for x in q]
        self.assertEqual(go((.05,.3,9),(.2,.3,9),(.3,.5,9),(.08,.4,9),(.2,.85,9),(.2,.6,9),(.55,.9,9),(.4,.8,9),(.2,.6,9),(.09,.4,9),(.04,.3,9)),['жив','жив','мало','жив','слабеет','слабеет','не виден','не виден','мало','мало','вернулся']); self.assertEqual(go(*[(.04,.3,9)]*28)[-1],'жив'); self.assertEqual(go((.01,.1,6)),['мало'])
    def test_noise_is_causal(self):
        r=np.random.default_rng(2); y=r.normal(.001,.01,300); w=np.ones(300); a=sg.noise(y,w,.001,1e-4); y2=y.copy(); y2[200:]*=9; b=sg.noise(y2,w,.001,1e-4); np.testing.assert_array_equal(a[:201],b[:201])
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
        """последние 120 дней на окне 1000 дней совпадают с полным пересчётом из дневника наблюдений (если он уже собран)"""
        o=H.parent/'research/data/out/obs'
        if not o.exists(): self.skipTest('нет полного прогона')
        import csv
        for i in ru.IDS:
            r={x['date']:float(x['y']) for x in csv.DictReader(open(o/f'{i}.csv')) if x['date']>=str(self.D[-120])}; z=self.Z[i]; q={str(self.full.D[t]):y for t,y in zip(z['t'],z['y']) if t>=1000-120}; self.assertEqual(sorted(r),sorted(q),i); np.testing.assert_allclose([r[d] for d in sorted(r)],[q[d] for d in sorted(r)],atol=2e-5,rtol=2e-2,err_msg=i)
    def test_signs(self):
        for i in ru.IDS: z=self.Z[i]; self.assertTrue((np.nan_to_num(z['c'])>=-1e-12).all(),i); self.assertTrue(np.isfinite(z['y']).all(),i); self.assertTrue((np.abs(z['y'])<1.5).all(),i)
if __name__=='__main__': unittest.main()

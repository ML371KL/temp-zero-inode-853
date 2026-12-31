"""Находки третьей проверки: устаревшая сделка до открытия, утренний список против открытий, бумага с вечной ошибкой, наблюдения после дыры, наполовину сменившиеся открытия, вторая попытка перед закрытием. Выдуманный рынок, без сети."""
import datetime as dt, gc, json, os, re, shutil, sys, tempfile, time, unittest, warnings
from pathlib import Path
H = Path(__file__).resolve().parents[1]; os.environ.setdefault('S853_STATE', tempfile.mkdtemp(prefix='s853-audit3-')); os.environ['S853_NOW'] = '2026-12-21T18:40'; os.environ.setdefault('S853_RELAY_KEY', 'k' * 40)
sys.path[:0] = [str(H / 'ops'), str(H / 'tests')]
import numpy as np
import test_fail as tf, test_ledger as tl, test_opens as to
from test_ops import daytime
from common import *
import build, feed, ingest, inputs, journal, lists, notify, rebuild, rules as ru, run
from store import Store
from yahoo import YahooError
warnings.simplefilter('ignore'); np.seterr(all='ignore')
DAY, LAST = tf.DAY, tf.LAST; setUpModule, tearDownModule = tf.setUpModule, tf.tearDownModule; O = 'regularMarketOpen'
at = to.at; stamp = lambda d, h, m: int(dt.datetime.combine(d, dt.time(h, m), NY).timestamp())


class Morning(tl.Case):
    """сделка до открытия старше десяти минут — уже не цена: ни у одного утреннего правила"""
    def q(self, **k):
        return {**dict(symbol='X', marketState='PRE', regularMarketTime=stamp(cal.shift(LAST, -1), 16, 0), regularMarketPrice=100.), **k}

    def test_price_before_the_open(self):
        o = lambda **k: lists.pre_row(self.q(**k), LAST, stamp(LAST, 9, 24))[0]; t = lambda m: dict(preMarketPrice=92., preMarketTime=stamp(LAST, 9, m)); two = dict(bid=99., ask=99.4)
        self.assertEqual([o(**t(24)), o(**t(14)), o(**t(13)), o(**t(13), **two), o(**t(12), bid=59.04, ask=0.), o(**t(12), bid=90., ask=99.), o(**two), o()], [92., 92., 100., 99.2, 100., 100., 99.2, 100.])
        self.assertEqual(o(**t(20), **two), 92.)   # свежая сделка сильнее котировки, даже если они далеко
        self.assertEqual(o(preMarketPrice=92., preMarketTime=stamp(cal.shift(LAST, -1), 9, 24)), 100.)
        at(LAST, '09:24'); self.assertEqual(lists.pre_row(self.q(**t(13)), LAST)[0], 100.)       # без момента снимка — по часам

    def test_moment_is_the_freshest_trade(self):
        self.assertEqual(lists.moment([self.q(preMarketTime=stamp(LAST, 9, m)) for m in (3, 23, 11)] + [self.q(), self.q(preMarketTime=stamp(DAY, 9, 50))], LAST), stamp(LAST, 9, 23)); self.assertEqual(lists.moment([self.q()], LAST), 0)

    def test_old_trade_makes_no_list(self):
        """у одной бумаги утром ложный разрыв: свежей сделкой он собирает целый список «Соседей», старой — не меняет ничего; запрет шорта и прочие — тоже"""
        R = tf.quotes(LAST, True); S = Store(STORE, '2026-11-01', trim=False); G = S.g['stk']; v = np.nan_to_num(G.C * G.V)[-20:].mean(0); base = lists.morning(LAST, R); names = lambda L: {(x[0], x[1]) for x in L}; found = {}
        for j in np.argsort(-v)[:60]:
            t = G.t[j]; q = next(x for x in R if x['symbol'] == t)
            for age, h, m in (('свежая', 9, 19), ('старая', 9, 8)):
                R2 = [x if x is not q else {**q, 'preMarketPrice': q['regularMarketPrice'] * .86, 'preMarketTime': stamp(LAST, h, m)} for x in R]; found[age] = lists.morning(LAST, R2, ('peers', 'ssr', 'gaps', 'report', 'traps'))
            still = [x if x is not q else {**q, 'preMarketPrice': None} for x in R]; ref = lists.morning(LAST, still, ('peers', 'ssr', 'gaps', 'report', 'traps'))
            self.assertEqual({k: names(L) for k, L in found['старая'].items()}, {k: names(L) for k, L in ref.items()}, t)
            if names(found['свежая']['peers']) - names(ref['peers']):
                break
        else:
            self.fail('ни одна бумага не стала источником: проверка пустая')
        self.assertTrue(base)

    def test_frozen_feed_is_not_a_snapshot(self):
        """Yahoo отдаёт цены часовой давности: по самому снимку они свежие, по часам — нет. Записи нет, причина названа"""
        R = tf.quotes(LAST, True); self.drop(LAST); old, feed.snapshot = feed.snapshot, lambda l, syms=None: (R, tf.snap(R, LAST, f'{now():%H%M}-{l}')); s, time.sleep = time.sleep, lambda x: None; self.addCleanup(lambda: (setattr(feed, 'snapshot', old), setattr(time, 'sleep', s))); at(LAST, '09:26'); self.assertEqual(run.main('morning'), 8 if WARN else 0); self.assertTrue(list((DIARY / str(LAST)).glob('*.json'))); shutil.rmtree(DIARY)
        for q in R:
            q['preMarketTime'] = q.get('preMarketTime') and stamp(LAST, 8, 20)
        WARN.clear(); self.assertEqual(run.main('morning'), 1); gc.collect(); self.assertFalse(list(DIARY.glob('*/*.json'))); self.assertIn('застывшие цены', load(STATE / 'fail.json')[f'{LAST}|morning'])


class Match(tl.Case):
    def test_morning_list_against_the_opens(self):
        """запись «Соседей» сверяется со списком по открытиям: ждёт подтверждения открытий, пустая запись — тоже день, чужая версия — нет; на страницу идут одни числа"""
        F = Store(STORE, trim=False); c = lists.Ctx(Store(STORE)); E = lists.sd.peers(c); T = sorted({int(t) for t in E['t']})[-2:]; self.assertEqual(len(T), 2); true = {t: {(c.k.t[a], int(s)) for a, s in zip(E['a'][E['t'] == t], E['sd'][E['t'] == t])} for t in T}; (STATE / 'match.json').unlink(missing_ok=True)
        a, b = [F.days[t].astype(object) for t in T]; Q = {d: tf.quotes(d) for d in cal.days(a, LAST)}; self.drop(*Q); [ingest.day_file(R, d) for d, R in Q.items()]; WARN.clear(); z = sorted(true[T[1]]); keep = z[1:]; self.assertTrue(keep)
        journal.record('morning', a, dict(peers=[], ssr=[]), {}); journal.record('morning', b, dict(peers=[[t, s, 5000, .01] for t, s in keep] + [['S419', 1, 5000, .01], [z[0][0], -z[0][1], 5000, .01]]), dict(peers=b)); at(LAST, '22:40')
        self.assertEqual(journal.match(), 0); sure(a, 'тест'); sure(b, 'тест'); self.assertEqual(journal.match(), 2); self.assertEqual(journal.match(), 0); m = load(STATE / 'match.json')[ru.VERSION]
        self.assertEqual(m, {str(a): [0, len(true[T[0]]), 0], str(b): [len(keep) + 2, len(z), len(keep)]}); P = journal.page()['match']; self.assertEqual(P, dict(days=2, morning=len(keep) + 2, open=len(true[T[0]]) + len(z), common=len(keep)))
        K, journal.K = journal.K, {**journal.K, 'version': '9.9.9'}
        try:
            self.assertEqual(journal.match(), 0); self.assertEqual(journal.page()['match']['days'], 0)
        finally:
            journal.K = K


class Broken500(to.Bars):
    """ряды, в которых часть бумаг всегда отвечает ошибкой 500; dead — закрыт весь источник"""
    bad, dead = 0, False

    def __init__(s, F, *names):
        super().__init__(F); s.names = set(names)

    def chart(s, sym, **k):
        if s.bad >= feed.SHUT:
            raise feed.Shut('закрыто')
        if s.dead or sym in s.names:
            s.bad += 1; s.asked.append(sym); raise YahooError('посредник 500')
        s.bad = 0
        if sym[0] == 'X' and sym[-1] == 'X' and len(sym) == 5:      # стоимости активов: ряд с закрытиями
            g = s.F.g['fnd']; j = g.ix[sym[1:-1]]; return {}, [(int(dt.datetime.combine(d.astype(object), dt.time(9, 30), NY).timestamp()), 1., 1., 1., float(g.N[i, j]), 0., 0.) for i, d in enumerate(s.F.days)], {}, {}
        return super().chart(sym, **k)


class Night(tl.Case):
    def setUp(self):
        super().setUp(); [(STATE / n).unlink(missing_ok=True) for n in ('rebuild.jsonl', 'rebuild.fail', 'opens.fail')]; self.F = Store(STORE, '2026-12-01', trim=False)

    def nights(self, y, n, f=rebuild.step):
        """n ночей подряд; каждая — свежий прогон"""
        o = []
        for i in range(n):
            y.bad = 0; at(cal.shift(LAST, i), '22:40'); o.append(f(y))
        return o

    def test_one_bad_paper_does_not_hold_the_day(self):
        """три ночи ошибок при живом источнике — бумага пустая, день собран без неё; в журнале названа"""
        L = tf.quotes(LAST); self.drop(DAY, LAST); ingest.day_file(L, LAST); y = Broken500(self.F, 'S001', 'S002', 'S003', 'S004', 'S005', 'XC05X'); import io, contextlib; b = io.StringIO()
        with contextlib.redirect_stdout(b):
            self.assertEqual(self.nights(y, 3), [False, False, True])
        x = np.load(STORE / f'live/{DAY}.npz'); i = self.F.idx(str(DAY)); self.assertTrue(np.isnan(x['stk_C'][1:6]).all()); np.testing.assert_allclose(x['stk_C'][6:], self.F.g['stk'].C[i, 6:], rtol=1e-6); self.assertEqual([h for h in holes() if h <= LAST], []); self.assertIn('S001', re.search(r'считаю пустыми и собираю без них: (.*)', b.getvalue())[1]); self.assertFalse(rebuild.PART.exists())

    def test_closed_source_blames_nobody(self):
        """не отвечает весь источник — ночь не засчитана никому, сколько бы их ни было; главные фонды пустыми не бывают"""
        L = tf.quotes(LAST); self.drop(DAY, LAST); ingest.day_file(L, LAST); y = Broken500(self.F); y.dead = True; self.assertEqual(self.nights(y, 5), [False] * 5); self.assertEqual(load(rebuild.PART.with_suffix('.fail')), {}); self.assertEqual(len(rebuild.PART.read_text().splitlines()), 1)
        y = Broken500(self.F, 'IWM', 'S001'); self.assertEqual(self.nights(y, 5), [False] * 5); T = [json.loads(q)[:2] for q in rebuild.PART.read_text().splitlines()[1:]]; self.assertIn(['stk', 1], T); self.assertNotIn(['fnd', load(STORE / 'assets.json')['fnd']['t'].index('IWM')], T); self.assertFalse((STORE / f'live/{DAY}.npz').exists())

    def test_opens_from_charts_the_same(self):
        """те же три ночи — у открытий из рядов"""
        R = tf.quotes(DAY); self.drop(DAY, LAST); at(DAY, '18:40'); ingest.day_file(daytime(R), DAY); WARN.clear(); ingest.day_file(tf.quotes(LAST), LAST); sure(LAST, 'тест'); y = Broken500(self.F, 'S001'); self.assertEqual(self.nights(y, 3, rebuild.opens), [False, False, True]); self.assertEqual(sure()[str(DAY)], 'ряды Yahoo')


class Hole(tl.Case):
    """потерян день: позже него не пишется ничего, пока его не собрали, — не дольше десяти торговых дней"""
    def setUp(self):
        super().setUp(); self.D = [cal.shift(LAST, -k) for k in (4, 3, 2, 1, 0)]; self.Q = {d: tf.quotes(d) for d in self.D}; self.full = {k: self.obs(k) for k in ru.IDS}; [f.write_text('\n'.join(x for x in f.read_text().split('\n') if x[:10] < str(self.D[0]) or x[:4] == 'date') + '\n') for f in (OUT / 'obs').glob('*.csv')]; self.drop(*self.D); [ingest.day_file(self.Q[d], d) for d in self.D[1:]]; [sure(d, 'тест') for d in self.D]; [seen(k, LAST) for k in ('cboe', 'eve', 'vx', 'ins', 'hour')]; WARN.clear(); self.nav()

    def nav(self):
        """стоимость активов — как в полном рынке: приходит наутро"""
        z = np.load(STORE / 'hist/2026.npz'); F = Store(self.base(), str(self.D[0]), groups=('fnd',), trim=False)
        for d in self.D:
            if (STORE / f'live/{d}.npz').exists():
                ingest.amend(d, lambda X, d=d: X.update(fnd_N=F.g['fnd'].N[F.idx(str(d))]))
        self.assertTrue(len(z['days']))

    def base(self):
        p = STATE / 'whole'
        if not p.exists():
            (p / 'hist').mkdir(parents=True); (p / 'live').mkdir(); shutil.copy(STORE / 'assets.json', p); (p / 'hist/2026.npz').write_bytes(self.hist)
        return p

    def obs(self, k):
        return {x.split(',')[0]: float(x.split(',')[1]) for x in (OUT / f'obs/{k}.csv').read_text().split('\n')[1:] if x}

    def test_nothing_is_written_after_the_hole(self):
        h = self.D[0]; self.assertEqual(holes(), [h]); P = run.calc(); self.assertEqual(P['asof'], str(LAST)); late = {k: [d for d in self.obs(k) if d > str(h)] for k in ru.IDS}; self.assertEqual({k: v for k, v in late.items() if v}, {}); self.assertTrue(sum(d > str(h) for k in ru.IDS for d in self.full[k]) > 20)
        import publish; late = publish.lateness({**P, 'asof': str(LAST)})[0]; self.assertEqual((len(late), set(late.values())), (22, {str(cal.shift(h, -1))})); at(cal.shift(h, 3), '18:40'); old, publish.holes = publish.holes, lambda n=20: [h]; self.assertEqual(publish.lateness({**P, 'asof': str(cal.shift(h, 3))})[0], {}); publish.holes = old; at(LAST, '18:40')      # пятый день без наблюдений — пометка на странице у каждого правила, раньше — нет
        ingest.day_file(self.Q[h], h); self.nav(); WARN.clear(); run.calc(); self.assertEqual([w for w in WARN if 'вышли бы другими' in w], [])
        for k in ru.IDS:
            a, b = self.obs(k), self.full[k]; self.assertEqual(set(a), {d for d in b if not (k in build.OPEN and d == str(LAST))}, k); self.assertLess(max(abs(a[d] - b[d]) for d in a), 3e-8, k)

    def test_after_ten_days_with_a_gap(self):
        """не собрали: дальше считаем с пропуском, без наблюдений, которым день нужен прямо; сказано один раз, ночью больше не собираем"""
        h, a, b = self.D[0], self.D[1], self.D[2]; self.assertTrue(awaited(h)); at(cal.shift(h, 10), '18:40'); self.assertTrue(awaited(h)); at(cal.shift(h, 11), '08:30'); self.assertTrue(awaited(h)); at(cal.shift(h, 11), '18:40'); self.assertFalse(awaited(h)); old, ingest.nav_holes = ingest.nav_holes, lambda n=20: []; self.addCleanup(setattr, ingest, 'nav_holes', old); say = lambda: [w for w in WARN if str(h) in w and 'нет цен' in w]; hol, run.holes = run.holes, lambda n=20: [h]; self.addCleanup(setattr, run, 'holes', hol)
        run.lost(); self.assertEqual(len(say()), 1); self.assertIn('дальше считаю с пропуском', say()[0]); WARN.clear(); run.lost(); self.assertEqual(say(), []); run.calc(); w = {k: set(self.obs(k)) for k in ru.IDS}; self.assertNotIn(str(a), w['peers']); self.assertIn(str(b), w['peers']); self.assertNotIn(str(self.D[3]), w['adr']); self.assertIn(str(LAST), w['adr']); self.assertIn(str(b), w['cef'])
        asked = []; c, feed.client = feed.client, lambda: asked.append(1) or (None, ''); self.addCleanup(setattr, feed, 'client', c); u, run.unsure = run.unsure, lambda n=20: []; self.addCleanup(setattr, run, 'unsure', u); run.mend(); self.assertEqual(asked, [])
        at(cal.shift(h, 9), '08:30'); WARN.clear(); run.lost(); self.assertIn('ждут, пока день не соберут', say()[0]); day = say()[0]; WARN.clear(); at(cal.shift(h, 10), '08:30'); run.lost(); self.assertNotEqual(re.sub(r'\d', '', day), re.sub(r'\d', '', say()[0]))

    def test_day_that_expired_while_being_built(self):
        """срок вышел посреди сборки: день в хранилище не пишется — позже него уже есть наблюдения с пропуском"""
        rebuild.PART.write_text(json.dumps([str(self.D[0])]) + '\n'); at(cal.shift(self.D[0], 12), '22:40'); self.assertEqual(rebuild.write([self.D[0]]), []); self.assertFalse((STORE / f'live/{self.D[0]}.npz').exists()); rebuild.PART.write_text(json.dumps([str(self.D[0])]) + '\n'); hol, rebuild.holes = rebuild.holes, lambda n=20: []; self.addCleanup(setattr, rebuild, 'holes', hol); self.assertFalse(rebuild.step(None)); self.assertFalse(rebuild.PART.exists())


class Opens(to.Case):
    def shots(self, *R):
        to.Snapshot.shots(self, *R)

    def part(self, share):
        """снимок, в котором окончательные открытия показаны лишь у доли share сменившихся бумаг"""
        T = {q['symbol']: q for q in self.true[LAST]}; D = json.loads(json.dumps(self.day[LAST])); w = [q for q in D if q.get(O) and abs(T[q['symbol']][O] / q[O] - 1) > 1e-4]
        for q in w[:round(share * len(w))]:
            q[O] = T[q['symbol']][O]
        return D

    def test_half_changed_is_not_final(self):
        """сменилась треть или половина нужных бумаг — открытия не подтверждены; раньше треть проходила"""
        at(LAST, '18:40'); tf.snap(self.day[LAST], LAST, '1540-last'); self.assertIn('дневные', ingest.doubt(self.part(0), LAST))
        for s in (.33, .5):
            self.assertRegex(ingest.doubt(self.part(s), LAST), r'сменились только у \d%', s)
        self.assertEqual(ingest.doubt(self.part(1), LAST), '')

    def test_the_fuller_snapshot_wins(self):
        """годятся несколько снимков, но в одном сменилось больше: берётся он, каким бы по счёту ни был; хватает и одного, если остальные не вышли"""
        self.drop(LAST); at(LAST, '18:40'); D, P, T = self.day[LAST], self.part(.8), self.true[LAST]; tf.snap(D, LAST, '1540-last'); f = STORE / f'live/{LAST}.npz'
        for a, b, how in ((P, T, '16:30'), (T, P, '16:20'), (T, T, '16:20'), (D, T, '16:30'), (None, T, '16:30'), (T, None, '16:20')):
            f.unlink(missing_ok=True); (STATE / 'opens.json').unlink(missing_ok=True); [p.unlink() for p in SNAP.glob('*-open.*')]; [tf.snap(q, LAST, f'{t}-open') for q, t in ((a, '1620'), (b, '1630')) if q]; ingest.day_file(D, LAST); ingest.opens(LAST, D); self.assertEqual((sure().get(str(LAST)), self.got(LAST)), (f'снимок {how}', 0))
        (STATE / 'opens.json').unlink(); (SNAP / f'{LAST}-1620-open.jsonl.gz').write_bytes(b'obryvok'); tf.snap(T, LAST, '1630-open'); self.assertEqual(ingest.opens(LAST), ''); self.assertEqual(sure()[str(LAST)], 'снимок 16:30')

    def test_redo(self):
        """сверка с рядами показала, что снимок был не окончательным: команда берёт открытия из рядов и пишет наблюдения с этого дня заново — те же, что без сбоя; прежние целы"""
        tl.Steps.quiet(self); full = {f.name: f.read_text() for f in (STATE / 'keep/obs').glob('*.csv')}; self.drop(DAY, LAST); at(DAY, '18:40'); ingest.day_file(self.day[DAY], DAY); sure(DAY, 'снимок 16:20'); at(LAST, '18:40'); ingest.day_file(self.true[LAST], LAST); sure(LAST, 'снимок 16:20'); [seen(k, LAST) for k in ('cboe', 'eve', 'vx', 'ins', 'hour')]; run.calc(); wrong = (OUT / 'obs/peers.csv').read_text(); self.assertGreater(self.got(), 10)
        at('2026-12-22', '08:40'); feed.client = lambda: (to.Bars(self.F), 'посредник'); run.mend = self.old[5]; dump(STATE / 'etalon.json', {'2026-12-01': dict(close1=1., open1=.8),            # запись версии 1.0.0: open20 в ней не было
             str(DAY): dict(open20=.89, close1=1.), str(LAST): dict(open20=.98, close1=1.)}); self.addCleanup(lambda: [(STATE / 'etalon.json').unlink(missing_ok=True), shutil.rmtree(STATE / 'redo', ignore_errors=True)]); WARN.clear(); self.assertEqual(run.main('redo'), 0, WARN); self.assertEqual((self.got(), sure()[str(DAY)], sure()[str(LAST)]), (0, 'ряды Yahoo', 'снимок 16:20'))
        for k in ('peers', 'adr', 'ssr', 'hot_s', 'turn'):
            a, b = [{q.split(',')[0]: float(q.split(',')[1]) for q in t.split('\n')[1:] if q} for t in ((OUT / f'obs/{k}.csv').read_text(), full[f'{k}.csv'])]; self.assertEqual(set(a), set(b), k); self.assertLess(max(abs(a[d] - b[d]) for d in a), 3e-8, k)
        self.assertEqual(next((STATE / 'redo').glob('*/obs/peers.csv')).read_text(), wrong); self.assertEqual(run.main('redo'), 0); self.assertEqual(len(list((STATE / 'redo').glob('*'))), 1)

    def test_run_takes_all_shots(self):
        """снимки берутся все, и после верного тоже; тревога — только если не годится ни один, и причина в ней — от лучшего из них; поздний звонок держит тот же шаг, прошлые отказы его не сбивают"""
        tf.snap(self.day[LAST], LAST, '1540-last'); T, D, N = self.true[LAST], self.day[LAST], ingest.SHOTS; self.assertGreater(N, 1)
        for shots, code in (([T], 0), ([T, None], 0), ([T, D], 0), ([D] * (N - 1) + [T], 0), ([D] * (N - 1) + [self.part(.4)], 8), ([self.part(.4)] + [D], 8)):
            WARN.clear(); (STATE / 'steps.json').unlink(missing_ok=True); [p.unlink() for p in SNAP.glob('*-open.*')]; at(LAST, '16:01'); self.shots(*shots); self.assertEqual(run.main('opens'), code); self.assertEqual((self.taken, self.when), (['open'] * N, to.plan()))
            if code:
                self.assertIn('сменились только у', WARN[-1])
        WARN.clear(); self.shots(T); at(LAST, '16:55'); self.assertEqual(run.main('opens'), 0); self.assertEqual(self.when, [55 + n * ingest.EVERY for n in range(N)])

    def test_one_place_for_minutes_and_threshold(self):
        """минуты, число снимков и порог меняют только в ops/ingest.py: будильник звонит не позже первого снимка, весь прогон с запасом на отказы укладывается в срок юнита, а руководство отсылает к числам, но не повторяет их"""
        ring = int(re.search(r'13,16:(\d\d):00', (H / 'ops/systemd/strategy853-opens.timer').read_text())[1]); stop = int(re.search(r'^TimeoutStartSec=(\d+)', (H / 'ops/systemd/strategy853@.service').read_text(), re.M)[1]) / 60; r = (H / 'ops/README.md').read_text(); self.assertTrue(0 < ring <= ingest.AFTER < 60); self.assertLess(to.plan()[-1] - ring + 5, stop); self.assertTrue(.01 < ingest.MOVED[0] < ingest.MOVED[1] <= 1)
        [self.assertIn(f'`{n}`', r) for n in ('AFTER', 'EVERY', 'SHOTS', 'MOVED')]; self.assertIn('разошёлся с рядами', r)


class Closing(tl.Case):
    def go(self, *shots):
        """прогон 15:40; shots — что отдаёт Yahoo по очереди: снимок или None — отказ. Часы идут"""
        WARN.clear(); R = list(shots); self.asked = 0; real = feed.snapshot, time.sleep

        def snap(label, syms=None):
            self.asked += 1; q = R.pop(0) if R else None
            if q is None:
                raise YahooError('посредник 502')
            return q, tf.snap(q, LAST, f'{now():%H%M}-{label}')
        feed.snapshot = snap; time.sleep = lambda s: os.environ.__setitem__('S853_NOW', (dt.datetime.fromisoformat(os.environ['S853_NOW']) + dt.timedelta(seconds=float(s))).isoformat()); at(LAST, '15:40')
        try:
            return run.main('closing')
        finally:
            feed.snapshot, time.sleep = real; gc.collect()      # замок прогона держит трасса упавшего: на сервере каждый прогон — свой процесс

    def setUp(self):
        super().setUp(); dump(STATE / 'start.json', dict(diary=str(LAST))); from test_ops import quotes; self.R = quotes(LAST, late=True); self.drop(LAST); self.half = [q for i, q in enumerate(self.R) if q['quoteType'] != 'EQUITY' or q['symbol'][0] != 'S' or i % 2]

    def test_refusal_is_not_the_end(self):
        """первый снимок не вышел — спрашиваем через минуту, пока до срока есть время; запись сделана"""
        self.assertEqual(self.go(None, None, self.R), 0); self.assertEqual(self.asked, 3); self.assertTrue(list((DIARY / str(LAST)).glob('*.json')))

    def test_stops_before_the_deadline(self):
        """отказы подряд: перестаём раньше, чем выйдет срок записи, причина названа"""
        self.assertEqual(self.go(), 1); self.assertLessEqual(self.asked, 5); self.assertGreater((close_time(LAST) - now()).total_seconds() / 60, 11); self.assertIn('502', load(STATE / 'fail.json')[f'{LAST}|closing'])

    def test_record_and_calculation_use_one_snapshot(self):
        """взят лучший снимок, и на диске остаётся он: вечером расчёт отбирает бумаги по тем же ценам, что в записи"""
        worse = [q for i, q in enumerate(self.R) if q['quoteType'] != 'EQUITY' or q['symbol'][0] != 'S' or not i % 3]; self.assertEqual(self.go(self.half, worse, worse, None, None), 8); p = feed.latest('last', LAST); self.assertEqual(p.name, f'{LAST}-1540-last.jsonl.gz'); import hashlib; o = [json.loads(f.read_text()) for f in (DIARY / str(LAST)).glob('*.json')]; self.assertEqual({x['inputs']['снимок'] for x in o}, {hashlib.sha256(p.read_bytes()).hexdigest()})
        shutil.rmtree(DIARY); shutil.rmtree(SNAP); shutil.rmtree(self.box); self.box.mkdir(); self.assertEqual(self.go(self.half, self.R), 0); self.assertEqual(feed.latest('last', LAST).name, f'{LAST}-1541-last.jsonl.gz'); self.assertEqual(len(list(SNAP.glob('*-last*'))), 1)


class Letters(tl.Case):
    def go(self, *W, **more):
        shutil.rmtree(STATE / 'outbox', ignore_errors=True); (STATE / 'said.json').unlink(missing_ok=True); P = load(OUT / 'panel.json'); r = P['rules'][0]; r.update(s=60, lo=-5, hi=95, **more); P['rules'] = [r]; o = []
        for i, w in enumerate(W):
            r['state'] = w; P['asof'] = str(dt.date(2027, 1, 8) + dt.timedelta(7 * i)); o.append(notify.changes(P))
        return o, [json.loads(p.read_text())['text'] for p in sorted((STATE / 'outbox').glob('*.json'))] if (STATE / 'outbox').exists() else []

    def test_doubt_after_few_data(self):
        """живое правило ушло в «мало данных» и вышло «под вопросом»: владелец помнит его живым — письмо есть, и о «третьей неделе» в нём нет; правило живым не было — письма нет"""
        n, t = self.go('жив', 'мало', 'под вопросом', 'мало', 'под вопросом', 'жив'); self.assertEqual(n, [0, 0, 1, 0, 0, 1]); self.assertIn('Было: мало данных', t[0]); self.assertNotIn('третью неделю', t[0]); self.assertIn('Новых денег не ставить', t[0]); self.assertIn('третью неделю', self.go('жив', 'под вопросом')[1][0])
        self.assertEqual(self.go('мало', 'под вопросом', 'жив')[0], [0, 0, 0]); self.assertEqual(self.go('жив', 'не виден', 'мало', 'под вопросом')[0], [0, 1, 0, 0])

    def test_letter_promises_no_measured_money(self):
        """каждая смена слова: «книга» у правила с расчётными издержками названа расчётной, «уверенных» денег нет ни в одном письме"""
        W = ('жив', 'под вопросом', 'слабеет', 'не виден', 'вернулся', 'мало'); n = 0
        for src in ('замер', 'расчёт'):
            for a in W:
                for b in W:
                    for t in self.go('жив', a, b, cost_src=src)[1]:
                        n += 1; self.assertEqual('издержки пока по расчёту' in t, src == 'расчёт', t); self.assertNotRegex(t, r'\bуверенно\b|окупается|None')
        self.assertGreater(n, 40)


class Small(tl.Case):
    def test_alarm_speaks_plain_numbers(self):
        """в тревоге владельцу — «1», а не «np.int64(1)»"""
        tl.Steps.quiet(self); f = OUT / 'obs/peers.csv'; R = f.read_text().rstrip('\n').split('\n'); x = R[-1].split(','); R[-1] = ','.join([x[0], '0.5', x[2]]); f.write_text('\n'.join(R) + '\n'); [sure(d, 'тест') for d in (DAY, LAST)]; run.calc(); w = [w for w in WARN if 'вышли бы другими' in w]; self.assertEqual(len(w), 1); self.assertIn("{'peers': 1}", w[0]); self.assertNotIn('np.', w[0])


if __name__ == '__main__':
    unittest.main()

"""Проверки сборщика, ежедневного прогона, дневника, писем и данных страницы — на выдуманном рынке, без сети."""
import datetime as dt, json, os, shutil, sys, tempfile, unittest, warnings
from pathlib import Path
H = Path(__file__).resolve().parents[1]; TMP = Path(tempfile.mkdtemp(prefix='s853-')); os.environ['S853_STATE'] = str(TMP); os.environ['S853_NOW'] = '2026-12-21T18:40'
sys.path[:0] = [str(H / 'ops'), str(H / 'tests')]
import numpy as np
import fake_store
from common import *
import build, collect as co, day_by_day, ingest, inputs, journal, lists, notify, publish, rules as ru
from ctx import Ctx
from diary import Diary
from ext import Ext
from store import Store
warnings.simplefilter('ignore'); np.seterr(all='ignore')
DAY = dt.date(2026, 12, 18); LAST = dt.date(2026, 12, 21)


def setUpModule():
    fake_store.make(STORE); build.main(STORE, OUT)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def quotes(day, pre=False, late=False):
    """котировки, какими их дал бы Yahoo в день day: до открытия, за двадцать минут до закрытия (late) или после закрытия. Открытия — окончательные; дневные — daytime()"""
    S = Store(STORE, str(cal.shift(day, -1)), str(day)); at = lambda d, h, m: int(dt.datetime.combine(d, dt.time(h, m), NY).timestamp()); f = lambda x: float(x) if np.isfinite(x) else None; R = []
    E = {t: 'NMS' if x == 'NASDAQ' else 'NYQ' for t, x in zip(S.g['stk'].t, S.g['stk'].A['ex'])}
    for g in S.g:
        q = S.late(S.T - 1, g) if late else None
        for j, t in enumerate(S.g[g].t):
            o, h, l, c, v, p = [f(S.g[g].X[k][-1, j]) for k in 'OHLCVP']; s = t.replace('.', '-')
            if late:
                c, h, l, v = [f(q[k][j]) for k in 'PHLV']
            R.append(dict(symbol=s, quoteType='EQUITY', marketState='PRE', regularMarketTime=at(cal.shift(day, -1), 16, 0), regularMarketPrice=p, preMarketPrice=o, preMarketTime=at(day, 9, 20)) if pre else dict(symbol=s, quoteType='EQUITY', regularMarketTime=at(day, 16, 0), regularMarketOpen=o, regularMarketDayHigh=h, regularMarketDayLow=l, regularMarketPrice=c, regularMarketVolume=v, regularMarketPreviousClose=p)); R[-1]['exchange'] = E.get(t, 'PCX')
            if g == 'fnd' and S.g['fnd'].A['kind'][j] == 'cef':
                R.append(dict(symbol='X' + t + 'X', quoteType='MUTUALFUND', regularMarketTime=at(day, 8, 8), regularMarketPrice=f(S.g['fnd'].N[0, j])))
    return R


def daytime(R, share=6):
    """те же котировки днём и поздним вечером: у каждой шестой бумаги NASDAQ открытие — первая сделка, а не открытие биржи"""
    R = json.loads(json.dumps(R)); O = 'regularMarketOpen'
    for q in [q for q in R if q.get('exchange') == 'NMS' and q.get(O)][::share]:
        h, l = q['regularMarketDayHigh'], q['regularMarketDayLow']; q[O] = min(q[O] * 1.004, h) if q[O] * 1.001 < h else max(q[O] * .996, l)
    return R


class Lists(unittest.TestCase):
    """список до события = сделки книги, которые потом посчитает расчёт"""
    @classmethod
    def setUpClass(k):
        F = Store(STORE, fields={'prf': ('C', 'V', 'P')}); k.c = Ctx(F); k.X = Ext(STORE); k.T = F.idx(str(DAY)); z = ru.FN['peers'](k.c, k.X)['ev']; k.M = int(z['t'][z['q'] > 0].max())      # день, когда у соседей есть сделки

    def book(self, k, on, t):
        z = ru.FN[k](self.c, self.X)['ev']; j = np.flatnonzero((z[on] == t) & (z['q'] > 0)); return {(self.c.k.t[z['a'][i]], int(z['sd'][i])) for i in j}

    def test_morning(self):
        T = self.M; d = self.c.D[T].astype(object); L = lists.morning(d, quotes(d, pre=True)); self.assertTrue(L['peers'])
        for k in ('peers', 'ssr', 'gaps', 'report', 'ins'):
            self.assertEqual({(x[0], x[1]) for x in L[k]}, self.book(k, 't', T), k)
        self.assertLessEqual({x[0] for x in self.book('traps', 't', T)}, {x[0] for x in L['traps']})

    def test_closing(self):
        """запись за двадцать минут до закрытия = сделки, которые потом посчитает расчёт: оба берут снимок, а не закрытие"""
        L, ex = lists.closing(DAY, quotes(DAY, late=True)); self.assertGreaterEqual(len(L['cef']), 20)
        for k in ('adr', 'hot_n'):
            self.assertEqual({(x[0], x[1]) for x in L[k]}, self.book(k, 't0', self.T), k)
        self.assertEqual(ex['adr'], '2026-12-21'); self.assertFalse(L['turn'])

    def test_evening(self):
        L, _ = lists.evening(DAY); self.assertEqual({(x[0], x[1]) for x in L['hot_s']}, self.book('hot_s', 't0', self.T + 1)); self.assertEqual(len(L['flow']), 40)      # третья пятница декабря


class Day(unittest.TestCase):
    def test_file_equals_store_and_never_rewritten(self):
        """файл дня из снимка даёт те же числа, что история; второй раз не пишется; стоимость активов ложится во вчерашний день"""
        T = TMP / 'daytest'; shutil.copytree(STORE, T, ignore=shutil.ignore_patterns('ext')); z = dict(np.load(T / 'hist/2026.npz')); keep = z['days'] < np.datetime64(DAY).astype(int); full = {k: v[~keep] for k, v in z.items()}; np.savez(T / 'hist/2026.npz', **{k: v[keep] for k, v in z.items()}); old = ingest.STORE; ingest.STORE = T
        try:
            R = quotes(DAY); self.assertTrue(ingest.day_file(R, DAY)); x = np.load(T / f'live/{DAY}.npz')
            for k in ('stk_O', 'stk_C', 'stk_P', 'fnd_C', 'prf_V'):
                np.testing.assert_allclose(x[k], full[k][0], rtol=1e-5, err_msg=k)
            self.assertFalse(np.isfinite(x['fnd_N']).any()); self.assertFalse(ingest.day_file(R, DAY))
            os.environ['S853_NOW'] = '2026-12-21T08:40'; ingest.fill_nav([{**q, 'regularMarketTime': int(dt.datetime(2026, 12, 21, 8, 8, tzinfo=NY).timestamp())} for q in R]); self.assertEqual(np.isfinite(np.load(T / f'live/{DAY}.npz')['fnd_N']).sum(), 60)
            with self.assertRaises(Alarm):
                ingest.day_file(quotes(LAST)[:50], LAST)
            half = quotes(LAST); half = [q for i, q in enumerate(half) if q['symbol'][0] != 'S' or q['symbol'] == 'SPY' or i % 2]
            with self.assertRaises(Alarm):
                ingest.day_file(half, LAST)
            self.assertFalse((T / f'live/{LAST}.npz').exists())
        finally:
            ingest.STORE = old; os.environ['S853_NOW'] = '2026-12-21T18:40'

    def test_late_file(self):
        """снимок до закрытия ложится в хранилище один раз; куцый снимок не пишется — расчёт возьмёт день по закрытию с поправкой"""
        T = TMP / 'latetest'; shutil.copytree(STORE, T, ignore=shutil.ignore_patterns('ext', 'hist')); shutil.rmtree(T / 'live'); (T / 'live').mkdir(); z = np.load(STORE / 'hist/2026.npz'); i = int(np.flatnonzero(z['days'] == np.datetime64(DAY).astype(int))[0]); np.savez(T / f'live/{DAY}.npz', stk_C=z['stk_C'][i]); (T / f'late/{DAY}.npz').unlink(); old = ingest.STORE; ingest.STORE = T; WARN.clear()
        try:
            R = quotes(DAY, late=True); self.assertFalse(ingest.late_file(None, DAY)); self.assertFalse(ingest.late_file(R[:200], DAY)); self.assertEqual(len(WARN), 2); self.assertFalse((T / f'late/{DAY}.npz').exists()); self.assertTrue(ingest.late_file(R, DAY)); self.assertFalse(ingest.late_file(R, DAY)); a, b = np.load(T / f'late/{DAY}.npz'), np.load(STORE / f'late/{DAY}.npz')
            for k in ('stk_P', 'stk_H', 'stk_L', 'stk_V', 'fnd_P', 'prf_P'):
                np.testing.assert_allclose(a[k], b[k], rtol=1e-5, err_msg=k)
        finally:
            ingest.STORE = old; WARN.clear()

    def test_dates(self):
        t = lambda *a: dt.datetime(*a, tzinfo=NY).timestamp(); self.assertEqual(str(ingest.nav_day(t(2026, 12, 22, 8, 8))), '2026-12-21'); self.assertIsNone(ingest.nav_day(t(2026, 12, 21, 18, 30))); self.assertEqual(str(ingest.nav_day(t(2026, 12, 21, 18, 49))), '2026-12-21'); self.assertEqual(str(ingest.nav_day(t(2026, 12, 25, 18, 9))), '2026-12-24'); self.assertEqual(str(ingest.nav_day(t(2026, 12, 28, 8, 8))), '2026-12-24')
        self.assertEqual([(str(a), b) for a, b in (inputs.reaction(t(2026, 12, 21, 16, 5)), inputs.reaction(t(2026, 12, 21, 8, 30)), inputs.reaction(t(2026, 12, 24, 16, 5)))], [('2026-12-22', 1), ('2026-12-21', 0), ('2026-12-28', 1)])

    def test_dividend_and_split(self):
        q = dict(symbol='X', regularMarketTime=int(dt.datetime(2026, 12, 17, 16, tzinfo=NY).timestamp()), regularMarketPrice=30., ca=[dict(meta=dict(eventType='DIVIDEND', dateEpochMs=1797570000000, amount='1.5')), dict(meta=dict(eventType='SPLIT', dateEpochMs=1797570000000, splitRatio='3:1'))]); r = lists.pre_row(q, DAY); self.assertAlmostEqual(r[5], 9.5)


class Daily(unittest.TestCase):
    def test_day_by_day_equals_full(self):
        """шестнадцать дней по одному, как на сервере, — те же наблюдения, сила и состояния, что у полного прогона; среди дней есть конец месяца и дни выплат"""
        self.assertEqual(day_by_day.main(STORE, OUT, TMP / 'dbd', '2026-11-27'), [])

    def test_word_changes_weekly(self):
        R = [(0, .1, 0, 0, 0, 0, 0, 0, 'жив'), (1, .1, 0, 0, 0, 0, 0, 0, 'мало')]; D = np.array(['2026-12-18', '2026-12-21'], 'datetime64[D]'); self.assertEqual(build.week_only(list(R), D)[1], 'жив'); D = np.array(['2026-12-18', '2026-12-24'], 'datetime64[D]'); self.assertEqual(build.week_only(list(R), D)[1], 'мало')

    def test_held_rule_keeps_old(self):
        o = TMP / 'held'; shutil.copytree(OUT, o); a = (o / 'obs/weekend.csv').read_text(); P = build.main(STORE, o, daily=True, hold=('weekend',)); self.assertEqual(a, (o / 'obs/weekend.csv').read_text()); self.assertEqual(len(P['rules']), 22)


class NoData(unittest.TestCase):
    def tearDown(self):
        os.environ['S853_NOW'] = '2026-12-21T18:40'; (STATE / 'inputs.json').unlink(missing_ok=True); (STATE / 'said.json').unlink(missing_ok=True); shutil.rmtree(STATE / 'outbox', ignore_errors=True)

    def words(self, **last):
        (STATE / 'inputs.json').unlink(missing_ok=True); [seen(k, v) for k, v in last.items()]; P = load(OUT / 'panel.json'); [r.update(state='жив') for r in P['rules']]; publish.no_data(P); return {r['id']: r['state'] for r in P['rules']}, P

    def test_same_rule_for_everybody(self):
        """19 торговых дней без входа — ещё «жив», 20 — «мало данных»; встали цены — это касается всех"""
        w, _ = self.words(ins=str(cal.shift(LAST, -19)), eve=str(cal.shift(LAST, -20))); self.assertEqual([w['ins'], w['ibit'], w['peers']], ['жив', 'мало', 'жив'])
        os.environ['S853_NOW'] = f'{cal.shift(LAST, 20)}T18:40'; w, _ = self.words(); self.assertEqual(set(w.values()), {'мало'})

    def test_no_letter_about_it(self):
        """ни когда слово сменилось из-за молчащего входа, ни когда данные вернулись"""
        (STATE / 'said.json').unlink(missing_ok=True); _, P = self.words(); notify.changes(P, first=True); _, P = self.words(eve='2026-10-01'); self.assertEqual(notify.changes(P), 0); _, P = self.words(eve=str(LAST)); self.assertEqual(notify.changes(P), 0)


class Cost(unittest.TestCase):
    def test_measured_cost_moves_only_money(self):
        """замер издержек даёт метку и деньги, а силу и слово не трогает"""
        P = load(OUT / 'panel.json'); r = next(x for x in P['rules'] if x['id'] == 'weekend'); E = json.loads((H / 'engine/execution.json').read_text()); K = json.loads((H / 'engine/rules.json').read_text())['rules']['weekend']; self.assertEqual(r['be'], round(E['weekend']['usd_cost'] / K['usd'] * 100)); self.assertEqual(r['cost_src'], 'замер'); self.assertIsNotNone(r['usd12'])
        self.assertEqual(round(2.1e-4 * 1e5 * K['per_year']), E['weekend']['usd_cost']); old = build.H; build.H = TMP / 'noexec'; shutil.copytree(H / 'engine', build.H, ignore=shutil.ignore_patterns('execution.json', '__pycache__'))
        try:
            o = TMP / 'noexec_out'; shutil.copytree(OUT, o); q = next(x for x in build.main(STORE, o, daily=True)['rules'] if x['id'] == 'weekend')
        finally:
            build.H = old
        self.assertIsNone(q['be']); self.assertEqual([q[k] for k in ('s', 'lo', 'hi', 'state')], [r[k] for k in ('s', 'lo', 'hi', 'state')])


    def test_every_rule_with_or_without_a_measure(self):
        """замер есть не у всех: у строки без usd_cost издержки расчётные, подпись видна; заявка LOC дорожает вместе с книгой своего правила"""
        P = {r['id']: r for r in load(OUT / 'panel.json')['rules']}; E = json.loads((H / 'engine/execution.json').read_text()); K = json.loads((H / 'engine/rules.json').read_text())['rules']; self.assertLessEqual({k for k in E if k[0] != '_'}, set(ru.IDS))
        for k, r in P.items():
            e = E.get(k, {}); self.assertEqual((r['cost_src'], r['note'], r['cost_text']), ('замер' if 'usd_cost' in e else 'расчёт', e.get('note'), e.get('text')), k)
            if r['be'] is not None:
                self.assertEqual(r['be'], round(e.get('usd_cost', K[k]['usd_cost']) / K[k]['usd'] * 100), k)
        q = K['adr']; self.assertEqual(P['adr']['loc']['be'], round(q['loc']['usd_cost'] * E['adr']['usd_cost'] / q['usd_cost'] / q['loc']['usd'] * 100))


class Journal(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(DIARY, ignore_errors=True); (STATE / 'inputs.json').unlink(missing_ok=True); self.st = Diary.stamp; Diary.stamp = lambda s, p: []; self.push = publish.push; self.box = TMP / 'open'; shutil.rmtree(self.box, ignore_errors=True); self.box.mkdir(); publish.push = lambda b, fill, m: fill(self.box)

    def tearDown(self):
        Diary.stamp = self.st; publish.push = self.push

    def test_lists_hidden_until_exit(self):
        """список — только после выхода; итог — когда открытие дня выхода подтверждено"""
        (STORE / 'live').mkdir(exist_ok=True); z = np.load(STORE / 'hist/2026.npz'); keep = (STORE / 'hist/2026.npz').read_bytes(); k = z['days'] == np.datetime64(LAST).astype(int); np.savez(STORE / f'live/{LAST}.npz', **{a: v[k][0] for a, v in z.items() if a != 'days'}); np.savez(STORE / 'hist/2026.npz', **{a: v[~k] for a, v in z.items()}); (STATE / 'opens.json').unlink(missing_ok=True)
        self.addCleanup(lambda: ((STORE / f'live/{LAST}.npz').unlink(), (STORE / 'hist/2026.npz').write_bytes(keep), (STATE / 'opens.json').unlink()))
        journal.record('closing', DAY, dict(adr=[['S000', 1, 3000, .01], ['S007', -1, 3000, .01]], turn=[]), dict(adr=LAST, turn=LAST)); journal.record('closing', LAST, dict(adr=[['S014', 1, 3000, .01]]), dict(adr='2026-12-22')); self.assertEqual(journal.results(), 0); sure(LAST, 'тест'); self.assertEqual(journal.results(), 1); journal.publish()
        self.assertTrue((self.box / f'{DAY}/adr.json').exists() and (self.box / f'{DAY}/adr.result.json').exists()); self.assertFalse((self.box / f'{LAST}/adr.json').exists()); t = ''.join(p.read_text() for p in self.box.rglob('*') if p.is_file()); self.assertNotIn('S014', t); self.assertIn('S000', t)
        r = load(DIARY / f'{DAY}/adr.result.json'); S = Store(STORE, str(LAST), str(LAST)); G = S.g['stk']; m = [float(G.O[0, G.ix[t]] / G.P[0, G.ix[t]] - 1) for t in ('S000', 'S007')]; self.assertAlmostEqual(r['x'], (m[0] - m[1]) / 2, 5); P = journal.page(); self.assertEqual(len(P['rows']), 2); self.assertNotIn('S014', json.dumps(P)); self.assertEqual(journal.results(), 0)

    def test_neighbours_against_spy(self):
        """итог «соседей» меряется против SPY, как и сама книга, у прочих дневных правил — против IWM"""
        L = [['S001', 1, 5000, None], ['S002', -1, 5000, None], ['S003', 1, 5000, None]]; journal.record('morning', DAY, dict(peers=L, ssr=L), dict(peers=DAY, ssr=DAY)); seen('open', LAST); self.assertEqual(journal.results(), 2); S = Store(STORE, str(DAY), str(DAY)); oc = lambda g, t: float(S.g[g].C[0, S.g[g].ix[t]] / S.g[g].O[0, S.g[g].ix[t]] - 1); m = (oc('stk', 'S001') - oc('stk', 'S002') + oc('stk', 'S003')) / 3
        for k, f in (('peers', 'SPY'), ('ssr', 'IWM')):
            self.assertAlmostEqual(load(DIARY / f'{DAY}/{k}.result.json')['x'], m - oc('fnd', f) / 3, 5, k)

    def test_record_once_and_salt(self):
        a = dict(adr=[['S000', 1, 1, None]]); self.assertEqual(journal.record('closing', DAY, a, dict(adr=LAST)), 1); self.assertEqual(journal.record('closing', DAY, a, dict(adr=LAST)), 0); o = json.loads((DIARY / f'{DAY}/adr.json').read_text()); self.assertEqual(len(o['inputs']['соль']), 32); self.assertEqual(o['cutoff'], '2026-12-18T15:50:00-05:00'); self.assertEqual(journal.cutoff('closing', '2026-12-24'), '2026-12-24T12:50:00-05:00')

    def test_new_version_starts_count_again(self):
        journal.record('closing', DAY, dict(adr=[['S000', 1, 1, None]]), dict(adr=LAST)); c = journal.page()['count']; self.assertEqual([c['all'], c['late'], c['since'], c['version']], [1, 1, str(DAY), ru.VERSION]); old = journal.K; journal.K = {**old, 'version': '9.9.9'}
        try:
            c = journal.page()['count']; self.assertEqual([c['all'], c['missed'], c['since']], [0, 0, None]); R = journal.page()['rows']; self.assertEqual([r['version'] for r in R], [ru.VERSION])          # запись прежней версии видна и подписана
        finally:
            journal.K = old

    def test_missed(self):
        dump(STATE / 'start.json', dict(diary=str(DAY))); (STATE / 'missed.json').unlink(missing_ok=True); journal.record('morning', DAY, dict(peers=[['S000', 1, 1, None]], ins=[], report=[], ssr=[], gaps=[], traps=[]), dict(peers=DAY)); journal.missed(DAY); z = load(STATE / 'missed.json'); self.assertFalse(any(k.endswith('peers') or k.endswith('|ssr') for k in z)); self.assertIn(f'{DAY}|adr', z)

    def test_broken_chain_stops_publication(self):
        journal.record('closing', DAY, dict(adr=[['S000', 1, 1, None]]), dict(adr=LAST)); p = DIARY / f'{DAY}/adr.json'; p.write_bytes(p.read_bytes().replace(b'S000', b'S001'))
        with self.assertRaises(RuntimeError):
            journal.publish()
        self.assertFalse(any(self.box.iterdir()))


class Words(unittest.TestCase):
    def test_letters_once(self):
        shutil.rmtree(STATE / 'outbox', ignore_errors=True); (STATE / 'said.json').unlink(missing_ok=True); P = load(OUT / 'panel.json'); r = P['rules'][0]; r.update(s=60, lo=-5, hi=95, m3=dict(n=9, s=26, lo=-35, hi=88, usd=-4100.)); n = lambda s, d: (r.update(state=s), P.update(asof=d), notify.changes(P))[2]; n('жив', '2026-12-04'); self.assertEqual(n('мало', '2026-12-11'), 0); self.assertEqual(n('не виден', '2026-12-18'), 1); self.assertEqual(n('не виден', '2026-12-18'), 0); self.assertEqual(n('мало', '2026-12-24'), 0); self.assertEqual(n('жив', '2026-12-31'), 1); self.assertEqual(n('мало', '2027-01-08'), 0); self.assertEqual(n('жив', '2027-01-15'), 0)
        t = json.loads((STATE / f"outbox/2026-12-18-{r['id']}.json").read_text())['text']; self.assertIn('Сила стратегий · Соседи: не виден', t); self.assertIn('У самих сделок правила осталось', t); self.assertIn('слово — по худшему из двух', t); self.assertIn('Было: мало данных', t); self.assertIn('книга −$4,1 тыс.\n', t); self.assertIn('МСК', t)
        for w in ('фильтр', 'апостериор', 'б.п.', 'None'):
            self.assertNotIn(w, t)

    def test_doubt_is_told_once(self):
        """«под вопросом» — письмо, если до того слово было живым, пусть и с «мало данных» между ними; пришло из «не виден» — молчим, и о том, что уже сказано, второй раз не пишем"""
        shutil.rmtree(STATE / 'outbox', ignore_errors=True); (STATE / 'said.json').unlink(missing_ok=True); P = load(OUT / 'panel.json'); r = P['rules'][1]; r.update(s=60, lo=-5, hi=95); d = iter(str(dt.date(2027, 1, 8) + dt.timedelta(7 * i)) for i in range(40)); n = lambda s: (r.update(state=s), P.update(asof=next(d)), notify.changes(P))[2]
        self.assertEqual([n(s) for s in ('жив', 'под вопросом', 'жив', 'под вопросом', 'не виден', 'под вопросом', 'не виден', 'под вопросом', 'вернулся', 'жив', 'мало', 'под вопросом', 'жив', 'под вопросом')], [0, 1, 1, 1, 1, 0, 0, 0, 1, 1, 0, 1, 1, 1]); t = [json.loads(p.read_text())['text'] for p in sorted((STATE / 'outbox').glob('*.json'))]; self.assertIn('под вопросом', t[0]); self.assertIn('третью неделю', t[0]); self.assertIn('Было: жив', t[0])
        for w in ('None', 'фильтр', 'б.п.'):
            self.assertNotIn(w, ''.join(t))

    def test_dash_without_data(self):
        """у «мало данных» силы нет нигде: ни числом, ни в графике, ни в словах о деньгах; у остальных есть всё"""
        (STATE / 'inputs.json').unlink(missing_ok=True); seen('eve', '2026-10-01'); o = publish.build(with_ref=False)
        for r in o['panel']['rules']:
            low = r['state'] == 'мало'; self.assertEqual(r['dash'], low); S = o['sig'][r['id']]; w = S['weekly']; self.assertEqual({r[k] is None for k in ('s', 'lo', 'hi', 'dead', 'eff', 'money')}, {low}, r['id']); self.assertEqual(w['s'][-1] is None, low, r['id']); self.assertEqual('quarters' in S, low); self.assertGreater(r['m24']['n'], 0); self.assertLessEqual(r['m24']['lo'], r['m24']['hi'])
        self.assertEqual(next(r for r in o['panel']['rules'] if r['id'] == 'ibit')['state'], 'мало')

    def test_page_json(self):
        (STATE / 'inputs.json').unlink(missing_ok=True); seen('forms', '2026-11-03'); seen('vx', '2026-11-10'); seen('eve', '2026-12-21'); o = publish.build(with_ref=False); self.assertEqual(set(o['late']), {'s1a', 'vix'}); self.assertEqual(set(o['nodata']), {'s1a', 'vix'}); self.assertIn('s1a', o['notes']); self.assertEqual({r['state'] for r in o['panel']['rules'] if r['id'] in o['nodata']}, {'мало'}); r = next(r for r in load(OUT / 'panel.json')['rules'] if r['id'] == 's1a')
        if r['state'] != 'мало':
            self.assertEqual(next(c for c in o['panel']['changes'] if c[1] == 's1a'), ['2026-12-02', 's1a', r['name'], r['state'], 'мало', '2026-11-03']); self.assertEqual(o['sig']['s1a']['states'][-1], ['2026-12-02', 'мало'])
        self.assertEqual(set(o['sig']), set(ru.IDS)); json.dumps(o, allow_nan=False); self.assertFalse(o['stale'])


if __name__ == '__main__':
    unittest.main()

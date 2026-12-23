"""Отказы: источник молчит или ограничил, день потерян, запись оборвалась. Каждый случай уже был на стенде; здесь — чтобы не вернулся. Выдуманный рынок, без сети."""
import datetime as dt, gzip, json, os, shutil, sys, tempfile, unittest, warnings
from pathlib import Path
H = Path(__file__).resolve().parents[1]; os.environ.setdefault('S853_STATE', tempfile.mkdtemp(prefix='s853-fail-')); os.environ['S853_NOW'] = '2026-12-21T18:40'; os.environ.setdefault('S853_RELAY_KEY', 'k' * 40)
sys.path[:0] = [str(H / 'ops'), str(H / 'tests')]
import numpy as np
import fake_store
import common
from common import *
import build, ext as xt, feed, ingest, inputs, lists, quiet, rebuild, run
from ctx import Ctx
from store import Store
from yahoo import YahooError
warnings.simplefilter('ignore'); np.seterr(all='ignore')
DAY, LAST = dt.date(2026, 12, 18), dt.date(2026, 12, 21); DAYS2 = (DAY, LAST); BASE = STATE / 'base'


def setUpModule():
    fake_store.make(STORE); build.main(STORE, OUT)


def tearDownModule():
    shutil.rmtree(STATE, ignore_errors=True)


def quotes(day, pre=False):
    from test_ops import quotes as q
    return q(day, pre)


def snap(R, day, name):
    """снимок на диске, каким его оставил бы прогон: name — ЧЧММ-метка"""
    SNAP.mkdir(exist_ok=True); p = SNAP / f'{day}-{name}.jsonl.gz'
    with gzip.open(p, 'wt') as f:
        f.writelines(json.dumps(q) + '\n' for q in R)
    return p


class Net(feed.Relay):
    """посредник с заданными отказами: down — что отвечать на ряды, nav — молчат ли стоимости активов"""
    def __init__(s, R=(), down=None, nav=True):
        super().__init__(pause=0); s.pas = {'crumb': 'c', 'cookie': 'k'}; s.R = {q['symbol']: q for q in R}; s.down = down; s.nav = nav; s.asked = []; s.charts = 0; s.on_chart = None

    def _post(s, body, tries=3):
        if body['op'] == 'quotes':
            s.asked += body['symbols']; return dict(quoteResponse=dict(result=[s.R[t] for t in body['symbols'] if t in s.R and (s.nav or s.R[t]['quoteType'] != 'MUTUALFUND')]))
        s.charts += 1
        if s.on_chart:
            s.on_chart()
        raise YahooError(s.down or 'посредник 429')


class Case(unittest.TestCase):
    def setUp(self):
        WARN.clear(); os.environ['S853_NOW'] = '2026-12-21T18:40'; [(STATE / n).unlink(missing_ok=True) for n in ('inputs.json', 'gone.json', 'alias.json', 'opens.json', 'opens.jsonl', 'steps.json')]
        self.client = feed.client; self.hist = (STORE / 'hist/2026.npz').read_bytes()

    def tearDown(self):
        feed.client = self.client; shutil.rmtree(SNAP, ignore_errors=True); (STORE / 'hist/2026.npz').write_bytes(self.hist); shutil.rmtree(STORE / 'live'); (STORE / 'live').mkdir(); os.environ['S853_NOW'] = '2026-12-21T18:40'; WARN.clear()

    def drop(self, *days):
        """убрать дни из истории: дальше они приходят файлами дня или теряются"""
        z = dict(np.load(STORE / 'hist/2026.npz')); k = ~np.isin(z['days'], [int(np.datetime64(d).astype(int)) for d in days]); np.savez(STORE / 'hist/2026.npz', **{a: v[k] for a, v in z.items()})


class Source(Case):
    def test_silent_navs_do_not_stop_the_day(self):
        """стоимости активов молчат — снимок готов и день пишется; днём их и не спрашиваем"""
        R = quotes(LAST); self.drop(LAST); y = Net(R, nav=False); feed.client = lambda: (y, 'посредник'); Q, _ = feed.snapshot('close'); self.assertTrue(any(t.startswith('XC') for t in y.asked)); self.assertTrue(ingest.day_file(Q, LAST)); self.assertFalse(np.isfinite(np.load(STORE / f'live/{LAST}.npz')['fnd_N']).any())
        y.asked = []; feed.snapshot('last'); self.assertFalse([t for t in y.asked if t in {'X' + a + 'X' for a in load(STORE / 'assets.json')['fnd']['t']}])

    def test_three_refusals_shut_the_charts(self):
        y = Net(); n = 0
        for i in range(50):
            try:
                y.chart('A', rng='5d')
            except feed.Shut:
                n += 1
            except YahooError:
                pass
        self.assertEqual((y.charts, n), (3, 47)); y = Net(down='посредник 404')
        for i in range(5):
            with self.assertRaises(YahooError):
                y.chart('A', rng='5d')
        self.assertEqual(y.charts, 5)              # незнакомая бумага — не отказ источника

    def test_no_wait_after_last_try(self):
        """код 429: пятнадцать секунд между двумя попытками и ни секундой больше"""
        import time, urllib.error, urllib.request
        old = time.sleep, urllib.request.urlopen; w = []

        def refuse(*a, **k):
            raise urllib.error.HTTPError('u', 429, 'много', {}, None)
        time.sleep, urllib.request.urlopen = w.append, refuse
        try:
            with self.assertRaises(YahooError):
                feed.Relay(pause=0).chart('A', rng='5d')
        finally:
            time.sleep, urllib.request.urlopen = old
        self.assertEqual(w, [15])

    def test_day_is_on_disk_before_any_chart(self):
        R = quotes(LAST); self.drop(LAST); S = {q['symbol']: q for q in R}
        for t in ('S001', 'S002', 'S003', 'S004', 'S005'):
            S[t].update(regularMarketOpen=S[t]['regularMarketPreviousClose'] * 1.3, regularMarketDayHigh=S[t]['regularMarketPreviousClose'] * 1.4, regularMarketVolume=1e8)
        y = Net(R); y.on_chart = lambda: self.assertTrue((STORE / f'live/{LAST}.npz').exists()); self.assertTrue(ingest.day_file(R, LAST, y)); self.assertEqual(y.charts, feed.SHUT)

    def test_bad_open_is_thrown_out_of_the_file(self):
        R = quotes(LAST); self.drop(LAST); q = next(q for q in R if q['symbol'] == 'S001'); p = q['regularMarketPreviousClose']; q.update(regularMarketOpen=p * 1.3, regularMarketDayHigh=p * 1.4, regularMarketVolume=1e8); y = Net(R); t = int(dt.datetime(2026, 12, 21, 9, 30, tzinfo=NY).timestamp())
        y._post = lambda body, tries=3: dict(chart=dict(result=[dict(meta={}, timestamp=[t], indicators=dict(quote=[dict(open=[p], high=[p], low=[p], close=[p], volume=[1])]))])); self.assertTrue(ingest.day_file(R, LAST, y)); x = np.load(STORE / f'live/{LAST}.npz'); self.assertTrue(np.isnan(x['stk_O'][1])); self.assertTrue(np.isfinite(x['stk_C'][1]))


class Lost(Case):
    def calc(self, o):
        old = run.OUT; run.OUT = o
        try:
            return run.calc()
        finally:
            run.OUT = old

    @staticmethod
    def obs(o, k):
        return [x for x in (o / f'obs/{k}.csv').read_text().split('\n')[1:] if x]

    def test_leftover_does_not_block(self):
        """обрывок записи прошлого прогона: до уборки хранилище не читалось вовсе"""
        for p in ('live/2026-12-21.tmp.npz', '2026-12-21.tmp.npz', 'ext/.vx.csvab12'):
            (STORE / p).write_bytes(b'obryvok')
        with self.assertRaises(ValueError):
            Store(STORE, groups=())
        sweep(); self.assertEqual(str(Store(STORE, groups=()).days[-1]), str(LAST)); self.assertFalse(list(STORE.glob('*.tmp.npz')) + list(STORE.glob('ext/.*')))

    def test_lost_day_does_not_stop_the_panel(self):
        """потерян день: следующий пишется, тревога названа, расчёт идёт; нашёлся день — его наблюдения дописаны"""
        D, L, full = quotes(DAY), quotes(LAST), {f.name: f.read_text() for f in (OUT / 'obs').glob('*.csv')}; o = STATE / 'gap'; shutil.rmtree(o, ignore_errors=True); shutil.copytree(OUT, o)
        for f in (o / 'obs').glob('*.csv'):
            f.write_text('\n'.join(x for x in f.read_text().split('\n') if x[:10] < str(DAY) or x[:4] == 'date') + '\n')
        [seen(k, LAST) for k in ('cboe', 'eve', 'vx', 'ins', 'hour')]; [sure(d, 'тест') for d in DAYS2]; self.drop(*DAYS2); self.assertTrue(ingest.day_file(L, LAST)); self.assertTrue(any('пропущено дней: 1 (2026-12-18)' in w for w in WARN)); self.assertEqual(holes(), [DAY]); P = self.calc(o); self.assertEqual(P['asof'], str(LAST)); self.assertEqual({k: self.obs(o, k)[-1][:10] for k in ('peers', 'adr', 'funds', 'cef')}, {k: max(x[:10] for x in full[f'{k}.csv'].split('\n')[1:] if '2' <= x[:10] < str(DAY)) for k in ('peers', 'adr', 'funds', 'cef')})      # день после дыры ждёт: отбор шёл бы по позавчерашним ценам
        os.environ['S853_NOW'] = '2026-12-22T09:20'; self.assertTrue(lists.morning(dt.date(2026, 12, 22), [{**q, 'regularMarketTime': q['regularMarketTime'], 'preMarketTime': None} for q in L])); os.environ['S853_NOW'] = '2026-12-21T18:40'
        self.assertTrue(ingest.day_file(D, DAY)); self.assertEqual(holes(), []); self.calc(o)
        for f in full:
            if '.money' not in f:
                self.assertEqual(sorted(self.obs(o, f[:-4])), sorted(x for x in full[f].split('\n')[1:] if x), f)      # догнали: те же дни и те же числа, что без потери

    def test_day_without_net_asset_values(self):
        """стоимость активов не пришла вовсе: наблюдение «дешёвых фондов» по ней не пишется; ряды её дали — записано то же, что без сбоя"""
        o = STATE / 'nav'; shutil.rmtree(o, ignore_errors=True); shutil.copytree(OUT, o); W = [cal.shift(LAST, -k) for k in (3, 2, 1, 0)]; full = self.obs(o, 'cef'); true = dict(zip(W, Store(STORE, str(W[0]), trim=False).g['fnd'].N.copy())); keep = true[W[0]]; R = [[q for q in quotes(d) if q['quoteType'] != 'MUTUALFUND'] for d in W]; f = o / 'obs/cef.csv'; f.write_text('\n'.join(x for x in f.read_text().split('\n') if x[:10] < str(W[0]) or x[:4] == 'date') + '\n'); self.drop(*W); [seen(k, LAST) for k in ('cboe', 'eve', 'vx', 'ins', 'hour')]; [sure(d, 'тест') for d in W[:3]]
        for d, q in zip(W, R):
            os.environ['S853_NOW'] = f'{d}T18:40'; ingest.day_file(q, d)
        for d in W[1:]:
            ingest.amend(d, lambda X, d=d: X.update(fnd_N=true[d]))
        self.assertEqual(ingest.nav_holes(), [W[0]]); self.calc(o); self.assertEqual(load(o / 'sig/cef.json')['last'][0][0], str(LAST)); self.assertLess(self.obs(o, 'cef')[-1][:10], str(LAST)); sure(LAST, 'тест'); self.calc(o); self.assertNotIn(str(W[2]), {x[:10] for x in self.obs(o, 'cef')}); self.assertIn(str(W[3]), {x[:10] for x in self.obs(o, 'cef')}); A = load(STORE / 'assets.json')['fnd']['t']

        class Y:
            def chart(s, sym, **k):
                return {}, [(int(dt.datetime.combine(W[0], dt.time(9, 30), NY).timestamp()), 1., 1., 1., float(keep[A.index(sym[1:-1])]), 0., 0.)], {}, {}
        ingest.nav_charts(Y()); self.assertEqual(ingest.nav_holes(), []); np.testing.assert_allclose(np.load(STORE / f'live/{W[0]}.npz')['fnd_N'], keep, rtol=1e-6); self.calc(o); self.assertEqual([x for x in self.obs(o, 'cef') if x[:10] == str(W[2])], [x for x in full if x[:10] == str(W[2])])

    def test_rebuild_from_charts(self):
        """день, собранный из рядов по одной бумаге, равен потерянному; обрыв посередине — продолжаем с того же места; чужих данных за сегодня не берём"""
        F = Store(STORE, '2026-12-01', trim=False); A = load(STORE / 'assets.json'); B = {}; at = lambda d: int(dt.datetime.combine(d.astype(object), dt.time(9, 30), NY).timestamp())
        for g in F.g:
            for j, t in enumerate(F.g[g].t):
                B[t.replace('.', '-')] = [(at(d), *(float(F.g[g].X[k][i, j]) for k in 'OHLCV'), 0.) for i, d in enumerate(F.days)]
                if g == 'fnd' and A['fnd']['kind'][j] == 'cef':
                    B['X' + t + 'X'] = [(at(d), 1., 1., 1., float(F.g[g].N[i, j]), 0., 0.) for i, d in enumerate(F.days)]
        full = {k: v[np.load(STORE / 'hist/2026.npz')['days'] == np.datetime64(DAY).astype(int)][0] for k, v in dict(np.load(STORE / 'hist/2026.npz')).items() if k != 'days'}; L = quotes(LAST); self.drop(*DAYS2)

        class Rows:
            bad, n, stop = 0, 0, 100

            def chart(s, sym, rng=None, **k):
                s.n += 1
                if s.n > s.stop:
                    raise feed.Shut('закрыто')
                if sym not in B:
                    raise YahooError('404')
                return {}, B[sym], {}, {}
        y = Rows(); ingest.day_file(L, LAST); self.assertFalse(rebuild.step(y)); self.assertFalse((STORE / f'live/{DAY}.npz').exists()); y.stop = 10 ** 6; y.n = 0; self.assertTrue(rebuild.step(y)); self.assertLess(y.n, len(B) + 100 - 90); x = np.load(STORE / f'live/{DAY}.npz')
        for k in full:
            np.testing.assert_allclose(x[k], full[k], rtol=1e-3 if k[-1] == 'V' else 2e-5, err_msg=k)
        self.assertEqual(holes(), []); self.assertFalse(rebuild.step(y)); (STORE / f'live/{LAST}.npz').unlink(); self.assertEqual(holes(), [LAST]); self.assertFalse(rebuild.step(y))        # последний закрытый день дают котировки, а не ряды

    def test_rebuild_undoes_later_split(self):
        """ряд Yahoo пересчитан на сплит 3:1, случившийся позже дня, и не знает о выплате в цене закрытия"""
        t = lambda d: int(dt.datetime(2026, 12, d, 9, 30, tzinfo=NY).timestamp()); r = rebuild.row(DAY, [(t(17), 10., 11., 9., 10., 300., 0.), (t(18), 9.5, 10., 9., 9.8, 600., 0.), (t(21), 9., 9., 9., 9., 1., 0.)], {DAY: .5}, {LAST: 3.}); self.assertEqual(r, [28.5, 30., 27., 29.4, 200, 28.5, 1.5]); self.assertIsNone(rebuild.row(DAY, [(t(17), 1., 1., 1., 1., 1., 0.)], {}, {}))

    def test_alarm_repeats_daily(self):
        """канал поломок различает причины без чисел: на другой день та же беда обязана звучать иначе"""
        import re
        cut = lambda s: re.sub(r'\d+', '#', s); a = cut(daily('нет дня 2026-12-18')); os.environ['S853_NOW'] = '2026-12-22T18:40'; self.assertNotEqual(a, cut(daily('нет дня 2026-12-18')))


class Tables(Case):
    def test_append_equals_full_pack(self):
        """дозапись потоком даёт тот же csv и те же столбцы npz, что полное перечитывание; обрыв между ними догоняется"""
        E = EXT / 'hour.csv.gz'; keep = E.read_bytes(); xt.pack(E); N = EXT / 'hour.npz'
        try:
            row = lambda t, d, v: dict(ticker=t, date=d, o=v, h1=v, l1=v, c1=v, v1=100, l2=v, h2=v); a = xt.table(E); n = len(a['date']); self.assertEqual(inputs.append('hour.csv.gz', [row('ДЛИННЫЙ-ТИКЕР', '2026-12-22', 1.25), row('S001', '2026-12-22', 2.5)], ('ticker', 'date')), 2); self.assertEqual(inputs.append('hour.csv.gz', [row('S001', '2026-12-22', 9), row('S002', '2026-12-22', 3)], ('ticker', 'date')), 1)
            inc = dict(np.load(N)); old = N.read_bytes(); xt.pack(E); ref = dict(np.load(N)); self.assertEqual(len(ref['date']), n + 3)
            for k in ref:
                np.testing.assert_array_equal(inc[k], ref[k], k); self.assertEqual(inc[k].dtype, ref[k].dtype, k)
            with gzip.open(E, 'at') as f:
                f.write('S003,2026-12-23,1,1,1,1,1,1,1\n')
            inputs.append('hour.csv.gz', [row('S004', '2026-12-23', 4)], ('ticker', 'date')); self.assertEqual(list(np.load(N)['ticker'][-2:]), ['S003', 'S004']); self.assertTrue(old)
        finally:
            E.write_bytes(keep); N.unlink()

    def test_few_hourly_bars_are_not_written(self):
        """ответили меньше 80 % бумаг — в таблицу не идёт ничего, вход не отмечен; ответили все — пишется"""
        E = EXT / 'hour.csv.gz'; keep = E.read_bytes(); S = Store(STORE, str(Store(STORE, groups=()).days[-140]), groups=('stk', 'fnd')); c = Ctx(S); P, V = np.asarray(c.k.P[-1], float), np.asarray(c.VOL[-2], float); t = int(dt.datetime(2026, 12, 21, 9, 30, tzinfo=NY).timestamp()); c.k.L[-1] = P * (1 - 3 * V); n = [0]

        class Some:
            few = 5

            def chart(s, sym, **k):
                n[0] += 1; return {}, [(t, 9., 9.1, 8.9, 9., 1000, 9.)] if n[0] <= s.few else [], {}, {}
        try:
            with self.assertRaises(Alarm):
                inputs.hour(Some(), S, c, str(LAST))
            self.assertGreater(n[0], 20); self.assertEqual(E.read_bytes(), keep); self.assertIsNone(seen('hour')); Some.few = 10 ** 6; inputs.hour(Some(), S, c, str(LAST)); self.assertEqual(seen('hour'), str(LAST)); self.assertNotEqual(E.read_bytes(), keep)
        finally:
            E.write_bytes(keep)


class Server(unittest.TestCase):
    def test_quiet_window_knows_short_days(self):
        q = lambda s: bool(quiet.quiet(dt.datetime.fromisoformat(s)))
        self.assertEqual([q(f'2026-12-23T{t}') for t in ('07:59', '08:00', '09:59', '10:00', '12:45', '15:30', '16:29', '16:30')], [False, True, True, False, False, True, True, False])
        self.assertEqual([q(f'2026-12-24T{t}') for t in ('08:30', '12:29', '12:30', '13:29', '13:30', '15:45')], [True, False, True, True, False, False]); self.assertFalse(q('2026-12-25T09:00')); self.assertFalse(q('2026-12-26T09:00'))

    def test_scripts_parse(self):
        import subprocess
        for f in ('install.sh', 'uninstall.sh'):
            self.assertEqual(subprocess.run(['bash', '-n', str(H / 'ops' / f)]).returncode, 0)
        self.assertIn('own-addresses.conf', (H / 'ops/install.sh').read_text())


if __name__ == '__main__':
    unittest.main()

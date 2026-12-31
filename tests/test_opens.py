"""Окончательные открытия: днём и поздним вечером Yahoo показывает у NASDAQ не открытие биржи, а первую сделку. Подменённые цены не должны пройти ни в наблюдения, ни в итоги — и панель не должна из-за них встать. Выдуманный рынок, без сети."""
import datetime as dt, json, os, re, shutil, sys, tempfile, time, unittest, warnings
from pathlib import Path
H = Path(__file__).resolve().parents[1]; os.environ.setdefault('S853_STATE', tempfile.mkdtemp(prefix='s853-opens-')); os.environ['S853_NOW'] = '2026-12-21T18:40'; os.environ.setdefault('S853_RELAY_KEY', 'k' * 40)
sys.path[:0] = [str(H / 'ops'), str(H / 'tests')]
import numpy as np
import test_fail as tf, test_ledger as tl
from test_ops import daytime
from common import *
import build, feed, ingest, inputs, journal, rebuild, run
from store import Store
from yahoo import YahooError
warnings.simplefilter('ignore'); np.seterr(all='ignore')
DAY, LAST = tf.DAY, tf.LAST; setUpModule, tearDownModule = tf.setUpModule, tf.tearDownModule; O = 'regularMarketOpen'


def plan():
    """минуты от закрытия, в которые обязаны быть снимки: числа — только из ops/ingest.py"""
    return [ingest.AFTER + n * ingest.EVERY for n in range(ingest.SHOTS)]


def at(day, t):
    os.environ['S853_NOW'] = f'{day}T{t}'


class Bars:
    """ряды Yahoo по одной бумаге: окончательные цены хранилища. empty — дни, места которых ещё пусты; stop — после скольких ответов источник закрылся"""
    def __init__(s, F, empty=(), stop=10 ** 9):
        s.F, s.empty, s.stop, s.n, s.bad, s.asked = F, set(empty), stop, 0, 0, []

    def chart(s, sym, rng=None, interval='1d', **k):
        if interval != '1d':
            raise YahooError('404')
        s.n += 1; s.asked.append(sym)
        if s.n > s.stop:
            raise feed.Shut('закрыто')
        g, j = next((g, G.ix[sym]) for g, G in s.F.g.items() if sym in G.ix); f = lambda i, x: float(s.F.g[g].X[x][i, j]); return {}, [(int(dt.datetime.combine(d.astype(object), dt.time(9, 30), NY).timestamp()), *(f(i, x) for x in 'OHLCV'), 0.) for i, d in enumerate(s.F.days) if d.astype(object) not in s.empty], {}, {}


class Case(tl.Case):
    def setUp(self):
        super().setUp(); self.true = {d: tf.quotes(d) for d in (DAY, LAST)}; self.day = {d: daytime(R) for d, R in self.true.items()}; self.F = Store(STORE, '2026-12-01', trim=False); self.sleep = time.sleep; self.slept = []; time.sleep = self.slept.append

    def tearDown(self):
        time.sleep = self.sleep; super().tearDown()

    def got(self, day=DAY):
        """открытия файла дня против окончательных: сколько акций разошлись"""
        x = np.load(STORE / f'live/{day}.npz')['stk_O']; y = self.F.g['stk'].O[self.F.idx(str(day))]; return int((np.abs(x / y - 1) > 1e-6).sum())

    def last(self, k):
        return max(x[:10] for x in (OUT / f'obs/{k}.csv').read_text().split('\n')[1:] if x)

    def row(self, k, d):
        return next((x for x in (OUT / f'obs/{k}.csv').read_text().split('\n') if x[:10] == str(d)), None)


class Doubt(Case):
    def test_snapshot_is_judged_by_its_own_prices(self):
        """верный снимок расходится с дневным у заметной доли бумаг NASDAQ, подменённый — ни у одной; неполный и целиком другой тоже не годятся"""
        T, D = self.true[DAY], self.day[DAY]; self.assertEqual(ingest.doubt(T, DAY), ''); tf.snap(D, DAY, '1540-last'); self.assertEqual(ingest.doubt(T, DAY), ''); self.assertIn('дневные открытия', ingest.doubt(D, DAY)); self.assertIn('неполный', ingest.doubt(T[::2], DAY)); self.assertIn('неполный', ingest.doubt([], DAY)); self.assertIn('неполный', ingest.doubt(self.true[LAST], DAY))
        self.assertIn('сменились у 100%', ingest.doubt([{**q, O: q[O] * 1.01} for q in T if q.get(O)], DAY)); few = [q if q['symbol'] not in ('S001', 'S003') else {**q, O: q[O] * 1.001} for q in D]; self.assertIn('дневные', ingest.doubt(few, DAY))

    def test_without_the_closing_snapshot_the_file_is_the_judge(self):
        """прогон 15:40 не состоялся: сравниваем с файлом дня, он записан по подменённым открытиям"""
        self.drop(DAY, LAST); at(DAY, '18:40'); ingest.day_file(self.day[DAY], DAY); self.assertGreater(self.got(), 10); self.assertEqual(ingest.doubt(self.true[DAY], DAY), ''); self.assertIn('дневные', ingest.doubt(self.day[DAY], DAY)); self.assertEqual(ingest.final_open(self.day[DAY], DAY), 'Yahoo показывает дневные открытия'); self.assertEqual(sure(), {}); self.assertEqual(unsure(), [DAY]); self.assertEqual(ingest.final_open(self.true[DAY], DAY), ''); self.assertEqual((self.got(), unsure()), (0, []))


class Snapshot(Case):
    def shots(self, *R):
        """снимки, которые Yahoo отдаст по очереди; None — отказ; кончились — повторяется последний. Часы идут вместе с ожиданием; self.when — минуты от закрытия до каждого снимка"""
        R = list(R); old = feed.snapshot; self.addCleanup(setattr, feed, 'snapshot', old); self.taken, self.when = [], []; time.sleep = lambda s: os.environ.__setitem__('S853_NOW', (now().replace(tzinfo=None) + dt.timedelta(seconds=float(s))).isoformat())

        def one(label, syms=None):
            q = R.pop(0) if len(R) > 1 else R[0]; self.taken.append(label); self.when.append(round((now() - close_time(now().date())).total_seconds() / 60, 6))
            if q is None:
                raise YahooError('посредник 502')
            return q, tf.snap(q, now().date(), f'{now():%H%M}-{label}')
        feed.snapshot = one

    def test_hour(self):
        """один будильник на обычный и короткий день: работает звонок, который вскоре после закрытия; лишний ничего не доказывает"""
        ring = re.search(r'13,16:(\d\d):00', (H / 'ops/systemd/strategy853-opens.timer').read_text())[1]; tf.snap(self.day[LAST], LAST, '1540-last')
        for d, h, n in ((LAST, 13, 0), (LAST, 16, ingest.SHOTS), ('2026-12-24', 16, 0), ('2026-12-25', 16, 0)):
            self.shots(self.true[LAST]); at(d, f'{h}:{ring}'); (STATE / 'idle').unlink(missing_ok=True); os.environ['INVOCATION_ID'] = 'x'; self.assertEqual(run.main('opens'), 0); self.assertEqual((len(self.taken), (STATE / 'idle').exists()), (n, not n), (d, h))
        del os.environ['INVOCATION_ID']; at('2026-12-24', f'13:{ring}'); short = lambda R: [{**q, 'regularMarketTime': int(dt.datetime(2026, 12, 24, 13, tzinfo=NY).timestamp())} for q in R]; tf.snap(short(self.day[LAST]), '2026-12-24', '1240-last'); self.shots(short(self.true[LAST])); self.assertEqual(run.main('opens'), 0); self.assertEqual(self.when, plan())

    def test_second_try(self):
        """окно верных открытий застал лишь один из снимков, любой по счёту, — этого хватает; не вышел ни один — тревога, больше SHOTS снимков не бывает"""
        tf.snap(self.day[LAST], LAST, '1540-last')
        for i in range(ingest.SHOTS):
            at(LAST, '16:01'); self.shots(*[self.true[LAST] if n == i else None if n % 2 else self.day[LAST] for n in range(ingest.SHOTS)]); self.assertEqual(run.main('opens'), 0, i); self.assertEqual((self.taken, self.when), (['open'] * ingest.SHOTS, plan()))
        at(LAST, '16:01'); self.shots(None); self.assertEqual(run.main('opens'), 8); self.assertIn('снимок не вышел', WARN[-1]); self.assertEqual(self.when, plan())

    def test_timer(self):
        """каждый будильник включают и установка, и восстановление; час снимка в нём один на обычный и короткий день и попадает в час после закрытия"""
        T = {p.name[12:-6] for p in (H / 'ops/systemd').glob('*.timer')}
        for f in ('install.sh', 'restore.sh'):
            self.assertEqual(set(re.search(r'^for t in (.*); do systemctl', (H / 'ops' / f).read_text(), re.M)[1].split()), T, f)
        t = re.findall(r'^OnCalendar=Mon\.\.Fri \*-\*-\* 13,16:(\d\d):00 America/New_York$', (H / 'ops/systemd/strategy853-opens.timer').read_text(), re.M); self.assertEqual(len(t), 1); self.assertTrue(0 < int(t[0]) < 60); self.assertIn(f'16:{t[0]} (13:{t[0]} в короткий день)', (H / 'ops/README.md').read_text())


class Evening(Case):
    def start(self, day=DAY, empty=(), stop=10 ** 9):
        """вечер дня day: 15:40 и 18:30 — подменённые открытия, ряды — окончательные"""
        tl.Steps.quiet(self); self.full = {k: (OUT / f'obs/{k}.csv').read_text() for k in ('peers', 'adr', 'hot_n', 'ssr', 'cef')}; self.y = tf.Net(); self.bars = Bars(self.F, empty, stop); self.drop(DAY, LAST); feed.client = lambda: (self.y, 'посредник'); run.mend = self.old[5]; self.y.chart = self.bars.chart; self.evening(day)

    def evening(self, day):
        at(day, '18:40'); self.y.R = {q['symbol']: q for q in self.day[day]}; tf.snap(self.day[day], day, '1540-last')

    def test_final_the_same_evening(self):
        """снимок после закрытия есть: файл дня сразу с окончательными открытиями, наблюдения и итог сделки записаны вечером, утренний прогон ничего не меняет"""
        full = {k: (OUT / f'obs/{k}.csv').read_text().split('\n') for k in ('peers', 'adr')}; self.put(cal.shift(DAY, -1)); self.start(); tf.snap(self.true[DAY], DAY, '1620-open'); run.main('close'); self.assertEqual((self.got(), unsure(), sure()), (0, [], {str(DAY): 'снимок 16:20'}))
        for k, x in full.items():
            self.assertEqual(self.row(k, DAY), next(q for q in x if q[:10] == str(DAY)), k)
        self.assertTrue((DIARY / f'{cal.shift(DAY, -1)}/adr.result.json').exists()); self.assertFalse([w for w in WARN if 'открыти' in w]); a = (STORE / f'live/{DAY}.npz').read_bytes(); at(LAST, '08:30'); run.main('check'); b = np.load(STORE / f'live/{DAY}.npz'); self.assertEqual(self.got(), 0); self.assertTrue(a and len(b.files))

    def test_substituted_opens_never_get_in(self):
        """верного снимка нет: день на странице виден, но ни наблюдений, ни итогов; тревога одна; следующий день идёт своим чередом, ночью открытия приходят из рядов, и всё дописывается теми же числами, что без сбоя"""
        self.put(cal.shift(DAY, -1)); full = {k: (OUT / f'obs/{k}.csv').read_text().split('\n') for k in ('peers', 'adr', 'hot_n', 'ssr', 'hot_s', 'cef')}; self.start(empty=[DAY]); say = lambda: [w for w in WARN if 'открытия' in w]
        self.assertEqual(run.main('close'), 8); self.assertEqual(len(say()), 1); self.assertIn('снимка вскоре после закрытия нет', say()[0]); self.assertGreater(self.got(), 10); self.assertEqual(load(OUT / 'sig/peers.json')['last'][0][0], str(DAY)); [self.assertLess(self.last(k), str(DAY), k) for k in full]; self.assertFalse((DIARY / f'{cal.shift(DAY, -1)}/adr.result.json').exists())
        WARN.clear(); at(DAY, '22:40'); run.main('night'); at(LAST, '08:30'); self.y.R = {q['symbol']: q for q in self.day[DAY]}; run.main('check'); self.assertEqual(say(), []); self.assertEqual(self.bars.asked.count('QQQ'), 0)          # ряды ещё пусты — не спрашиваем
        self.evening(LAST); tf.snap(self.true[LAST], LAST, '1620-open'); [seen(k, LAST) for k in ('cboe', 'eve', 'vx', 'ins', 'hour')]; run.main('close'); self.assertEqual((self.got(LAST), unsure()), (0, [DAY])); self.assertEqual({k: (self.row(k, DAY) is None, self.row(k, LAST) is None) for k in ('peers', 'adr', 'hot_n', 'cef')}, dict(peers=(True, False), adr=(True, True), hot_n=(True, True), cef=(False, False)))
        self.bars.empty.clear(); at(LAST, '22:40'); run.main('night'); self.assertEqual((self.got(), unsure(), sure()[str(DAY)]), (0, [], 'ряды Yahoo')); self.assertEqual(say(), []); self.assertTrue((DIARY / f'{cal.shift(DAY, -1)}/adr.result.json').exists())
        for k, x in full.items():
            a, b = [{q.split(',')[0]: float(q.split(',')[1]) for q in z[1:] if q} for z in ((OUT / f'obs/{k}.csv').read_text().split('\n'), x)]; self.assertEqual(set(a), set(b), k); self.assertLess(max(abs(a[d] - b[d]) for d in a), 3e-8, k)
        A = load(STORE / 'assets.json')['stk']; self.assertTrue({A['ex'][A['t'].index(s)] for s in self.bars.asked if s[0] == 'S' and s[1:].isdigit()} <= {'NASDAQ'})

    def test_rows_later_and_in_parts(self):
        """ряды пусты — один запрос за ночь; источник закрылся посередине — продолжаем с того же места; пришло меньше 90 % — день не подтверждён, каждое утро тревога"""
        self.start(empty=[DAY]); run.main('close'); at(LAST, '22:40'); self.assertFalse(rebuild.opens(self.bars)); self.assertEqual(self.bars.asked, ['QQQ']); self.bars.empty.clear(); self.bars.n, self.bars.stop = 0, 40; self.assertFalse(rebuild.opens(self.bars)); self.assertGreater(self.got(), 0); n = len(rebuild.OPART.read_text().splitlines()); self.assertEqual(n, 40); self.bars.n, self.bars.stop = 0, 10 ** 9; self.assertTrue(rebuild.opens(self.bars)); self.assertEqual((self.got(), unsure(), rebuild.OPART.exists()), (0, [], False)); self.assertFalse(rebuild.opens(self.bars))
        (STATE / 'opens.json').unlink(); far = self.F.g['stk'].C.copy(); self.F.g['stk'].X['C'] = far * 1.05; self.assertFalse(rebuild.opens(self.bars)); self.F.g['stk'].X['C'] = far; self.assertEqual(unsure(), [DAY]); WARN.clear(); at('2026-12-22', '08:30'); run.lost(); self.assertIn('открытия не подтверждены за 2026-12-18', WARN[-1])      # чужое закрытие — чужая бумага

    def test_torn_snapshot_does_not_stop_the_evening(self):
        """снимок на диске битый: день, списки на завтра и расчёт на месте, день ждёт рядов"""
        self.start(); (SNAP / f'{DAY}-1620-open.jsonl.gz').write_bytes(b'obryvok'); self.assertEqual(run.main('close'), 8); self.assertTrue(any(w.startswith('открытия: BadGzipFile') for w in WARN)); self.assertEqual(unsure(), [DAY]); self.assertTrue(list((DIARY / str(LAST)).glob('*.json'))); self.assertEqual(load(OUT / 'panel.json')['asof'], str(DAY))

    def test_missing_opens_end_in_words(self):
        """верных открытий так и не нашлось: через 15 торговых дней итог закрыт словами, а не числом"""
        self.put(cal.shift(DAY, -1)); self.start(); run.main('close'); self.assertEqual(journal.results(), 0); at(cal.shift(DAY, 17), '12:00'); self.assertEqual(journal.results(), 1); r = load(DIARY / f'{cal.shift(DAY, -1)}/adr.result.json'); self.assertEqual((r['x'], r['note']), (None, 'нет верных цен открытия'))

    def test_suspicious_open_is_checked_after_the_correction(self):
        """разрыв 30 % по дневному открытию, а окончательное обычное: бумагу не выбрасываем"""
        self.start(); q = self.y.R['S001']; p = q['regularMarketPreviousClose']; q.update({O: p * 1.3, 'regularMarketDayHigh': p * 1.4, 'regularMarketVolume': 1e8}); true = json.loads(json.dumps(self.true[DAY])); next(x for x in true if x['symbol'] == 'S001').update(q | {O: p * 1.01, 'regularMarketDayLow': p * .9}); q['regularMarketDayLow'] = p * .9; tf.snap(true, DAY, '1620-open'); ask = []
        self.y.chart = lambda s, **k: ask.append(s) or (_ for _ in ()).throw(YahooError('404')); run.main('close'); self.assertAlmostEqual(float(np.load(STORE / f'live/{DAY}.npz')['stk_O'][1]) / p, 1.01, 5); self.assertNotIn('S001', ask)


class Etalon(Case):
    def test_yesterday_is_not_ready(self):
        """утренняя сверка с рядами берёт позавчерашний день: места вчерашнего в рядах ещё пусты. Порог открытий свой: верный снимок проходит, подменённый — нет"""
        [(STATE / n).unlink(missing_ok=True) for n in ('etalon.json',)]; self.drop(DAY, LAST); at(LAST, '18:40'); b = Bars(self.F, [LAST]); ingest.day_file(self.true[DAY], DAY); sure(DAY, 'снимок 16:20'); ingest.etalon(b, DAY); z = load(STATE / 'etalon.json')[str(DAY)]; self.assertEqual((z['open1'], z['open20'], z['opens']), (1., 1., 'снимок 16:20'))
        with self.assertRaises(Alarm):
            ingest.day_file(self.true[LAST], LAST); ingest.etalon(b, LAST)
        bad = daytime(self.true[DAY], 3); ingest.amend(DAY, lambda Z: Z['stk_O'].__setitem__(slice(None), [next(q[O] for q in bad if q['symbol'] == t) for t in load(STORE / 'assets.json')['stk']['t']]))
        with self.assertRaisesRegex(Alarm, r'разошёлся с рядами: ближе 0,2 % закрытий 100% \(до 0,01 % — 100%\), открытий NASDAQ [0-8]'):
            ingest.etalon(b, DAY)
        day = []; old = ingest.etalon, feed.snapshot; ingest.etalon = lambda y, d, k=250: day.append(d); feed.snapshot = lambda l, s=None: (self.true[LAST], None); feed.client = lambda: (tf.Net(), 'посредник'); self.addCleanup(lambda: (setattr(ingest, 'etalon', old[0]), setattr(feed, 'snapshot', old[1]))); tl.Steps.quiet(self); (STATE / 'etalon.json').unlink(); at('2026-12-22', '08:30'); run.main('check'); self.assertEqual(day, [DAY])

    def test_closes_are_compared_within_a_fifth_of_a_percent(self):
        """у мелких бумаг котировка и ряд Yahoo дают чуть разные закрытия: восьмая часть бумаг на 0,05 % — не тревога, на 0,5 % — тревога"""
        (STATE / 'etalon.json').unlink(missing_ok=True); self.drop(DAY, LAST); at(LAST, '18:40'); b = Bars(self.F, [LAST]); ingest.day_file(self.true[DAY], DAY); sure(DAY, 'снимок 16:20'); C = np.load(STORE / f'live/{DAY}.npz')['stk_C']
        def shift(x):
            ingest.amend(DAY, lambda Z: Z['stk_C'].__setitem__(slice(None), np.where(np.arange(len(C)) % 8, C, C * (1 + x))))
        shift(.0005); ingest.etalon(b, DAY); z = load(STATE / 'etalon.json')[str(DAY)]; self.assertLess(z['close1'], .95); self.assertEqual(z['close20'], 1.)
        shift(.005)
        with self.assertRaisesRegex(Alarm, 'закрытий [89]\d%'):
            ingest.etalon(b, DAY)


if __name__ == '__main__':
    unittest.main()

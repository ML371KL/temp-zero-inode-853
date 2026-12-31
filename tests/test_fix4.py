"""Правки 31.12.2026: сверки — только по бумагам с оборотом, вечерняя стоимость активов не берётся, дни без SEC, сплит после дня в сверке с рядами."""
import copy, json, unittest
import test_ops as to
from test_ops import *
for _k in [k for k, v in globals().items() if isinstance(v, type) and issubclass(v, unittest.TestCase)]:
    del globals()[_k]                             # чужие проверки идут в своём файле


def setUpModule():
    to.setUpModule()


class Fix4(unittest.TestCase):
    def setUp(self):
        self.new = dt.date(2026, 12, 22); os.environ['S853_NOW'] = '2026-12-22T18:40'; self.addCleanup(lambda: os.environ.__setitem__('S853_NOW', '2026-12-21T18:40')); (STORE / 'live').mkdir(exist_ok=True); z = np.load(STORE / 'hist/2026.npz'); d = z['days'] == np.datetime64(LAST).astype(int); self.X = {k: v[d][0] for k, v in z.items() if k != 'days'}; self.R = quotes(LAST); h = STORE / 'hist/2026.npz'; raw = h.read_bytes(); np.savez(h, **{k: v[~d] for k, v in z.items()}); self.addCleanup(h.write_bytes, raw); self.p = STORE / f'live/{LAST}.npz'; np.savez(self.p, **self.X); self.addCleanup(lambda: self.p.unlink(missing_ok=True))      # последний день — файлом дня, как на сервере
        A = load(STORE / 'assets.json')['stk']; self.t = A['t']; self.ex = A['ex']; self.pc = {'stk': self.X['stk_C'].copy()}; a = self.X['stk_C'].astype(float) * self.X['stk_V']; self.big = [t for t, k in zip(self.t, a >= ingest.LIQUID) if k]; self.assertGreater(len(self.big), 100); WARN.clear(); self.addCleanup(WARN.clear)

    def test_liquid(self):
        """мелкая бумага — та, у которой оборот прошлого дня меньше порога; нет дня — нет бумаг"""
        self.assertEqual(ingest.liquid(LAST), set(self.big)); self.assertEqual(ingest.liquid(dt.date(2030, 1, 2)), set())

    def test_small_stocks_do_not_ring(self):
        """закрытие мелкой бумаги разошлось — не в счёт; той же бумаги с оборотом — в счёт"""
        R = [dict(q) for q in self.R if q['symbol'] in self.big[:2]]; at = int(dt.datetime.combine(self.new, dt.time(16), NY).timestamp())
        for q in R:
            q['regularMarketTime'] = at; q['regularMarketPreviousClose'] = float(self.pc['stk'][self.t.index(q['symbol'])]) * 1.01
        A = load(STORE / 'assets.json'); one = R[0]['symbol']; self.assertEqual(sorted(ingest.differ(R, A, self.pc, self.new)), sorted(q['symbol'] for q in R)); self.assertEqual(ingest.differ(R, A, self.pc, self.new, {one}), [one]); self.assertEqual(ingest.differ(R, A, self.pc, self.new, set()), [])

    def test_evening_nav_waits(self):
        """с 15:00 до 18:45 под сегодняшней отметкой бывает вчерашнее число: такая котировка не пишется никуда, утренняя ложится в свой день"""
        p = self.p; np.savez(p, **{**self.X, 'fnd_N': np.full_like(self.X['fnd_N'], np.nan)})
        f = lambda h, m, d=LAST: [{**q, 'regularMarketTime': int(dt.datetime.combine(d, dt.time(h, m), NY).timestamp())} for q in self.R if q['quoteType'] == 'MUTUALFUND']; n = lambda: int(np.isfinite(np.load(p)['fnd_N']).sum())
        ingest.fill_nav(f(18, 9)); self.assertEqual(n(), 0); ingest.fill_nav(f(18, 49)[:5]); self.assertEqual(n(), 5); ingest.fill_nav(f(8, 8, self.new)); self.assertEqual(n(), 60)

    def test_quiet_dividend_needs_turnover(self):
        """выплата без события у Yahoo выводится из закрытия, поэтому только у бумаг с оборотом"""
        keep = (STORE / 'ext/divs.csv').read_bytes(); self.addCleanup((STORE / 'ext/divs.csv').write_bytes, keep); p = self.p; X = copy.deepcopy(self.X); j = [self.t.index(t) for t in self.big if self.X['stk_C'][self.t.index(t)] > 5][:2]; X['stk_V'][j[1]] = 1.; np.savez(p, **X); at = int(dt.datetime.combine(self.new, dt.time(16), NY).timestamp())
        R = [dict(symbol=self.t[i], quoteType='EQUITY', regularMarketTime=at, regularMarketPrice=float(X['stk_C'][i]), regularMarketPreviousClose=float(X['stk_C'][i]) * .95) for i in j]; inputs.divs(R, self.new); self.assertEqual([r['ticker'] for r in inputs.rows('divs.csv', str(self.new))], [self.t[j[0]]])

    def test_sec_shut(self):
        """биржа работает, SEC нет: второй понедельник октября, 11 ноября с переносом с выходного, разовые дни из файла"""
        for d in ('2026-10-12', '2027-10-11', '2026-11-11', '2028-11-10', '2029-11-12', '2026-12-24'):
            self.assertTrue(inputs.sec_shut(d), d)
        for d in ('2026-10-05', '2026-11-10', '2026-12-23', '2026-12-28', '2027-10-04', '2028-11-13'):
            self.assertFalse(inputs.sec_shut(d), d)

    def feed(self, last, **m):
        F = [dict(t=self.big[0], fdate=last, tdate=last, drop=None, sh=10, px=10., val=100., role='C', who='X', own=100, b5=0)]; M = dict(coverage=dict(status='complete'), pricesAsOf='2026-12-24', listFor=last, days=[]) | m
        inputs.get = lambda u, t=0: json.dumps(F if u.endswith('feed.json') else M).encode()

    def test_insiders_on_sec_holiday(self):
        """24.12.2026: лента кончается 23-м и собрана — день пуст, но есть; кончается 22-м — опоздала; обычный день без подач — опоздала"""
        keep, old, s = (STORE / 'ext/ins.csv').read_bytes(), inputs.get, load(STATE / 'inputs.json', {}); self.addCleanup(lambda: ((STORE / 'ext/ins.csv').write_bytes(keep), setattr(inputs, 'get', old), dump(STATE / 'inputs.json', s)))
        self.feed('2026-12-22'); self.assertFalse(inputs.insiders(dt.date(2026, 12, 24))); self.feed('2026-12-23', coverage=dict(status='partial')); self.assertFalse(inputs.insiders(dt.date(2026, 12, 24)))
        self.feed('2026-12-23'); self.assertTrue(inputs.insiders(dt.date(2026, 12, 24))); self.assertEqual(seen('ins'), '2026-12-24'); self.assertEqual({r['date'] for r in inputs.rows('ins.csv', '2026-12-22')}, {'2026-12-23'})
        self.feed('2026-12-28', pricesAsOf='2026-12-30'); self.assertFalse(inputs.insiders(dt.date(2026, 12, 29)))

    def test_etalon_skips_later_split(self):
        """сплит после дня: ряд пересчитан, файл дня — нет. Это не расхождение; без сплита то же число — расхождение"""
        self.addCleanup(lambda: (STATE / 'etalon.json').unlink(missing_ok=True)); O, C = self.X['stk_O'].astype(float), self.X['stk_C'].astype(float); at = int(dt.datetime.combine(LAST, dt.time(9, 30), NY).timestamp()); ix = {t: i for i, t in enumerate(self.t)}
        class Y:
            def __init__(s, split): s.split = split
            def chart(s, t, **k): i = ix[t]; m = 20 if i % 6 == 0 else 1; return {}, [(at, O[i] * m, 0, 0, C[i] * m, 1, 0)], {}, ({dt.date(2026, 12, 22): .05} if s.split and m > 1 else {})
        ingest.etalon(Y(True), LAST); z = load(STATE / 'etalon.json')[str(LAST)]; self.assertEqual((z['close20'], z['open20']), (1., 1.))
        with self.assertRaisesRegex(Alarm, 'разошёлся с рядами'):
            ingest.etalon(Y(False), LAST)


if __name__ == '__main__':
    unittest.main()

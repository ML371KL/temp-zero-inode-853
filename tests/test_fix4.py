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

    def test_settle(self):
        """вчерашнее закрытие Yahoo не наше: выплату подтверждает ряд — остаётся его цена, и выплата идёт в divs.csv; не подтверждает — берётся своё закрытие, с объявленной выплатой; ряд молчит — всё как было; мелкая бумага не спрашивается"""
        t = [x for x in self.big if self.X['stk_C'][self.t.index(x)] > 5][:8]; J = [self.t.index(x) for x in t]; C = self.X['stk_C'].astype(float); X = copy.deepcopy(self.X); X['stk_V'][J[4]] = 1.; np.savez(self.p, **X); new = STORE / f'live/{self.new}.npz'; self.addCleanup(lambda: new.unlink(missing_ok=True)); k = [.95, .95, 1.06, .97, .9, .975, .99, 1.01]; Y = {**X, 'stk_P': X['stk_C'].copy()}
        for j, m in zip(J, k):
            Y['stk_P'][j] = C[j] * m
        np.savez(new, **Y); at = int(dt.datetime.combine(self.new, dt.time(16), NY).timestamp()); R = [dict(symbol=x, quoteType='EQUITY', regularMarketTime=at, regularMarketPrice=C[j], regularMarketPreviousClose=C[j] * m) for x, j, m in zip(t, J, k)]; R[2]['ca'] = R[6]['ca'] = [dict(meta=dict(eventType='DIVIDEND', dateEpochMs=int(dt.datetime.combine(self.new, dt.time(9), NY).timestamp() * 1000), amount=str(round(C[J[2]] * .01, 6))))]
        asked = []
        class S:
            def chart(s, x, **kw):
                asked.append(x)
                if x == t[3]:
                    raise ingest.YahooError('404')
                old = {dt.date(2026, 6, 30): .1}; return {}, [], ({**old, self.new: C[J[0]] * .05} if x == t[0] else {self.new: C[J[7]] * .04} if x == t[7] else old if x in (t[2], t[5], t[6]) else {}), {}      # вторая не платила ни разу, шестая платила, но сегодняшней выплаты в ряде ещё нет, третья подорожала — это не выплата; у седьмой выплата объявлена другой суммой, у восьмой она есть в ряде, а цена не уменьшена
        self.addCleanup(lambda: (STATE / 'quiet.json').unlink(missing_ok=True)); A = load(STORE / 'assets.json'); P, paid = ingest.settle(R, A, self.pc, self.new, S()); self.assertEqual(sorted(asked), sorted([*t[:4], *t[5:]])); self.assertEqual(paid, {t[0]: .05, t[5]: .025, t[6]: .01, t[7]: .04}); Z = np.load(new)
        np.testing.assert_allclose(Z['stk_P'][J], [C[J[0]] * .95, C[J[1]], C[J[2]] * .99, C[J[3]] * .97, C[J[4]] * .9, C[J[5]] * .975, C[J[6]] * .99, C[J[7]] * .96], rtol=1e-5); self.assertEqual(int((Z['stk_P'] != Y['stk_P']).sum() - np.isnan(Y['stk_P']).sum()), 3)
        keep = (STORE / 'ext/divs.csv').read_bytes(); self.addCleanup((STORE / 'ext/divs.csv').write_bytes, keep); inputs.divs(R, self.new); self.assertEqual(sorted((r['ticker'], r['frac']) for r in inputs.rows('divs.csv', str(self.new))), sorted([(t[0], '0.05'), (t[5], '0.025'), (t[7], '0.04')]))

    def test_morning_check_skips_small(self):
        """утренняя сверка закрытий: мелкие бумаги, у которых Yahoo ошибается, тревогу не вызывают, бумаги с оборотом — вызывают"""
        X = copy.deepcopy(self.X); small = [i for i in range(len(self.t)) if np.isfinite(X['stk_C'][i])][-60:]; X['stk_V'][small] = 1.; np.savez(self.p, **X); at = int(dt.datetime.combine(LAST, dt.time(16), NY).timestamp()); A = {t: float(c) for t, c in zip(self.t, X['stk_C']) if np.isfinite(c)}; f = lambda bad: [dict(symbol=t.replace('.', '-'), regularMarketPrice=c * (1.01 if self.t.index(t) in bad else 1), regularMarketTime=at) for t, c in A.items()]
        try:
            ingest.verify(f(small), LAST); ok = True
        except Alarm as e:
            ok = 'разошлись 0' in str(e)                   # на выдуманном рынке бумаг меньше двух тысяч: важно, что расхождений нет
        self.assertTrue(ok)
        with self.assertRaisesRegex(Alarm, 'разошлись 60'):
            ingest.verify(f([self.t.index(t) for t in self.big if self.t.index(t) not in small][:60]), LAST)

    def test_sec_shut(self):
        """биржа работает, SEC нет: второй понедельник октября, 11 ноября с переносом с выходного, разовые дни из файла"""
        for d in ('2026-10-12', '2027-10-11', '2026-11-11', '2028-11-10', '2029-11-12', '2026-12-24'):
            self.assertTrue(inputs.sec_shut(d), d)
        for d in ('2026-10-05', '2026-11-10', '2026-12-23', '2026-12-28', '2027-10-04', '2028-11-13'):
            self.assertFalse(inputs.sec_shut(d), d)

    def feed(self, *days, **m):
        F = [dict(t=self.big[0], fdate=d, tdate=d, drop=None, sh=10, px=10., val=100., role='C', who='X', own=100, b5=0) for d in days]; M = dict(coverage=dict(status='complete'), pricesAsOf='2027-01-08', listFor=days[-1], days=[]) | m
        inputs.get = lambda u, t=0: json.dumps(F if u.endswith('feed.json') else M).encode()

    def book(self):
        """вход полон по 22.12; что лежит в таблице после него"""
        keep, old, s, k = (STORE / 'ext/ins.csv').read_bytes(), inputs.get, load(STATE / 'inputs.json', {}), load(STATE / 'steps.json', {}); self.addCleanup(lambda: ((STORE / 'ext/ins.csv').write_bytes(keep), setattr(inputs, 'get', old), dump(STATE / 'inputs.json', s), dump(STATE / 'steps.json', k))); z = {**s, 'ins': '2026-12-22'}; z.pop('ins_day', None); dump(STATE / 'inputs.json', z)
        return lambda: [(r['date'], r['since']) for r in inputs.rows('ins.csv', '2026-12-23')]

    def test_insiders_on_sec_holiday(self):
        """24.12.2026: лента по 23-е собрана — день пуст, но есть; лента не собрана или без цен дня — нет"""
        got = self.book(); X = dt.date(2026, 12, 24)
        self.feed('2026-12-23', coverage=dict(status='partial')); self.assertFalse(inputs.insiders(X)); self.feed('2026-12-23', pricesAsOf='2026-12-23'); self.assertFalse(inputs.insiders(X)); self.assertEqual(got(), [])
        self.feed('2026-12-23'); self.assertTrue(inputs.insiders(X)); self.assertEqual((seen('ins'), seen('ins_day')), ('2026-12-24', '2026-12-24')); self.assertEqual([d for d, _ in got()], ['2026-12-23'])

    def test_late_sec_list(self):
        """список SEC за 29.12.2026 опоздал: запись на 30-е невозможна, на 31-е — есть, наблюдения ждут; список пришёл — его строки на месте, и давность прошлой покупки посчитана по порядку; не пришёл за пять торговых дней — одна тревога, дальше без него"""
        got = self.book(); d = lambda n: dt.date(2026, 12, n); self.feed('2026-12-23', '2026-12-28'); self.assertFalse(inputs.insiders(d(29))); self.assertEqual((seen('ins'), seen('ins_day')), ('2026-12-28', None))
        self.feed('2026-12-23', '2026-12-28', '2026-12-30'); self.assertTrue(inputs.insiders(d(30))); self.assertEqual((seen('ins'), seen('ins_day')), ('2026-12-28', '2026-12-30')); self.assertEqual([x for x, _ in got()], ['2026-12-23', '2026-12-28', '2026-12-30'])
        keep, z = (STORE / 'ext/ins.csv').read_bytes(), load(STATE / 'inputs.json'); self.feed('2026-12-23', '2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31'); self.assertTrue(inputs.insiders(d(31))); self.assertEqual(seen('ins'), '2026-12-31'); r = dict(got()); self.assertEqual((sorted(r), r['2026-12-29'], r['2026-12-31']), (['2026-12-23', '2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31'], '1', '1')); self.assertEqual(WARN, [])
        (STORE / 'ext/ins.csv').write_bytes(keep); dump(STATE / 'inputs.json', z); more = ['2026-12-23', '2026-12-28', '2026-12-30', '2026-12-31', '2027-01-04', '2027-01-05']; self.feed(*more); self.assertTrue(inputs.insiders(dt.date(2027, 1, 5))); self.assertEqual((seen('ins'), WARN), ('2026-12-28', []))
        self.feed(*more, '2027-01-06'); [self.assertTrue(inputs.insiders(dt.date(2027, 1, 6))) for _ in (0, 1)]; self.assertEqual(seen('ins'), '2027-01-06'); self.assertEqual(len(WARN), 1); self.assertIn('2026-12-29', WARN[0])

    def test_only_days_after_the_hole_wait(self):
        """покупки полны по 23.12: наблюдения «Инсайдеров» по следующий торговый день пишутся, позже — ждут; прочим правилам дыра в покупках не мешает"""
        import run
        D = np.array(['2026-12-22', '2026-12-23', '2026-12-24', '2026-12-28', '2026-12-29'], 'datetime64[D]'); z = dict(t=np.arange(5), y=np.zeros(5), n=np.ones(5)); got = {}
        def f(out, k, D, w, al): w['open'] = None; got[k] = w['t'].tolist()
        for k in ('ins', 'adr'):
            run.wait_for([], [], f, (), dt.date(2026, 12, 23))(None, k, D, dict(z), None)
        self.assertEqual(got, {'ins': [0, 1, 2], 'adr': [0, 1, 2, 3, 4]}); run.wait_for([], [], f)(None, 'ins', D, dict(z), None); self.assertEqual(got['ins'], [0, 1, 2, 3, 4])

    def test_etalon_skips_later_split(self):
        """сплит после дня: ряд пересчитан, файл дня — нет. Это не расхождение; без сплита то же число — расхождение"""
        self.addCleanup(lambda: (STATE / 'etalon.json').unlink(missing_ok=True)); O, C = self.X['stk_O'].astype(float), self.X['stk_C'].astype(float); at = int(dt.datetime.combine(LAST, dt.time(9, 30), NY).timestamp()); ix = {t: i for i, t in enumerate(self.t)}
        class Y:
            def __init__(s, split): s.split = split
            def chart(s, t, **k): i = ix[t]; m = 20 if i % 6 == 0 else 1; return {}, [(at, O[i] * m, 0, 0, C[i] * m, 1, 0)], {}, ({dt.date(2026, 12, 22): .05} if s.split and m > 1 else {})
        ingest.etalon(Y(True), LAST); z = load(STATE / 'etalon.json')[str(LAST)]; self.assertEqual((z['close20'], z['open20']), (1., 1.))
        with self.assertRaisesRegex(Alarm, 'разошёлся с рядами'):
            ingest.etalon(Y(False), LAST)


    def test_quarter_never_finished(self):
        """последний день квартала SEC закрыта, список кончается днём раньше: пять дней ждём, потом берём следующий квартал"""
        import test_forms as tm
        old = inputs.sec, os.environ.get('SEC_UA'), (STORE / 'ext/forms.csv').read_bytes(), load(STATE / 'inputs.json', {}); self.addCleanup(lambda: (setattr(inputs, 'sec', old[0]), os.environ.pop('SEC_UA', None), (STORE / 'ext/forms.csv').write_bytes(old[2]), dump(STATE / 'inputs.json', old[3]))); os.environ['SEC_UA'] = 'x'; (STORE / 'ext/forms.csv').write_text('ticker,date,form\nS001,2026-12-30,S-1/A\n')
        A = load(STORE / 'assets.json'); keep = (STORE / 'assets.json').read_bytes(); self.addCleanup((STORE / 'assets.json').write_bytes, keep); A['stk']['cik'] = [1000 + i for i in range(len(A['stk']['t']))]; dump(STORE / 'assets.json', A); c = lambda t: 1000 + A['stk']['t'].index(t); box = {'2026QTR4': tm.quarter([('S-1/A', c('S001'), '2026-12-30')], 'December 30, 2026'), '2027QTR1': tm.quarter([('F-1/A', c('S002'), '2027-01-04')], 'January 6, 2027')}
        inputs.sec = lambda p: box.get(p.split('/')[3] + p.split('/')[4]) if 'full-index' in p else tm.daily(day='20270106') if '20270106' in p else None; dump(STATE / 'inputs.json', {**old[3], 'forms': '2026-12-28'}); inputs.forms(dt.date(2027, 1, 5)); self.assertEqual(seen('forms'), '2026-12-30'); inputs.forms(dt.date(2027, 1, 6)); self.assertEqual(seen('forms'), '2027-01-06'); self.assertEqual([r['ticker'] for r in inputs.rows('forms.csv', '2027')], ['S002'])

    def test_tell_is_quiet_when_github_is_silent(self):
        """GitHub молчит — без тревоги; дневник не сошёлся — громко"""
        import run
        old = journal.publish; self.addCleanup(lambda: setattr(journal, 'publish', old))
        def bad(e):
            def f(): raise e
            return f
        journal.publish = bad(OSError('x')); run.soft('дневник', run.tell); self.assertEqual((WARN, run.RED), ([], [])); journal.publish = bad(Broken('x')); run.soft('дневник', run.tell); self.assertEqual(len(run.RED), 1); run.RED.clear()

    def test_no_open_of_the_market(self):
        """нет открытия IWM — день не подтверждён, хоть снимок и годен; вернулось — подтверждён. NaN в запись дневника не попадает"""
        import diary
        F = load(STORE / 'assets.json')['fnd']['t']; j = F.index('IWM'); X = copy.deepcopy(self.X); X['fnd_O'][j] = np.nan; np.savez(self.p, **X); old = load(STATE / 'opens.json', {}), ingest.judge; self.addCleanup(lambda: (dump(STATE / 'opens.json', old[0]), setattr(ingest, 'judge', old[1]))); dump(STATE / 'opens.json', {}); ingest.judge = lambda R, d: ('', .2)
        R = [dict(q) for q in self.R]; q = next(q for q in R if q['symbol'] == 'IWM'); o = q.pop('regularMarketOpen'); self.assertEqual(ingest.headless(LAST), ['IWM']); self.assertIn('IWM', ingest.final_open(R, LAST)); self.assertEqual(load(STATE / 'opens.json'), {}); q['regularMarketOpen'] = o; self.assertEqual(ingest.final_open(R, LAST), ''); self.assertIn(str(LAST), load(STATE / 'opens.json'))
        with self.assertRaises(ValueError):
            diary.canon(dict(x=float('nan')))

    def test_hung_github(self):
        """git завис: один отказ без повторов, папка клона убрана вместе с её замком"""
        import subprocess
        p = STATE / 'pub-ledger/.git'; p.mkdir(parents=True); (p / 'index.lock').write_text(''); old = publish.subprocess.run, publish.clone; self.addCleanup(lambda: (setattr(publish.subprocess, 'run', old[0]), setattr(publish, 'clone', old[1]))); n = []
        def hang(*a, **k):
            n.append(k['timeout']); raise subprocess.TimeoutExpired('git', k['timeout'])
        publish.subprocess.run = hang
        with self.assertRaises(subprocess.TimeoutExpired):
            publish.push('ledger', lambda p: None, 'x')
        self.assertEqual(n, [120]); self.assertFalse((STATE / 'pub-ledger').exists())

    def test_open_beyond_the_range(self):
        """размах Yahoo не включает аукцион открытия NYSE: открытие за краем до 3 % остаётся, размах расширяется; дальше — ошибка источника"""
        self.assertEqual(co.span(10.2, 10., 9., 9.5), (10.2, 10.2, 9.)); self.assertEqual(co.span(8.8, 10., 9., 9.5), (8.8, 10., 8.8)); self.assertEqual(co.span(9.5, 10., 9., 9.5), (9.5, 10., 9.)); self.assertEqual(co.span(10.4, 10., 9., 9.5), (None, 10., 9.)); self.assertEqual(co.span(None, 10., 9., 9.5), (None, 10., 9.)); self.assertEqual(co.span(9.5, None, None, 9.4), (None, 9.4, 9.4))
        A = load(STORE / 'assets.json'); q = next(dict(q) for q in self.R if q['symbol'] == self.big[0]); i = self.t.index(q['symbol']); h = q['regularMarketDayHigh']; q['regularMarketOpen'] = h * 1.01
        X, _ = co.day([q], A, LAST); np.testing.assert_allclose([X['stk_O'][i], X['stk_H'][i], X['stk_L'][i]], [h * 1.01, h * 1.01, q['regularMarketDayLow']], rtol=1e-6)
        o, hi, lo, c, v, p = lists.close_row(q, LAST); self.assertEqual((o, hi), (h * 1.01, h * 1.01)); q['regularMarketOpen'] = h * 1.05; self.assertTrue(np.isnan(lists.close_row(q, LAST)[0]))
        import rebuild
        at = lambda d: int(dt.datetime.combine(d, dt.time(9, 30), NY).timestamp()); r = rebuild.row(LAST, [(at(DAY), 9., 10., 9., 9.5, 1, 9.5), (at(LAST), 10.2, 10., 9., 9.5, 1, 9.5)], {}, {}); self.assertEqual(r[:4], [10.2, 10.2, 9., 9.5])

    def test_edge_restores_a_written_day(self):
        """записанный день: у бирж, кроме NASDAQ, верное открытие берётся из вечернего снимка; разрыв больше 12 % (его выбросил check_open) и NASDAQ без своего снимка остаются пустыми; чужие столбцы и прежние открытия целы"""
        import gzip
        ny = [t for t in self.big if self.ex[self.t.index(t)] != 'NASDAQ'][:3]; nq = next(t for t in self.big if self.ex[self.t.index(t)] == 'NASDAQ'); X = copy.deepcopy(self.X); J = {t: self.t.index(t) for t in [*ny, nq]}
        for j in J.values():
            X['stk_O'][j] = np.nan
        X['stk_P'][J[ny[2]]] = X['stk_H'][J[ny[2]]] / 1.3; np.savez(self.p, **X); R = [dict(q) for q in self.R]
        for q in R:
            if q['symbol'] in J:
                q['regularMarketOpen'] = q['regularMarketDayHigh'] * 1.01
        SNAP.mkdir(exist_ok=True); f = SNAP / f'{LAST}-1830-close.jsonl.gz'; f.write_bytes(gzip.compress('\n'.join(map(json.dumps, R)).encode())); self.addCleanup(f.unlink)
        self.assertEqual(ingest.edge(LAST), 2); Z = np.load(self.p); hi = {q['symbol']: q.get('regularMarketOpen') for q in R}
        for t in ny[:2]:
            np.testing.assert_allclose([Z['stk_O'][J[t]], Z['stk_H'][J[t]]], [hi[t], hi[t]], rtol=1e-6)
        self.assertTrue(np.isnan(Z['stk_O'][[J[ny[2]], J[nq]]]).all()); same = np.ones(len(X['stk_O']), bool); same[[J[t] for t in ny[:2]]] = False
        for k in X:
            np.testing.assert_array_equal(Z[k][same] if k in ('stk_O', 'stk_H') else Z[k], X[k][same] if k in ('stk_O', 'stk_H') else X[k], err_msg=k)
        self.assertEqual(ingest.edge(LAST), 0); self.assertIsNone(ingest.edge(DAY))

    def test_edge_nasdaq(self):
        """NASDAQ: на месте отвергнутого верного открытия стоит первая сделка. Её заменяет снимок, давший открытия дня; открытие, которое снимок и так мог поставить, не трогается"""
        import gzip
        nq = [t for t in self.big if self.ex[self.t.index(t)] == 'NASDAQ'][:2]; J = [self.t.index(t) for t in nq]; old = load(STATE / 'opens.json', {}); dump(STATE / 'opens.json', {str(LAST): 'снимок 16:16'}); self.addCleanup(lambda: dump(STATE / 'opens.json', old)); SNAP.mkdir(exist_ok=True); R = [dict(q) for q in self.R]; N = [dict(q) for q in self.R]
        for q in N:
            if q['symbol'] == nq[0]:
                q['regularMarketOpen'] = q['regularMarketDayHigh'] * 1.02
            if q['symbol'] == nq[1]:
                q['regularMarketOpen'] = (q['regularMarketDayHigh'] + q['regularMarketDayLow']) / 2
        for name, Q in (('1830-close', R), ('1616-open', N)):
            f = SNAP / f'{LAST}-{name}.jsonl.gz'; f.write_bytes(gzip.compress('\n'.join(map(json.dumps, Q)).encode())); self.addCleanup(f.unlink)
        self.assertEqual(ingest.edge(LAST), 1); Z = np.load(self.p); np.testing.assert_allclose([Z['stk_O'][J[0]], Z['stk_H'][J[0]]], [self.X['stk_H'][J[0]] * 1.02] * 2, rtol=1e-6); self.assertEqual(Z['stk_O'][J[1]], self.X['stk_O'][J[1]])

    def test_exchange_open_is_not_the_first_trade(self):
        """разрыв больше 12 %, первая минута на 3 % в стороне: у NASDAQ открытие из годного снимка остаётся, на неподтверждённом дне и у прочих бирж — выбрасывается; выброшенное раньше у NASDAQ возвращает edge"""
        import gzip
        nq, ny = (next(t for t in self.big if (self.ex[self.t.index(t)] == 'NASDAQ') == k) for k in (True, False)); J = [self.t.index(t) for t in (nq, ny)]; old = load(STATE / 'opens.json', {}); self.addCleanup(lambda: dump(STATE / 'opens.json', old)); X = copy.deepcopy(self.X); A = load(STORE / 'assets.json')
        for j in J:
            X['stk_P'][j] = X['stk_O'][j] / 1.3; X['stk_V'][j] = 1e7
        class Y:
            def chart(s, t, **k): i = J[(nq, ny).index(t)] if t in (nq, ny) else self.t.index(t); return {}, [(int(dt.datetime.combine(LAST, dt.time(9, 30), NY).timestamp()), float(X['stk_O'][i]) * 1.03, 0, 0, 0, 1, 0)], {}, {}
        for how, want in (('снимок 16:16', [ny]), ('ряды Yahoo', sorted([nq, ny]))):
            np.savez(self.p, **X); dump(STATE / 'opens.json', {str(LAST): how}); bad = [t for t in ingest.check_open(LAST, X, A, Y()) if t in (nq, ny)]; self.assertEqual(sorted(bad), sorted(want))
        dump(STATE / 'opens.json', {str(LAST): 'снимок 16:16'}); SNAP.mkdir(exist_ok=True); R = [dict(q) for q in self.R]
        for name in ('1830-close', '1616-open'):
            f = SNAP / f'{LAST}-{name}.jsonl.gz'; f.write_bytes(gzip.compress('\n'.join(map(json.dumps, R)).encode())); self.addCleanup(f.unlink)
        ingest.edge(LAST); O = np.load(self.p)['stk_O'][J]; self.assertAlmostEqual(float(O[0]), float(X['stk_O'][J[0]]), 3); self.assertTrue(np.isnan(O[1]))

    def test_redo_by_list(self):
        """redo.json: открытия дня возвращаются, наблюдения с него пишутся заново, прежние — в redo/, список стирается; подтверждения открытий остаются"""
        import run
        old = run.mend, run.calc, run.finish, ingest.edge, load(STATE / 'opens.json', {}); self.addCleanup(lambda: (setattr(run, 'mend', old[0]), setattr(run, 'calc', old[1]), setattr(run, 'finish', old[2]), setattr(ingest, 'edge', old[3]), dump(STATE / 'opens.json', old[4]), shutil.rmtree(STATE / 'redo', ignore_errors=True)))
        did = []; run.mend = lambda: did.append('mend'); run.calc = lambda: did.append('calc'); run.finish = lambda: did.append('finish'); ingest.edge = lambda d: did.append(str(d)); dump(STATE / 'opens.json', {str(LAST): 'снимок 16:16'}); dump(STATE / 'redo.json', [str(LAST), '2026-12-19']); f = OUT / 'obs/adr.csv'; keep = f.read_bytes(); self.addCleanup(f.write_bytes, keep); n = [x for x in keep.decode().splitlines()[1:]]
        run.redo(); self.assertEqual(did, [str(LAST), 'mend', 'calc', 'finish']); self.assertEqual(f.read_text().splitlines()[1:], [x for x in n if x[:10] < str(LAST)]); self.assertFalse((STATE / 'redo.json').exists()); self.assertEqual(load(STATE / 'opens.json'), {str(LAST): 'снимок 16:16'}); self.assertEqual(next((STATE / 'redo').glob('*/obs/adr.csv')).read_bytes(), keep); self.assertTrue(list((STATE / 'redo').glob(f'*/{LAST}.npz')))
        did.clear(); run.redo(); self.assertEqual(did, [])


if __name__ == '__main__':
    unittest.main()

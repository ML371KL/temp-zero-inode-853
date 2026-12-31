"""Дневник и недоделанные шаги: что нельзя подделать, потерять или пропустить молча. Выдуманный рынок, без сети; службы времени — свои, на openssl."""
import datetime as dt, json, os, shutil, subprocess, sys, tempfile, time, unittest, warnings
from pathlib import Path
H = Path(__file__).resolve().parents[1]; os.environ.setdefault('S853_STATE', tempfile.mkdtemp(prefix='s853-ledger-')); os.environ['S853_NOW'] = '2026-12-21T18:40'; os.environ.setdefault('S853_RELAY_KEY', 'k' * 40)
sys.path[:0] = [str(H / 'ops'), str(H / 'tests')]
import numpy as np
import test_fail as tf
from common import *
import assets, build, diary, feed, ingest, inputs, journal, lists, notify, publish, rebuild, run
from diary import Diary, canon
from store import Store
warnings.simplefilter('ignore'); np.seterr(all='ignore')
DAY, LAST = tf.DAY, tf.LAST; setUpModule, tearDownModule = tf.setUpModule, tf.tearDownModule


class Tsa:
    """служба времени: корень, сертификат и подпись отметок"""
    def __init__(s, name):
        s.d = Path(tempfile.mkdtemp(prefix='s853-tsa-')); (s.d / 'c.cnf').write_text('[req]\ndistinguished_name=dn\n[dn]\n[ca]\nbasicConstraints=critical,CA:TRUE\n[v3]\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=critical,timeStamping\n[tsa]\ndefault_tsa=t\n[t]\nserial=serial\nsigner_digest=sha256\ndefault_policy=1.2.3.4.1\ndigests=sha256\n'); (s.d / 'serial').write_text('01\n')
        for c in ('req -x509 -newkey rsa:2048 -nodes -keyout ca.key -out ca.pem -days 9 -config c.cnf -extensions ca -subj /CN=' + name, 'req -newkey rsa:2048 -nodes -keyout t.key -out t.csr -config c.cnf -subj /CN=tsa-' + name, 'x509 -req -in t.csr -CA ca.pem -CAkey ca.key -CAcreateserial -out t.pem -days 9 -extfile c.cnf -extensions v3'):
            subprocess.run(['openssl', *c.split()], cwd=s.d, check=True, capture_output=True)

    def stamp(s, p, service):
        subprocess.run(['openssl', 'ts', '-query', '-data', str(p), '-sha256', '-cert', '-out', 'q'], cwd=s.d, check=True, capture_output=True); subprocess.run(['openssl', 'ts', '-reply', '-config', 'c.cnf', '-queryfile', 'q', '-signer', 't.pem', '-inkey', 't.key', '-out', str(p.with_suffix(f'.{service}.tsr'))], cwd=s.d, check=True, capture_output=True)


class Case(tf.Case):
    def setUp(self):
        super().setUp(); [shutil.rmtree(STATE / n, ignore_errors=True) for n in ('diary', 'diary-lost', 'outbox', 'snap')]; [(STATE / n).unlink(missing_ok=True) for n in ('missed.json', 'fail.json', 'steps.json', 'seals.json', 'listed.json', 'retired.json', 'said.json', 'closures.json', 'start.json')]
        self.old = Diary.stamp, publish.push, dict(vars(inputs)), build.main, publish.ref840, run.mend; Diary.stamp = lambda s, p: []; self.box = STATE / 'open'; shutil.rmtree(self.box, ignore_errors=True); self.box.mkdir(); publish.push = lambda b, fill, m: fill(self.box) if b == 'ledger' else None; publish.ref840 = lambda: None; shutil.rmtree(STATE / 'keep', ignore_errors=True); shutil.copytree(OUT, STATE / 'keep')

    def tearDown(self):
        Diary.stamp, publish.push, v, build.main, publish.ref840, run.mend = self.old; [setattr(inputs, k, v[k]) for k in ('series', 'vx', 'eve', 'hours', 'insiders', 'borrow')]; shutil.rmtree(OUT); (STATE / 'keep').rename(OUT); super().tearDown()

    def put(self, day=DAY, rule='adr', t='S000'):
        journal.record('closing', day, {rule: [[t, 1, 1, None]]}, {rule: cal.nxt(day)}); return DIARY / f'{day}/{rule}.json'


class Chain(Case):
    def test_file_past_the_chain(self):
        """файл мимо цепочки не идёт ни в счёт, ни наружу: один — обрыв записи, убираем и говорим; несколько — подделка или откат, публикация стоит"""
        self.put(); p = DIARY / f'{DAY}/turn.json'; p.write_bytes((DIARY / f'{DAY}/adr.json').read_bytes()); self.assertIn('мимо цепочки', Diary(DIARY).verify()[0][1]); journal.publish(); self.assertFalse(p.exists()); self.assertFalse((self.box / f'{DAY}/turn.json').exists()); self.assertTrue(any('мимо цепочки' in w for w in WARN)); self.assertEqual(len(list((STATE / 'diary-lost').rglob('turn.json'))), 1)
        [(DIARY / f'{DAY}/{n}.json').write_bytes(b'{}') for n in ('turn', 'bonds')]
        with self.assertRaises(Broken):
            journal.publish()

    def test_torn_last_line(self):
        """обрыв посреди строки цепочки: строка срезана, её файл убран, дневник пишется дальше"""
        self.put(); self.put(LAST); c = DIARY / 'chain.jsonl'; c.write_text(c.read_text()[:-40]); self.put(LAST, 'hot_n'); d = Diary(DIARY); self.assertEqual(d.verify(), []); self.assertEqual([r['f'] for r in d.lines()], [f'{DAY}/adr.json', f'{LAST}/hot_n.json']); self.assertEqual(len(WARN), 2)

    def test_rollback_is_not_published(self):
        """срезали хвост или подняли старую копию: опубликованное не стирается, тревога красная"""
        self.put(); old = (DIARY / 'chain.jsonl').read_text(); self.put(LAST); journal.publish(); full = (self.box / 'chain.jsonl').read_text(); (DIARY / 'chain.jsonl').write_text(old); shutil.rmtree(DIARY / str(LAST))
        with self.assertRaises(Broken):
            journal.publish()
        self.assertEqual((self.box / 'chain.jsonl').read_text(), full); self.put(LAST, 'hot_n')
        with self.assertRaises(Broken):
            journal.publish()

    def test_red_alarm_code(self):
        self.put(); p = DIARY / f'{DAY}/adr.json'; p.write_bytes(p.read_bytes().replace(b'S000', b'S001')); run.mend = lambda: None; os.environ['S853_NOW'] = '2026-12-20T10:00'; new, assets.new = assets.new, lambda y: None; news, inputs.news = inputs.news, lambda: None; c, feed.client = feed.client, lambda: (None, '')
        try:
            self.assertEqual(run.main('weekly'), 1)
        finally:
            assets.new, inputs.news, feed.client = new, news, c

    def test_only_real_services_count(self):
        """отметку с верным отпечатком и любым временем рисует кто угодно; засчитывается только подписанная корнем службы"""
        good, bad = Tsa('good'), Tsa('bad'); roots, diary.ROOTS = diary.ROOTS, str(good.d / 'ca.pem')
        try:
            p = self.put('2099-01-05' and dt.date(2099, 1, 5)); d = Diary(DIARY); self.assertEqual(d.status(p), 'unstamped'); bad.stamp(p, 'digicert'); self.assertEqual(d.status(p), 'unstamped'); self.assertIn('подпись службы не сошлась', d.verify()[0][1]); self.assertEqual(journal.stamped(d, journal.records(d))[p][1], 'unstamped'); self.assertEqual(d.verify('2099-02-01'), [])
            p.with_suffix('.digicert.tsr').unlink(); good.stamp(p, 'freetsa'); self.assertEqual(d.status(p), 'ok'); self.assertEqual(d.verify(), []); self.assertEqual(journal.stamped(d, journal.records(d))[p][1], 'ok')
            was = p.with_suffix('.freetsa.tsr').read_bytes(); Diary.stamp = self.old[0]; tsa, diary.TSA = diary.TSA, (('freetsa', 'http://127.0.0.1:9/x'),); self.assertEqual(d.stamp(p), []); diary.TSA = tsa; self.assertEqual(p.with_suffix('.freetsa.tsr').read_bytes(), was)       # первую отметку не заменяем и не теряем
        finally:
            diary.ROOTS = roots

    def test_silent_services_are_reported(self):
        Diary.stamp = lambda s, p: [('digicert', None), ('freetsa', None)]; self.put(); self.assertTrue(any('службы времени молчат' in w for w in WARN))


class Missed(Case):
    def test_counted_while_the_panel_stands(self):
        """цен нет неделю — пропуски всё равно видны, и причина настоящая; день, когда биржа была закрыта, не пропуск"""
        dump(STATE / 'start.json', dict(diary='2026-12-14')); journal.because('2026-12-15', 'ins', 'лента 840 не пришла'); journal.because('2026-12-16', 'closing', 'посредник 429'); self.put(DAY); shutil.move(STORE / 'hist', STATE / 'hist-away')
        try:
            journal.missed(LAST)
        except Alarm:
            pass
        finally:
            shutil.move(STATE / 'hist-away', STORE / 'hist')
        z = load(STATE / 'missed.json'); self.assertEqual({k[:10] for k in z}, {str(d) for d in cal.days(dt.date(2026, 12, 14), LAST)}); self.assertEqual(z['2026-12-15|ins'], 'лента 840 не пришла'); self.assertEqual(z['2026-12-16|adr'], 'посредник 429'); self.assertEqual(z['2026-12-14|adr'], 'прогон не состоялся'); self.assertNotIn(f'{DAY}|adr', z)
        extra = set(cal.EXTRA)
        try:
            closures(dt.date(2026, 12, 16)); self.assertFalse(cal.is_open(dt.date(2026, 12, 16)))
            try:
                journal.missed(LAST)
            except Alarm:
                pass
            self.assertFalse([k for k in load(STATE / 'missed.json') if k[:10] == '2026-12-16'])
        finally:
            cal.EXTRA.clear(); cal.EXTRA |= extra


class Steps(Case):
    def quiet(self):
        """прочие входы — без сети"""
        for k in ('series', 'vx', 'eve', 'hours', 'borrow'):
            setattr(inputs, k, lambda *a: None)
        [f.write_text('\n'.join(x for x in f.read_text().split('\n') if x[:10] < str(DAY) or x[:4] == 'date') + '\n') for f in (OUT / 'obs').glob('*.csv')]; inputs.insiders = lambda d: False; run.mend = lambda: None; [seen(k, DAY) for k in ('cboe', 'eve', 'vx', 'ins', 'hour')]

    def test_crash_after_the_day_file(self):
        """расчёт упал в последний день недели: списки на завтра всё равно записаны, письма уходят той же ночью, а не через неделю, и один раз"""
        dump(STATE / 'start.json', dict(diary=str(DAY))); self.quiet(); R = tf.quotes(DAY); self.drop(DAY, LAST); feed.client = lambda: (tf.Net(R), 'посредник'); os.environ['S853_NOW'] = f'{DAY}T18:40'; sent = []; letters, notify.changes = notify.changes, lambda P: sent.append(P['asof']) or len(sent); self.addCleanup(setattr, notify, 'changes', letters); real = build.main

        def boom(*a, **k):
            raise MemoryError('стенд')
        build.main = boom; self.assertEqual(run.main('close'), 8); self.assertTrue((STORE / f'live/{DAY}.npz').exists()); self.assertTrue(list((DIARY / str(LAST)).glob('*.json'))); self.assertEqual(sent, []); n = len(Diary(DIARY).lines())
        build.main = real; WARN.clear(); os.environ['S853_NOW'] = f'{DAY}T22:40'; run.main('night'); self.assertEqual(sent, [str(DAY)]); self.assertEqual(len(Diary(DIARY).lines()), n); WARN.clear(); os.environ['S853_NOW'] = '2026-12-21T08:30'; run.main('check'); self.assertEqual(sent, [str(DAY)])

    def test_silent_github_does_not_cost_the_lists(self):
        self.quiet(); R = tf.quotes(DAY); self.drop(DAY, LAST); feed.client = lambda: (tf.Net(R), 'посредник'); os.environ['S853_NOW'] = f'{DAY}T18:40'

        def dead(*a):
            raise RuntimeError('git push: Connection timed out')
        publish.push = dead; self.assertEqual(run.main('close'), 8); self.assertTrue(list((DIARY / str(LAST)).glob('*.json')))

    def test_evening_opens_are_provisional(self):
        """вечером Yahoo подменил открытия: на странице день есть, в дневник наблюдений он идёт только с подтверждёнными открытиями; выброшенное открытие само не возвращается"""
        true = tf.quotes(DAY); full = {k: (OUT / f'obs/{k}.csv').read_text().split('\n') for k in ('peers', 'adr')}; self.quiet(); self.drop(DAY, LAST); os.environ['S853_NOW'] = f'{DAY}T18:40'; R = json.loads(json.dumps(true)); O = 'regularMarketOpen'
        for q in R[::3]:
            if q.get(O):
                q[O] = min(max(q[O] * 1.004, q['regularMarketDayLow']), q['regularMarketDayHigh'])
        tf.snap(R, DAY, '1540-last'); ingest.day_file(R, DAY); ingest.amend(DAY, lambda Z: Z['stk_O'].__setitem__(5, np.nan)); P = run.calc(); self.assertEqual(P['asof'], str(DAY)); last = lambda k: (OUT / f'obs/{k}.csv').read_text().split('\n')[-2]; self.assertLess(last('peers')[:10], str(DAY)); self.assertEqual(load(OUT / 'sig/peers.json')['last'][0][0], str(DAY))
        os.environ['S853_NOW'] = '2026-12-21T08:30'; big = json.loads(json.dumps(true)); q = next(q for q in big if q['symbol'] == 'S005'); q.update({O: q['regularMarketPreviousClose'] * 1.3, 'regularMarketDayHigh': 1e6}); ingest.amend(DAY, lambda Z: Z['stk_H'].__setitem__(5, 1e6)); ingest.final_open(big, DAY); x = np.load(STORE / f'live/{DAY}.npz'); self.assertTrue(np.isnan(x['stk_O'][5])); ingest.final_open(true, DAY); x = np.load(STORE / f'live/{DAY}.npz'); ref = {q['symbol']: q.get(O) for q in true}; np.testing.assert_allclose(x['stk_O'][:20], [ref[f'S{i:03d}'] for i in range(20)], rtol=1e-6); run.calc()
        for k in full:
            self.assertEqual(last(k), next(x for x in full[k] if x[:10] == str(DAY)), k)

    def test_half_empty_snapshot_is_marked(self):
        """меньше 90 % котировок: запись делается, но с пометкой и тревогой"""
        dump(STATE / 'start.json', dict(diary=str(DAY))); R = tf.quotes(DAY); self.drop(DAY, LAST); full = feed.snapshot; half = [q for i, q in enumerate(R) if q['quoteType'] != 'EQUITY' or q['symbol'][0] != 'S' or i % 2]; s, time.sleep = time.sleep, lambda x: None; os.environ['S853_NOW'] = f'{DAY}T15:40'; (STATE / 'snap').mkdir(exist_ok=True); p = STATE / 'snap/x'; p.write_bytes(b'x'); feed.snapshot = lambda l, syms=None: (half, p)
        try:
            self.assertGreater(lists.share(DAY, R, lists.close_row), .99); self.assertEqual(run.main('closing'), 8)
        finally:
            feed.snapshot, time.sleep = full, s
        o = [json.loads(p.read_text()) for p in (DIARY / str(DAY)).glob('*.json')]; self.assertTrue(o and all(journal.FEW in x['note'] for x in o)); self.assertTrue(any('неполному снимку' in w for w in WARN)); self.assertTrue(all('по неполному снимку' in r['stamp'] for r in journal.page()['rows']))

    def test_idle_run_proves_nothing(self):
        """12:40 обычного дня: холостой прогон не должен гасить вчерашнюю тревогу"""
        os.environ.update(S853_NOW='2026-12-21T12:40', INVOCATION_ID='abc'); self.assertEqual(run.main('closing'), 0); b = STATE / 'bridge'; b.write_text('#!/bin/bash\necho "мост $1"\n'); b.chmod(0o755); go = lambda i, r='success': subprocess.run(['bash', str(H / 'ops/alert.sh'), 'u'], env={**os.environ, 'S853_STATE': str(STATE), 'S853_BRIDGE': str(b), 'INVOCATION_ID': i, 'SERVICE_RESULT': r}, capture_output=True, text=True).stdout.strip(); self.assertEqual([go('abc'), go('def'), go('abc', 'exit-code')], ['', 'мост u', 'мост u']); del os.environ['INVOCATION_ID']

    def test_unsent_letter_is_noticed(self):
        os.environ['S853_NOW'] = '2026-12-21T12:40'; dump(STATE / 'outbox/x.json', dict(text='т')); self.assertEqual(run.main('closing'), 0); os.utime(STATE / 'outbox/x.json', (1, 1)); self.assertEqual(run.main('closing'), 8); self.assertIn('письма владельцу не ушли', WARN[-1])

    def test_broken_letter_does_not_hold_the_rest(self):
        """битое письмо остаётся лежать (о нём скажет следующий прогон), остальные уходят"""
        import importlib.util, io
        spec = importlib.util.spec_from_file_location('send', H / 'ops/send.py'); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); box = STATE / 'outbox'; box.mkdir(); (box / '0-bad.json').write_text('{обрыв'); dump(box / '1-good.json', dict(text='т')); conf = STATE / 'tg'; conf.write_text('TELEGRAM_BOT_TOKEN=0:x\nTELEGRAM_CHAT_ID=1\n'); m.BOX, m.CONF = box, conf; real, m.urllib.request.urlopen = m.urllib.request.urlopen, lambda *a, **k: io.BytesIO(b'{"ok":true}')
        try:
            self.assertEqual(m.main(), 1)
        finally:
            m.urllib.request.urlopen = real
        self.assertEqual([f.name for f in box.iterdir()], ['0-bad.json'])

    def test_standing_panel_does_not_look_fresh(self):
        """по времени публикации сторож судит, жива ли панель: публикация старых данных его не обновляет"""
        os.environ['S853_NOW'] = '2026-12-22T08:30'; a = publish.build(with_ref=False)['at']; self.assertGreater(a, str(utc().date() - dt.timedelta(1))); os.environ['S853_NOW'] = '2026-12-26T10:00'; self.assertEqual(publish.build(with_ref=False)['at'], '2026-12-21T23:30:00Z')


class Universe(Case):
    def test_reused_ticker_gets_its_own_record(self):
        """тикер ушедшей компании заняла новая: новая запись, котировка только ей; давно молчащая бумага с биржи снова спрашивается"""
        A = load(STORE / 'assets.json'); keep = (STORE / 'assets.json').read_bytes(); i = A['stk']['t'].index('S003'); z = dict(np.load(STORE / 'hist/2026.npz')); raw = {p: p.read_bytes() for p in (STORE / 'hist').glob('*.npz')}; listed, assets.listed = assets.listed, lambda: {**{f'S{k:03d}': ('NYSE', f'STOCK {k}') for k in range(420)}, **{f'Z{k}': ('NYSE', 'x') for k in range(4000)}}
        try:
            for p in raw:
                x = dict(np.load(p)); x['stk_C'][:, i] = np.nan; x['stk_C'][x['days'] > np.datetime64('2026-08-14').astype(int), 4] = np.nan; np.savez(p, **x)

            class Y:
                def profile(s, t):
                    if t != 'S003':
                        raise YahooError('404')
                    return dict(country='United States', sector='Technology', industry='Software')
            from yahoo import YahooError
            assets.new(Y()); B = load(STORE / 'assets.json')['stk']; self.assertEqual(B['t'][-1], 'S003.2'); self.assertEqual(B['t'][i], 'S003'); self.assertEqual(load(STATE / 'retired.json'), ['S003']); U = feed.universe(); self.assertIn('S003', U); self.assertNotIn('S003-2', U); self.assertIn('S004', U)
            import gzip
            p = STATE / 'q.gz'; gzip.open(p, 'wt').write(json.dumps(dict(symbol='S003', regularMarketPrice=1.)) + '\n'); self.assertEqual([q['symbol'] for q in feed.read(p)], ['S003-2']); self.assertEqual(feed.ask('S003.2'), 'S003')
        finally:
            assets.listed = listed; (STORE / 'assets.json').write_bytes(keep); [p.write_bytes(b) for p, b in raw.items()]

    def test_dividend_without_event(self):
        """выплаты нет в событиях Yahoo, но вчерашнее закрытие он на неё уменьшил, а ряд бумаги её назвал (ingest.settle)"""
        L = tf.quotes(LAST); D = tf.quotes(DAY); self.drop(DAY, LAST); ingest.day_file(D, DAY); q = next(q for q in L if q['symbol'] == 'S007'); q['regularMarketPreviousClose'] *= .96; keep = (EXT / 'divs.csv').read_bytes(); dump(STATE / 'quiet.json', {str(LAST): {'S007': .04}}); self.addCleanup((STATE / 'quiet.json').unlink)
        try:
            inputs.divs(L, LAST); r = inputs.rows('divs.csv', str(LAST)); self.assertEqual([(x['ticker'], round(float(x['frac']), 3)) for x in r if x['ticker'] == 'S007'], [('S007', .04)]); self.assertEqual(len([x for x in r if x['date'] == str(LAST)]), 1 + sum(x.split(b',')[1] == str(LAST).encode() for x in keep.split(b'\n') if b',' in x))
        finally:
            (EXT / 'divs.csv').write_bytes(keep)

    def test_unplanned_closure(self):
        """биржа не открылась: у главных фондов нет бара этого дня, а позже есть — день вычёркивается, дыры нет"""
        extra = set(cal.EXTRA); t = lambda d: int(dt.datetime.combine(d, dt.time(9, 30), NY).timestamp()); L = tf.quotes(LAST); self.drop(DAY, LAST); ingest.day_file(L, LAST); WARN.clear()

        class Y:
            bad = 0

            def chart(s, sym, **k):
                return {}, [(t(d), 1., 1., 1., 1., 1., 1.) for d in (dt.date(2026, 12, 17), LAST)], {}, {}
        try:
            self.assertEqual(holes(), [DAY]); self.assertFalse(rebuild.step(Y())); self.assertEqual(holes(), []); self.assertIn('биржа была закрыта', WARN[0]); self.assertIn(str(DAY), publish.closed('2026-12-17'))
        finally:
            cal.EXTRA.clear(); cal.EXTRA |= extra


class Restore(Case):
    def test_backup_becomes_a_panel(self):
        """копия без неизменной части и с дневником старше опубликованного: данные те же до последнего числа, цепочка продолжает открытую, утраченные записи названы"""
        import hashlib, restore
        keep = {p: p.read_bytes() for p in (EXT / 'hour.csv.gz', STORE / 'hist/2026.npz')}; base = inputs.HOUR_BASE; code, clone = restore.CODE, publish.clone; h = EXT / 'hour.csv.gz'; row = dict(ticker='S001', date='2026-12-22', o=1, h1=1, l1=1, c1=1, v1=1, l2=1, h2=1)
        try:
            inputs.HOUR_BASE = str(LAST); src = {p.name: p.read_bytes() for p in (STORE / 'hist').glob('20*.npz')}; src[h.name] = h.read_bytes(); inputs.append('hour.csv.gz', [row], ('ticker', 'date')); inputs.append('hour.csv.gz', [{**row, 'ticker': 'S002'}], ('ticker', 'date')); want = inputs.rows('hour.csv.gz', '2026-12-18'); self.assertEqual(len((EXT / 'hour-new.csv').read_text().split()), 3)
            self.put(); journal.publish(); old = shutil.copytree(DIARY, STATE / 'copy'); self.put(LAST); Diary(DIARY).result('adr', str(LAST), dict(x=.01, deals=1, lost=0, items=[], made='')); self.put(cal.nxt(LAST), 'hot_n'); os.environ['S853_NOW'] = '2026-12-22T18:40'; journal.publish(); shutil.rmtree(DIARY); (STATE / 'copy').rename(DIARY); shutil.rmtree(STORE / 'hist'); h.unlink(); R = STATE / 'restore-src'; R.mkdir(); [(R / n).write_bytes(b) for n, b in src.items()]
            c = STATE / 'code/ops'; c.mkdir(parents=True); (c / 'hist.sha256').write_text('\n'.join(f'{hashlib.sha256(b).hexdigest()}  {n}' for n, b in src.items()) + '\n'); restore.CODE = c.parent; publish.clone = lambda b: self.box; full = (self.box / 'chain.jsonl').read_text(); restore.main()
            self.assertEqual(inputs.rows('hour.csv.gz', '2026-12-18'), want); self.assertTrue((EXT / 'ins.npz').exists()); d = Diary(DIARY); self.assertEqual(d.verify(), []); self.assertTrue(d.c.read_text().startswith(full)); self.assertTrue((DIARY / f'{LAST}/adr.json').exists()); self.assertEqual([r['f'] for r in d.lines() if r['k'] == 'lost'], ['2026-12-22/hot_n.json']); self.put(cal.nxt(LAST), 'hot_n'); self.assertEqual(Diary(DIARY).verify(), []); self.assertFalse((DIARY / '2026-12-22/hot_n.json').exists()); journal.publish(); self.assertEqual(load(STATE / 'fail.json')['2026-12-22|hot_n'], 'запись утрачена вместе с сервером')
        finally:
            restore.CODE, publish.clone, inputs.HOUR_BASE = code, clone, base; (STORE / 'hist').mkdir(exist_ok=True); [(STORE / 'hist' / n).write_bytes(b) for n, b in src.items() if n != h.name]; [p.write_bytes(b) for p, b in keep.items()]; [(EXT / n).unlink(missing_ok=True) for n in ('hour.npz', 'ins.npz', 'earn.npz', 'hour-new.csv')]


if __name__ == '__main__':
    unittest.main()

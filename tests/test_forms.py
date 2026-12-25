"""Поправки к размещениям из списков SEC: дневной и квартальный, праздник, ещё не вышел, сменился вид, отказ. Выдуманный рынок, без сети."""
import datetime as dt, gzip, io, json, os, sys, tempfile, unittest, urllib.error, urllib.request
from pathlib import Path
H = Path(__file__).resolve().parents[1]; os.environ.setdefault('S853_STATE', tempfile.mkdtemp(prefix='s853-forms-')); os.environ['S853_NOW'] = '2026-12-21T18:40'; os.environ.setdefault('S853_RELAY_KEY', 'k' * 40)
sys.path[:0] = [str(H / 'ops'), str(H / 'tests')]
import test_fail as tf
from common import *
import assets, inputs, publish, run
setUpModule, tearDownModule = tf.setUpModule, tf.tearDownModule
LAST = tf.LAST


def daily(*x, n=1200, day='20261221'):
    """дневной список: x — (форма, CIK), остальное — чужие формы"""
    return json.dumps([dict(cik=str(c), companyName='X', formType=f, dateFiled=day, fileName=f'edgar/data/{c}/0.txt') for f, c in x] + [dict(cik=str(900000 + i), companyName='Y', formType='4', dateFiled=day, fileName='edgar/data/9/1.txt') for i in range(n)]).encode()


def quarter(x, end='December 21, 2026'):
    """квартальный список, как у SEC: шапка, даты с дефисами, хвостовые пробелы. x — (форма, CIK, день)"""
    return gzip.compress(('Description:           Master Index of EDGAR Dissemination Feed by Form Type\n' + f'Last Data Received:    {end}\n' + 'Comments:              webmaster@sec.gov\n\nForm Type   Company Name   CIK   Date Filed  File Name\n' + '-' * 120 + '\n' + ''.join(f'{f:<17}{"MÜLLER 2026-01-01 CO":<62}{c:<12}{d}  edgar/data/{c}/0000000009-26-000001.txt    \n' for f, c, d in x)).encode('latin-1'))


class Forms(tf.Case):
    def setUp(self):
        super().setUp(); self.keep = {p: p.read_bytes() for p in (EXT / 'forms.csv', STORE / 'assets.json')}; self.old = inputs.sec, inputs.time.sleep; inputs.time.sleep = lambda s: None; os.environ['SEC_UA'] = 'Imya pochta@example.invalid'; self.asked = []; A = load(STORE / 'assets.json'); K = A['stk']
        K['cik'] = [1000 + i for i in range(len(K['t']))]; K['cik'][3] = 1002; K['cik'][5] = 0; dump(STORE / 'assets.json', A); (EXT / 'forms.csv').write_text('ticker,date,form\nS001,2026-10-05,S-1/A\nS004,2026-11-03,F-1/A\n')

    def tearDown(self):
        inputs.sec, inputs.time.sleep = self.old; [p.write_bytes(b) for p, b in self.keep.items()]; os.environ.pop('SEC_UA', None); super().tearDown()

    def serve(self, **files):
        """files — что лежит у SEC: имя без точек → байты; прочего нет"""
        def sec(path):
            self.asked.append(path); return files.get(path.split('/')[-1].replace('.', '_').replace('index_', 'd'))
        inputs.sec = sec

    def got(self, since='2026-11-04'):
        return [(r['ticker'], r['date'], r['form']) for r in inputs.rows('forms.csv', since)]

    def test_quarter_fills_the_gap_and_agrees_with_history(self):
        """пропуск в полтора месяца — один запрос; все тикеры компании, дубль дня один раз, прежние строки на месте, чужие формы и бумаги без номера мимо"""
        seen('forms', '2026-11-03'); X = [('S-1/A', 1001, '2026-10-05'), ('F-1/A', 1004, '2026-11-03'), ('S-1/A', 1002, '2026-11-10'), ('S-1/A', 1002, '2026-11-10'), ('F-1/A', 1007, '2026-12-21'), ('S-1', 1008, '2026-11-11'), ('S-1/A', 77, '2026-11-12'), ('S-1/A', 1009, '2026-12-22')]
        self.serve(form_gz=quarter(X)); inputs.forms(LAST); self.assertEqual(self.asked, ['Archives/edgar/full-index/2026/QTR4/form.gz']); self.assertEqual(self.got(), [('S002', '2026-11-10', 'S-1/A'), ('S003', '2026-11-10', 'S-1/A'), ('S007', '2026-12-21', 'F-1/A')]); self.assertEqual(seen('forms'), str(LAST)); self.assertEqual(len(self.got('2020')), 5)
        inputs.forms(LAST); self.assertEqual(len(self.asked), 1)

    def test_quarter_that_disagrees_is_not_taken(self):
        """прежних строк в списке нет — значит, разбор сломан: ничего не пишем"""
        seen('forms', '2026-11-03'); self.serve(form_gz=quarter([('S-1/A', 1002, '2026-11-10')]))
        with self.assertRaisesRegex(ValueError, 'не сходится с историей'):
            inputs.forms(LAST)
        self.assertEqual((self.got(), seen('forms')), ([], '2026-11-03'))

    def test_quarter_not_yet_full(self):
        """список полон по пятницу: строки понедельника ждут, день не закрыт"""
        seen('forms', '2026-11-03'); self.serve(form_gz=quarter([('S-1/A', 1001, '2026-10-05'), ('F-1/A', 1004, '2026-11-03'), ('S-1/A', 1006, '2026-12-18'), ('S-1/A', 1007, '2026-12-21')], 'December 18, 2026')); inputs.forms(LAST); self.assertEqual(([r[0] for r in self.got()], seen('forms')), (['S006'], '2026-12-18'))

    def test_days_holiday_and_not_yet(self):
        """дневные списки: день без файла закрывается следующим; последний без файла ждёт следующего прогона, а выходные не спрашиваем"""
        seen('forms', '2026-12-16'); self.serve(d20261217_json=daily(('S-1/A', 1001), day='20261217'), d20261221_json=None); inputs.forms(LAST); self.assertEqual([p[-13:-5] for p in self.asked], ['20261217', '20261218', '20261221']); self.assertEqual((self.got(), seen('forms')), ([('S001', '2026-12-17', 'S-1/A')], '2026-12-17'))
        self.asked.clear(); old = [('S-1/A', 1001, '2026-10-05'), ('F-1/A', 1004, '2026-11-03'), ('S-1/A', 1001, '2026-12-17')]; self.serve(d20261221_json=daily(('F-1/A', 1002), ('10-K', 1006)), form_gz=quarter(old + [('F-1/A', 1002, '2026-12-21')])); inputs.forms(LAST); self.assertEqual([p.split('/')[-1] for p in self.asked], ['index.20261218.json', 'index.20261221.json', 'form.gz']); self.assertEqual((self.got('2026-12-18'), seen('forms')), ([('S002', '2026-12-21', 'F-1/A'), ('S003', '2026-12-21', 'F-1/A')], str(LAST)))

    def test_closed_file_of_a_working_day_is_not_lost(self):
        """SEC закрыла файл рабочего дня, а следующий вышел: строки берутся из квартального списка; нет и его — день не закрыт"""
        seen('forms', '2026-12-17'); old = [('S-1/A', 1001, '2026-10-05'), ('F-1/A', 1004, '2026-11-03')]; self.serve(d20261221_json=daily()); inputs.forms(LAST); self.assertEqual((self.got(), seen('forms')), ([], '2026-12-17'))
        self.serve(d20261221_json=daily(), form_gz=quarter(old + [('S-1/A', 1006, '2026-12-18')])); inputs.forms(LAST); self.assertEqual((self.got(), seen('forms')), ([('S006', '2026-12-18', 'S-1/A')], str(LAST)))

    def test_turn_of_the_quarter(self):
        """пропуск на стыке кварталов: без старого списка новый не берём; старый не доведён до конца квартала — тоже; оба на месте — всё по порядку"""
        end = dt.date(2027, 1, 5); q4 = [('S-1/A', 1001, '2026-10-05'), ('F-1/A', 1004, '2026-11-03'), ('S-1/A', 1006, '2026-12-31')]; box = {}

        def sec(path):
            self.asked.append(path); return box.get(path.split('/')[3] + path.split('/')[4] if 'full-index' in path else '')
        inputs.sec = sec
        for q, want in ((None, '2026-12-22'), (quarter(q4[:2], 'December 30, 2026'), '2026-12-30')):
            seen('forms', '2026-12-22') if q is None else None; box.update({'2026QTR4': q, '2027QTR1': quarter([('S-1/A', 1007, '2027-01-04')], 'January 5, 2027')})
            try:
                inputs.forms(end)
            except Alarm:
                self.assertIsNone(q)
            self.assertEqual((self.got(), seen('forms')), ([], want))
        p = load(STATE / 'inputs.json'); dump(STATE / 'inputs.json', p | {'forms': '2026-12-22'}); box['2026QTR4'] = quarter(q4, 'December 31, 2026'); inputs.forms(end); self.assertEqual(([r[:2] for r in self.got()], seen('forms')), ([('S006', '2026-12-31'), ('S007', '2027-01-04')], str(end)))

    def test_address_never_reaches_the_journal(self):
        """имя кириллицей или перевод строки: до запроса — понятная тревога без самой строки"""
        for ua in ('Иван Петров pochta@example.invalid', 'Imya\npochta@example.invalid', 'bez adresa'):
            os.environ['SEC_UA'] = ua; WARN.clear(); run.soft('формы SEC', self.old[0], 'x'); self.assertEqual(len(WARN), 1); self.assertIn('латиницей', WARN[0]); self.assertNotIn('pochta', WARN[0]); self.assertNotIn('adresa', WARN[0])

    def test_changed_file_is_an_error(self):
        """SEC переименовала поле или отдала страницу: ошибка, а не пустой день"""
        for b in (daily(('S-1/A', 1001)).replace(b'formType', b'form_type'), b'<html>busy</html>', b'{"a": 1}', b'[]'):
            with self.assertRaises(ValueError):
                inputs.sec_day(b)
        for b in (quarter([]), quarter([('S-1/A', 1001, '2026/10/05')])):
            with self.assertRaises(ValueError):
                inputs.sec_quarter(b)
        self.assertEqual(inputs.sec_quarter(quarter([('S-1', 5, '2026-10-01')], 'Oct 1, 2026')), ([], '2026-10-01'))

    def test_refusal_is_not_a_holiday(self):
        """403 хранилища — файла нет; 403 за заголовок или темп — отказ. Почта в текст ошибки не попадает"""
        real = urllib.request.urlopen; seen_ua = []

        def answer(code, body):
            def f(q, timeout=0):
                seen_ua.append(q.get_header('User-agent')); raise urllib.error.HTTPError(q.full_url, code, 'x', {}, io.BytesIO(body))
            urllib.request.urlopen = f
        try:
            answer(403, b'<Error><Code>AccessDenied</Code></Error>'); self.assertIsNone(self.old[0]('x')); answer(404, b''); self.assertIsNone(self.old[0]('x')); answer(403, b'Your Request Originates from an Undeclared Automated Tool')
            with self.assertRaises(OSError) as e:
                self.old[0]('x')
        finally:
            urllib.request.urlopen = real
        self.assertNotIn('pochta', str(e.exception)); self.assertEqual(set(seen_ua), {os.environ['SEC_UA']})

    def test_silence_is_said(self):
        """нет SEC_UA — молча стоим; списка нет больше трёх торговых дней — тревога"""
        seen('forms', '2026-12-15'); self.serve(); ua = os.environ.pop('SEC_UA'); inputs.forms(LAST); self.assertEqual(self.asked, []); os.environ['SEC_UA'] = ua
        with self.assertRaisesRegex(Alarm, 'списков SEC нет с 2026-12-15'):
            inputs.forms(LAST)
        self.assertEqual(self.got(), [])

    def test_numbers_for_new_papers(self):
        """новой бумаге справочник ставит CIK по списку SEC; прежние номера не тронуты; куцый список не берём"""
        M = {str(i): dict(cik_str=5000 + i, ticker=f'T{i}', title='') for i in range(6000)} | {'x': dict(cik_str=4242, ticker='S005', title='')}; inputs.sec = lambda p: json.dumps(M).encode(); assets.ciks(); K = load(STORE / 'assets.json')['stk']; self.assertEqual((K['cik'][5], K['cik'][6]), (4242, 1006)); K['cik'][5] = 0; dump(STORE / 'assets.json', dict(load(STORE / 'assets.json'), stk=K)); inputs.sec = lambda p: b'{}'
        with self.assertRaises(ValueError):
            assets.ciks()

    def test_page_says_the_real_day(self):
        """подпись под правилом называет день, до которого есть заявки"""
        self.assertEqual(publish.WHY['forms'].format('3 ноября 2026 года'), 'Новые заявки SEC не поступают: последние — за 3 ноября 2026 года.')


if __name__ == '__main__':
    unittest.main()

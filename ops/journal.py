"""Дневник вперёд: записи до события, отметки времени, итоги после выхода, пропуски, открытая копия.
Полный дневник лежит на сервере. Наружу отпечаток и отметки уходят сразу, список бумаг — только после выхода из сделки.
В каждую запись добавлена случайная «соль»: по отпечатку нельзя перебором угадать список раньше времени."""
import hashlib, json, secrets, shutil
from common import *
import numpy as np
from diary import Diary, ROOTS
import rules as ru
from store import Store
from ext import Ext

NAME = {r[0]: r[3] for r in ru.R}; K = json.loads((CODE / 'engine/rules.json').read_text())
MODE = dict(peers='oc', ins='oc', report='oc', ssr='oc', gaps='oc', traps='lim', hot_s='oc', vix='oc', adr='on', hot_n='on', news='on', cef='cc', funds='cc', rebal='cc', turn='cc', bonds='cc', prefs='cc', exdiv='cc', s1a='cc', flow='ocn', ibit='eve', weekend='idx')
OPENS = ('oc', 'on', 'lim', 'ocn')                # ход считается от открытия или до него
FEW = 'неполный снимок'                           # пометка в записи: котировок было меньше 90 %
AGAINST = dict.fromkeys(('ins', 'report', 'ssr', 'gaps', 'traps', 'hot_s', 'hot_n', 'exdiv', 's1a'), 'IWM') | {'peers': 'SPY'}      # правила, чей ход меряется против рынка: малых компаний или, у соседей, крупных — так же, как в книге


def book():
    return Diary(DIARY)


def repair():
    """прогон оборвался посреди записи: недописанный хвост цепочки срезается, файл без строки уходит в diary-lost/ — в счёт и наружу он не идёт. Обрыв оставляет один такой файл; больше — это уже не обрыв, решает check()"""
    d = book(); t = d.c.read_text() if d.c.exists() else ''
    if t and not t.endswith('\n'):
        keep = t[:t.rfind('\n') + 1]; write(d.c, keep); warn(f'дневник: недописанная строка цепочки срезана ({len(t) - len(keep)} знаков)')
    S = d.strays()
    if len(S) == 1:
        p = S[0]; to = STATE / f'diary-lost/{now():%Y%m%d-%H%M%S}'; to.mkdir(parents=True)
        for f in [p, *p.parent.glob(p.stem + '.*.ts?')]:
            f.rename(to / f.name)
        warn(f'дневник: файл мимо цепочки {p.parent.name}/{p.name} убран из дневника')


def records(d=None):
    """все записи: (путь, содержание), пустые тоже"""
    d = d or book(); return [(p, json.loads(p.read_bytes())) for p in sorted(d.r.glob('*/*.json')) if not p.name.endswith('.result.json')]


def stamped(d, R):
    """{запись: (время первой отметки с верной подписью службы, слово)}; отметки не меняются, поэтому прочитанное помним — openssl на тысячи файлов каждый день не зовём"""
    p = STATE / 'seals.json'; Z = load(p, {}); o = {}
    for f, c in R:
        k = f'{f.parent.name}/{f.stem}'
        if k not in Z:
            t = d.sealed(f)
            if t:
                Z[k] = t.isoformat()
        t = dt.datetime.fromisoformat(Z[k]) if k in Z else None; o[f] = (t, 'unstamped' if t is None else 'ok' if t <= dt.datetime.fromisoformat(c['cutoff']) else 'late')
    dump(p, Z); return o


def cutoff(moment, entry):
    e = dt.date.fromisoformat(str(entry)); t = close_time(e) - dt.timedelta(minutes=10) if moment == 'closing' else dt.datetime.combine(e, dt.time(9, 28), NY); return t.isoformat()


def record(moment, entry, lists, exits, snap=None, note=''):
    """записать списки одного момента: по файлу на правило со сделками и один общий — о правилах без сделок"""
    repair(); d = book(); fp = {'снимок': hashlib.sha256(Path(snap).read_bytes()).hexdigest()} if snap else {}; live = sorted((STORE / 'live').glob('????-??-??.npz')); fp.update({'день': live[-1].stem} if live else {}); code = K['code_sha256'][:12]; done = []; old = {r['f'] for r in d.lines()}      # имя, занятое в цепочке, второй раз не берём, даже если файл утрачен вместе с сервером
    for k, items in lists.items():
        if items and f'{entry}/{k}.json' not in old:
            cut = close_time(dt.date.fromisoformat(str(entry))).isoformat() if k == 'ibit' else cutoff(moment, entry); done.append(d.intent(k, K['version'], code, str(entry), str(exits[k]), cut, items, {**fp, 'соль': secrets.token_hex(16)}, note))
    empty = sorted(k for k, v in lists.items() if not v); n = f'empty-{moment}'
    if empty and f'{entry}/{n}.json' not in old:
        done.append(d.intent(n, K['version'], code, str(entry), str(entry), cutoff(moment, entry), [], fp, (f'{FEW}; ' if FEW in note else '') + 'сделок нет: ' + ', '.join(empty)))
    for p, s in done:
        log('запись', p.parent.name, p.stem, '·', d.status(p), '·', ', '.join(f'{a} {b:%H:%M:%S}' if b else f'{a} молчит' for a, b in s))
    dumb = [p.stem for p, s in done if s and not any(b for _, b in s)]
    if dumb:
        warn(f'службы времени молчат: без отметки {", ".join(dumb)}')
    return len(done)


def restamp():
    """служба времени молчала — отметка ставится следующим кругом и честно показывает опоздание"""
    d = book(); lim = str(now().date() - dt.timedelta(5))
    for p, o in records(d):
        if o['entry'] >= lim and d.status(p) == 'unstamped':
            log('повторная отметка', p.parent.name, p.stem, ', '.join(f'{a} {b:%H:%M:%S}' if b else f'{a} молчит' for a, b in d.stamp(p)))


def results():
    """итог сделки — отдельным файлом, когда выход уже в хранилище. Ход книги до издержек, доля; у правил против рынка — за вычетом его фонда (AGAINST)"""
    d = book(); D = [str(x) for x in Store(STORE, groups=()).days]; last = D[-1]; old = {r['f'] for r in d.lines()}; todo = [(p, o) for p, o in records(d) if o['items'] and o['exit'] <= last and f'{p.parent.name}/{p.stem}.result.json' not in old]
    if not todo:
        return 0
    raw = {str(x) for x in unsure(60)}; first = min(o['entry'] for _, o in todo); S = Store(STORE, D[max(0, D.index(first) - 2)] if first in D else first, last, trim=False); T = {t: (g, i) for g in ('prf', 'fnd', 'stk') for i, t in enumerate(S.g[g].t)}; ix = {str(x): i for i, x in enumerate(S.days)}; X = Ext(STORE); n = 0

    def move(t, mode, a, b):
        if t not in T:
            return np.nan
        g, j = T[t]; O, C, P = [np.asarray(S.g[g].X[f][:, j], float) for f in ('O', 'C', 'P')]; ch = lambda i, k: np.prod(1 + np.nan_to_num(C[i:k + 1] / P[i:k + 1] - 1)) - 1
        return C[b] / O[b] - 1 if mode == 'oc' else O[b] / P[b] - 1 if mode == 'on' else ch(a + 1, b) if mode == 'cc' else (C[a] / O[a]) * (1 + ch(a + 1, b)) - 1
    for p, o in todo:
        m = MODE[o['rule']]; a, b = ix.get(o['entry']), ix.get(o['exit']); it, w, r = o['items'], [], []
        gap = a is None or b is None or any(str(x) not in ix for x in cal.days(dt.date.fromisoformat(o['entry']), dt.date.fromisoformat(o['exit'])))
        if gap or m in OPENS and raw & {o['entry'], o['exit']}:       # дня нет или его открытия не подтверждены: итог был бы неверным, ждём, пока их соберут
            if o['exit'] < str(cal.shift(last_open(), -15)):
                d.result(o['rule'], o['entry'], dict(x=None, deals=0, lost=len(it), items=[], note='нет цен одного из дней сделки: день потерян или биржа была закрыта' if gap else 'нет верных цен открытия', made=utc().isoformat(timespec='seconds'))); n += 1
            continue
        if m == 'idx':
            s = X.series(); v = lambda k, x: float(s[k][np.searchsorted(s[k + '_d'], int(np.datetime64(x).astype(int)), side='right') - 1])
            if seen('cboe') is None or seen('cboe') < o['exit']:
                continue
            r = [v(i[0], o['exit']) / v(i[0], o['entry']) - 1 for i in it]; w = [i[2] for i in it]
        elif m == 'eve':
            e = X.eve(); g = (e['ticker'] == it[0][0]) & (e['date'] == np.datetime64(o['entry']))
            if not g.any():
                continue
            r, w = [float(e['x18'][g][0] / e['e0'][g][0] - 1)], [1.]
        elif m == 'lim':
            if (seen('hour') or '') < o['exit']:
                continue
            h = X.hour(); g = h['date'] == np.datetime64(o['entry']); H = {t: (x, l) for t, x, l in zip(h['ticker'][g], h['o'][g], h['l1'][g])}; f = sorted((H[t][0] / lim, t, lim) for t, _, _, lim in it if t in H and H[t][0] > lim and H[t][1] <= lim * .999)[:20]
            r = [float(S.g[T[t][0]].C[b, T[t][1]]) / lim - 1 for _, t, lim in f]; w = [1.] * len(f); it = [[t, 1, 3000, lim] for _, t, lim in f]
        else:
            r = [move(i[0], m, a, b) for i in it]; w = [i[2] for i in it]
        r, w = np.array(r, float), np.array(w, float); k = np.isfinite(r); hedge = move(AGAINST[o['rule']], 'oc' if m == 'lim' else m, a, b) if o['rule'] in AGAINST else 0.; sd = np.array([i[1] for i in it], float)
        if not np.isfinite(hedge):                    # у фонда, против которого меряем, нет цены этого дня: NaN в итоге остался бы навсегда и остановил бы страницу
            if o['exit'] < str(cal.shift(last_open(), -15)):
                d.result(o['rule'], o['entry'], dict(x=None, deals=0, lost=len(it), items=[], note=f'нет цены {AGAINST[o["rule"]]}', made=utc().isoformat(timespec='seconds'))); n += 1
            continue
        x = float((w[k] * sd[k] * (r[k] - hedge)).sum() / w[k].sum()) if k.any() else None
        d.result(o['rule'], o['entry'], dict(x=None if x is None else round(x, 6), deals=int(k.sum()), lost=int((~k).sum()), items=[[i[0], i[1], None if not np.isfinite(v) else round(float(v), 5)] for i, v in zip(it, r)], hedge=round(float(hedge), 6), made=utc().isoformat(timespec='seconds'))); n += 1
    log(f'итогов записано: {n}'); return n


def match():
    """сколько бумаг утренней записи «Соседей» оказалось и в списке по самим ценам открытия: доход правила посчитан по ним, а торговать пришлось бы утренним списком. {версия: {день: [утром, по открытию, общих]}}.
    День считается, когда его открытия подтверждены и перед ним нет дня, который ещё собирают"""
    import lists
    p = STATE / 'match.json'; Z = load(p, {}); V = Z.setdefault(K['version'], {}); ok = sure(); gap = min((str(h) for h in holes() if awaited(h)), default='9999'); W = {}
    for f, o in records():
        d = o['entry']
        if o['version'] == K['version'] and d not in V and d in ok and d < gap and (STORE / f'live/{d}.npz').exists() and (f.stem == 'peers' or f.stem == 'empty-morning' and 'peers' in o['note'].split(': ')[-1].split(', ')):
            W[d] = {(t, s) for t, s, *_ in o['items']}
    if W:
        for d, L in lists.by_open([dt.date.fromisoformat(d) for d in sorted(W)]).items():
            b = {(t, s) for t, s, *_ in L}; V[str(d)] = [len(W[str(d)]), len(b), len(W[str(d)] & b)]; log(f'«Соседи» {d}: утром бумаг {len(W[str(d)])}, по открытию {len(b)}, общих {len(W[str(d)] & b)}')
        dump(p, Z)
    return len(W)


def because(day, what, why):
    """запомнить настоящую причину, по которой записи за день может не быть: what — момент или правило"""
    p = STATE / 'fail.json'; z = load(p, {}); z[f'{day}|{what}'] = str(why)[:200]; dump(p, dict(sorted(z.items())[-120:]))


def missed(day):
    """каких записей нет за все торговые дни с начала дневника до day: {день|правило: причина}. Считается первым шагом ночи и утра и от цен не зависит: стоит панель — пропуски всё равно видны.
    Запись дня «на открытие» делается накануне вечером, поэтому к концу дня срок вышел у всех трёх моментов"""
    import lists as L
    d = book(); p = STATE / 'missed.json'; Z = {k: v for k, v in load(p, {}).items() if cal.is_open(dt.date.fromisoformat(k[:10]))}; why = load(STATE / 'fail.json', {}); start = load(STATE / 'start.json', {}).get('diary', '9999')
    for t in cal.days(max(dt.date.fromisoformat(start), day - dt.timedelta(90)), day) if start <= str(day) else []:
        for moment, rules in (('evening', L.EVENING), ('morning', L.MORNING), ('closing', L.CLOSING)):
            e = d.r / f'{t}/empty-{moment}.json'; none = json.loads(e.read_bytes())['note'].split(': ')[1].split(', ') if e.exists() else []
            for k in rules:
                if k in none or (d.r / f'{t}/{k}.json').exists():
                    Z.pop(f'{t}|{k}', None)
                else:
                    Z.setdefault(f'{t}|{k}', why.get(f'{t}|{k}') or why.get(f'{t}|{moment}') or 'прогон не состоялся')
    dump(p, Z); lim = str(cal.shift(day, -63)); q = sum(k[:10] >= lim for k in Z); a = sum(1 for _, o in records(d) if o['entry'] >= lim and o['items']) + q; log(f'пропусков за квартал: {q} из {a}')
    if a > 40 and q > .1 * a:
        raise Alarm(f'дневник: пропусков {q} из {a} за квартал')


def check(deep=False):
    """дневник цел? Нет — красная тревога, наружу ничего не уходит. Подписи служб времени каждый день проверяются у свежих записей, deep — у всех"""
    e = book().verify('' if deep else str(now().date() - dt.timedelta(7)))
    if e:
        raise Broken(f'дневник не сошёлся: {[x[1] for x in e[:3]]}')
    log('дневник цел')


def publish():
    """открытая копия: цепочка и отметки — сразу, записи и итоги — после выхода"""
    import publish as pb
    repair(); check(); d = book(); last = str(last_open()); Z = load(STATE / 'missed.json', {})

    def fill(p):
        was, new = (p / 'chain.jsonl').read_text() if (p / 'chain.jsonl').exists() else '', d.c.read_text() if d.c.exists() else ''
        if not new.startswith(was):                # восстановили старую копию или вырезали хвост: опубликованное молча стирать нельзя
            raise Broken(f'опубликованная цепочка дневника ({was.count(chr(10))} строк) — не начало нынешней ({new.count(chr(10))}): дневник откатили')
        for q in p.glob('20??-??-??'):
            shutil.rmtree(q)
        if d.c.exists():
            shutil.copy(d.c, p / 'chain.jsonl')
        for f, o in records(d):
            t = p / f.parent.name; t.mkdir(exist_ok=True)
            for x in f.parent.glob(f.stem + '.*.tsr'):
                shutil.copy(x, t / x.name)
            r = f.with_name(f.stem + '.result.json')
            if o['exit'] <= last and (r.exists() or not o['items'] or o['exit'] < str(cal.shift(last_open(), -10))):
                shutil.copy(f, t / f.name)
                if r.exists():
                    shutil.copy(r, t / r.name)
        shutil.copy(ROOTS, p / 'tsa-roots.pem'); write(p / 'missed.json', json.dumps(Z, ensure_ascii=False, indent=1) + '\n')
        write(p / 'README.md', '# Дневник вперёд\n\n`chain.jsonl` — цепочка: каждая строка содержит отпечаток записи (SHA-256) и отпечаток предыдущей строки. Рядом с записью — отметки времени DigiCert и FreeTSA (`openssl ts -reply -in файл.tsr -text`).\n\nСама запись (`<вход>/<правило>.json`) появляется после выхода из сделки: до этого виден только отпечаток. Проверка: `openssl ts -verify -data запись.json -in запись.digicert.tsr -CAfile tsa-roots.pem`.\n\n`missed.json` — пропуски и причины.\n')
    pb.push('ledger', fill, f'дневник на {now():%Y-%m-%d %H:%M} по Нью-Йорку')


def page(n=16):
    """строки дневника для страницы: последние записи без списков бумаг. Счёт — только по нынешней версии правил: новая версия начинает его заново, а записи прежней остаются видны с её номером"""
    import publish as pb
    d = book(); R = [(p, o) for p, o in records(d) if o['items']]; st = stamped(d, R); Z = load(STATE / 'missed.json', {}); rows = []
    order = [r[0] for r in ru.R]
    for p, o in sorted(R, key=lambda z: (z[1]['entry'], -order.index(z[1]['rule'])), reverse=True)[:n]:
        t, v = st[p]; r = load(p.with_name(p.stem + '.result.json')); w = {'ok': 'до срока', 'late': 'с опозданием', 'unstamped': 'без отметки'}[v] + (', по неполному снимку' if FEW in o['note'] else '')
        rows.append(dict(name=NAME[o['rule']], entry=o['entry'], exit=o['exit'], stamp=(f'{t.astimezone(MSK):%d.%m %H:%M} МСК, ' if t else '') + w, x=None if not r or r['x'] is None else round(r['x'] * 100, 2), note='сделок не вышло' if r and r['x'] is None else None, version=None if o['version'] == K['version'] else o['version']))
    V = [(p, o) for p, o in R if o['version'] == K['version']]; a = min((o['entry'] for _, o in V), default='9999'); ok = sum(st[p][1] == 'ok' for p, _ in V)
    M = list(load(STATE / 'match.json', {}).get(K['version'], {}).values()); q = [sum(x[i] for x in M) for i in range(3)]
    return dict(rows=rows, match=dict(days=len(M), morning=q[0], open=q[1], common=q[2]), count=dict(version=K['version'], since=a if V else None, all=len(V), ok=ok, late=len(V) - ok, missed=sum(k[:10] >= a for k in Z)), url=f'{pb.REPO_WEB}/tree/ledger')

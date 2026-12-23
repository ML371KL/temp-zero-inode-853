"""Дневник вперёд: записи до события, отметки времени, итоги после выхода, пропуски, открытая копия.
Полный дневник лежит на сервере. Наружу отпечаток и отметки уходят сразу, список бумаг — только после выхода из сделки.
В каждую запись добавлена случайная «соль»: по отпечатку нельзя перебором угадать список раньше времени."""
import hashlib, json, secrets, shutil
from common import *
import numpy as np
from diary import Diary
import rules as ru
from store import Store
from ext import Ext

NAME = {r[0]: r[3] for r in ru.R}; K = json.loads((CODE / 'engine/rules.json').read_text())
MODE = dict(peers='oc', ins='oc', report='oc', ssr='oc', gaps='oc', traps='lim', hot_s='oc', vix='oc', adr='on', hot_n='on', news='on', cef='cc', funds='cc', rebal='cc', turn='cc', bonds='cc', prefs='cc', exdiv='cc', s1a='cc', flow='ocn', ibit='eve', weekend='idx')
IWM = ('peers', 'ins', 'report', 'ssr', 'gaps', 'traps', 'hot_s', 'hot_n', 'exdiv', 's1a')      # правила, чей ход меряется против рынка малых


def book():
    return Diary(DIARY)


def records(d=None):
    """все записи: (путь, содержание), пустые тоже"""
    d = d or book(); return [(p, json.loads(p.read_bytes())) for p in sorted(d.r.glob('*/*.json')) if not p.name.endswith('.result.json')]


def stamped(d, R):
    """{запись: (время первой отметки, слово)}; отметки не меняются, поэтому прочитанное помним — openssl на тысячи файлов каждый день не зовём"""
    p = STATE / 'stamps.json'; Z = load(p, {}); o = {}
    for f, c in R:
        k = f'{f.parent.name}/{f.stem}'
        if k not in Z:
            T = [d.time(x) for x in f.parent.glob(f.stem + '.*.tsr')]
            if T:
                Z[k] = min(T).isoformat()
        t = dt.datetime.fromisoformat(Z[k]) if k in Z else None; o[f] = (t, 'unstamped' if t is None else 'ok' if t <= dt.datetime.fromisoformat(c['cutoff']) else 'late')
    dump(p, Z); return o


def cutoff(moment, entry):
    e = dt.date.fromisoformat(str(entry)); t = close_time(e) - dt.timedelta(minutes=10) if moment == 'closing' else dt.datetime.combine(e, dt.time(9, 28), NY); return t.isoformat()


def record(moment, entry, lists, exits, snap=None, note=''):
    """записать списки одного момента: по файлу на правило со сделками и один общий — о правилах без сделок"""
    d = book(); fp = {'снимок': hashlib.sha256(Path(snap).read_bytes()).hexdigest()} if snap else {}; live = sorted((STORE / 'live').glob('????-??-??.npz')); fp.update({'день': live[-1].stem} if live else {}); code = K['code_sha256'][:12]; done = []
    for k, items in lists.items():
        if items and not (d.r / str(entry) / f'{k}.json').exists():
            cut = close_time(dt.date.fromisoformat(str(entry))).isoformat() if k == 'ibit' else cutoff(moment, entry); done.append(d.intent(k, K['version'], code, str(entry), str(exits[k]), cut, items, {**fp, 'соль': secrets.token_hex(16)}, note))
    empty = sorted(k for k, v in lists.items() if not v); n = f'empty-{moment}'
    if empty and not (d.r / str(entry) / f'{n}.json').exists():
        done.append(d.intent(n, K['version'], code, str(entry), str(entry), cutoff(moment, entry), [], fp, 'сделок нет: ' + ', '.join(empty)))
    for p, s in done:
        log('запись', p.parent.name, p.stem, '·', d.status(p), '·', ', '.join(f'{a} {b:%H:%M:%S}' if b else f'{a} молчит' for a, b in s))
    return len(done)


def restamp():
    """служба времени молчала — отметка ставится следующим кругом и честно показывает опоздание"""
    d = book(); lim = str(now().date() - dt.timedelta(5))
    for p, o in records(d):
        if o['entry'] >= lim and d.status(p) == 'unstamped':
            log('повторная отметка', p.parent.name, p.stem, d.stamp(p))


def results():
    """итог сделки — отдельным файлом, когда выход уже в хранилище. Ход книги до издержек, доля; у правил против рынка — за вычетом фонда малых IWM"""
    d = book(); D = [str(x) for x in Store(STORE, groups=()).days]; last = D[-1]; todo = [(p, o) for p, o in records(d) if o['items'] and o['exit'] <= last and not p.with_name(p.stem + '.result.json').exists()]
    if not todo:
        return 0
    first = min(o['entry'] for _, o in todo); S = Store(STORE, D[max(0, D.index(first) - 2)] if first in D else first, last, trim=False); T = {t: (g, i) for g in ('prf', 'fnd', 'stk') for i, t in enumerate(S.g[g].t)}; ix = {str(x): i for i, x in enumerate(S.days)}; X = Ext(STORE); n = 0

    def move(t, mode, a, b):
        if t not in T:
            return np.nan
        g, j = T[t]; O, C, P = [np.asarray(S.g[g].X[f][:, j], float) for f in ('O', 'C', 'P')]; ch = lambda i, k: np.prod(1 + np.nan_to_num(C[i:k + 1] / P[i:k + 1] - 1)) - 1
        return C[b] / O[b] - 1 if mode == 'oc' else O[b] / P[b] - 1 if mode == 'on' else ch(a + 1, b) if mode == 'cc' else (C[a] / O[a]) * (1 + ch(a + 1, b)) - 1
    for p, o in todo:
        m = MODE[o['rule']]; a, b = ix.get(o['entry']), ix.get(o['exit']); it, w, r = o['items'], [], []
        if any(str(x) not in ix for x in cal.days(dt.date.fromisoformat(o['entry']), dt.date.fromisoformat(o['exit']))):       # в ценах дыра: итог без неё был бы неверным, ждём, пока день соберут
            if o['exit'] < str(cal.shift(last_open(), -15)):
                d.result(o['rule'], o['entry'], dict(x=None, deals=0, lost=len(it), items=[], note='нет цен одного из дней сделки', made=utc().isoformat(timespec='seconds'))); n += 1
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
        r, w = np.array(r, float), np.array(w, float); k = np.isfinite(r); hedge = move('IWM', 'oc' if m == 'lim' else m, a, b) if o['rule'] in IWM else 0.; sd = np.array([i[1] for i in it], float)
        x = float((w[k] * sd[k] * (r[k] - hedge)).sum() / w[k].sum()) if k.any() else None
        d.result(o['rule'], o['entry'], dict(x=None if x is None else round(x, 6), deals=int(k.sum()), lost=int((~k).sum()), items=[[i[0], i[1], None if not np.isfinite(v) else round(float(v), 5)] for i, v in zip(it, r)], hedge=round(float(hedge), 6), made=utc().isoformat(timespec='seconds'))); n += 1
    log(f'итогов записано: {n}'); return n


def missed(day):
    """каких записей за день нет: {правило: причина}. Причину кладёт сам упавший прогон (fail.json)"""
    import lists as L
    d = book(); p = STATE / 'missed.json'; Z = load(p, {}); why = load(STATE / 'fail.json', {})
    if str(day) < load(STATE / 'start.json', {}).get('diary', '9999'):
        return
    for moment, rules, entry in (('morning', L.MORNING, day), ('closing', L.CLOSING, day), ('evening', L.EVENING, cal.nxt(day))):
        e = d.r / str(entry) / f'empty-{moment}.json'; none = json.loads(e.read_bytes())['note'].split(': ')[1].split(', ') if e.exists() else []
        for k in rules:
            if k not in none and not (d.r / str(entry) / f'{k}.json').exists():
                Z.setdefault(f'{entry}|{k}', why.get(f'{day}|{moment}', 'прогон не состоялся'))
    dump(p, Z); lim = str(cal.shift(day, -63)); q = sum(k[:10] >= lim for k in Z); a = sum(1 for _, o in records(d) if o['entry'] >= lim and o['items']) + q; log(f'пропусков за квартал: {q} из {a}')
    if a > 40 and q > .1 * a:
        raise Alarm(f'дневник: пропусков {q} из {a} за квартал')


def check():
    """цепочка дневника цела? Нет — красная тревога, наружу ничего не уходит"""
    e = book().verify()
    if e:
        raise RuntimeError(f'цепочка дневника не сошлась: {e[:3]}')
    log('цепочка дневника цела')


def publish():
    """открытая копия: цепочка и отметки — сразу, записи и итоги — после выхода"""
    import publish as pb
    check(); d = book(); last = str(last_open()); Z = load(STATE / 'missed.json', {})

    def fill(p):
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
        write(p / 'missed.json', json.dumps(Z, ensure_ascii=False, indent=1) + '\n')
        write(p / 'README.md', '# Дневник вперёд\n\n`chain.jsonl` — цепочка: каждая строка содержит отпечаток записи (SHA-256) и отпечаток предыдущей строки. Рядом с записью — отметки времени DigiCert и FreeTSA (`openssl ts -reply -in файл.tsr -text`).\n\nСама запись (`<вход>/<правило>.json`) появляется после выхода из сделки: до этого виден только отпечаток. Проверка: `openssl ts -verify -data запись.json -in отметка.tsr -CAfile корневой.pem`.\n\n`missed.json` — пропуски и причины.\n')
    pb.push('ledger', fill, f'дневник на {now():%Y-%m-%d %H:%M} по Нью-Йорку')


def page(n=16):
    """строки дневника для страницы: последние записи без списков бумаг"""
    import publish as pb
    d = book(); R = [(p, o) for p, o in records(d) if o['items']]; st = stamped(d, R); Z = load(STATE / 'missed.json', {}); rows = []
    order = [r[0] for r in ru.R]
    for p, o in sorted(R, key=lambda z: (z[1]['entry'], -order.index(z[1]['rule'])), reverse=True)[:n]:
        t, v = st[p]; r = load(p.with_name(p.stem + '.result.json')); w = {'ok': 'до срока', 'late': 'с опозданием', 'unstamped': 'без отметки'}[v]
        rows.append(dict(name=NAME[o['rule']], entry=o['entry'], exit=o['exit'], stamp=(f'{t.astimezone(MSK):%d.%m %H:%M} МСК, ' if t else '') + w, x=None if not r or r['x'] is None else round(r['x'] * 100, 2), note='сделок не вышло' if r and r['x'] is None else None))
    return dict(rows=rows, count=dict(all=len(R), ok=sum(v == 'ok' for _, v in st.values()), late=sum(v != 'ok' for _, v in st.values()), missed=len(Z)), url=f'{pb.REPO_WEB}/tree/ledger')

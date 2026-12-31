"""Панель из резервной копии. В копии нет того, что не меняется (история цен, часовые бары по 22.12.2026), — это лежит вне сервера, и restore.sh кладёт его в restore-src/; столбцы таблиц собираются здесь.
restore.py [--offline]: разложить и собрать недостающее, свести дневник с опубликованным, проверить всё вместе. Код 0 — можно включать таймеры.
Копия снимается раз в сутки, поэтому дневник на GitHub новее её: цепочка берётся оттуда, вышедшие записи — тоже, а записи, чьи списки ещё не были открыты, пропали — так и отмечаем в цепочке."""
import gzip, hashlib, shutil, sys
from common import *
import ext as xt, journal, publish
from diary import Diary


SRC = STATE / 'restore-src'


def history():
    """неизменная часть — на место, по контрольным суммам; новые часовые бары — вслед за старыми"""
    S = dict(reversed(l.split()) for l in (CODE / 'ops/hist.sha256').read_text().split('\n') if l); bad = [n for n, h in S.items() if not (SRC / n).exists() or hashlib.sha256((SRC / n).read_bytes()).hexdigest() != h]
    if bad:
        raise Broken(f'неизменная часть данных не та: {bad}. Где взять — ops/README.md, «Восстановление»')
    (STORE / 'hist').mkdir(exist_ok=True); h = EXT / 'hour.csv.gz'; new = EXT / 'hour-new.csv'
    for n in S:
        to = h if n == h.name else STORE / 'hist' / n; to.unlink(missing_ok=True); shutil.copyfile(SRC / n, to)      # без прав источника: привезённые файлы бывают только для чтения, а hour.csv.gz дописывается
    if new.exists():
        with open(h, 'ab') as f:
            f.write(gzip.compress(new.read_bytes().split(b'\n', 1)[1], 6))
    shutil.rmtree(SRC); log('история цен и часовые бары на месте')


def tables():
    """столбцы рядом с таблицами: разовая работа, полтора гигабайта памяти"""
    for n in ('hour.csv.gz', 'earn.csv', 'ins.csv'):
        if not (EXT / (n.split('.')[0] + '.npz')).exists():
            xt.pack(EXT / n); log('собраны столбцы', n)


def diary():
    """продолжить опубликованную цепочку, а не свою"""
    p = publish.clone('ledger'); d = Diary(DIARY); mine = d.c.read_text() if d.c.exists() else ''; pub = (p / 'chain.jsonl').read_text() if (p / 'chain.jsonl').exists() else ''
    if mine.startswith(pub):
        log('дневник копии не старше опубликованного'); return []
    if not pub.startswith(mine):
        raise Broken('дневник копии разошёлся с опубликованным: одна цепочка не продолжает другую')
    write(d.c, pub); gone = []
    for r in d.lines():
        f, q = DIARY / r['f'], p / r['f']
        if not f.exists() and q.exists():
            f.parent.mkdir(exist_ok=True); shutil.copy(q, f)
        if r['k'] == 'intent':
            for t in q.parent.glob(q.stem + '.*.tsr'):
                if not (f.parent / t.name).exists() and f.exists():
                    shutil.copy(t, f.parent / t.name)
        gone += [r['f']] if not f.exists() and r['k'] != 'lost' else []
    d.lose(gone); [journal.because(g[:10], Path(g).stem, 'запись утрачена вместе с сервером') for g in gone]; log(f'из открытого дневника взято строк: {pub.count(chr(10)) - mine.count(chr(10))}, записей утрачено: {len(gone)}'); return gone


def together():
    """наблюдения не новее цен, календарь без дыр"""
    import csv
    from store import Store
    D = {str(x) for x in Store(STORE, groups=()).days}; late = sorted({r[0] for f in (OUT / 'obs').glob('*.csv') for r in list(csv.reader(open(f)))[1:]} - D)
    if late:
        raise Broken(f'наблюдения есть, а цен нет: {late[-5:]}')
    h = holes(); log(f'хранилище до {max(D)}' + (f', нет дней {[str(x) for x in h]}: последний доберёт первый же прогон, прежние соберёт mend' if h else ', дыр нет'))


def main(offline=False):
    history(); tables(); together()
    if not offline:
        diary()
    journal.check(True); log('ВОССТАНОВЛЕНО: можно включать таймеры')


if __name__ == '__main__':
    main('--offline' in sys.argv)

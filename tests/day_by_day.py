"""Каждый день по отдельности против полного прогона: дневник наблюдений обрезан, дальше ежедневный расчёт идёт по одному дню, как на сервере.
Наблюдения, сила и состояния в конце обязаны совпасть. Нужно настоящее хранилище и готовый полный прогон: day_by_day.py <хранилище> <полный out> <куда> [с какого дня]"""
import csv, json, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import build
from store import Store


def main(root, full, out, start='2026-11-19'):
    root, full, out = Path(root), Path(full), Path(out); shutil.rmtree(out, ignore_errors=True); (out / 'obs').mkdir(parents=True)
    for f in (full / 'obs').glob('*.csv'):
        R = list(csv.reader(open(f))); csv.writer(open(out / 'obs' / f.name, 'w')).writerows([R[0]] + [r for r in R[1:] if r[0] <= start])
    for d in [str(x) for x in Store(root, start, groups=()).days if str(x) > start]:
        rep = {}; P = build.main(root, out, daily=True, asof=d, report=rep); print(d, {k: v for k, v in rep.items() if v[1]} or 'прежние наблюдения не изменились', flush=True)
    Q = json.load(open(full / 'panel.json')); bad = []
    for a, b in zip(P['rules'], Q['rules']):
        if a['state'] != b['state'] or a['own'] != b['own'] or not a['dash'] and abs(a['s'] - b['s']) > 1 or abs((a['m3']['s'] or 0) - (b['m3']['s'] or 0)) > 1:
            bad.append((a['id'], a['s'], b['s'], a['state'], b['state']))
        for n in ('', '.money'):
            x, y = [{r[0]: [float(v) for v in r[1:]] for r in list(csv.reader(open(p / f"obs/{a['id']}{n}.csv")))[1:]} for p in (out, full)]
            miss = [d for d in y if d not in x]; diff = [d for d in y if d in x and max(abs(u - v) for u, v in zip(x[d], y[d]) if u == u and v == v) > 2e-5]
            if miss or diff or set(x) - set(y):
                bad.append((a['id'] + n, 'нет', miss[:5], 'иначе', diff[:5], 'лишние', sorted(set(x) - set(y))[:5]))
    print('разница силы, п.п.:', max(abs((a['s'] or 0) - (b['s'] or 0)) for a, b in zip(P['rules'], Q['rules'])), '; расхождения:', bad or 'нет'); return bad


if __name__ == '__main__':
    sys.exit(bool(main(*sys.argv[1:])))

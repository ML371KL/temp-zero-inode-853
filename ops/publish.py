"""Публикация. data — ветка с одним файлом latest.json (всё, что рисует страница) и копией наблюдений; ledger — дневник.
Обе ветки живут в отдельных клонах каталога состояния; коммит только при изменении, отправка с повтором."""
import csv, json, shutil, subprocess, time, urllib.request
from common import *

REMOTE = os.environ.get('S853_REMOTE', '')
RULE_INPUT = {'ibit': 'eve', 'news': 'cboe', 'ins': 'ins', 'weekend': 'cboe', 'gaps': 'cboe', 'vix': 'vx', 'cef': 'nav', 'traps': 'hour', 's1a': 'forms', 'report': 'earn', 'exdiv': 'divs'}   # правило → вход, без которого оно стоит; всем остальным хватает цен дня
LATE_DAYS = 5                                    # столько торговых дней без входа — пометка в строке
DEAD_DAYS = 20                                   # столько — «мало данных», каким бы ни было слово расчёта
WHY = {'forms': 'Новые заявки SEC не поступают: последние — за {}.'}
MONTH = 'января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split()


def git(*a, cwd=None, check=True):
    r = subprocess.run(['git', '-c', 'gc.autoDetach=false', '-c', 'user.name=strategy853', '-c', 'user.email=strategy853@tzi-853.invalid', *a], cwd=cwd, capture_output=True, text=True, timeout=120)      # зависшая связь с GitHub держала бы замок прогонов, и opens пропустил бы пик открытий
    if check and r.returncode:
        raise RuntimeError(f"git {a[0]}: {(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout.strip()


def clone(branch):
    """клон одной ветки; перед записью приводится к тому, что лежит на GitHub"""
    p = STATE / f'pub-{branch}'
    if not (p / '.git').exists():
        shutil.rmtree(p, ignore_errors=True); git('clone', '-q', '--single-branch', '--branch', branch, REMOTE, str(p))
    git('fetch', '-q', 'origin', branch, cwd=p); git('reset', '-q', '--hard', f'origin/{branch}', cwd=p); git('clean', '-qfd', cwd=p)
    return p


def push(branch, fill, message):
    """fill(папка) раскладывает файлы; три попытки отправки, каждая — с чистого клона"""
    for n in range(3):
        try:
            p = clone(branch); fill(p); git('add', '-A', cwd=p)
            if not git('status', '--porcelain', cwd=p):
                return False
            git('commit', '-q', '-m', message, cwd=p); git('push', '-q', 'origin', f'HEAD:{branch}', cwd=p); return True
        except Broken:                             # данные не сошлись — повторять нечего
            raise
        except subprocess.TimeoutExpired:          # прерванный git оставляет замок в своей папке: следующий прогон начнёт с чистого клона
            shutil.rmtree(STATE / f'pub-{branch}', ignore_errors=True); raise
        except RuntimeError as e:
            log(f'публикация {branch}, попытка {n + 1}: {e}')
            if n == 2:
                raise
            time.sleep(15 * (n + 1))


def ref840():
    """здоровье бота 840 — готовый блок его открытой панели; не ответила — прежнее значение не старше недели"""
    p = STATE / 'ref840.json'
    try:
        q = urllib.request.Request('https://ml371kl.github.io/temp-zero-inode-840/data/morning.json', headers={'User-Agent': 'tzi-853/1.0'})
        m = json.loads(urllib.request.urlopen(q, timeout=30).read())['health']; k = m['params']['mu0']
        o = dict(s=round(m['m'] / k * 100), lo=round((m['m'] - 1.28 * m['se']) / k * 100), hi=round((m['m'] + 1.28 * m['se']) / k * 100), word={'normal': 'норма', 'watch': 'наблюдение', 'alarm': 'тревога'}.get(m['status'], 'мало данных'), asof=m['asOf'])
        dump(p, o); return o
    except Exception as e:
        log('панель 840 не ответила:', repr(e)[:120]); o = load(p); return o if o and o['asof'] >= str(now().date() - dt.timedelta(7)) else None


def lateness(P):
    """каким правилам давно не приходит вход: {правило: последний день данных}, и у кого он не приходит DEAD_DAYS торговых дней. Одинаково для всех: нет цен дня — стоят все. Потерянный день, пока его собирают, — тоже: позже него новых наблюдений нет"""
    now_, late, dead = last_open(), {}, []; h = min((d for d in holes() if awaited(d)), default=None); top = min(P['asof'], str(cal.shift(h, -1))) if h else P['asof']
    for r in P['rules']:
        s = min(top, seen(RULE_INPUT.get(r['id'], '')) or top); n = len(cal.days(dt.date.fromisoformat(s), now_)) - 1
        if n >= LATE_DAYS:
            late[r['id']] = s
        if n >= DEAD_DAYS:
            dead.append(r['id'])
    return late, dead


def no_data(P, sig=None):
    """без новых данных уверенности быть не может: слово таких правил — «мало данных» с того дня, как прошло DEAD_DAYS торговых дней, а вместо силы — прочерк. Последние месяцы сами по себе (m3, m24) остаются: это то, что было"""
    from build import blank
    late, dead = lateness(P)
    for r in P['rules']:
        if r['id'] not in dead or r['state'] == 'мало':
            continue
        d = str(cal.shift(dt.date.fromisoformat(late[r['id']]), DEAD_DAYS)); P['changes'] = sorted([c for c in P['changes'] if c[1] != r['id'] or c[0] < d] + [[d, r['id'], r['name'], r['state'], 'мало', late[r['id']]]], reverse=True)
        if sig:
            g = sig[r['id']]; g['states'] = [x for x in g['states'] if x[0] < d] + [[d, 'мало']]; w = g['weekly']
            for f in ('s', 'lo', 'hi'):
                w[f] = [None if a >= d else b for a, b in zip(w['d'], w[f])]
        r.update(prev=r['state'], state='мало', since=d); blank(r)
    return late, dead


def closed(day, ahead=500):
    """будни, когда биржа закрыта: по ним страница сама считает, сколько торговых дней нет данных"""
    a = dt.date.fromisoformat(day); return [str(d) for d in (a + dt.timedelta(i) for i in range(ahead)) if d.weekday() < 5 and not cal.is_open(d)]


def build(out=None, diary=None, with_ref=True):
    """один JSON для страницы"""
    out = Path(out or OUT); P = load(out / 'panel.json')
    if not P:
        raise RuntimeError('нет panel.json — расчёта ещё не было')
    keep = ('weekly', 'months', 'last', 'trades', 'states', 'be')
    S = {r['id']: {k: v for k, v in load(out / f"sig/{r['id']}.json").items() if k in keep} for r in P['rules']}
    late, dead = no_data(P, S)
    for r in P['rules']:
        if r['dash']:                             # силы нет — вместо её графика есть сами наблюдения по кварталам
            S[r['id']]['quarters'] = load(out / f"sig/{r['id']}.json")['quarters']
    said = lambda d: f'{int(d[8:])} {MONTH[int(d[5:7]) - 1]} {d[:4]} года'; notes = {r: WHY[i].format(said(late[r])) for r, i in RULE_INPUT.items() if i in WHY and r in late}
    due = close_time(last_open()) + dt.timedelta(hours=5); fresh = P['asof'] >= str(last_open() if now() > due else cal.shift(last_open(), -1)); at = utc() if fresh else (close_time(dt.date.fromisoformat(P['asof'])) + dt.timedelta(hours=2.5)).astimezone(dt.timezone.utc)      # по этому времени сторож судит, жива ли панель: публикация старых данных её не оживляет
    o = dict(v=1, at=at.isoformat(timespec='seconds').replace('+00:00', 'Z'), panel=P, sig=S, ref=ref840() if with_ref else None, diary=diary or dict(rows=[], count={}), late=late, nodata=dead, notes=notes, stale=P['asof'] < str(cal.shift(last_open(), -1)), closed=closed(P['asof']))
    json.dumps(o, allow_nan=False)                # NaN страница не прочтёт
    return o


def data(diary=None):
    """страница: latest.json и копия наблюдений (она же резервная)"""
    o = build(diary=diary)

    def fill(p):
        dump(p / 'latest.json', o); shutil.rmtree(p / 'obs', ignore_errors=True); shutil.copytree(OUT / 'obs', p / 'obs')
        dump(p / 'check.json', load(STATE / 'etalon.json', {}))
        write(p / 'README.md', '# Данные панели «Сила стратегий»\n\n`latest.json` — то, что рисует страница. `obs/` — наблюдения каждого правила по дням, только дописывание. `check.json` — ежедневная сверка файла дня с рядами Yahoo по одной бумаге: когда файл записан и у какой доли бумаг открытие и закрытие совпали до 0,01 % (у закрытий обычно 94 %: у мелких бумаг котировка и ряд чуть расходятся); `open20`, `close20` — ближе 0,2 %; открытия — только NASDAQ, бумаги — с оборотом от $300 тыс., `opens` — откуда взяты открытия дня.\n')
    push('data', fill, f"данные за {o['panel']['asof']}")
    return o


if __name__ == '__main__':
    o = data(); log('опубликовано', o['at'], 'данные за', o['panel']['asof'])

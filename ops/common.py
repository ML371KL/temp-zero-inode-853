"""Общее для всех шагов: пути, время Нью-Йорка, запись файлов целиком, журнал, память о последних удачах входов."""
import json, os, sys, tempfile, datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo

CODE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE / 'engine'))
import cal  # noqa: E402  (календарь биржи из движка)

STATE = Path(os.environ.get('S853_STATE', '/var/lib/strategy853'))
STORE, OUT, SNAP, DIARY = STATE / 'store', STATE / 'out', STATE / 'snap', STATE / 'diary'
EXT = STORE / 'ext'
NY, MSK = ZoneInfo('America/New_York'), ZoneInfo('Europe/Moscow')
REPO_WEB = 'https://github.com/ML371KL/temp-zero-inode-853'
PAGE = 'https://tzi-853.pages.dev/'


def now():
    """сейчас по Нью-Йорку; S853_NOW подменяет часы на стенде"""
    t = os.environ.get('S853_NOW')
    return dt.datetime.fromisoformat(t).replace(tzinfo=NY) if t else dt.datetime.now(NY)


def utc():
    return dt.datetime.now(dt.timezone.utc)


def log(*a):
    print(*a, flush=True)


def close_time(d):
    """закрытие биржи в этот день, часы Нью-Йорка"""
    return dt.datetime.combine(d, dt.time(13 if cal.half(d) else 16), NY)


def day_of(ts):
    """торговый день котировки по её времени (секунды UTC)"""
    return dt.datetime.fromtimestamp(ts, NY).date()


def last_open(t=None):
    """последний торговый день, чьё закрытие уже прошло"""
    t = t or now()
    d = t.date()
    return d if cal.is_open(d) and t >= close_time(d) else cal.shift(d, -1)


def write(p, text):
    """файл появляется целиком или не появляется"""
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    fd, t = tempfile.mkstemp(dir=p.parent, prefix='.' + p.name)
    with os.fdopen(fd, 'wb') as f:
        f.write(text if isinstance(text, bytes) else text.encode()); f.flush(); os.fsync(f.fileno())
    os.chmod(t, 0o640); os.replace(t, p)


def sweep():
    """обрывки прошлого сбоя: черновики файла дня и недописанные входы. Зовётся до первого чтения хранилища"""
    for p in [*STORE.glob('*.tmp.npz'), *STORE.glob('live/*.tmp.npz'), *STORE.glob('ext/.*'), *STATE.glob('nav-*.npz')]:
        p.unlink(); log('убран обрывок', p.name)


def dump(p, o):
    write(p, json.dumps(o, ensure_ascii=False, separators=(',', ':')))


def load(p, default=None):
    p = Path(p)
    return json.loads(p.read_text()) if p.exists() else default


class Alarm(RuntimeError):
    """прогон выполнен, но нужен человек: код выхода 8, мост тревог назовёт причину"""


class Broken(RuntimeError):
    """данные не сошлись сами с собой: красная тревога, код выхода 1"""


DAYS = ('понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота', 'воскресенье')


def daily(text):
    """тревога, которая обязана повторяться каждый день, пока беда не прошла: канал поломок глушит повтор той же причины, а числа в ней не различает — поэтому день недели словом"""
    return f'{text} ({DAYS[now().weekday()]})'


def holes(n=20):
    """торговые дни без файла за последние n: то, что панель потеряла и может собрать заново"""
    from store import Store
    D = {str(x) for x in Store(STORE, groups=()).days}; end = last_open(); return [d for d in cal.days(cal.shift(end, -n), end) if str(d) not in D and str(d) > min(D)]


WAIT = 10                                        # столько торговых дней собираем неполный день и ничего не пишем позже него; дальше считаем с пропуском


def awaited(day):
    """неполный день ещё собирают"""
    return day >= cal.shift(last_open(), -WAIT)


WARN = []                                        # мелкие отказы прогона: он идёт дальше, а в конце выходит с кодом 8


def warn(text):
    log('!!', text); WARN.append(text)


def seen(name, day=None):
    """память о последнем дне, до которого вход полон: без day — прочитать"""
    p = STATE / 'inputs.json'; z = load(p, {})
    if day is None:
        return z.get(name)
    if str(day) > z.get(name, ''):
        z[name] = str(day); dump(p, z)
    return z[name]


def sure(day=None, how=None):
    """дни, чьи открытия подтверждены: {день: откуда}; day и how — подтвердить ещё один. Дня здесь нет — в его файле дневные открытия Yahoo, у NASDAQ часть их неверна"""
    p = STATE / 'opens.json'; z = load(p, {})
    if day:
        z[str(day)] = how; dump(p, dict(sorted(z.items())))
    return z


def unsure(n=20):
    """записанные дни с неподтверждёнными открытиями, не старше n торговых: их наблюдения и итоги сделок ждут"""
    z = sure(); lim = str(cal.shift(last_open(), -n)); return [dt.date.fromisoformat(p.stem) for p in sorted((STORE / 'live').glob('????-??-??.npz')) if p.stem >= lim and p.stem not in z]


def done(day, step, mark=False):
    """сделан ли шаг за день day; mark — отметить. Для шагов, которые повторять нельзя"""
    p = STATE / 'steps.json'; z = load(p, {}); L = z.setdefault(str(day), [])
    if mark and step not in L:
        L.append(step); dump(p, dict(sorted(z.items())[-40:]))
    return step in L


# ---------- разовые закрытия биржи: траур, ураган. Календарь движка входит в отпечаток правил, поэтому новые даты живут здесь и добавляются при запуске
def closures(day=None):
    """day — запомнить ещё одно закрытие (его нашла сборка потерянных дней)"""
    p = STATE / 'closures.json'; L = load(p, [])
    if day and str(day) not in L:
        L.append(str(day)); dump(p, sorted(L))
    cal.EXTRA |= {dt.date.fromisoformat(d) for d in L + load(CODE / 'ops/closures.json', [])}


closures()

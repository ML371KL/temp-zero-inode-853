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
        f.write(text if isinstance(text, bytes) else text.encode())
    os.chmod(t, 0o640); os.replace(t, p)


def dump(p, o):
    write(p, json.dumps(o, ensure_ascii=False, separators=(',', ':')))


def load(p, default=None):
    p = Path(p)
    return json.loads(p.read_text()) if p.exists() else default


class Alarm(RuntimeError):
    """прогон выполнен, но нужен человек: код выхода 8, мост тревог назовёт причину"""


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

#!/usr/bin/env python3
"""Окно тишины. Бот 840 на этой же машине подаёт заявки у открытия и у закрытия биржи: с 08:00 до 10:00 и полчаса до и после закрытия (обычный день — 16:00, короткий — 13:00) ничего не ставим.
Код 3 и причина — окно; код 0 — можно. S853_NOW подменяет часы на стенде."""
import datetime as dt, os, sys
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine')); sys.dont_write_bytecode = True
import cal  # noqa: E402


def quiet(t):
    """причина не ставить в момент t (Нью-Йорк) или None"""
    if not cal.is_open(t.date()):
        return None
    c = 13 if cal.half(t.date()) else 16; m = t.hour * 60 + t.minute
    for a, b in ((480, 600), (c * 60 - 30, c * 60 + 30)):
        if a <= m < b:
            return f'{t:%H:%M} по Нью-Йорку — окно тишины до {b // 60}:{b % 60:02d}' + (', день короткий' if c == 13 else '')


if __name__ == '__main__':
    n = os.environ.get('S853_NOW'); w = quiet(dt.datetime.fromisoformat(n) if n else dt.datetime.now(ZoneInfo('America/New_York')))
    if w:
        print(w)
    sys.exit(3 if w else 0)

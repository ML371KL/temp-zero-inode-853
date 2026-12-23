#!/usr/bin/env python3
"""Отправка писем из outbox/ ботом панелей. Запускается отдельно от расчёта с правами root: ключ бота берётся из файла настроек панели 842 и никуда не копируется.
Печатает только имена файлов. Письмо удаляется после подтверждения Telegram; что осталось лежать, назовёт тревогой следующий прогон (run.py)."""
import json, re, sys, urllib.parse, urllib.request
from pathlib import Path

BOX, CONF = Path('/var/lib/strategy853/outbox'), Path('/usr/local/etc/moex-radar/env')


def main():
    F = sorted(BOX.glob('*.json')) if BOX.is_dir() else []
    if not F:
        return 0
    c = dict(re.findall(r'^(TELEGRAM_BOT_TOKEN|TELEGRAM_CHAT_ID)=["\']?([^"\'\n]+)["\']?$', CONF.read_text(), re.M)); bad = 0
    for f in F:
        if f.is_symlink() or f.stat().st_size > 20000:
            continue
        try:
            q = urllib.parse.urlencode(dict(chat_id=c['TELEGRAM_CHAT_ID'], text=json.loads(f.read_text())['text'], parse_mode='HTML', disable_web_page_preview='true')).encode()
            ok = json.loads(urllib.request.urlopen(f"https://api.telegram.org/bot{c['TELEGRAM_BOT_TOKEN']}/sendMessage", data=q, timeout=30).read()).get('ok')
        except Exception as e:                    # в тексте ошибки адрес с ключом — его не печатаем
            ok = False; print('не ушло:', f.name, type(e).__name__)
        if ok:
            f.unlink(); print('отправлено:', f.name)
        bad += not ok
    return int(bool(bad))


if __name__ == '__main__':
    sys.exit(main())

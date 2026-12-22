"""Сообщения владельцу: только смена состояния, раз в неделю. Прогон кладёт письма в outbox/, отправляет их send.py (у расчёта ключа бота нет)."""
import html, json
from common import *

LOUD = ('слабеет', 'не виден', 'вернулся')
MEAN = {'не виден': 'вероятнее, что эффекта больше нет. Денег не ставить; следим, не вернётся ли.', 'слабеет': 'эффект, скорее всего, меньше половины обычного. Размер не увеличивать, следить.', 'вернулся': 'эффект снова виден. Это повод проверить издержки, а не сразу ставить деньги.', 'жив': 'эффект снова в обычных пределах.'}
RARE = ((6, 20, 20), (4.3, 25, 25), (3, 25, 33), (2.2, 33, 33), (1.77, 33, 50))       # сведений в год → раз в сколько лет ошибается «не виден» и «вернулся» (DESIGN, 3.3)
word = lambda s: 'мало данных' if s == 'мало' else s
num = lambda v: str(v).replace('-', '−')


def text(r, was, t):
    y = next((z for z in RARE if r['info'] >= z[0]), None); f = y and {'не виден': y[1], 'вернулся': y[2]}.get(r['state'])
    return (f"🔔 <b>Сила стратегий · {html.escape(r['name'])}: {word(r['state'])}</b>\nБыло: {word(was)}. Осталось {num(r['s'])}% обычной силы (от {num(r['lo'])} до {num(r['hi'])}).\n<b>Что это значит:</b> {MEAN[r['state']]}\n"
            + (f'Ошибка такого сообщения — примерно раз в {f} {"года" if f % 10 in (2, 3, 4) and f not in (12, 13, 14) else "лет"} на правило.\n' if f else '') + f'\n<a href="{PAGE}#r-{r["id"]}">Открыть панель</a> · {t.astimezone(MSK):%d.%m, %H:%M} МСК')


def changes(P, first=False):
    """сравнить слова с прошлой неделей и положить письма. Повторный прогон молчит: ключ письма уже есть"""
    p = STATE / 'said.json'; Z = load(p, dict(state={}, last={}, sent=[])); n = 0
    for r in P['rules']:
        k, s = r['id'], r['state']; was = Z['state'].get(k)
        if was is None or first:
            Z['state'][k] = s; Z['last'][k] = s if s != 'мало' else Z['last'].get(k); continue
        if s != was:
            key = f"853|{k}|{P['asof']}|{s}"
            if (s in LOUD or s == 'жив' and Z['last'].get(k) in LOUD) and key not in Z['sent']:
                dump(STATE / f"outbox/{P['asof']}-{k}.json", dict(key=key, text=text(r, was, utc()))); Z['sent'] = Z['sent'][-400:] + [key]; n += 1
            Z['state'][k] = s
            if s != 'мало':
                Z['last'][k] = s
    dump(p, Z); log(f'писем о смене состояния: {n}'); return n

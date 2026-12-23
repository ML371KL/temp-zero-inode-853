"""Сообщения владельцу: только смена состояния, раз в неделю. Прогон кладёт письма в outbox/, отправляет их send.py (у расчёта ключа бота нет)."""
import html, json
from common import *

ALIVE = ('жив', 'слабеет', 'вернулся')
LOUD = ('под вопросом', 'слабеет', 'не виден', 'вернулся')
MEAN = {'под вопросом': 'данных хватает, а уверенности, что эффект жив, больше нет — третью неделю подряд. Новых денег не ставить, ждать следующего слова.', 'не виден': 'вероятнее, что эффекта больше нет. Денег не ставить; следим, не вернётся ли.', 'слабеет': 'эффект, скорее всего, меньше половины обычного. Размер не увеличивать, следить.', 'вернулся': 'эффект снова виден. Это повод проверить издержки, а не сразу ставить деньги.', 'жив': 'эффект снова в обычных пределах.'}
# раз в сколько лет ошибается «не виден» (эффект на месте) и «вернулся» (эффекта нет): симуляция на настоящем шуме каждого правила, v11/lab/e04; у соседей с двумя ключами — release/work-peers-simple/scripts/s05_machine.py
ERR = dict(peers=(20, 30), ins=(20, 15), adr=(10, 7), report=(50, 50), cef=(10, 4), turn=(50, 15), traps=(25, 40), weekend=(20, 8), ssr=(50, 30), s1a=(20, 40), hot_n=(8, 4), ibit=(40, 20), hot_s=(20, 30))
ASK = 'Таких сообщений — около одного в год на все правила. В трети случаев эффект на месте, в остальных он ослаб больше чем вдвое или пропал. До «не виден», если дойдёт, обычно ещё 3–4 месяца.'
word = lambda s: 'мало данных' if s == 'мало' else s
num = lambda v: str(v).replace('-', '−')
usd = lambda v: ('−' if v < 0 else '+') + '$' + f'{abs(v) / 1000:.1f}'.replace('.', ',') + ' тыс.'


def text(r, was, t):
    s = r['state']; f = {'не виден': 0, 'вернулся': 1}.get(s); y = ERR.get(r['id'], (None, None))[f] if f is not None else None; m = r.get('m3') or {}
    alone = (f"Последние три месяца сами по себе: {num(m['s'])}% (от {num(m['lo'])} до {num(m['hi'])})" + (f", книга {usd(m['usd'])}" if m.get('usd') is not None else '')).rstrip('.') + '.\n' if m.get('n', 0) >= 5 and m.get('s') is not None else ''
    own = r.get('own'); alone = (f"У самих сделок правила осталось {num(own['s'])}% (от {num(own['lo'])} до {num(own['hi'])}): слово — по худшему из двух.\n" if own else '') + alone      # сила меряется по широкому срезу, а торгуют другие бумаги
    return (f"🔔 <b>Сила стратегий · {html.escape(r['name'])}: {word(s)}</b>\nБыло: {word(was)}. Осталось {num(r['s'])}% обычной силы (от {num(r['lo'])} до {num(r['hi'])}).\n{alone}<b>Что это значит:</b> {MEAN[s]}\n"
            + (ASK + '\n' if s == 'под вопросом' else f'Ошибка такого сообщения — примерно раз в {y} {"года" if y % 10 in (2, 3, 4) and y not in (12, 13, 14) else "лет"} на это правило.\n' if y else '') + f'\n<a href="{PAGE}#r-{r["id"]}">Открыть панель</a> · {t.astimezone(MSK):%d.%m, %H:%M} МСК')


def changes(P, first=False):
    """сравнить слова с прошлой неделей и положить письма. last — последнее слово, о котором владелец знает: о нём второй раз не пишем. Повторный прогон молчит: ключ письма уже есть"""
    p = STATE / 'said.json'; Z = load(p, dict(state={}, last={}, sent=[])); n = 0
    for r in P['rules']:
        k, s = r['id'], r['state']; was = Z['state'].get(k)
        if was is None or first:
            Z['state'][k] = s; Z['last'][k] = s if s not in ('мало', 'под вопросом') else Z['last'].get(k); continue
        if s != was:
            said = Z['last'].get(k); key = f"853|{k}|{P['asof']}|{s}"; loud = s != said and (s in ('слабеет', 'не виден', 'вернулся') or s == 'под вопросом' and was in ALIVE or s == 'жив' and said in LOUD)
            if loud and key not in Z['sent']:
                dump(STATE / f"outbox/{P['asof']}-{k}.json", dict(key=key, text=text(r, was, utc()))); Z['sent'] = Z['sent'][-400:] + [key]; n += 1
            Z['state'][k] = s
            if loud or s == 'жив':
                Z['last'][k] = s
    dump(p, Z); log(f'писем о смене состояния: {n}'); return n

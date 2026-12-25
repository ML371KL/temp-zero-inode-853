/* Страница «Сила стратегий»: читает /api/data и рисует. Чисел и слов о деньгах сама не считает: только положение на шкале и счётчики состояний. */
'use strict';
const $ = s => document.querySelector(s);
const MO = 'янв фев мар апр мая июн июл авг сен окт ноя дек'.split(' ');
const CLS = { 'жив': 'ok', 'под вопросом': 'weak', 'слабеет': 'weak', 'не виден': 'dead', 'вернулся': 'back', 'мало': 'low' };
const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
const GEN = ['', 'одного', 'двух', 'трёх', 'четырёх', 'пяти', 'шести', 'семи'];
const NUM = ['ни один', 'один', 'два', 'три', 'четыре', 'пять', 'шесть', 'семь'];
const LO = -25, HI = 175;

/* «По … данных мало» — у лучших нужен дательный падеж */
const DAT = { peers: 'Соседям', ins: 'Инсайдерам, второй книге', adr: 'Ночи иностранных акций', report: 'Утру после отчёта', cef: 'Дешёвым фондам против дорогих', turn: 'Стыку месяцев', rebal: 'Перебалансировке' };
const SEARCH = 'Опора короткая и найдена после большого перебора, поэтому 100 % скорее завышены.';
/* Пояснения в карточке. Фраза, которая держится на числе, исчезает вместе с ним */
const NOTE = {
  peers: r => ['Сила — по всем отставшим соседям, около 70 бумаг в день: так общую пропажу видно вдвое раньше. Торгует правило другими бумагами: до десяти в день по $5 тыс., под них нужно $50 тыс.' + (r.own ? ` Сами эти сделки — ${min(r.own.s)} % обычного (от ${min(r.own.lo)} до ${min(r.own.hi)}). Слово ставится по худшему из двух; пропади эффект только у них, «не виден» появится года через полтора-два.` : ''),
    'Доход посчитан при отборе по цене открытия. Утром её ещё нет, и список немного другой: на истории это стоило $2,8 ± 5,8 тыс. в год, разница не доказана.' + match()],
  adr: r => (r.usd[0] <= 0 && r.usd[0] != null ? 'При таком отборе сейчас не зарабатывает. ' : '') + 'Бумаги отобраны по ценам 15:40 — так можно торговать на самом деле. Если вместо этого поставить заявку LOC с порогом цены закрытия, по расчёту 2024–2026 годов доход почти как при отборе по закрытию — примерно на $6 тыс. в год больше. Заявкой это ещё не проверено.',
  cef: () => 'Посчитано по фондам, которые живы сегодня. С ушедшими обычный ход был бы примерно на 7 % меньше.',
  s1a: r => r.usd12 < 0 ? 'За год вышел минус: издержки последнего года выше обычных в полтора раза, и были очень крупные убытки.' : '',
  hot_s: r => r.state === 'не виден' && r.usd12 > 0 ? 'Сила и деньги расходятся. Слово ставится по широкому срезу: там преимущества перед средней горячей бумагой не осталось. Но сами сделки правила живы: по отдельной проверке на 22 декабря 2026 года — 98 % обычного (от 52 до 138), и сведений за год они дают столько же, сколько срез. «Не виден» здесь — о срезе, а не приговор сделкам.' : '',
  news: r => r.usd12 < 0 ? 'За год вышел минус, но ночей мало, и разброс во много раз больше эффекта. Отличить невезение от пропажи пока нельзя.' : '',
  ibit: r => 'Осеннюю проверку не прошёл' + (r.m3 && r.m3.n >= 5 ? `; последние три месяца сами по себе — ${min(r.m3.s)} % обычного` : '') + '. ' + SEARCH,
  traps: r => (r.cost_src === 'замер' ? 'Исполнение проверено на заявках близкого правила: глубину там выбирала модель, поэтому у этого числа могут выйти другими. ' : 'Неизвестно, достанутся ли нам удачные сделки: заявки ещё не измерены. ') + SEARCH,
};
const CONFLICT = 'За год деньги вышли не такими, как обещает сила: сделок мало, и разброс больше самого эффекта.';
/* утренние записи «Соседей» против списка по самим ценам открытия; меньше двадцати дней — не о чем говорить */
const match = () => { const m = D && D.match; return m && m.days >= 20 && m.morning ? ` За ${m.days} ${pl(m.days, 'день', 'дня', 'дней')} дневника из ${m.morning} ${pl(m.morning, 'бумаги утренних записей', 'бумаг утренних записей', 'бумаг утренних записей')} по открытию подтвердились ${m.common} — ${Math.round(m.common / m.morning * 100)} %.` : ''; };
const DOUBT = 'Данных хватает, но уверенности, что эффект жив, нет';

let P, X, D;                                                              // панель, все данные, дневник
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const min = s => String(s).replace('-', '−');
const d = (s, y) => { const [a, b, c] = s.split('-'); return +c + ' ' + MO[b - 1] + (y || a !== P.asof.slice(0, 4) && y !== 0 ? ' ' + a : ''); };
const since = s => /^\d{4}-\d\d-\d\d$/.test(s || '') ? ' — последние за ' + d(s) : '';      // почему слово сменилось без новых сделок
const stn = s => s === 'мало' ? 'мало данных' : s;
const x = v => (Math.max(LO, Math.min(HI, v)) - LO) / (HI - LO) * 100;
const usd = v => v == null ? '—' : (v < 0 ? '−\u2060' : '') + '$' + (Math.abs(v) >= 1000 ? (Math.abs(v) / 1000).toFixed(1).replace('.', ',').replace(',0', '') + '\u00a0тыс.' : Math.abs(v));
const c = v => v == null ? '—' : min((Math.abs(v) < 100 ? Math.round(v * 10) / 10 || 0 : Math.round(v)).toLocaleString('ru'));       // «|| 0» — чтобы не было «−0»
const pl = (n, a, b, e) => n % 10 === 1 && n % 100 !== 11 ? a : n % 10 > 1 && n % 10 < 5 && (n % 100 < 10 || n % 100 > 20) ? b : e;
/* «22 цента», «706 центов», «9,3 цента» */
const cents = v => { const n = +c(Math.abs(v)).replace(/\s/g, '').replace(',', '.'); return n % 1 ? 'цента' : pl(n, 'цент', 'цента', 'центов'); };
const obs = n => `${n} ${pl(n, 'наблюдение', 'наблюдения', 'наблюдений')}`;
const by = g => P.rules.filter(r => r.grp === g);
const nm = a => { const z = a.map(r => '«' + esc(r.name) + '»'); return z.length > 1 ? z.slice(0, -1).join(', ') + ' и ' + z[z.length - 1] : z[0] || ''; };
/* слово о деньгах приходит из расчёта. Вне лучших оно честно говорит, что издержки пока посчитаны, а не измерены; у прочерка слова нет */
const money = r => !r.money ? '' : (r.be != null && r.grp !== 'best' && r.cost_src !== 'замер' ? 'по расчёту ' : '') + r.money;
/* срок по группе: наименьшая и наибольшая середина, [3, 11] */
const span = (a, k) => { const E = a.map(r => r[k] && r[k][0]).filter(Boolean); return E.length ? [Math.min(...E), Math.max(...E)] : null; };
const dash = q => q[0] === q[1] ? `${q[0]}` : `${q[0]}–${q[1]}`;

const live = r => r.state === 'жив' || r.state === 'вернулся';

/* сколько торговых дней уже закрылось после последнего дня данных. Считает страница: вставшая панель сама о себе не скажет */
const STAND = 3;                                                          // столько — и это главное сообщение экрана
function gap(t = new Date()) {
  const z = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', hourCycle: 'h23' }).formatToParts(t).map(q => [q.type, q.value]));
  const today = `${z.year}-${z.month}-${z.day}`, off = X.closed || [], q = new Date(P.asof + 'T12:00:00Z');
  for (let n = 0; ;) {
    q.setUTCDate(q.getUTCDate() + 1);
    const s = q.toISOString().slice(0, 10);
    if (s > today || s === today && +z.hour < 20) return n;                // к 20:00 по Нью-Йорку день уже должен быть на странице
    if (q.getUTCDay() % 6 && !off.includes(s)) n++;
  }
}

function hero() {
  const B = by('best'), N = B.length, n = gap(), show = (c, kick, small, big, em, h1, p) => {
    $('#hero').innerHTML = `<div class="kick ${c}">${kick}</div><div class="big"><small>${small}</small>${big}${em ? `<em>${em}</em>` : ''}</div><div><h1>${h1}</h1><p>${p}</p></div>`;
  };
  if (n >= STAND) return show('w', 'Панель стоит', 'Новых данных нет уже', n, `${pl(n, 'торговый день', 'торговых дня', 'торговых дней')}, последние — за ${d(P.asof)}`,
    `Судить не по чему: данных нет с ${d(P.asof).replace(/ /g, '\u00a0')}`, 'Слова и числа ниже — последние известные. Пропал сигнал или вернулся, сейчас не увидеть.');
  const alive = B.filter(live), pay = alive.filter(r => r.money === 'окупается'), sure = pay.filter(r => r.cost_src === 'замер').length, est = pay.length - sure, all = alive.length, is = w => B.filter(r => r.state === w), one = a => a.length === 1;
  const bad = is('не виден'), ask = is('под вопросом'), wk = is('слабеет'), lw = is('мало'), few = lw.length > 1, first = span(alive, 'eta_ask');
  const count = alive.length === N ? `Все ${NUM[N] || N} сигналов живы` : `${cap(NUM[alive.length] || alive.length)} из ${GEN[N] || N} сигналов ${one(alive) ? 'жив' : 'живы'}`;
  /* «Уверенно» — только там, где издержки измерены; у прочих окупаемость пока посчитана */
  const gain = !pay.length ? ', но денег уверенно не даёт ни один' : sure === all ? ` и уверенно ${one(alive) ? 'окупается' : 'окупаются'}`
    : !est ? `, но деньги уверенно ${sure === 1 ? 'даёт' : 'дают'} только ${NUM[sure] || sure}` : !sure ? `; издержки покрыты${all === 1 ? '' : ` у ${est === all ? 'всех' : GEN[est] || est}`}, пока по расчёту`
      : `; деньги уверенно ${sure === 1 ? 'даёт' : 'дают'} ${NUM[sure] || sure}, ещё ${NUM[est] || est} — пока по расчёту`;
  const h1 = bad.length ? (bad.length === N ? 'Все главные сигналы пропали' : one(bad) ? 'Один из главных сигналов пропал' : 'Часть главных сигналов пропала')
    : ask.length ? (one(ask) ? 'Есть сигнал под вопросом' : 'Есть сигналы под вопросом')
      : wk.length ? (one(wk) ? 'Есть сигнал, который слабеет' : 'Есть сигналы, которые слабеют')
        : !alive.length ? 'Судить не по чему: данных мало по всем'
          : few ? `${count}, по остальным данных мало`
            : count + gain;
  /* не больше трёх коротких фраз; про остальные группы — у самих групп */
  const p = [bad.length ? '«Не виден» — вероятнее, что эффекта больше нет: денег не ставить.' : ask.length ? DOUBT + ': новых денег не ставить, ждать следующего слова.'
    : first ? `Исчезни эффект сегодня, первое сомнение появилось бы через ${dash(first)} ${pl(first[1], 'месяц', 'месяца', 'месяцев')}, а в половине случаев — ещё позже.` : '',
  'Эту группу собрали уже после осенней проверки, поэтому осень её не подтверждает.',
  one(lw) ? (DAT[lw[0].id] ? `По «${DAT[lw[0].id]}» данных мало.` : `${nm(lw)}: данных мало.`) : few && (bad.length || ask.length || wk.length) ? `Данных мало: ${nm(lw)}.` : ''];
  const say = (a, x, y) => a.length ? (one(a) ? x : y) + ': ' + nm(a) : '', kick = [say(bad, 'Пропал', 'Пропали'), say(ask, 'Под вопросом', 'Под вопросом'), say(wk, 'Слабеет', 'Слабеют')].filter(Boolean).join(' · ');
  show(bad.length ? 'b' : kick || few ? 'w' : '', kick || (lw.length === N ? 'Новых выводов нет' : few ? 'Данных мало: ' + nm(lw) : 'Пропажи пока не видно'),
    'Лучшие сигналы, которые живы', `${alive.length} из ${N}`, all ? (est && !sure ? `издержки покрыты у ${est} из ${all}, пока по расчёту` : `издержки уверенно покрыты у ${sure} из ${all}` + (est ? `, ещё у ${est} — по расчёту` : '')) : '', h1, p.filter(Boolean).join(' '));
}
/* одна фраза о провалившихся осенью — у их группы */
function rest() {
  const G = by('gone'), on = G.filter(live), off = G.filter(r => r.state === 'не виден'), one = a => a.length === 1;
  $('#gs').textContent = 'Осенью 2026 года эти правила не оправдали ожиданий; следим, не вернутся ли. ' + cap([off.length ? `${one(off) ? 'не виден' : 'не видны'} ${nm(off)}` : '', on.length ? `${nm(on)} ${one(on) ? 'жив, но осеннюю проверку не прошёл' : 'живы, но осеннюю проверку не прошли'}` : ''].filter(Boolean).join('; ') || 'уверенных слов пока нет') + '.';
}

const AXIS = `<div class="axis" aria-hidden="true"><span></span><i>${[[0, 'нет'], [50, 'половина'], [100, 'как обычно'], [150, '×1,5']].map(([v, t]) => `<span style="left:${(v - LO) / (HI - LO) * 100}%">${t}</span>`).join('')}</i><span style="text-align:right">сила</span><span></span></div>`;
function row(r) {
  const late = X.late && X.late[r.id], no = r.s == null, w = money(r);
  return `<div class="row ${CLS[r.state] || 'low'}" id="r-${r.id}"><button type="button" aria-expanded="false" data-id="${r.id}"><span class="nm">${esc(r.name)}${late ? `<small>новых данных нет с ${d(late)}</small>` : ''}</span>`
    + `<span class="bar" role="img" aria-label="${no ? 'Силы нет: данных мало' : `Сила ${r.s} %, с вероятностью 80 % от ${r.lo} до ${r.hi}${r.be != null ? `; окупается выше ${r.be}` : ''}`}"><u></u><s class="z" style="left:${x(0)}%"></s><s class="h" style="left:${x(100)}%"></s>`
    + (no ? '' : `<span class="bd" style="left:${x(r.lo)}%;width:${x(r.hi) - x(r.lo)}%"></span>${r.be != null ? `<s class="be" style="left:${x(r.be)}%"></s>` : ''}<span class="pt" style="left:${x(r.s)}%"></span>`)
    + `</span><span class="pc">${no ? '—' : min(r.s) + ' %'}</span><span class="st"${r.state === 'под вопросом' ? ` title="${DOUBT}"` : ''}>${stn(r.state)}${w ? `<small>${w}</small>` : ''}</span></button></div>`;
}

/* одна пометка под шкалой лучших: у кого издержки ещё посчитаны, а не измерены */
function calc() {
  const B = by('best'), m = B.filter(r => r.cost_src === 'замер'), n = B.filter(r => r.cost_src !== 'замер');
  return !n.length ? '' : `<span>издержки пока по расчёту${m.length < n.length ? (m.length ? ', кроме: ' + nm(m) : '') : ': ' + nm(n) + '; у остальных — замер'}</span>`;
}

function facts() {
  const B = by('best'), ch = P.changes[0], nx = P.rules.filter(r => r.grp === 'best' && r.next[0] && !/кажд/.test(r.next[2])).sort((a, b) => a.next[0] < b.next[0] ? -1 : 1)[0];
  const A = span(B, 'eta_ask'), E = span(B, 'eta_gone'), R = X.ref;
  $('#facts').innerHTML = `<div><small>Последняя перемена</small><b>${ch ? d(ch[0], 0) : '—'}</b><span>${ch ? esc(ch[2]) + ': ' + stn(ch[3]) + ' → ' + stn(ch[4]) + since(ch[5]) : 'за четыре месяца перемен не было'}</span></div>`
    + (nx ? `<div><small>Ближайшее окно</small><b>${d(nx.next[0], 0)} — ${d(nx.next[1], 0)}</b><span>${esc(nx.name)}: ${esc(nx.next[2])}</span></div>` : '<div><small>Ближайшее окно</small><b>—</b><span></span></div>')
    + `<div><small>Если пропадёт, первое сомнение</small><b>${A ? `Через ${dash(A)} мес.` : 'Срок не посчитан'}</b><span>${E ? `«Не виден» — через ${dash(E)} мес. ` : ''}Это середина случаев, в половине — дольше. Быстрее нельзя: дневной шум больше самого эффекта</span></div>`
    + (R ? `<div><small>Для сравнения — бот 840</small><b>${min(R.s)} % обычного</b><span>разброс ${min(R.lo)}–${R.hi} %, «${esc(R.word)}» по его панели</span></div>` : '<div><small>Для сравнения — бот 840</small><b>—</b><span>его панель сейчас не ответила</span></div>');
}

function diary() {
  const R = D.rows || [];
  $('#dy').innerHTML = '<tr><th scope="col">Правило</th><th scope="col">Вход</th><th scope="col">Выход</th><th scope="col">Записано</th><th scope="col">Итог</th></tr>' + (R.map(q => `<tr><td>${esc(q.name)}${q.version ? `<small>по версии ${esc(q.version)}</small>` : ''}</td><td>${d(q.entry)}</td><td>${q.exit ? d(q.exit) : '—'}</td><td>${esc(q.stamp)}</td>${q.x == null ? `<td>${esc(q.note || 'ждём выхода')}</td>` : `<td class="${q.x >= 0 ? 'p' : 'm'}">${pct(q.x)}</td>`}</tr>`).join('') || '<tr><td colspan="5">Записей пока нет</td></tr>');
  const n = D.count || {};
  $('#dn').innerHTML = (n.all ? `Счёт версии ${esc(n.version || P.version)}${n.since ? ' с ' + d(n.since) : ''}: записей ${n.all}, до срока — ${n.ok}, с опозданием — ${n.late}, пропусков — ${n.missed}. ` : `Счёт версии ${esc(P.version)} начнётся с её первой записи. `) + 'Отпечаток записи публикуется сразу, список бумаг — после выхода из сделки.' + (D.url ? ` <a href="${esc(D.url)}" rel="noopener">Открыть дневник</a>` : '');
}

/* подписи лет под графиком: d — даты точек, px — их место */
const years = (d, px, H, W, few) => d.map((v, i) => i && v.slice(0, 4) !== d[i - 1].slice(0, 4) && (few || +v.slice(0, 4) % (W < 600 ? 4 : 2) === 0) ? `<text x="${px(i)}" y="${H - 2}">${v.slice(0, 4)}</text>` : '').join('');
/* График силы с полосой 80 %. Где данных было мало, силы нет — там разрыв; пустое начало не рисуем, но меньше двух лет не показываем */
function line(S, W) {
  const H = W < 600 ? 200 : 230, L = 44, q = S.weekly, from = Math.max(0, Math.min(q.s.findIndex(v => v != null), q.d.length - 104)), w = Object.fromEntries(['d', 's', 'lo', 'hi'].map(k => [k, q[k].slice(from)])), m = w.d.length, runs = [];
  w.s.forEach((v, i) => { if (v == null) return; const z = runs[runs.length - 1]; if (z && z[z.length - 1] === i - 1) z.push(i); else runs.push([i]); });
  const all = runs.flat(), n = all[all.length - 1], px = i => L + i / Math.max(m - 1, 1) * (W - L), mx = Math.max(150, ...all.map(i => w.hi[i])) * 1.02, mn = Math.min(-20, ...all.map(i => w.lo[i])), Y = v => H - 22 - (v - mn) / (mx - mn) * (H - 34), pa = (z, a) => z.map((i, k) => (k ? 'L' : 'M') + px(i).toFixed(1) + ' ' + Y(a[i]).toFixed(1)).join('');
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Сила по неделям: сейчас ${w.s[n]} %, от ${w.lo[n]} до ${w.hi[n]}">` + runs.map(z => `<path d="${pa(z, w.hi)}${pa([...z].reverse(), w.lo).replace('M', 'L')}Z" fill="var(--mid-bg)"/>`).join('')
    + [[0, '0'], [100, '100 %']].map(([v, s]) => `<line x1="${L}" x2="${W}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="0" y="${Y(v) + 4}">${s}</text>`).join('')
    + (S.be != null ? `<line x1="${L}" x2="${W}" y1="${Y(S.be)}" y2="${Y(S.be)}" stroke="var(--ink)" stroke-dasharray="2 5"/><text x="${W - 4}" y="${Y(S.be) + 15}" text-anchor="end" class="halo">окупается выше ${S.be} %</text>` : '')
    + runs.map(z => `<path d="${pa(z, w.s)}" fill="none" stroke="var(--ink)" stroke-width="2"/>`).join('') + `<circle cx="${px(n)}" cy="${Y(w.s[n])}" r="4.5" fill="var(--ink)"/>${years(w.d, px, H, W, m < 250)}</svg>`;
}
/* У правил с прочерком силы нет — вместо неё сами наблюдения: средний ход за квартал и его разброс */
function quarts(S, W, r) {
  const Q = S.quarters || [], H = W < 600 ? 200 : 230, L = 44, a = Q.map(q => Math.abs(q[1])).sort((u, v) => u - v), top = Math.max(r.wide_ref * 1.6, a[Math.floor(a.length * .9)] || 0) * 1.25, cut = v => Math.max(-top, Math.min(top, v)), px = i => L + 8 + i / Math.max(Q.length - 1, 1) * (W - L - 16), Y = v => 8 + (top - cut(v)) / (2 * top) * (H - 34);
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Средний ход по кварталам, центов со $100; обычный — ${c(r.wide_ref)}"><line x1="${L}" x2="${W}" y1="${Y(0)}" y2="${Y(0)}" stroke="var(--line)"/><text x="0" y="${Y(0) + 4}">0</text><line x1="${L}" x2="${W}" y1="${Y(r.wide_ref)}" y2="${Y(r.wide_ref)}" stroke="var(--ink)" stroke-dasharray="2 5"/><text x="0" y="${Math.min(Y(r.wide_ref), Y(0) - 14) + 4}">${c(r.wide_ref)}</text>`
    + Q.map((q, i) => `<line x1="${px(i)}" x2="${px(i)}" y1="${Y(q[1] - 1.28 * q[2])}" y2="${Y(q[1] + 1.28 * q[2])}" stroke="var(--mid-rim)" stroke-width="2" opacity=".55"/><circle cx="${px(i)}" cy="${Y(q[1])}" r="3.5" fill="var(--ink)"/>`).join('')
    + years(Q.map(q => q[0]), px, H, W, Q.length < 20) + '</svg><div class="key"><span>точка — средний ход за квартал, центов со $100</span><span>черта — его разброс, 80 %</span><span>пунктир — обычный ход</span></div>';
}
/* Накопленный доход книги после издержек; для правил без издержек — до них */
function cash(S, W) {
  const H = W < 600 ? 200 : 230, L = 50, M = S.months; let a = 0;
  const v = M.map(q => a += q[1] || 0), mx = Math.max(1, ...v), mn = Math.min(0, ...v), px = i => L + i / Math.max(v.length - 1, 1) * (W - L), Y = q => H - 22 - (q - mn) / (mx - mn) * (H - 36);
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Накопленный доход: ${usd(v[v.length - 1])}"><line x1="${L}" x2="${W}" y1="${Y(0)}" y2="${Y(0)}" stroke="var(--line)"/><text x="0" y="${Y(0) + 4}">0</text><text x="0" y="${Y(mx) + 4}">$${Math.round(mx / 1000)} т.</text><path d="${v.map((q, i) => (i ? 'L' : 'M') + px(i).toFixed(1) + ' ' + Y(q).toFixed(1)).join('')}" fill="none" stroke="var(--ink)" stroke-width="2"/>`
    + M.map((q, i) => /-01$/.test(q[0]) && (M.length < 60 || +q[0].slice(0, 4) % (W < 600 ? 4 : 2) === 0) ? `<text x="${px(i)}" y="${H - 2}">${q[0].slice(0, 4)}</text>` : '').join('') + '</svg>';
}
const pct = v => (v > 0 ? '+' : '') + min(String(v).replace('.', ',')) + ' %';
const sg = v => `<td class="${v >= 0 ? 'p' : 'm'}">${pct(v)}</td>`;

function when(r) {
  if (X.nodata && X.nodata.includes(r.id)) return ['Когда придут данные', 'без новых сделок ни пропажу, ни силу не увидеть'];
  if (r.slow) { const n = Math.max(2, Math.ceil(r.need_years)); return ['Нужны годы', `чтобы отличить живой эффект от нуля — около ${n} ${pl(n, 'года', 'лет', 'лет')} наблюдений`]; }
  if (r.dash) return ['Когда наберутся данные', `за два года ${obs(r.m24.n)} — для вывода мало`];
  if (r.state === 'не виден') return r.eta_back && r.eta_back[0] ? [`Через ${r.eta_back[0]} мес.`, 'увидим возвращение, если эффект оживёт сегодня'] : ['Не раньше 5 лет', 'увидим возвращение'];
  const g = r.eta_gone, gone = g && g[0] ? `через ${g[0]} мес.${g[1] ? `, в 8 случаях из 10 — до ${g[1]}` : ''}` : 'не раньше 5 лет';
  return r.eta_ask && r.eta_ask[0] ? [`Сомнение через ${r.eta_ask[0]} мес.`, `если эффект исчез сегодня${r.eta_ask[1] ? `, в 8 случаях из 10 — до ${r.eta_ask[1]}` : ', но в каждом пятом случае — дольше 5 лет'}; «не виден» — ${gone}`] : [cap(gone.split(',')[0]), `«не виден», если эффект исчез сегодня${g && g[1] ? '; в 8 случаях из 10 — до ' + g[1] : ''}`];
}
function note(r) {
  const a = [];
  if (r.state === 'под вопросом') a.push(`${DOUBT} с ${d(r.since)}.`);
  if (NOTE[r.id]) a.push(...[].concat(NOTE[r.id](r)));
  else if (r.usd[0] != null && r.usd12 != null && Math.abs(r.usd12) >= 100 && Math.sign(r.usd[0]) !== Math.sign(r.usd12)) a.push(CONFLICT);
  if (r.note) a.push(esc(r.note));
  if (X.notes && X.notes[r.id]) a.push(esc(X.notes[r.id]));
  return a.filter(Boolean).map(t => `<p class="note">${t}</p>`).join('');
}
const tile = (small, b, text, tip) => `<div${tip ? ' class="tip"' : ''}><small>${small}${tip ? `<i class="i" tabindex="0" role="note" aria-label="${tip}" data-t="${tip}">?</i>` : ''}</small><b>${b}</b><span>${text}</span></div>`;
const plus = v => (v > 0 ? '+' : '') + usd(v);
/* последние три месяца сами по себе; меньше пяти наблюдений — без процента */
function quarter(r) {
  const m = r.m3, few = m.n < 5, k = m.usd == null ? '' : few ? `книга ${plus(m.usd)} ±\u00a0${(m.pm / 1000).toFixed(1).replace('.', ',')}` : `книга ${plus(m.usd)}, случай качает её на ±\u2060${usd(m.pm)}`;
  return tile('Последние 3 месяца', few ? (m.n ? obs(m.n) : 'Наблюдений нет') : min(m.s) + ' % обычного', [few ? (m.n ? 'для процента мало' : '') : `сами по себе, от ${min(m.lo)} до ${min(m.hi)}`, k].filter(Boolean).join('; '), 'Без памяти о прошлых годах. Один такой отрезок почти ничего не доказывает');
}
function costs(r) {
  const y = r.y12 || [];
  return tile(r.cost != null && r.cost_src === 'замер' ? 'Издержки, замер ' + esc(r.cost_text || 'по настоящим ценам') : 'Издержки, расчёт', r.cost == null ? 'не измерены' : `${c(r.cost)} ${cents(r.cost)}`,
    `со $100 ${esc(r.per)}; обычный ход ${c(r.ref)}` + (r.eff != null ? `, при нынешней силе ${c(r.eff)}` : '') + (r.be != null && !r.dash ? `; окупается выше ${r.be} % силы` : '') + '.' + (y[0] != null ? ` За последний год: ход ${c(y[0])}${y[1] != null ? `, издержки ${c(y[1])}` : ''}` : ''));
}
function card(r) {
  const S = X.sig[r.id], w = when(r), el = document.createElement('div'), m = r.m24;
  el.className = 'det';
  el.innerHTML = `<p>${esc(r.what)}. ${esc(r.hold)}.</p>${note(r)}<div class="g4">`
    + (r.dash ? tile('Сила сейчас', '—', `${X.nodata && X.nodata.includes(r.id) ? 'новых данных нет' : 'данных мало'}; два года сами по себе — ${m.n ? `${min(m.s)} % (от ${min(m.lo)} до ${min(m.hi)}), ` : ''}${obs(m.n)}`) : '') + quarter(r) + costs(r)
    + (r.dash ? '' : tile('Деньги при этой силе', r.usd[0] == null ? '—' : usd(r.usd[0]) + ' в год', r.usd[0] == null ? '' : `от ${usd(r.usd[1])} до ${usd(r.usd[2])} на счёт $100 тыс.${r.loc ? `; с заявкой LOC — ${usd(r.loc.usd[0])}` : ''}; за год вышло бы по расчёту ${usd(r.usd12)}`))
    + tile('Когда ждать вывода', w[0], w[1]) + '</div>'
    + `<div class="tabs"><button type="button" aria-pressed="true" data-v="s">${r.dash ? 'Наблюдения' : 'Сила'}</button><button type="button" aria-pressed="false" data-v="m">${r.cost == null ? 'Доход до издержек' : 'Доход после издержек'}</button></div><div class="cv"></div>`
    + `<div class="g2"><div><h3>Последние наблюдения</h3><table><tr><th scope="col">День выхода</th><th scope="col">сделок</th><th scope="col">ход</th></tr>${S.last.slice(0, 8).map(q => `<tr><td>${d(q[0])}</td><td>${q[2]}</td>${sg(q[1])}</tr>`).join('')}</table></div>`
    + `<div><h3>${S.trades.length ? 'Расчётные сделки ' + d(S.trades[0][0]) : 'Перемены состояния'}</h3><table>${S.trades.length ? '<tr><th scope="col">Бумага</th><th scope="col">сторона</th><th scope="col">итог</th></tr>' + S.trades.slice(0, 8).map(q => `<tr><td>${esc(q[1])}</td><td>${q[2] > 0 ? 'покупка' : 'шорт'}</td>${sg(q[3])}</tr>`).join('') : '<tr><th scope="col">Дата</th><th scope="col">стало</th></tr>' + S.states.slice(-8).reverse().map(q => `<tr><td>${d(q[0], 1)}</td><td>${stn(q[1])}</td></tr>`).join('')}</table></div></div>`;
  const tabs = el.querySelectorAll('.tabs button');
  tabs.forEach(b => b.onclick = () => { tabs.forEach(z => z.setAttribute('aria-pressed', z === b)); el.draw(); });
  el.draw = () => { const v = el.querySelector('.cv'), W = Math.max(300, v.clientWidth); v.innerHTML = (el.querySelector('[aria-pressed=true]').dataset.v === 'm' ? cash : r.dash ? quarts : line)(S, W, r); };
  return el;
}
function toggle(b) {
  const open = b.getAttribute('aria-expanded') === 'true';
  document.querySelectorAll('.det').forEach(e => e.remove());
  document.querySelectorAll('.row>button').forEach(e => e.setAttribute('aria-expanded', 'false'));
  if (open) { history.replaceState(null, '', location.pathname); return; }
  b.setAttribute('aria-expanded', 'true');
  const e = card(P.rules.find(r => r.id === b.dataset.id));
  b.parentNode.appendChild(e); e.draw();
  history.replaceState(null, '', '#r-' + b.dataset.id);
}

/* адрес с #r-правило открывает карточку, с #раздел — прокручивает к нему */
function jump() {
  if (/^#r-[a-z0-9_]+$/.test(location.hash)) { const b = $(location.hash + '>button'); if (b) { if (b.getAttribute('aria-expanded') !== 'true') toggle(b); b.scrollIntoView(); } } else if (location.hash.length > 1) { const e = document.getElementById(location.hash.slice(1)); if (e) e.scrollIntoView(); }
}

function render() {
  P = X.panel; D = X.diary || {};
  const a = $('#asof'), late = gap() > 0;
  a.textContent = (late ? 'обновление задержалось, ' : '') + 'данные за ' + d(P.asof, 0); a.className = late ? 'late' : '';
  hero(); facts(); rest(); diary();
  $('#best').innerHTML = AXIS + by('best').map(row).join('') + '<div class="key"><span><em class="k3"></em>сила сейчас</span><span><em class="k1"></em>где она с вероятностью 80 %</span><span><em class="k2"></em>левее — издержки съедают доход</span>' + calc() + '</div>';
  $('#w').innerHTML = AXIS + by('wait').map(row).join(''); $('#gn').innerHTML = AXIS + by('gone').map(row).join('');
  $('#lg').innerHTML = P.changes.map(q => `<li><time datetime="${q[0]}">${d(q[0])}</time><span><b>${esc(q[2])}</b>: ${stn(q[3])} → ${stn(q[4])}${since(q[5])}</span></li>`).join('') || '<li>Перемен не было</li>';
  $('#ft').innerHTML = `100 % — средняя сила правила с 2015 года до 14 августа 2026-го. Состояние пересматривается по пятницам. Из двух десятков правил одно ложное сообщение в год — норма. Семёрку лучших собрали уже после осенней проверки: честный счёт для неё — только дневник. Версия правил ${esc(P.version)}, отпечаток ${esc(P.code)}. Подробности — в <a href="guide.html">руководстве</a>.`;
  $('#body').hidden = false;
  document.querySelectorAll('.row>button').forEach(b => b.onclick = () => toggle(b));
  jump();
}

async function load(n = 0) {
  try {
    const r = await fetch('/api/data', { cache: 'no-cache', signal: AbortSignal.timeout(12000) });
    if (!r.ok) throw new Error(r.status);
    X = await r.json();
    if (!X.panel.rules[0].m3) throw new Error('данные прежней версии');       // страница и расчёт выходят вместе, но край отдаёт прежний файл ещё несколько минут
    render();
  } catch (e) {
    if (n < 2) { $('#hero').innerHTML = '<p class="wait">Данные идут дольше обычного, пробую ещё раз…</p>'; setTimeout(() => load(n + 1), 2000 * (n + 1)); return; }
    $('#hero').innerHTML = '<p class="wait">Данные сейчас не загрузились. Обновите страницу через минуту.</p>';
  }
}
const T = $('#theme'), tt = () => { T.textContent = document.documentElement.dataset.theme === 'dark' ? 'Светлая' : 'Тёмная'; };
tt(); T.onclick = () => { window.t853.toggle(); tt(); };
addEventListener('hashchange', () => { if (P) jump(); });
addEventListener('resize', () => { const e = $('.det'); if (e) e.draw(); });
if (document.getElementById('hero') && document.getElementById('body')) load();

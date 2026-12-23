/* Страница «Сила стратегий»: читает /api/data и рисует. Чисел сама не считает, кроме положения на шкале и счётчиков состояний. */
'use strict';
const $ = s => document.querySelector(s);
const MO = 'янв фев мар апр мая июн июл авг сен окт ноя дек'.split(' ');
const CLS = { 'жив': 'ok', 'слабеет': 'weak', 'не виден': 'dead', 'вернулся': 'back', 'мало': 'low' };
const NUM = ['ни один', 'один', 'два', 'три', 'четыре', 'пять', 'шесть', 'семь'];
const GEN = ['', 'одного', 'двух', 'трёх', 'четырёх', 'пяти', 'шести', 'семи'];
const LO = -25, HI = 175;

/* Пояснения к правилам, где сила и деньги за год спорят или опора выбрана перебором. */
const NOTE = {
  s1a: 'Сила и деньги за год расходятся: редкие убытки здесь очень большие, а заём дорогой. Сила меряет обычный ход сделки, а не такие хвосты.',
  hot_s: 'Сила и деньги за год расходятся: деньги принесли несколько сотен самых сильных ставок, а на широком срезе преимущества перед средней горячей бумагой не осталось. Судим по срезу: сделок в нём в десятки раз больше.',
  news: 'За год вышел минус, а сила почти не сдвинулась: ночей мало, и разброс во много раз больше эффекта. Отличить невезение от пропажи пока нельзя.',
  ibit: 'Жив, но на контроле: заранее записанную проверку осени 2026 года правило не прошло. Опора короткая и найдена после большого перебора, поэтому 100 % скорее завышены.',
  traps: 'Неизвестно, достанутся ли нам удачные сделки: заявки ещё не измерены. Опора короткая и найдена после большого перебора, поэтому 100 % скорее завышены.',
};
const CONFLICT = 'За год деньги вышли не такими, как обещает сила: сделок мало, и разброс больше самого эффекта.';

let P, X, D;                                                              // панель, все данные, дневник
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const min = s => String(s).replace('-', '−');
const d = (s, y) => { const [a, b, c] = s.split('-'); return +c + ' ' + MO[b - 1] + (y || a !== P.asof.slice(0, 4) && y !== 0 ? ' ' + a : ''); };
const since = s => /^\d{4}-\d\d-\d\d$/.test(s || '') ? ' — последние за ' + d(s) : '';      // почему слово сменилось без новых сделок
const stn = s => s === 'мало' ? 'мало данных' : s;
const x = v => (Math.max(LO, Math.min(HI, v)) - LO) / (HI - LO) * 100;
const usd = v => v == null ? '—' : (v < 0 ? '−' : '') + '$' + (Math.abs(v) >= 1000 ? (Math.abs(v) / 1000).toFixed(1).replace('.', ',').replace(',0', '') + ' тыс.' : Math.abs(v));
const c = v => v == null ? '—' : min((Math.abs(v) < 10 ? Math.round(v * 10) / 10 : Math.round(v)).toLocaleString('ru'));
const pl = (n, a, b, e) => n % 10 === 1 && n % 100 !== 11 ? a : n % 10 > 1 && n % 10 < 5 && (n % 100 < 10 || n % 100 > 20) ? b : e;
/* «22 цента», «706 центов», «9,3 цента»; после «из» — «из 21 цента», «из 22 центов» */
const cents = (v, of) => { const n = Math.abs(v) < 10 ? Math.round(Math.abs(v) * 10) / 10 : Math.round(Math.abs(v)); return n % 1 ? 'цента' : of ? pl(n, 'цента', 'центов', 'центов') : pl(n, 'цент', 'цента', 'центов'); };
const by = g => P.rules.filter(r => r.grp === g);
const nm = a => a.map(r => '«' + esc(r.name) + '»').join(', ');
/* деньги: вся полоса справа от метки, поверх неё или слева. Вне лучших слово честно говорит, что издержки пока посчитаны, а не измерены */
const pays = r => r.be == null ? 'издержки не измерены' : r.lo > r.be ? 'окупается' : r.hi < r.be ? 'не окупается' : 'на грани';
const money = r => (r.be != null && r.grp !== 'best' && r.cost_src !== 'замер' ? 'по расчёту ' : '') + pays(r);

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
  const B = by('best'), G = by('gone'), N = B.length, n = gap(), show = (c, kick, small, big, em, h1, p) => {
    $('#hero').innerHTML = `<div class="kick ${c}">${kick}</div><div class="big"><small>${small}</small>${big}${em ? `<em>${em}</em>` : ''}</div><div><h1>${h1}</h1><p>${p}</p></div>`;
  };
  if (n >= STAND) return show('w', 'Панель стоит', 'Новых данных нет уже', n, `${pl(n, 'торговый день', 'торговых дня', 'торговых дней')}, последние — за ${d(P.asof)}`,
    `Судить не по чему: данных нет с ${d(P.asof).replace(/ /g, '\u00a0')}`, 'Слова и числа ниже — последние известные. Пропал сигнал или вернулся, сейчас не увидеть.');
  const alive = B.filter(live), pay = alive.filter(r => pays(r) === 'окупается'), edge = alive.length - pay.length;
  const bad = B.filter(r => r.state === 'не виден'), wk = B.filter(r => r.state === 'слабеет'), lw = B.filter(r => !live(r) && !bad.includes(r) && !wk.includes(r)), few = lw.length > 1;
  const h1 = bad.length ? (bad.length === N ? 'Все главные сигналы пропали' : bad.length > 1 ? 'Часть главных сигналов пропала' : 'Один из главных сигналов пропал')
    : !alive.length ? (wk.length ? 'Уверенно живых сигналов нет' : 'Судить не по чему: данных мало по всем')
      : wk.length ? (wk.length > 1 ? 'Есть сигналы, которые слабеют' : 'Есть сигнал, который слабеет')
        : few ? `${alive.length > 1 ? 'Живы' : 'Жив'} ${alive.length} из ${N}, по остальным данных мало`
          : 'Главные сигналы живы' + (!edge ? ' и уверенно окупаются' : !pay.length ? ', но денег уверенно не даёт ни один' : `, но деньги уверенно ${pay.length === 1 ? 'даёт' : 'дают'} только ${NUM[pay.length] || pay.length}`);
  const gl = G.filter(live), gd = G.filter(r => r.state === 'не виден'), one = a => a.length === 1;
  const p = [pay.length && edge ? `У ${GEN[edge] || edge} издержки на грани.` : '',
    one(lw) ? `По одному — ${nm(lw)} — данных мало.` : few && (bad.length || wk.length) ? `Данных мало: ${nm(lw)}.` : '',
    gl.length ? `Из провалившихся осенью ${one(gl) ? 'жив' : 'живы'} ${nm(gl)}, но ${one(gl) ? 'остаётся' : 'остаются'} на контроле${gd.length ? `; ${one(gd) ? 'не виден' : 'не видны'} ${nm(gd)}` : ''}.`
      : gd.length ? `Из провалившихся осенью ${one(gd) ? 'не виден' : 'не видны'} ${nm(gd)}.` : ''];
  show(bad.length ? 'b' : wk.length || few ? 'w' : '', bad.length ? (one(bad) ? 'Пропал: ' : 'Пропали: ') + nm(bad) : wk.length ? (one(wk) ? 'Слабеет: ' : 'Слабеют: ') + nm(wk) : lw.length === N ? 'Новых выводов нет' : few ? 'Данных мало: ' + nm(lw) : 'Пропажи пока не видно',
    'Лучшие сигналы, которые живы', `${alive.length} из ${N}`, alive.length ? `издержки уверенно покрыты у ${pay.length} из ${alive.length}` : '', h1, p.filter(Boolean).join(' '));
}

const AXIS = `<div class="axis" aria-hidden="true"><span></span><i>${[[0, 'нет'], [50, 'половина'], [100, 'как обычно'], [150, '×1,5']].map(([v, t]) => `<span style="left:${(v - LO) / (HI - LO) * 100}%">${t}</span>`).join('')}</i><span style="text-align:right">сила</span><span></span></div>`;
function row(r) {
  const late = X.late && X.late[r.id];
  return `<div class="row ${CLS[r.state]}" id="r-${r.id}"><button type="button" aria-expanded="false" data-id="${r.id}"><span class="nm">${esc(r.name)}${late ? `<small>новых данных нет с ${d(late)}</small>` : ''}</span>`
    + `<span class="bar" role="img" aria-label="Сила ${r.s} %, с вероятностью 80 % от ${r.lo} до ${r.hi}${r.be != null ? `; окупается выше ${r.be}` : ''}"><u></u><s class="z" style="left:${x(0)}%"></s><s class="h" style="left:${x(100)}%"></s><span class="bd" style="left:${x(r.lo)}%;width:${x(r.hi) - x(r.lo)}%"></span>${r.be != null ? `<s class="be" style="left:${x(r.be)}%"></s>` : ''}<span class="pt" style="left:${x(r.s)}%"></span></span>`
    + `<span class="pc">${min(r.s)} %</span><span class="st">${stn(r.state)}<small>${money(r)}</small></span></button></div>`;
}

/* одна пометка под шкалой лучших: у кого издержки ещё посчитаны, а не измерены */
function calc() {
  const B = by('best'), m = B.filter(r => r.cost_src === 'замер');
  return m.length === B.length ? '' : `<span>издержки пока по расчёту${m.length ? ', кроме: ' + nm(m) : ''}</span>`;
}

function facts() {
  const B = by('best'), ch = P.changes[0], nx = P.rules.filter(r => r.grp === 'best' && r.next[0] && !/кажд/.test(r.next[2])).sort((a, b) => a.next[0] < b.next[0] ? -1 : 1)[0];
  const E = B.filter(r => r.eta_gone && r.eta_gone[0]).map(r => r.eta_gone[0]).sort((a, b) => a - b), R = X.ref;
  $('#facts').innerHTML = `<div><small>Последняя перемена</small><b>${ch ? d(ch[0], 0) : '—'}</b><span>${ch ? esc(ch[2]) + ': ' + stn(ch[3]) + ' → ' + stn(ch[4]) + since(ch[5]) : 'за четыре месяца перемен не было'}</span></div>`
    + (nx ? `<div><small>Ближайшее окно</small><b>${d(nx.next[0], 0)} — ${d(nx.next[1], 0)}</b><span>${esc(nx.name)}: ${esc(nx.next[2])}</span></div>` : '<div><small>Ближайшее окно</small><b>—</b><span></span></div>')
    + `<div><small>Если сигнал пропадёт</small><b>${E.length ? `Узнаем через ${E[0]}–${E[E.length - 1]} мес.` : 'Срок не посчитан'}</b><span>Быстрее нельзя: дневной шум больше самого эффекта</span></div>`
    + (R ? `<div><small>Для сравнения — бот 840</small><b>${min(R.s)} % обычного</b><span>разброс ${min(R.lo)}–${R.hi} %, «${esc(R.word)}» по его панели</span></div>` : '<div><small>Для сравнения — бот 840</small><b>—</b><span>его панель сейчас не ответила</span></div>');
}

function diary() {
  const R = D.rows || [];
  $('#dy').innerHTML = '<tr><th scope="col">Правило</th><th scope="col">Вход</th><th scope="col">Выход</th><th scope="col">Записано</th><th scope="col">Итог</th></tr>' + (R.map(q => `<tr><td>${esc(q.name)}</td><td>${d(q.entry)}</td><td>${q.exit ? d(q.exit) : '—'}</td><td>${esc(q.stamp)}</td>${q.x == null ? `<td>${esc(q.note || 'ждём выхода')}</td>` : `<td class="${q.x >= 0 ? 'p' : 'm'}">${pct(q.x)}</td>`}</tr>`).join('') || '<tr><td colspan="5">Записей пока нет</td></tr>');
  const n = D.count || {};
  $('#dn').innerHTML = (n.all ? `Всего записей ${n.all}, до срока — ${n.ok}, с опозданием — ${n.late}, пропусков — ${n.missed}. ` : '') + 'Отпечаток записи публикуется сразу, список бумаг — после выхода из сделки.' + (D.url ? ` <a href="${esc(D.url)}" rel="noopener">Открыть дневник</a>` : '');
}

/* График силы с полосой 80 % */
function line(S, W) {
  const H = W < 600 ? 200 : 230, L = 44, w = S.weekly, m = w.d.length, px = i => L + i / Math.max(m - 1, 1) * (W - L), mx = Math.max(150, ...w.hi) * 1.02, mn = Math.min(-20, ...w.lo), Y = v => H - 22 - (v - mn) / (mx - mn) * (H - 34), pa = a => a.map((v, i) => (i ? 'L' : 'M') + px(i).toFixed(1) + ' ' + Y(v).toFixed(1)).join('');
  let t = '';
  for (let i = 1; i < m; i++) { const y = w.d[i].slice(0, 4); if (y !== w.d[i - 1].slice(0, 4) && (m < 250 || +y % (W < 600 ? 4 : 2) === 0)) t += `<text x="${px(i)}" y="${H - 2}">${y}</text>`; }
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Сила по неделям: сейчас ${w.s[m - 1]} %, от ${w.lo[m - 1]} до ${w.hi[m - 1]}"><path d="${pa(w.hi)}L${w.lo.map((v, i) => [px(m - 1 - i).toFixed(1), Y(w.lo[m - 1 - i]).toFixed(1)].join(' ')).join('L')}Z" fill="var(--mid-bg)"/>`
    + [[0, '0'], [100, '100 %']].map(([v, s]) => `<line x1="${L}" x2="${W}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="0" y="${Y(v) + 4}">${s}</text>`).join('')
    + (S.be != null ? `<line x1="${L}" x2="${W}" y1="${Y(S.be)}" y2="${Y(S.be)}" stroke="var(--ink)" stroke-dasharray="2 5"/><text x="${W - 4}" y="${Y(S.be) + 15}" text-anchor="end" class="halo">окупается выше ${S.be} %</text>` : '')
    + `<path d="${pa(w.s)}" fill="none" stroke="var(--ink)" stroke-width="2"/><circle cx="${px(m - 1)}" cy="${Y(w.s[m - 1])}" r="4.5" fill="var(--ink)"/>${t}</svg>`;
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
  if (r.state === 'не виден') return r.eta_back && r.eta_back[0] ? [`Через ${r.eta_back[0]} мес.`, 'увидим возвращение, если эффект оживёт сегодня'] : ['Не раньше 5 лет', 'увидим возвращение'];
  return r.eta_gone && r.eta_gone[0] ? [`Через ${r.eta_gone[0]} мес.`, `увидим пропажу, если эффект исчез сегодня${r.eta_gone[1] ? '; в 8 случаях из 10 — до ' + r.eta_gone[1] : ''}`] : ['Не раньше 5 лет', 'увидим пропажу'];
}
function note(r) {
  const a = [];
  if (NOTE[r.id]) a.push(NOTE[r.id]);
  else if (r.usd[0] != null && r.usd12 != null && Math.abs(r.usd12) >= 100 && Math.sign(r.usd[0]) !== Math.sign(r.usd12)) a.push(CONFLICT);
  if (r.note) a.push(esc(r.note));
  if (X.notes && X.notes[r.id]) a.push(esc(X.notes[r.id]));
  return a.map(t => `<p class="note">${t}</p>`).join('');
}
function card(r) {
  const S = X.sig[r.id], w = when(r), el = document.createElement('div');
  el.className = 'det';
  el.innerHTML = `<p>${esc(r.what)}. ${esc(r.hold)}.</p>${note(r)}<div class="g4"><div><small>Эффект сейчас</small><b>${c(r.eff)} из ${c(r.ref)} ${cents(r.ref, 1)}</b><span>со $100 за ${r.unit === 'сделка' ? 'сделку' : esc(r.unit)}, до издержек</span></div>`
    + `<div><small>Издержки</small><b>${r.cost == null ? 'не измерены' : c(r.cost) + ' ' + cents(r.cost)}</b><span>${r.cost == null ? 'ждём настоящих котировок' : r.cost_src === 'замер' ? esc(r.cost_text || 'по настоящим ценам') : 'пока расчёт, не замер'}</span></div>`
    + `<div><small>Деньги при этой силе</small><b>${r.usd[0] == null ? '—' : usd(r.usd[0]) + ' в год'}</b><span>${r.usd[0] == null ? '' : 'от ' + usd(r.usd[1]) + ' до ' + usd(r.usd[2]) + ' на счёт $100 тыс.; за год вышло ' + usd(r.usd12)}</span></div>`
    + `<div><small>Когда ждать вывода</small><b>${w[0]}</b><span>${w[1]}</span></div></div>`
    + `<div class="tabs"><button type="button" aria-pressed="true" data-v="s">Сила</button><button type="button" aria-pressed="false" data-v="m">${r.cost == null ? 'Доход до издержек' : 'Доход после издержек'}</button></div><div class="cv"></div>`
    + `<div class="g2"><div><h3>Последние наблюдения</h3><table><tr><th scope="col">День выхода</th><th scope="col">сделок</th><th scope="col">ход</th></tr>${S.last.slice(0, 8).map(q => `<tr><td>${d(q[0])}</td><td>${q[2]}</td>${sg(q[1])}</tr>`).join('')}</table></div>`
    + `<div><h3>${S.trades.length ? 'Сделки ' + d(S.trades[0][0]) : 'Перемены состояния'}</h3><table>${S.trades.length ? '<tr><th scope="col">Бумага</th><th scope="col">сторона</th><th scope="col">итог</th></tr>' + S.trades.slice(0, 8).map(q => `<tr><td>${esc(q[1])}</td><td>${q[2] > 0 ? 'покупка' : 'шорт'}</td>${sg(q[3])}</tr>`).join('') : '<tr><th scope="col">Дата</th><th scope="col">стало</th></tr>' + S.states.slice(-8).reverse().map(q => `<tr><td>${d(q[0], 1)}</td><td>${stn(q[1])}</td></tr>`).join('')}</table></div></div>`;
  const tabs = el.querySelectorAll('.tabs button');
  tabs.forEach(b => b.onclick = () => { tabs.forEach(z => z.setAttribute('aria-pressed', z === b)); el.draw(); });
  el.draw = () => { const v = el.querySelector('.cv'), W = Math.max(300, v.clientWidth); v.innerHTML = (el.querySelector('[aria-pressed=true]').dataset.v === 's' ? line : cash)(S, W); };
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
  hero(); facts(); diary();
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
    X = await r.json(); render();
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

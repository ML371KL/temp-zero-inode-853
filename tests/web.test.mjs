/* Первый экран и карточка: слова обязаны следовать за данными. app.js исполняется как есть, документ — подставной. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const code = readFileSync(new URL('../web/app.js', import.meta.url), 'utf8');
const BEST = [['peers', 'Соседи'], ['ins', 'Инсайдеры'], ['adr', 'Ночь'], ['report', 'Утро'], ['cef', 'Фонды'], ['turn', 'Стык'], ['rebal', 'Перебалансировка']], GONE = [['hot_n', 'Ночь горячих'], ['ibit', 'Вечер фонда'], ['hot_s', 'Шорт дня']];

/* правило, каким его отдаёт расчёт; у «мало» — прочерк, как в build.blank */
function rule(grp, id, name, state, ok, more = {}) {
  const r = { id, grp, name, what: 'что', hold: 'сколько', unit: 'день', state, since: '2026-12-11', dash: state === 'мало', s: 80, lo: ok ? 50 : 10, hi: 110, be: 30, money: ok ? 'окупается' : 'на грани', per: 'сделки', ref: 28.5, eff: 22.6, cost: 12.1, y12: [25.1, 12.2], wide_ref: 22, cost_src: 'расчёт', note: null, usd: [16300, -7500, 30800], usd12: 26800,
    m3: { since: '2026-09-24', n: 63, s: 26, lo: -35, hi: 88, usd: -4100, pm: 12000 }, m24: { since: '2024-12-23', n: 24, s: 81, lo: -82, hi: 243 }, loc: null, slow: false, need_years: 1, eta_ask: [3, 6], eta_gone: [6, 13], eta_back: null, next: ['2026-12-23', '2026-12-23', 'каждый день'] };
  return Object.assign(r, r.dash ? { s: null, lo: null, hi: null, eff: null, money: null, usd: [null, null, null], eta_ask: null, eta_gone: null } : {}, more);
}
const sig = r => ({ be: r.be, weekly: { d: ['2026-12-04', '2026-12-11', '2026-12-18'], s: r.dash ? [null, null, null] : [null, 70, 80], lo: r.dash ? [null, null, null] : [null, 20, 30], hi: r.dash ? [null, null, null] : [null, 100, 110] }, months: [['2026-11', 100], ['2026-12', -50]], last: [['2026-12-22', 0.5, 12]], trades: [['2026-12-22', 'AAA', 1, 0.5]], states: [['2015-01-02', 'мало']], ...(r.dash ? { quarters: [['2026-3', 12, 5, 9], ['2026-4', -3, 6, 8]] } : {}) });

function page(states, { gone = ['не виден', 'жив'], asof = '2026-12-22', now = '2026-12-23T02:00:00Z', closed = ['2026-12-25', '2027-01-01'], pays = [1, 1, 1, 0, 0, 0, 1], more = {}, diary = {} } = {}) {
  const el = {}, node = () => ({ innerHTML: '', textContent: '', className: '', dataset: {}, setAttribute() {}, addEventListener() {}, querySelectorAll: () => [] });
  const document = { querySelector: s => el[s] ||= node(), querySelectorAll: () => [], getElementById: () => null, documentElement: { dataset: {} }, createElement: node };
  const box = vm.createContext({ document, addEventListener() {}, AbortSignal, Intl, console, setTimeout, location: { hash: '' }, window: {} });
  vm.runInContext(code, box);
  const rules = [...states.map((s, i) => rule('best', ...BEST[i], s, pays[i], more[BEST[i][0]])), ...gone.map((s, i) => rule('gone', ...GONE[i], s, 1, more[GONE[i][0]]))];
  box.DATA = { closed, diary, panel: { version: '1.1.0', code: 'abc', asof, changes: [], rules }, sig: Object.fromEntries(rules.map(r => [r.id, sig(r)])) };
  box.NOW = new Date(now).getTime();
  vm.runInContext('X = DATA; { const g = gap; gap = t => g(t || new Date(NOW)); } render();', box);
  const html = el['#hero'].innerHTML, run = s => vm.runInContext(s, box);
  return { html, el, run, gap: run('gap()'), h1: html.match(/<h1>(.*?)<\/h1>/)[1], p: html.match(/<p>(.*?)<\/p>/)[1], kick: html.match(/class="kick[^>]*>(.*?)<\/div>/)[1], sub: el['#gs'].textContent, card: id => run(`card(P.rules.find(r => r.id === '${id}')).innerHTML`), chart: id => run(`{ const r = P.rules.find(r => r.id === '${id}'); (r.dash ? quarts : line)(X.sig[r.id], 1000, r) }`) };
}
const seven = (n, rest = 'мало') => Array.from({ length: 7 }, (_, i) => i < n ? 'жив' : rest), from = (...a) => [...a, ...seven(6).slice(a.length)];      // первые — как названо, дальше живые, последний — «мало»

test('живы шестеро: деньги — отдельным счётом, обещаний нет, в абзаце три фразы', () => {
  const p = page(seven(6)); assert.equal(p.h1, 'Шесть из семи сигналов живы, но деньги уверенно дают только три'); assert.equal(p.kick, 'Пропажи пока не видно');
  assert.equal(p.p, 'Исчезни эффект сегодня, первое сомнение появилось бы через 3 месяца. Эту группу собрали уже после осенней проверки, поэтому осень её не подтверждает. По «Перебалансировке» данных мало.');
  assert.doesNotMatch(p.html, /Большинство|никто|не пропал/); assert.match(p.html, /покрыты у 3 из 6/);
});
test('сроки — наименьшая и наибольшая середина у лучших', () => {
  const p = page(seven(6), { more: { turn: { eta_ask: [11, 18], eta_gone: [23, 48] } } }); assert.match(p.p, /через 3–11 месяцев\./); assert.match(p.el['#facts'].innerHTML, /<b>Через 3–11 мес\.<\/b><span>«Не виден» — через 6–23 мес\. /);
});
test('ноль живых: ни «живы», ни «окупаются», ни «не пропал»', () => {
  const p = page(seven(0)); assert.match(p.h1, /Судить не по чему/); assert.doesNotMatch(p.html, /окупаются|уверенно покрыты|не видно/); assert.match(p.html, /0 из 7/);
});
test('живы трое из семи: сказано, что по остальным данных мало', () => {
  const p = page(seven(3)); assert.equal(p.h1, 'Три из семи сигналов живы, по остальным данных мало'); assert.match(p.kick, /^Данных мало: «Утро»/); assert.doesNotMatch(p.html, /окупаются/);
});
test('живы все: «все семь», один — в единственном числе', () => {
  assert.equal(page(seven(7), { pays: Array(7).fill(1) }).h1, 'Все семь сигналов живы и уверенно окупаются'); assert.equal(page(seven(7)).h1, 'Все семь сигналов живы, но деньги уверенно дают только четыре');
  assert.equal(page(seven(7), { pays: Array(7).fill(0) }).h1, 'Все семь сигналов живы, но денег уверенно не даёт ни один'); assert.equal(page(seven(1)).h1, 'Один из семи сигналов жив, по остальным данных мало');
});
test('пропал — под вопросом — слабеет: важнее счёта живых и в этом порядке', () => {
  assert.equal(page(from('не виден')).h1, 'Один из главных сигналов пропал'); assert.equal(page(seven(0, 'не виден')).h1, 'Все главные сигналы пропали');
  let p = page(from('слабеет')); assert.equal(p.h1, 'Есть сигнал, который слабеет'); assert.match(p.kick, /^Слабеет: «Соседи»/);
  p = page(from('под вопросом')); assert.equal(p.h1, 'Есть сигнал под вопросом'); assert.equal(p.kick, 'Под вопросом: «Соседи»'); assert.match(p.p, /новых денег не ставить/); assert.match(p.html, /5 из 7/);
  p = page(from('слабеет', 'под вопросом', 'не виден')); assert.equal(p.kick, 'Пропал: «Ночь» · Под вопросом: «Инсайдеры» · Слабеет: «Соседи»'); assert.match(p.h1, /пропал/);
});
test('провалившиеся осенью названы у своей группы, живой — тоже', () => {
  assert.match(page(seven(6)).sub, /Не виден «Ночь горячих»; «Вечер фонда» жив, но осеннюю проверку не прошёл\.$/); assert.match(page(seven(6), { gone: ['не виден', 'жив', 'не виден'] }).sub, /Не видны «Ночь горячих» и «Шорт дня»; «Вечер фонда» жив/); assert.match(page(seven(6), { gone: ['мало', 'мало'] }).sub, /Уверенных слов пока нет\.$|уверенных слов пока нет\.$/);
});
test('нет данных три торговых дня — это главное сообщение, каким бы ни был счёт', () => {
  const p = page(seven(7), { now: '2026-12-29T02:00:00Z' });              // 28.12, 21:00 по Нью-Йорку: нет 23, 24 и 28 декабря
  assert.equal(p.gap, 3); assert.match(p.h1, /данных нет с 22\u00a0дек/); assert.equal(p.kick, 'Панель стоит'); assert.doesNotMatch(p.html, /сигналов живы/);
});
test('счёт дней без данных: выходные и праздники не в счёт, сегодняшний день — после 20:00', () => {
  const g = now => page(seven(7), { now }).gap;
  assert.equal(g('2026-12-23T02:00:00Z'), 0); assert.equal(g('2026-12-24T00:30:00Z'), 0); assert.equal(g('2026-12-24T01:30:00Z'), 1); assert.equal(g('2026-12-28T15:00:00Z'), 2); assert.equal(g('2027-01-05T02:00:00Z'), 7);
});
test('прочерк: ни силы, ни полосы, ни метки, ни слова о деньгах; в карточке — два года наблюдений и график по кварталам', () => {
  const p = page(seven(6)), row = p.el['#best'].innerHTML.split('id="r-rebal"')[1]; assert.match(row, /<span class="pc">—<\/span>/); assert.doesNotMatch(row.split('class="key"')[0], /class="(bd|pt|be)"|окупается|на грани|null/);
  const c = p.card('rebal'); assert.match(c, /<b>—<\/b><span>данных мало; два года сами по себе — 81 % \(от −82 до 243\), 24 наблюдения</); assert.doesNotMatch(c, /null|undefined|NaN|окупается|Деньги при этой силе/); assert.match(c, /Наблюдения<\/button>/); assert.match(p.chart('rebal'), /по кварталам/); assert.doesNotMatch(p.chart('rebal'), /NaN|null|undefined/);
});
test('карточка: последние месяцы, издержки, деньги и сроки', () => {
  const p = page(seven(6), { more: { turn: { m3: { n: 3, s: 222, lo: 114, hi: 329, usd: 2000, pm: 2600 } } } }), c = p.card('peers').replaceAll('\u2060', '').replaceAll('\u00a0', ' ');
  assert.match(c, /<b>26 % обычного<\/b><span>сами по себе, от −35 до 88; книга −\$4,1 тыс\., случай качает её на ±\$12 тыс\.</); assert.match(c, /<b>12,1 цента<\/b><span>со \$100 сделки; обычный ход 28,5, при нынешней силе 22,6; окупается выше 30 % силы\. За последний год: ход 25,1, издержки 12,2</);
  assert.match(c, /за год вышло бы по расчёту \$26,8 тыс\./); assert.match(c, /Сомнение через 3 мес\.<\/b><span>если эффект исчез сегодня; «не виден» — через 6 мес\., в 8 случаях из 10 — до 13</); assert.match(c, /Расчётные сделки 22 дек/); assert.doesNotMatch(c, /NaN|undefined|null/);
  assert.match(p.card('turn').replaceAll('\u2060', '').replaceAll('\u00a0', ' '), /<b>3 наблюдения<\/b><span>для процента мало; книга \+\$2 тыс\. ± 2,6</); assert.doesNotMatch(p.chart('peers'), /NaN|undefined|null/);
});
test('«Соседи»: рядом с силой — сами сделки правила; нет их числа — нет и фразы', () => {
  const own = { own: { s: -5, lo: -40, hi: 30, dead: .6 } }; assert.match(page(seven(6), { more: { peers: own } }).card('peers'), /Сами эти сделки — −5 % обычного \(от −40 до 30\)\. Слово ставится по худшему из двух/); assert.doesNotMatch(page(seven(6)).card('peers'), /Сами эти сделки|undefined|null/);
});
test('фраза, которая держится на числе, исчезает вместе с ним', () => {
  const bad = { usd: [-3600, -10800, 2200], loc: { be: 62, usd: [600, -10000, 9000] } }; assert.match(page(seven(6), { more: { adr: bad } }).card('adr'), /При таком отборе сейчас не зарабатывает\. .*с заявкой LOC — \$600/s); assert.doesNotMatch(page(seven(6)).card('adr'), /не зарабатывает/);
  assert.match(page(seven(6)).card('ibit'), /Осеннюю проверку не прошёл; последние три месяца сами по себе — 26 % обычного\./);
  const p = page(from('под вопросом')); assert.match(p.card('peers'), /уверенности, что эффект жив, нет с 11 дек\./); assert.match(p.el['#best'].innerHTML, /title="Данных хватает/);
});
test('слово о деньгах — из расчёта: страница его не пересчитывает, вне лучших добавляет «по расчёту»', () => {
  const w = 'скорее не окупается', p = page(seven(6), { more: { adr: { s: 64, lo: 30, hi: 92, be: 81, money: w }, ibit: { s: 64, lo: 30, hi: 92, be: 81, money: w }, hot_n: { money: 'не окупается', cost_src: 'замер' } } }), small = (box, id) => p.el[box].innerHTML.split(`id="r-${id}"`)[1].match(/<small>([^<]*)<\/small><\/span><\/button>/)[1];
  assert.equal(small('#best', 'adr'), w); assert.equal(small('#gn', 'ibit'), 'по расчёту ' + w); assert.equal(small('#gn', 'hot_n'), 'не окупается'); assert.equal(small('#best', 'report'), 'на грани');
  assert.match(p.html, /покрыты у 2 из 6/);                              // уверенно окупаются только «окупается»: «скорее не…» в счёт не идёт
});
test('дневник: счёт новой версии отдельно, записи прежней — с её номером', () => {
  const rows = [{ name: 'Соседи', entry: '2026-12-28', exit: '2026-12-28', stamp: 'до срока', x: 0.4, version: null }, { name: 'Ночь', entry: '2026-12-23', exit: '2026-12-24', stamp: 'до срока', x: null, version: '1.0.0' }];
  let p = page(seven(6), { diary: { rows, count: { version: '1.1.0', since: '2026-12-28', all: 1, ok: 1, late: 0, missed: 0 } } }); assert.equal(p.el['#dy'].innerHTML.match(/по версии 1\.0\.0/g).length, 1); assert.match(p.el['#dn'].innerHTML, /^Счёт версии 1\.1\.0 с 28 дек: записей 1, до срока — 1/);
  p = page(seven(6), { diary: { rows, count: { version: '1.1.0', since: null, all: 0, ok: 0, late: 0, missed: 0 } } }); assert.match(p.el['#dn'].innerHTML, /^Счёт версии 1\.1\.0 начнётся с её первой записи\./);
});
test('замер вместо расчёта: пометка под шкалой, карточка ловушек и группа «Ждут данных» говорят о том, что есть', () => {
  const m = { cost_src: 'замер' }, p = page(seven(6), { more: { peers: m, ins: m, adr: m, report: { ...m, cost_text: 'по настоящим ценам аукциона', note: 'Деньги не доказаны.' } } });
  assert.match(p.el['#best'].innerHTML, /издержки пока по расчёту: «Фонды», «Стык» и «Перебалансировка»; у остальных — замер</); assert.match(page(seven(6), { more: { peers: m } }).el['#best'].innerHTML, /издержки пока по расчёту, кроме: «Соседи»</); assert.doesNotMatch(page(seven(7), { more: Object.fromEntries(BEST.map(b => [b[0], m])) }).el['#best'].innerHTML, /по расчёту/);
  assert.match(p.card('report'), /Издержки, замер по настоящим ценам аукциона/); assert.match(p.card('report'), /class="note">Деньги не доказаны\./); assert.match(p.card('cef'), /Издержки, расчёт/);
  assert.match(p.run(`NOTE.traps({ cost_src: 'замер' })`), /^Исполнение проверено на заявках близкого правила/); assert.match(p.run(`NOTE.traps({ cost_src: 'расчёт' })`), /ещё не измерены/); assert.doesNotMatch(readFileSync(new URL('../web/index.html', import.meta.url), 'utf8'), /не измерены заявки/);
});

/* Первый экран: заголовок обязан следовать за числом живых и за свежестью данных. app.js исполняется как есть, документ — подставной. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const code = readFileSync(new URL('../web/app.js', import.meta.url), 'utf8');
const NAMES = ['Соседи', 'Инсайдеры', 'Ночь', 'Утро', 'Фонды', 'Стык', 'Перебалансировка'];

function page(states, { gone = ['не виден', 'жив'], asof = '2026-12-22', now = '2026-12-23T02:00:00Z', closed = ['2026-12-25', '2027-01-01'], pays = [1, 1, 1, 0, 0, 0, 1] } = {}) {
  const el = {}, node = () => ({ innerHTML: '', textContent: '', className: '', dataset: {}, setAttribute() {}, addEventListener() {} });
  const document = { querySelector: s => el[s] ||= node(), querySelectorAll: () => [], getElementById: () => null, documentElement: { dataset: {} }, createElement: node };
  const box = vm.createContext({ document, addEventListener() {}, AbortSignal, Intl, console, setTimeout, location: { hash: '' }, window: {} });
  vm.runInContext(code, box);
  const rule = (grp, i, state, ok) => ({ id: grp + i, grp, name: grp === 'best' ? NAMES[i] : ['Ночь горячих', 'Вечер фонда'][i], state, s: 80, lo: ok ? 50 : 10, hi: 110, be: 30, cost_src: 'замер' });
  box.DATA = { closed, panel: { asof, rules: [...states.map((s, i) => rule('best', i, s, pays[i])), ...gone.map((s, i) => rule('gone', i, s, 1))] } };
  box.NOW = new Date(now).getTime();
  vm.runInContext('X = DATA; P = X.panel; { const g = gap; gap = t => g(t || new Date(NOW)); } hero();', box);
  return { html: el['#hero'].innerHTML, gap: vm.runInContext('gap()', box), h1: el['#hero'].innerHTML.match(/<h1>(.*?)<\/h1>/)[1], kick: el['#hero'].innerHTML.match(/class="kick[^>]*>(.*?)<\/div>/)[1] };
}
const seven = (n, rest = 'мало') => Array.from({ length: 7 }, (_, i) => i < n ? 'жив' : rest);

test('ноль живых: ни «живы», ни «окупаются», ни «не пропал»', () => {
  const p = page(seven(0));
  assert.match(p.h1, /Судить не по чему/); assert.doesNotMatch(p.html, /окупаются|уверенно покрыты|не видно/); assert.match(p.html, /0 из 7/);
});
test('живы трое из семи: сказано, что по остальным данных мало', () => {
  const p = page(seven(3)); assert.equal(p.h1, 'Живы 3 из 7, по остальным данных мало'); assert.match(p.kick, /^Данных мало: «Утро»/); assert.doesNotMatch(p.html, /окупаются/);
});
test('живы шестеро: деньги — отдельным счётом, обещаний нет', () => {
  const p = page(seven(6)); assert.equal(p.h1, 'Главные сигналы живы, но деньги уверенно дают только три'); assert.equal(p.kick, 'Пропажи пока не видно');
  assert.match(p.html, /По одному — «Перебалансировка» — данных мало\./); assert.doesNotMatch(p.html, /Большинство|никто|не пропал/);
});
test('живы и окупаются все', () => assert.equal(page(seven(7), { pays: Array(7).fill(1) }).h1, 'Главные сигналы живы и уверенно окупаются'));
test('пропажа и ослабление важнее счёта живых', () => {
  assert.equal(page(['не виден', ...seven(6)]).h1, 'Один из главных сигналов пропал'); assert.equal(page(seven(0, 'не виден')).h1, 'Все главные сигналы пропали');
  const p = page(['слабеет', ...seven(6)]); assert.equal(p.h1, 'Есть сигнал, который слабеет'); assert.match(p.kick, /^Слабеет: «Соседи»/);
});
test('среди провалившихся осенью есть живой — он назван', () => {
  assert.match(page(seven(6)).html, /жив «Вечер фонда», но остаётся на контроле; не виден «Ночь горячих»/); assert.match(page(seven(6), { gone: ['не виден', 'не виден'] }).html, /не видны «Ночь горячих», «Вечер фонда»\./);
});
test('нет данных три торговых дня — это главное сообщение, каким бы ни был счёт', () => {
  const p = page(seven(7), { now: '2026-12-29T02:00:00Z' });              // 28.12, 21:00 по Нью-Йорку: нет 23, 24 и 28 декабря
  assert.equal(p.gap, 3); assert.match(p.h1, /данных нет с 22\u00a0дек/); assert.equal(p.kick, 'Панель стоит'); assert.doesNotMatch(p.html, /Главные сигналы живы/);
});
test('счёт дней без данных: выходные и праздники не в счёт, сегодняшний день — после 20:00', () => {
  const g = now => page(seven(7), { now }).gap;
  assert.equal(g('2026-12-23T02:00:00Z'), 0); assert.equal(g('2026-12-24T00:30:00Z'), 0); assert.equal(g('2026-12-24T01:30:00Z'), 1); assert.equal(g('2026-12-28T15:00:00Z'), 2); assert.equal(g('2027-01-05T02:00:00Z'), 7);
});

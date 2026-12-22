/* Тема до первой отрисовки. С 20:00 до 07:00 по часам устройства страница открывается тёмной; дневной выбор при этом не затирается. */
(() => {
  const h = new Date().getHours(), night = h >= 20 || h < 7;
  let s = null;
  try { s = sessionStorage.getItem('t853-tonight') || (night ? 'dark' : localStorage.getItem('t853')); } catch (e) { /* память закрыта */ }
  document.documentElement.dataset.theme = s || (night || matchMedia('(prefers-color-scheme:dark)').matches ? 'dark' : 'light');
  window.t853 = {
    toggle() {
      const v = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark', n = new Date().getHours();
      document.documentElement.dataset.theme = v;
      try { n >= 20 || n < 7 ? sessionStorage.setItem('t853-tonight', v) : localStorage.setItem('t853', v); } catch (e) { /* память закрыта */ }
    },
  };
})();

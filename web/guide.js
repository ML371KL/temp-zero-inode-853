'use strict';
const T = document.getElementById('theme'), tt = () => { T.textContent = document.documentElement.dataset.theme === 'dark' ? 'Светлая' : 'Тёмная'; };
tt(); T.onclick = () => { window.t853.toggle(); tt(); };

// Run before stylesheets so the first paint already uses the chosen palette.
(function () {
  'use strict';
  const system = window.matchMedia('(prefers-color-scheme: dark)');
  const key = 'giftbridge.theme';
  let mode;
  let picker;

  function apply(value) {
    mode = ['light', 'dark'].includes(value) ? value : 'system';
    document.documentElement.dataset.theme = mode === 'system'
      ? (system.matches ? 'dark' : 'light') : mode;
    if (picker) picker.value = mode;
  }

  try { apply(localStorage.getItem(key)); }
  catch { apply('system'); }

  system.addEventListener('change', () => apply(mode));
  window.addEventListener('storage', event => {
    if (event.key === key || event.key === null) apply(event.newValue);
  });
  document.addEventListener('DOMContentLoaded', () => {
    picker = document.querySelector('[data-theme-picker]');
    if (!picker) return;
    picker.value = mode;
    picker.addEventListener('change', () => {
      apply(picker.value);
      try { localStorage.setItem(key, mode); }
      catch { /* Storage may be disabled in private browsing. */ }
    });
  });
})();

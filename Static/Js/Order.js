/* 下单页：商品选择与金额联动 */
(function () {
  'use strict';

  function money(cents) {
    const value = cents / 100;
    return '¥' + (Number.isInteger(value)
      ? value.toLocaleString('zh-CN')
      : value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
  }

  function init() {
    const form = document.querySelector('.order-form');
    if (!form) return;

    const radios = form.querySelectorAll('input[name="product_id"]');
    const qtyInput = form.querySelector('#quantity');
    const sumName = document.getElementById('sumName');
    const sumSub = document.getElementById('sumSub');
    const sumUnit = document.getElementById('sumUnit');
    const sumQty = document.getElementById('sumQty');
    const sumTotal = document.getElementById('sumTotal');
    if (!radios.length || !qtyInput) return;

    function clampQty() {
      qtyInput.value = Math.max(1, Math.min(10, parseInt(qtyInput.value || '1', 10) || 1));
    }

    function sync() {
      const picked = form.querySelector('input[name="product_id"]:checked');
      if (!picked) return;
      clampQty();
      const qty = parseInt(qtyInput.value, 10) || 1;
      document.querySelectorAll('.product-option').forEach(function (label) {
        const input = label.querySelector('input');
        label.classList.toggle('is-selected', !!input && input.checked);
      });
      if (sumName) sumName.textContent = picked.dataset.name || '';
      if (sumSub) sumSub.textContent = picked.dataset.subtitle || '';
      if (sumUnit) sumUnit.textContent = money(parseInt(picked.dataset.price, 10) || 0);
      if (sumQty) sumQty.textContent = qty;
      if (sumTotal) sumTotal.textContent = money((parseInt(picked.dataset.price, 10) || 0) * qty);
    }

    radios.forEach(function (radio) { radio.addEventListener('change', sync); });

    form.querySelectorAll('.qty-btn').forEach(function (button) {
      button.addEventListener('click', function () {
        const delta = parseInt(button.dataset.qty, 10) || 0;
        qtyInput.value = (parseInt(qtyInput.value || '1', 10) || 1) + delta;
        clampQty();
        sync();
      });
    });
    qtyInput.addEventListener('input', sync);
    qtyInput.addEventListener('change', sync);

    form.addEventListener('submit', function () {
      const submit = form.querySelector('button[type="submit"]');
      if (!submit) return;
      submit.classList.add('is-loading');
      submit.disabled = true;
      submit.setAttribute('aria-busy', 'true');
      const label = submit.querySelector('[data-loading]');
      if (label) label.textContent = label.dataset.loading;
    });

    sync();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();

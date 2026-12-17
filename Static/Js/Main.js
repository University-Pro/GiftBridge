/* GiftBridge — 全站交互 */
(function () {
  'use strict';

  const en = document.documentElement.lang === 'en';
  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  function showToast(message, type, timeout) {
    type = type || 'success';
    let stack = document.getElementById('toastStack');
    if (!stack) {
      stack = document.createElement('div');
      stack.id = 'toastStack';
      stack.className = 'toast-stack';
      stack.setAttribute('role', 'status');
      stack.setAttribute('aria-live', 'polite');
      document.body.appendChild(stack);
    }
    const toast = document.createElement('div');
    toast.className = 'toast toast--' + type;
    const dot = document.createElement('span');
    dot.className = 'toast-dot';
    dot.setAttribute('aria-hidden', 'true');
    const text = document.createElement('span');
    text.className = 'toast-text';
    text.textContent = message;
    const close = document.createElement('button');
    close.className = 'toast-close';
    close.type = 'button';
    close.setAttribute('aria-label', en ? 'Dismiss' : '关闭提示');
    close.textContent = '×';
    toast.appendChild(dot);
    toast.appendChild(text);
    toast.appendChild(close);
    stack.appendChild(toast);

    function dismiss() {
      if (toast.classList.contains('is-leaving')) return;
      toast.classList.add('is-leaving');
      window.setTimeout(function () { toast.remove(); }, 300);
    }
    close.addEventListener('click', dismiss);
    window.setTimeout(dismiss, timeout || 5600);
  }
  window.showToast = showToast;

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (err) { /* 回退到 execCommand */ }
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.left = '-9999px';
    document.body.appendChild(area);
    area.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (err) { ok = false; }
    area.remove();
    return ok;
  }

  ready(function () {
    /* ---------- 导航滚动状态 ---------- */
    const nav = document.getElementById('siteNav');
    function onScroll() {
      if (nav) nav.classList.toggle('is-scrolled', window.scrollY > 10);
    }
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });

    /* ---------- 移动端菜单 ---------- */
    const navToggle = document.getElementById('navToggle');
    const navLinks = document.getElementById('navLinks');
    if (navToggle && navLinks) {
      navToggle.addEventListener('click', function (event) {
        event.stopPropagation();
        const language = document.querySelector('[data-lang-switch].is-open .lang-btn');
        if (language) language.click();
        const open = navLinks.classList.toggle('is-open');
        navToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
        if (open && event.detail === 0) navLinks.querySelector('a')?.focus();
      });
      navLinks.addEventListener('click', function (event) {
        if (event.target.closest('a')) {
          navLinks.classList.remove('is-open');
          navToggle.setAttribute('aria-expanded', 'false');
        }
      });
      document.addEventListener('click', function (event) {
        if (!navLinks.classList.contains('is-open')) return;
        if (event.target.closest('#siteNav')) return;
        navLinks.classList.remove('is-open');
        navToggle.setAttribute('aria-expanded', 'false');
      });
    }

    /* ---------- 后台侧边栏 ---------- */
    const adminToggle = document.getElementById('adminMenuToggle');
    const adminSidebar = document.getElementById('adminSidebar');
    if (adminToggle && adminSidebar) {
      adminToggle.addEventListener('click', function (event) {
        event.stopPropagation();
        const open = adminSidebar.classList.toggle('is-open');
        adminToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
        if (open && event.detail === 0) adminSidebar.querySelector('a')?.focus();
      });
      adminSidebar.addEventListener('click', function (event) {
        if (event.target.closest('a') && window.innerWidth <= 1024) {
          adminSidebar.classList.remove('is-open');
          adminToggle.setAttribute('aria-expanded', 'false');
        }
      });
      document.addEventListener('click', function (event) {
        if (!adminSidebar.classList.contains('is-open')) return;
        if (event.target.closest('#adminSidebar') || event.target.closest('#adminMenuToggle')) return;
        adminSidebar.classList.remove('is-open');
        adminToggle.setAttribute('aria-expanded', 'false');
      });
    }

    document.addEventListener('keydown', event => {
      if (event.key !== 'Escape') return;
      for (const [panel, trigger] of [[navLinks, navToggle], [adminSidebar, adminToggle]]) {
        if (!panel || !panel.classList.contains('is-open')) continue;
        panel.classList.remove('is-open');
        trigger.setAttribute('aria-expanded', 'false');
        trigger.focus();
      }
    });

    /* ---------- 提示条关闭与自动消失 ---------- */
    document.addEventListener('click', function (event) {
      const close = event.target.closest('.toast-close');
      if (!close) return;
      const toast = close.closest('.toast');
      if (!toast) return;
      toast.classList.add('is-leaving');
      window.setTimeout(function () { toast.remove(); }, 280);
    });
    document.querySelectorAll('.toast').forEach(function (toast) {
      if (toast.closest('.toast-stack--admin')) return;
      window.setTimeout(function () {
        if (!toast.isConnected) return;
        toast.classList.add('is-leaving');
        window.setTimeout(function () { toast.remove(); }, 280);
      }, 6500);
    });

    /* ---------- 复制 ---------- */
    document.addEventListener('click', async function (event) {
      const trigger = event.target.closest('[data-copy]');
      if (!trigger) return;
      event.preventDefault();
      const ok = await copyText(trigger.getAttribute('data-copy') || '');
      showToast(ok ? (en ? 'Copied' : '已复制到剪贴板') : (en ? 'Copy failed. Please copy manually.' : '复制失败，请手动选择后复制'), ok ? 'success' : 'error', 2600);
    });

    /* ---------- 需要确认的表单 ---------- */
    document.addEventListener('submit', function (event) {
      const form = event.target;
      const message = form.getAttribute && form.getAttribute('data-confirm');
      if (message && !window.confirm(message)) {
        event.preventDefault();
      }
    });

    /* ---------- 语言切换下拉 ---------- */
    document.querySelectorAll('[data-lang-switch]').forEach(function (Wrap) {
      const Btn = Wrap.querySelector('.lang-btn');
      if (!Btn) return;
      Btn.addEventListener('click', function (Event) {
        Event.stopPropagation();
        if (navLinks && navLinks.classList.contains('is-open')) navToggle.click();
        const Open = Wrap.classList.toggle('is-open');
        Btn.setAttribute('aria-expanded', Open ? 'true' : 'false');
      });
      document.addEventListener('click', function (Event) {
        if (!Wrap.classList.contains('is-open')) return;
        if (Event.target.closest('[data-lang-switch]')) return;
        Wrap.classList.remove('is-open');
        Btn.setAttribute('aria-expanded', 'false');
      });
      document.addEventListener('keydown', function (Event) {
        if (Event.key === 'Escape' && Wrap.classList.contains('is-open')) {
          Wrap.classList.remove('is-open');
          Btn.setAttribute('aria-expanded', 'false');
          Btn.focus();
        }
      });
    });

    /* ---------- 导航阅读进度条 ---------- */
    const Progress = document.getElementById('navProgress');
    if (Progress) {
      let RailFrame = null;
      function PaintProgress() {
        const ScrollTop = window.scrollY;
        const Height = document.documentElement.scrollHeight - window.innerHeight;
        const Ratio = Height > 0 ? Math.min(1, ScrollTop / Height) : 0;
        Progress.style.width = (Ratio * 100).toFixed(2) + '%';
        RailFrame = null;
      }
      window.addEventListener('scroll', function () {
        if (RailFrame !== null) return;
        RailFrame = window.requestAnimationFrame(PaintProgress);
      }, { passive: true });
      PaintProgress();
    }

  });
})();

/* 管理后台：文件提示、防重复提交、付款提醒 */
(function () {
  'use strict';

  function InitAlerts() {
    const CountEl = document.getElementById('ClaimAlertCount');
    const LinkEl = document.getElementById('ClaimAlertLink');
    const EnableBtn = document.getElementById('EnableNotify');
    const Url = document.body.dataset.alertsUrl;
    if (!CountEl || !Url) return;

    let LastLatest = null;
    let Started = false;

    function Beep() {
      try {
        const Ctx = new (window.AudioContext || window.webkitAudioContext)();
        const Osc = Ctx.createOscillator();
        const Gain = Ctx.createGain();
        Osc.type = 'sine';
        Osc.frequency.value = 880;
        Gain.gain.setValueAtTime(0.0001, Ctx.currentTime);
        Gain.gain.exponentialRampToValueAtTime(0.12, Ctx.currentTime + 0.02);
        Gain.gain.exponentialRampToValueAtTime(0.0001, Ctx.currentTime + 0.6);
        Osc.connect(Gain);
        Gain.connect(Ctx.destination);
        Osc.start();
        Osc.stop(Ctx.currentTime + 0.65);
        window.setTimeout(function () { Ctx.close(); }, 1200);
      } catch (Err) { /* 浏览器限制自动播放时忽略 */ }
    }

    function Notify(Data) {
      if (window.showToast) {
        window.showToast('客户已标记付款：' + Data.order_no + ' ' + Data.total + '，请核对收款', 'success', 12000);
      }
      Beep();
      if ('Notification' in window && Notification.permission === 'granted') {
        try {
          new Notification('新的付款待确认', {
            body: Data.order_no + ' · ' + Data.total,
            tag: 'giftbridge-claim',
          });
        } catch (Err) { /* ignore */ }
      }
    }

    async function Poll() {
      try {
        const Resp = await fetch(Url, {
          headers: { Accept: 'application/json' },
          cache: 'no-store',
        });
        if (!Resp.ok) return;
        const Data = await Resp.json();
        CountEl.textContent = Data.count;
        if (LinkEl) LinkEl.classList.toggle('has-alerts', Data.count > 0);
        if (!Started) {
          LastLatest = Data.latest;
          Started = true;
          return;
        }
        if (Data.latest && Data.latest !== LastLatest) {
          LastLatest = Data.latest;
          Notify(Data);
        }
      } catch (Err) { /* 网络异常时静默重试 */ }
    }

    if (EnableBtn) {
      if (!('Notification' in window) || Notification.permission === 'granted') {
        EnableBtn.hidden = true;
      }
      EnableBtn.addEventListener('click', async function () {
        try {
          const Permission = await Notification.requestPermission();
          if (Permission === 'granted') {
            EnableBtn.hidden = true;
            if (window.showToast) window.showToast('桌面通知已开启', 'success');
          }
        } catch (Err) { /* ignore */ }
      });
    }

    Poll();
    window.setInterval(Poll, 30000);
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) Poll();
    });
  }

  function init() {
    // 文件选择后显示已选数量
    document.querySelectorAll('input[type="file"][multiple]').forEach(function (input) {
      input.addEventListener('change', function () {
        const hint = input.parentElement.querySelector('.field-hint');
        if (!hint) return;
        const count = input.files ? input.files.length : 0;
        if (count > 0) {
          hint.dataset.original = hint.dataset.original || hint.textContent;
          hint.textContent = '已选择 ' + count + ' 个文件，保存后上传。';
        } else if (hint.dataset.original) {
          hint.textContent = hint.dataset.original;
        }
      });
    });

    // 表单提交防重复点击
    document.querySelectorAll('form').forEach(function (form) {
      form.addEventListener('submit', function () {
        const button = form.querySelector('button[type="submit"]');
        if (!button || button.dataset.submitting === '1') return;
        button.dataset.submitting = '1';
        window.setTimeout(function () {
          button.dataset.submitting = '0';
          button.disabled = false;
          button.classList.remove('is-loading');
        }, 8000);
        button.classList.add('is-loading');
      });
    });

    InitAlerts();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();

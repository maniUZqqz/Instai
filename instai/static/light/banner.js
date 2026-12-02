/**
 * نوارِ «حالتِ سبک» برای InstAIِ روی سرور (بدونِ کارت گرافیک): یک نوارِ باریکِ پایینِ صفحه می‌گوید ساختِ متن/تصویر/صدا/ویدئو روی کامپیوترِ گرافیکی اجرا می‌شود،
 * وقتی سرور برای یک کارِ سازنده جواب ۵۰۳ با کدِ `gpu_pc_only` می‌دهد همان جمله به‌صورتِ یک پیامِ گذرا نشان داده می‌شود (حتی اگر آن صفحه خطا را نمایش ندهد)،
 * و جملهٔ «کارگر اجرا نیست؛ START.bat را اجرا کنید» (که برای رایانهٔ مالک درست است و روی سرور گمراه‌کننده) را با توضیحِ حالتِ سبک عوض می‌کند.
 * این فایل را `core/insight.inject_scripts` فقط در حالتِ سبک به صفحه می‌چسباند؛ منبعِ React و ساختِ آن تغییر نکرده است. متن‌ها از `/api/system/mode` می‌آیند.
 * نوار بالای نوارِ رضایتِ ردیاب (`#nmi-banner`) می‌نشیند تا روی هم نیفتند. زبان: کلیدِ `instai.lang` در localStorage؛ `en` ⇒ انگلیسی، وگرنه فارسی (راست‌به‌چپ).
 */
(function () {
  'use strict';
  var STORE_KEY = 'instai_light_banner_closed';
  var WORKER_MARK = 'START.bat';     // the UI's «worker is not running; run START.bat» sentence (frontend/src/i18n/fa.ts: dash.worker_down, mon.worker_down)

  var texts = { message_fa: 'این بخش روی کامپیوترِ گرافیکی اجرا می‌شود.', message_en: 'This part runs on the graphics computer.',
                banner_fa: '', banner_en: '', worker_fa: '', worker_en: '' };

  /** زبانِ فعلیِ رابط: 'en' یا 'fa' (همان کلیدِ `instai.lang` که خودِ برنامه در localStorage می‌گذارد؛ نبودش ⇒ فارسی). */
  function lang() {
    try { return localStorage.getItem('instai.lang') === 'en' ? 'en' : 'fa'; } catch (e) { return 'fa'; }
  }

  /** یک المانِ ثابت (position: fixed) با سبکِ مشترکِ نوار و پیامِ گذرا می‌سازد؛ `data-base` فاصلهٔ پایهٔ آن از پایینِ صفحه است. */
  function box(id, bottom) {
    var el = document.createElement('div');
    el.id = id;
    el.setAttribute('role', 'status');
    el.setAttribute('data-base', String(bottom));
    el.dir = lang() === 'en' ? 'ltr' : 'rtl';
    el.style.cssText = 'position:fixed;inset-inline:12px;bottom:' + bottom + 'px;z-index:2147482990;margin:0 auto;max-width:720px;' +
      'padding:8px 14px;border-radius:10px;font:13px/1.7 Vazirmatn,Tahoma,sans-serif;background:#fff4d6;color:#4a3500;' +
      'border:1px solid #e0b84a;box-shadow:0 2px 10px rgba(0,0,0,.18);display:flex;gap:10px;align-items:center;';
    return el;
  }

  /** نوار و پیامِ گذرا را بالای نوارِ رضایتِ ردیاب نگه می‌دارد (آن نوار پایینِ صفحه است و تا انتخابِ کاربر می‌ماند). */
  function place() {
    var c = document.getElementById('nmi-banner');
    var lift = c ? c.offsetHeight + 12 : 0;
    var ids = ['instai-light-banner', 'instai-light-toast'];
    for (var i = 0; i < ids.length; i++) {
      var el = document.getElementById(ids[i]);
      if (el) el.style.bottom = (parseInt(el.getAttribute('data-base'), 10) + lift) + 'px';
    }
  }

  /** نوارِ دائمیِ حالتِ سبک را (اگر کاربر نبسته باشد) به صفحه می‌افزاید. */
  function showBanner(text) {
    try { if (sessionStorage.getItem(STORE_KEY) === '1') return; } catch (e) { /* storage may be blocked */ }
    if (document.getElementById('instai-light-banner')) return;
    var el = box('instai-light-banner', 8);
    var span = document.createElement('span');
    span.style.flex = '1';
    span.textContent = text;
    var close = document.createElement('button');
    close.type = 'button';
    close.textContent = '×';
    close.setAttribute('aria-label', lang() === 'en' ? 'Close' : 'بستن');
    close.style.cssText = 'border:0;background:transparent;font-size:18px;line-height:1;cursor:pointer;color:inherit;';
    close.onclick = function () {
      try { sessionStorage.setItem(STORE_KEY, '1'); } catch (e) { /* ignore */ }
      el.remove();
    };
    el.appendChild(span);
    el.appendChild(close);
    document.body.appendChild(el);
    place();
  }

  var lastToast = 0;
  /** پیامِ گذرای «این بخش روی کامپیوترِ گرافیکی اجرا می‌شود» را ۵ ثانیه نشان می‌دهد (حداکثر یکی در هر ۴ ثانیه). */
  function toast(text) {
    var now = Date.now();
    if (now - lastToast < 4000) return;
    lastToast = now;
    var el = box('instai-light-toast', 64);
    el.style.background = '#fde8e8';
    el.style.color = '#5a1010';
    el.style.borderColor = '#e08a8a';
    el.textContent = text;
    document.body.appendChild(el);
    place();
    setTimeout(function () { el.remove(); }, 5000);
  }

  /** `window.fetch` را می‌پوشاند: پاسخِ ۵۰۳ با کدِ gpu_pc_only ⇒ پیامِ گذرا. پاسخ را دست‌نخورده به برنامه برمی‌گرداند. */
  function watchFetch() {
    if (!window.fetch || window.__instaiLightFetch) return;
    window.__instaiLightFetch = true;
    var orig = window.fetch;
    window.fetch = function () {
      return orig.apply(this, arguments).then(function (res) {
        try {
          if (res && res.status === 503) {
            res.clone().json().then(function (j) {
              if (j && j.error && j.error.code === 'gpu_pc_only') toast(lang() === 'en' ? texts.message_en : texts.message_fa);
            }).catch(function () { /* not JSON: ignore */ });
          }
        } catch (e) { /* never break the app */ }
        return res;
      });
    };
  }

  /** هر متنِ داخلِ برنامه که «START.bat» دارد (جملهٔ «کارگر اجرا نیست») را با توضیحِ حالتِ سبک عوض می‌کند؛ فقط گرهٔ متنیِ همان جمله را. */
  function fixWorkerText() {
    var root = document.getElementById('root');
    var want = lang() === 'en' ? texts.worker_en : texts.worker_fa;
    if (!root || !want) return;
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
    var n;
    while ((n = walker.nextNode())) {
      if (n.nodeValue && n.nodeValue.indexOf(WORKER_MARK) >= 0 && n.nodeValue !== want) n.nodeValue = want;
    }
  }

  /** `fixWorkerText` را با تأخیرِ کوتاه و پشتِ سرِ هم‌نیفتادن صدا می‌زند (رابط مدام دوباره‌رندر می‌شود). */
  function watchWorkerText() {
    var root = document.getElementById('root');
    if (!root || !window.MutationObserver) return;
    var timer = null;
    new MutationObserver(function () {
      if (timer) return;
      timer = setTimeout(function () { timer = null; fixWorkerText(); }, 250);
    }).observe(root, { childList: true, subtree: true, characterData: true });
    fixWorkerText();
  }

  /** نقطهٔ شروع: حالتِ سرور را می‌پرسد؛ فقط اگر «سبک» بود نوار، پوششِ fetch و اصلاحِ جملهٔ کارگر را روشن می‌کند. */
  function start() {
    fetch('/api/system/mode', { credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(function (j) {
      if (!j || !j.light) return;
      for (var k in texts) if (j[k]) texts[k] = j[k];
      watchFetch();
      showBanner(lang() === 'en' ? texts.banner_en : texts.banner_fa);
      watchWorkerText();
      setInterval(place, 700);
    }).catch(function () { /* the API is down: nothing to show */ });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();

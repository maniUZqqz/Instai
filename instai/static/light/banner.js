/**
 * نوارِ «حالتِ سبک» برای InstAIِ روی سرور (بدونِ کارت گرافیک): یک نوارِ باریکِ پایینِ صفحه می‌گوید ساختِ متن/تصویر/صدا/ویدئو روی کامپیوترِ گرافیکی اجرا می‌شود،
 * وقتی سرور برای یک کارِ سازنده جواب ۵۰۳ با کدِ `gpu_pc_only` می‌دهد همان جمله به‌صورتِ یک پیامِ گذرا نشان داده می‌شود (حتی اگر آن صفحه خطا را نمایش ندهد)،
 * و دو جملهٔ رابط که فقط برای رایانهٔ مالک (`START.bat`) درست‌اند و روی سرور گمراه‌کننده (جملهٔ «کارگر اجرا نیست؛ START.bat را اجرا کنید» و توضیحِ «نصب خودکار با هر بار START.bat» در صفحهٔ Remotion)
 * را با توضیحِ حالتِ سبک عوض می‌کند. ⚠ فقط همین جمله‌های شناخته‌شده (`RULES`) عوض می‌شوند؛ پیش‌تر هر متنی که «START.bat» داشت عوض می‌شد و مثلاً یک خطِ «چه چیزی تازه است» را می‌خورد.
 * این فایل را `core/insight.inject_scripts` فقط در حالتِ سبک به صفحه می‌چسباند؛ منبعِ React و ساختِ آن تغییر نکرده است. متن‌ها از `/api/system/mode` می‌آیند.
 * زبان: کلیدِ `instai.lang` در localStorage؛ `en` ⇒ انگلیسی، وگرنه فارسی (راست‌به‌چپ).
 */
(function () {
  'use strict';
  var STORE_KEY = 'instai_light_banner_closed';
  var REMOTION_FA = 'حالتِ سبکِ سرور: ساختِ ویدئو با Remotion و نصبِ ابزارهایش روی این سرور انجام نمی‌شود (حافظهٔ کم، بدونِ کارت گرافیک)؛ پیش‌نمایش در همین صفحه کار می‌کند و ساختِ فایلِ ویدئو روی کامپیوترِ گرافیکی انجام می‌شود.';
  var REMOTION_EN = 'Light server mode: building video files with Remotion (and installing its tools) does not run on this server (little memory, no graphics card); the preview works on this page and the video file is built on the graphics computer.';
  /** جمله‌های رابطِ مخصوصِ رایانهٔ مالک: `fa`/`en` = متنِ دقیقِ رابط (frontend/src/i18n)، `exact` = تمامِ متنِ گره یا فقط آغازِ آن، `to()` = متنِ جایگزین. آزمونِ `test_the_worker_sentence_marker_still_matches_the_ui_text` یکی‌بودنِ این متن‌ها با رابط را می‌سنجد. */
  var RULES = [
    { fa: 'کارگر اجرا نیست؛ START.bat را اجرا کنید. تا آن موقع هیچ کاری پیش نمی‌رود.', en: 'The worker is not running; start START.bat. Nothing progresses until then.', exact: true,
      to: function () { return lang() === 'en' ? texts.worker_en : texts.worker_fa; } },
    { fa: 'نصب خودکار با هر بار START.bat شروع می‌شود', en: 'The setup starts by itself with every START.bat', exact: false,
      to: function () { return lang() === 'en' ? REMOTION_EN : REMOTION_FA; } }
  ];

  var texts = { message_fa: 'این بخش روی کامپیوترِ گرافیکی اجرا می‌شود.', message_en: 'This part runs on the graphics computer.',
                banner_fa: '', banner_en: '', worker_fa: '', worker_en: '' };

  /** زبانِ فعلیِ رابط: 'en' یا 'fa' (همان کلیدِ `instai.lang` که خودِ برنامه در localStorage می‌گذارد؛ نبودش ⇒ فارسی). */
  function lang() {
    try { return localStorage.getItem('instai.lang') === 'en' ? 'en' : 'fa'; } catch (e) { return 'fa'; }
  }

  /** یک المانِ ثابت (position: fixed) با سبکِ مشترکِ نوار و پیامِ گذرا می‌سازد؛ `bottom` فاصلهٔ آن از پایینِ صفحه است. */
  function box(id, bottom) {
    var el = document.createElement('div');
    el.id = id;
    el.setAttribute('role', 'status');
    el.dir = lang() === 'en' ? 'ltr' : 'rtl';
    el.style.cssText = 'position:fixed;inset-inline:12px;bottom:' + bottom + 'px;z-index:2147482990;margin:0 auto;max-width:720px;' +
      'padding:8px 14px;border-radius:10px;font:13px/1.7 Vazirmatn,Tahoma,sans-serif;background:#fff4d6;color:#4a3500;' +
      'border:1px solid #e0b84a;box-shadow:0 2px 10px rgba(0,0,0,.18);display:flex;gap:10px;align-items:center;';
    return el;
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

  /** گره‌های متنیِ رابط را می‌گردد و فقط جمله‌هایی را که با یکی از `RULES` یکی‌اند با توضیحِ حالتِ سبک عوض می‌کند؛ هر متنِ دیگر (حتی اگر «START.bat» داشته باشد) دست‌نخورده می‌ماند. */
  function fixWorkerText() {
    var root = document.getElementById('root');
    if (!root) return;
    var en = lang() === 'en';
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
    var n;
    while ((n = walker.nextNode())) {
      var v = n.nodeValue ? n.nodeValue.trim() : '';
      if (!v || v.indexOf('START.bat') < 0) continue;       // only a sentence that mentions the PC launcher can be one of the rules
      for (var i = 0; i < RULES.length; i++) {
        var r = RULES[i], mark = en ? r.en : r.fa;
        if (r.exact ? v === mark : v.indexOf(mark) === 0) {
          var want = r.to();
          if (want && n.nodeValue !== want) n.nodeValue = want;
          break;
        }
      }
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

  /** نقطهٔ شروع: حالتِ سرور را می‌پرسد؛ فقط اگر «سبک» بود نوار، پوششِ fetch و اصلاحِ جمله‌های مخصوصِ رایانهٔ مالک را روشن می‌کند. */
  function start() {
    fetch('/api/system/mode', { credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(function (j) {
      if (!j || !j.light) return;
      for (var k in texts) if (j[k]) texts[k] = j[k];
      watchFetch();
      showBanner(lang() === 'en' ? texts.banner_en : texts.banner_fa);
      watchWorkerText();
    }).catch(function () { /* the API is down: nothing to show */ });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();

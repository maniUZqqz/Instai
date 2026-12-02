/**
 * رفعِ یک ایرادِ کوچکِ ردیابِ nm_insight نسخهٔ ۱٫۰٫۲ برای «ضبط نشست» (فقط وقتی مالک ضبط را روشن کند به کار می‌آید): ردیاب بخش‌های ضبط را با `fetch(..., {keepalive: true})` می‌فرستد،
 * ولی مرورگر برای keepalive بدنهٔ بزرگ‌تر از ۶۴ کیلوبایت را بی‌صدا رد می‌کند («Failed to fetch») و عکسِ اولِ یک صفحهٔ واقعی (React) از این بزرگ‌تر است؛ پس هیچ ضبطی نمی‌رسید.
 * این فایل `window.fetch` را می‌پوشاند: فقط برای آدرس‌های `/insight/` و بدنهٔ بزرگ‌تر از ۶۰ هزار نویسه، `keepalive` را برمی‌دارد (درخواست همان‌طور ارسال می‌شود).
 * رفتارِ درخواست‌های کوچک و همهٔ آدرس‌های دیگر دست‌نخورده است. وقتی بستهٔ nm_insight خودش درست شد این فایل و تگِ آن در `core/insight.script_tags` را بردارید.
 * `core/insight.inject_scripts` آن را پیش از `/insight/t.js` به صفحه می‌چسباند.
 */
(function () {
  'use strict';
  var orig = window.fetch;
  if (!orig || window.__instaiKeepaliveFix) return;
  window.__instaiKeepaliveFix = true;
  /** بدنهٔ بزرگ‌تر از مرزِ keepalive به `/insight/` را بدونِ keepalive می‌فرستد؛ بقیه را همان‌طور رد می‌کند. */
  window.fetch = function (url, opts) {
    try {
      if (opts && opts.keepalive && typeof opts.body === 'string' && opts.body.length > 60000 && String(url).indexOf('/insight/') >= 0) {
        var o = {};
        for (var k in opts) o[k] = opts[k];
        o.keepalive = false;
        opts = o;
      }
    } catch (e) { /* never break the page */ }
    return orig.call(this, url, opts);
  };
})();

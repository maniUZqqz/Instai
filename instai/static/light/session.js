/**
 * دکمهٔ کاربر روی سرور: نامِ کسی که وارد شده، پیوندِ «مدیریت» (اگر مدیر است) و «خروج». اگر ورود تمام شده باشد (۴۰۱ با کدِ login_required) صفحهٔ ورود را باز می‌کند.
 * این فایل را `core/insight.script_tags` فقط وقتی `settings.SITE_LOGIN` روشن است به صفحه می‌چسباند؛ منبعِ React تغییر نکرده است.
 */
(function () {
  'use strict';
  /** زبانِ رابط، همان کلیدِ خودِ برنامه. */
  function en() { try { return localStorage.getItem('instai.lang') === 'en'; } catch (e) { return false; } }
  /** به صفحهٔ ورود می‌رود و بعد از ورود به همین‌جا برمی‌گردد. */
  function toLogin() { location.href = '/login/?next=' + encodeURIComponent(location.pathname + location.search); }

  var orig = window.fetch;
  if (orig) window.fetch = function () {
    return orig.apply(this, arguments).then(function (res) {
      if (res && res.status === 401) res.clone().json().then(function (j) {
        if (j && j.error && j.error.code === 'login_required') toLogin();
      }).catch(function () { /* not our answer */ });
      return res;
    });
  };

  /** یک پیوند در منوی کوچک. */
  function link(text, href) {
    var a = document.createElement('a');
    a.href = href; a.textContent = text;
    a.style.cssText = 'display:block;padding:7px 14px;color:inherit;text-decoration:none;white-space:nowrap;';
    return a;
  }

  /** دکمه و منو را می‌سازد. */
  function show(me) {
    var box = document.createElement('details');
    box.id = 'instai-user';
    box.dir = en() ? 'ltr' : 'rtl';
    box.style.cssText = 'position:fixed;left:12px;bottom:12px;z-index:2147482980;font:13px/1.7 Vazirmatn,Tahoma,sans-serif;color:#1c1b2e;';
    var head = document.createElement('summary');
    head.textContent = me.username.slice(0, 1).toUpperCase();
    head.title = me.username;
    head.setAttribute('aria-label', (en() ? 'Account: ' : 'کاربر: ') + me.username);
    head.style.cssText = 'list-style:none;width:34px;height:34px;border-radius:50%;display:grid;place-items:center;cursor:pointer;background:#5b4be0;color:#fff;font-weight:700;box-shadow:0 2px 8px rgba(0,0,0,.25);';
    var menu = document.createElement('div');
    menu.style.cssText = 'position:absolute;left:0;bottom:42px;background:#fff;border:1px solid #d9d8e8;border-radius:10px;padding:6px 0;box-shadow:0 4px 16px rgba(0,0,0,.2);';
    var who = document.createElement('div');
    who.textContent = me.username;
    who.style.cssText = 'padding:4px 14px;color:#676580;';
    menu.appendChild(who);
    if (me.staff) menu.appendChild(link(en() ? 'Management' : 'مدیریت، کاربرها و رمزها', '/admin/'));
    menu.appendChild(link(en() ? 'Sign out' : 'خروج', '/logout/'));
    box.appendChild(head); box.appendChild(menu);
    document.body.appendChild(box);
  }

  /** نامِ کاربر را می‌پرسد. */
  function start() {
    fetch('/login/me/', { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (me) { if (me && me.username) show(me); }).catch(function () { /* nothing to show */ });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();

/**
 * نخِ آزمونِ banner.js (حالتِ سبک): آن را بدونِ مرورگر و با یک DOM ساختگی اجرا می‌کند و متنِ گره‌ها را پس از اصلاحِ جمله‌ها چاپ می‌کند.
 * استفاده:  node banner_harness.js <مسیر banner.js> '{"nodes":["متن۱","متن۲"],"lang":"fa|en"}'   ⇒ خروجی: آرایهٔ JSON از متنِ گره‌ها.
 */
'use strict';
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync(process.argv[2], 'utf8');
const sc = JSON.parse(process.argv[3] || '{}');
const nodes = (sc.nodes || []).map((v) => ({ nodeValue: v }));
const root = {};
const store = { 'instai.lang': sc.lang || 'fa' };
const mode = { light: true, message_fa: 'پیام', message_en: 'msg', banner_fa: 'نوار', banner_en: 'bar',
  worker_fa: 'حالتِ سبکِ سرور: اینجا کارگر اجرا نمی‌شود؛ این بخش روی کامپیوترِ گرافیکی اجرا می‌شود.',
  worker_en: 'Light server mode: no worker runs here; this part runs on the graphics computer.' };
const el = () => ({ style: {}, setAttribute() {}, appendChild() {}, remove() {}, set textContent(v) {}, });
const sandbox = {
  document: {
    readyState: 'complete', body: { appendChild() {} }, addEventListener() {},
    getElementById: (id) => (id === 'root' ? root : null),
    createElement: el,
    createTreeWalker: () => { let i = -1; return { nextNode() { i += 1; return i < nodes.length ? nodes[i] : null; } }; },
  },
  NodeFilter: { SHOW_TEXT: 4 },
  MutationObserver: class { observe() {} },
  localStorage: { getItem: (k) => (k in store ? store[k] : null) },
  sessionStorage: { getItem: () => null, setItem() {} },
  fetch: () => Promise.resolve({ json: () => Promise.resolve(mode) }),
  setTimeout() { return 0; },
  Date,
};
sandbox.window = sandbox;
vm.createContext(sandbox);
vm.runInContext(code, sandbox, { filename: 'banner.js' });
setImmediate(() => setImmediate(() => { process.stdout.write(JSON.stringify(nodes.map((n) => n.nodeValue))); }));

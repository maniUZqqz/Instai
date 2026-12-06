#!/usr/bin/env node
/**
 * ابزارِ «افزودنِ توضیحِ فارسی به کامنتِ انگلیسی» برای TypeScript/JS (فقط کامنت؛ رفتارِ کد عوض نمی‌شود).
 *
 * Comment-only helper: finds the functions / components / classes whose comment is English only (no Persian letters) and, from a map file,
 * adds a Persian line to that comment (the English text stays). `scripts/check_comments_only.py` proves afterwards that the compiled output is identical.
 *
 *   node scripts/docs_fa_ts.mjs scan  [PATH ...]      list the declarations whose comment has no Persian letter (default: frontend/src and remotion/src)
 *   node scripts/docs_fa_ts.mjs apply MAPFILE [--dry] add the Persian lines of a map file
 *
 * Map file (same shape as scripts/docs_ts.mjs): `@@ path` starts a file, `Name: متن` is one entry, `Name#2: متن` the second declaration of that name
 * in the file, a line that starts with a space continues the previous entry, `##` lines are comments. A comment that already has Persian is never touched.
 * Where the Persian goes: into the JSDoc right above the declaration (as its first line); when the comment above is a `//` line (or there is none)
 * a new one-line JSDoc is put right above the declaration.
 */
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const FA = /[؀-ۿ]/;

/** پکیجِ `typescript` را از frontend/node_modules (یا `$TS_MODULE`) بار می‌کند؛ نبود ⇒ خطای روشن. */
function loadTypeScript() {
  for (const c of [process.env.TS_MODULE, path.join(ROOT, 'frontend', 'node_modules', 'typescript')]) {
    if (c && fs.existsSync(path.join(c, 'package.json'))) return createRequire(import.meta.url)(c);
  }
  throw new Error('typescript not found: run `npm install` in frontend/ or set TS_MODULE');
}
const ts = loadTypeScript();

/** فهرستِ فایل‌های ts/tsx/mjs زیرِ مسیرها (پوشه‌های node_modules و dist و فایل‌های d.ts کنار گذاشته می‌شوند). */
function listFiles(paths) {
  const out = [];
  const walk = (p) => {
    const st = fs.statSync(p);
    if (st.isDirectory()) {
      for (const n of fs.readdirSync(p)) if (n !== 'node_modules' && n !== 'dist') walk(path.join(p, n));
    } else if (/\.(ts|tsx|mjs)$/.test(p) && !p.endsWith('.d.ts')) out.push(p);
  };
  for (const p of paths) walk(path.resolve(ROOT, p));
  return out.sort();
}

/** پوشاننده‌هایی که یک «مؤلفه» می‌سازند و خودشان تابع نیستند (`memo`، `forwardRef`، `React.memo`، `React.forwardRef`)؛ useMemo/useCallback و `.map(...)` عمداً نیستند (مقدارِ محلی‌اند). */
const WRAPPERS = new Set(['memo', 'forwardRef', 'React.memo', 'React.forwardRef']);

/** آیا عبارت یک تابعِ نام‌دار است: `() => ...`، `function () {}` یا (از ۰٫۲۵٫۴) مؤلفه‌ای که تابع را در `memo(function X() {})` / `forwardRef(() => ...)` می‌پیچد. */
function isFnLike(expr) {
  if (!expr) return false;
  if (ts.isArrowFunction(expr) || ts.isFunctionExpression(expr)) return true;
  return ts.isCallExpression(expr) && WRAPPERS.has(expr.expression.getText()) && expr.arguments.some((a) => ts.isArrowFunction(a) || ts.isFunctionExpression(a));
}

/** آیا گره یک تابع/کلاس/متد یا `const x = () =>` (یا `const x = memo(function ...)`) است. */
function isFn(node) {
  if (ts.isFunctionDeclaration(node) || ts.isClassDeclaration(node) || ts.isMethodDeclaration(node)) return true;
  if (ts.isVariableStatement(node)) return node.declarationList.declarations.some((d) => isFnLike(d.initializer));
  return false;
}

/** نامِ یک اعلان (برای `const` چند نام با ویرگول). */
function nameOf(node, sf) {
  if (ts.isVariableStatement(node)) return node.declarationList.declarations.map((d) => d.name.getText(sf)).join(',');
  return node.name ? node.name.getText(sf) : '(anon)';
}

/** همهٔ اعلان‌های تابع‌مانندِ یک فایل با کلیدِ یکتا (`Name` یا `Name#2`)، جای شروع و کامنتِ بالایشان. */
function declsOf(file) {
  const text = fs.readFileSync(file, 'utf8');
  const sf = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, file.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const seen = {};
  const out = [];
  const visit = (node) => {
    if (isFn(node)) {
      const nm = nameOf(node, sf);
      seen[nm] = (seen[nm] || 0) + 1;
      const ranges = ts.getLeadingCommentRanges(text, node.getFullStart()) || [];
      const start = node.getStart(sf);
      out.push({ key: seen[nm] > 1 ? `${nm}#${seen[nm]}` : nm, start, line: sf.getLineAndCharacterOfPosition(start).line + 1, ranges: ranges.map((r) => ({ pos: r.pos, end: r.end, text: text.slice(r.pos, r.end) })) });
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
  return { text, decls: out };
}

/** `scan`: اعلان‌هایی که کامنتِ بالایشان حرفِ فارسی ندارد را چاپ می‌کند. */
function cmdScan(paths) {
  let bad = 0;
  let total = 0;
  for (const f of listFiles(paths.length ? paths : ['frontend/src', 'remotion/src'])) {
    for (const d of declsOf(f).decls) {
      total++;
      const c = d.ranges.map((r) => r.text).join(' ');
      if (!FA.test(c)) {
        bad++;
        console.log(`${path.relative(ROOT, f).split(path.sep).join('/')}\t${d.key}\t${d.line}\t${c.replace(/\s+/g, ' ').slice(0, 160)}`);
      }
    }
  }
  console.error(`declarations: ${total}; comment without Persian: ${bad}`);
  return bad ? 1 : 0;
}

/** فایلِ نقشه را به `{مسیر: {کلید: متن}}` می‌خواند. */
function parseMap(file) {
  const out = {};
  let cur = null;
  let last = null;
  for (const raw of fs.readFileSync(file, 'utf8').split('\n')) {
    const line = raw.replace(/\r$/, '');
    if (!line.trim() || line.startsWith('##')) continue;
    if (line.startsWith('@@ ')) { cur = out[line.slice(3).trim()] ??= {}; last = null; continue; }
    if (!cur) throw new Error('map line outside a file section: ' + line.slice(0, 60));
    if (line[0] === ' ' || line[0] === '\t') { cur[last] += ' ' + line.trim(); continue; }
    const m = /^([A-Za-z_$][\w$.,#]*)\s*:\s?(.*)$/.exec(line);
    if (!m) throw new Error('bad map line: ' + line.slice(0, 60));
    last = m[1];
    cur[last] = m[2];
  }
  return out;
}

/** متنِ فارسی را برای قرار گرفتن در JSDoc امن می‌کند (پایانِ کامنت را نمی‌شکند). */
function safe(t) {
  return t.replace(/\*\//g, '* /').trim();
}

/** یک اعلان را ویرایش می‌کند: برمی‌گرداند `{pos, remove, insert}` یا null (کامنتِ فارسی از قبل هست). */
function editFor(text, d, fa) {
  const last = d.ranges[d.ranges.length - 1];
  const lineStart = text.lastIndexOf('\n', d.start - 1) + 1;
  const indent = text.slice(lineStart, d.start).match(/^[ \t]*/)[0];
  if (last && last.text.startsWith('/**') && /^\s*$/.test(text.slice(last.end, d.start))) {
    const body = last.text;
    if (!body.includes('\n')) {
      const inner = body.replace(/^\/\*\*\s?/, '').replace(/\s?\*\/$/, '');
      return { pos: last.pos, remove: last.end - last.pos, insert: `/**\n${indent} * ${fa}\n${indent} * ${inner}\n${indent} */` };
    }
    const nl = body.indexOf('\n');
    const first = body.slice(3, nl).trim();
    if (first === '') return { pos: last.pos + nl + 1, remove: 0, insert: `${indent} * ${fa}\n` };
    return { pos: last.pos, remove: nl, insert: `/**\n${indent} * ${fa}\n${indent} * ${first}` };
  }
  return { pos: lineStart, remove: 0, insert: `${indent}/** ${fa} */\n` };
}

/** `apply`: خطِ فارسیِ فایلِ نقشه را به کامنتِ هر اعلان می‌افزاید و فایل را می‌نویسد (مگر `--dry`). */
function cmdApply(mapfile, dry) {
  const map = parseMap(mapfile);
  let done = 0;
  const missing = [];
  for (const [rel, entries] of Object.entries(map)) {
    const file = path.resolve(ROOT, rel);
    const { text, decls } = declsOf(file);
    const edits = [];
    for (const [key, fa] of Object.entries(entries)) {
      const d = decls.find((x) => x.key === key);
      if (!d) { missing.push(`${rel}: ${key}`); continue; }
      if (FA.test(d.ranges.map((r) => r.text).join(' '))) continue;
      edits.push(editFor(text, d, safe(fa)));
    }
    edits.sort((a, b) => b.pos - a.pos);
    let t = text;
    for (const e of edits) { t = t.slice(0, e.pos) + e.insert + t.slice(e.pos + e.remove); done++; }
    if (!dry && edits.length) fs.writeFileSync(file, t, 'utf8');
  }
  console.log(`${dry ? 'would add' : 'added'} ${done} Persian comment lines` + (missing.length ? `; keys that match nothing (${missing.length}): ${missing.slice(0, 10).join(', ')}` : ''));
  return missing.length ? 1 : 0;
}

const [cmd, ...rest] = process.argv.slice(2);
if (cmd === 'scan') process.exit(cmdScan(rest));
else if (cmd === 'apply' && rest[0]) process.exit(cmdApply(rest[0], rest.includes('--dry')));
else { console.error('usage: docs_fa_ts.mjs scan [PATH...] | apply MAPFILE [--dry]'); process.exit(2); }

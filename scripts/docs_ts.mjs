#!/usr/bin/env node
/**
 * ابزار مستندسازیِ TypeScript/JavaScript (فقط کامنت): فهرستِ توابع و کامپوننت‌ها، نمای فشرده، و درج کامنتِ JSDoc از روی فایل نقشه.
 *
 * Comment-only documentation helper for .ts / .tsx / .mjs files (the TypeScript compiler API finds the declarations).
 *
 *   node scripts/docs_ts.mjs keys     FILE ...            map keys of every declaration (function, class, method, const arrow function, type)
 *   node scripts/docs_ts.mjs skeleton FILE ... [--body N] compact view: signature + first lines of every declaration without a comment
 *   node scripts/docs_ts.mjs apply    MAPFILE [--dry]      insert the comments of a map file (same format as scripts/docs_tool.py; key __file__ = header)
 *
 * The map file is plain text:  `@@ path`  starts a file, `Key: text` is one entry, a line starting with a space continues it.
 * A declaration that already has a comment right above it is never touched. `scripts/check_comments_only.py` proves afterwards that the
 * compiled output is identical. TypeScript is found in frontend/node_modules (or $TS_MODULE / a sibling worktree).
 */
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

/** Load the `typescript` package from the repo's frontend, $TS_MODULE or a sibling worktree's frontend/node_modules. */
function loadTypeScript() {
  const cands = [process.env.TS_MODULE, path.join(ROOT, 'frontend', 'node_modules', 'typescript')];
  try {
    for (const d of fs.readdirSync(path.dirname(ROOT))) cands.push(path.join(path.dirname(ROOT), d, 'frontend', 'node_modules', 'typescript'));
  } catch { /* no siblings */ }
  for (const c of cands) {
    if (c && fs.existsSync(path.join(c, 'package.json'))) return createRequire(import.meta.url)(c);
  }
  throw new Error('typescript not found: run `npm install` in frontend/ or set TS_MODULE');
}
const ts = loadTypeScript();

/** Parse a map file into { relativePath: { key: text } } (continuation lines start with a space). */
function parseMap(file) {
  const out = {};
  let cur = null;
  let last = null;
  for (const raw of fs.readFileSync(file, 'utf8').split('\n')) {
    const line = raw.replace(/\r$/, '');
    if (!line.trim() || line.startsWith('##')) continue;
    if (line.startsWith('@@ ')) { cur = out[line.slice(3).trim().replace(/\\/g, '/')] ??= {}; last = null; continue; }
    if (!cur) throw new Error('map line outside a file section: ' + line.slice(0, 60));
    if (line[0] === ' ' || line[0] === '\t') {
      if (!last) throw new Error('continuation without entry: ' + line.slice(0, 60));
      cur[last] += '\n' + line.trim();
      continue;
    }
    const m = /^([A-Za-z_$][\w$.#]*)\s*:\s?(.*)$/.exec(line);
    if (!m) throw new Error('bad map line: ' + line.slice(0, 80));
    last = m[1];
    cur[last] = m[2].trim();
  }
  return out;
}

/** True when the expression is a function (arrow / function expression) or a React wrapper around one (useCallback, memo, forwardRef...). */
function isFnLike(e) {
  if (!e) return false;
  if (ts.isParenthesizedExpression(e)) return isFnLike(e.expression);
  if (ts.isArrowFunction(e) || ts.isFunctionExpression(e)) return true;
  if (ts.isCallExpression(e) && ts.isIdentifier(e.expression) && ['useCallback', 'memo', 'forwardRef', 'useMemo'].includes(e.expression.text)) {
    return e.arguments.length > 0 && isFnLike(e.arguments[0]);
  }
  return false;
}

/** The identifier-like name of a property / declaration name node, or null (computed and string names are skipped). */
function nameOf(n) {
  if (!n) return null;
  if (ts.isIdentifier(n) || ts.isPrivateIdentifier(n)) return n.text;
  return null;
}

/**
 * Every declaration worth a comment in a source file: { key, kind, line (0-based line of the statement start), endLine, doc (already commented), indent }.
 * Keys are Outer.inner chains; a repeated key gets #2, #3 ...
 */
function collect(sf) {
  const text = sf.text;
  const lines = text.split('\n');
  const out = [];
  const seen = new Map();
  /** Add one declaration found at `node` (the statement whose first line gets the comment). */
  function add(prefix, name, kind, node, end) {
    const start = node.getStart(sf);
    const line = sf.getLineAndCharacterOfPosition(start).line;
    const endLine = sf.getLineAndCharacterOfPosition(end ?? node.getEnd()).line;
    let q = prefix + name;
    seen.set(q, (seen.get(q) ?? 0) + 1);
    const key = seen.get(q) === 1 ? q : `${q}#${seen.get(q)}`;
    let p = line - 1;
    while (p >= 0 && lines[p].trim() === '') p--;
    const prev = p >= 0 ? lines[p].trim() : '';
    const doc = prev.endsWith('*/') || prev.startsWith('//') || prev.startsWith('/*') || prev.startsWith('*');
    const indent = /^\s*/.exec(lines[line])[0];
    out.push({ key, kind, line, endLine, doc, indent });
    return q;
  }
  /** Walk the tree; `prefix` is the dotted chain of enclosing named declarations. */
  function visit(node, prefix, top) {
    let next = prefix;
    if (ts.isFunctionDeclaration(node) && node.name) {
      next = add(prefix, node.name.text, 'function', node) + '.';
    } else if (ts.isFunctionDeclaration(node) && !node.name && node.modifiers?.some((m) => m.kind === ts.SyntaxKind.DefaultKeyword)) {
      next = add(prefix, 'default', 'function', node) + '.';
    } else if (ts.isClassDeclaration(node) && node.name) {
      next = add(prefix, node.name.text, 'class', node) + '.';
    } else if (ts.isConstructorDeclaration(node)) {
      next = add(prefix, 'constructor', 'method', node) + '.';
    } else if ((ts.isMethodDeclaration(node) || ts.isGetAccessor(node) || ts.isSetAccessor(node)) && nameOf(node.name)) {
      next = add(prefix, nameOf(node.name), 'method', node) + '.';
    } else if (ts.isVariableStatement(node)) {
      const decls = node.declarationList.declarations;
      if (decls.length === 1 && nameOf(decls[0].name) && isFnLike(decls[0].initializer)) {
        next = add(prefix, nameOf(decls[0].name), 'function', node) + '.';
        visit(decls[0].initializer, next, false);
        return;
      }
      if (top && decls.length === 1 && nameOf(decls[0].name) && node.parent && ts.isSourceFile(node.parent)) {
        add(prefix, nameOf(decls[0].name), 'const', node);
      }
    } else if (ts.isPropertyAssignment(node) && nameOf(node.name) && isFnLike(node.initializer)) {
      next = add(prefix, nameOf(node.name), 'function', node) + '.';
    } else if (ts.isPropertyDeclaration(node) && nameOf(node.name) && isFnLike(node.initializer)) {
      next = add(prefix, nameOf(node.name), 'function', node) + '.';
    } else if (top && (ts.isInterfaceDeclaration(node) || ts.isTypeAliasDeclaration(node) || ts.isEnumDeclaration(node))) {
      add(prefix, node.name.text, 'type', node);
    }
    ts.forEachChild(node, (c) => visit(c, next, false));
  }
  ts.forEachChild(sf, (c) => visit(c, '', true));
  return out;
}

/** Read and parse one file; returns { sf, text }. */
function load(rel) {
  const full = path.join(ROOT, rel);
  const text = fs.readFileSync(full, 'utf8');
  const kind = rel.endsWith('x') ? ts.ScriptKind.TSX : rel.endsWith('.ts') ? ts.ScriptKind.TS : ts.ScriptKind.JS;
  return { text, sf: ts.createSourceFile(rel, text, ts.ScriptTarget.Latest, true, kind) };
}

/** Render a comment as JSDoc lines at the given indentation. */
function jsdoc(text, indent) {
  const clean = text.trim().replace(/\*\//g, '* /');
  const parts = clean.split('\n');
  if (parts.length === 1 && indent.length + parts[0].length < 150) return [`${indent}/** ${parts[0]} */`];
  return [`${indent}/**`, ...parts.map((p) => (p ? `${indent} * ${p}` : `${indent} *`)), `${indent} */`];
}

/** Print the keys of the given files. */
function cmdKeys(files) {
  for (const f of files) {
    const { sf } = load(f);
    console.log('@@ ' + f);
    for (const d of collect(sf)) console.log(`  ${d.key}  L${d.line + 1}  ${d.kind}  ${d.doc ? 'doc' : 'NODOC'}`);
  }
}

/** Print a compact view of each file. */
function cmdSkeleton(files, body) {
  for (const f of files) {
    const { sf, text } = load(f);
    const lines = text.split('\n');
    const decls = collect(sf);
    const first = lines.slice(0, 30).filter((l) => l.trim()).slice(0, 10);
    console.log(`=== ${f} (${lines.length} lines) declarations: ${decls.length}`);
    for (const l of first) console.log('   | ' + l.slice(0, 118));
    for (const d of decls) {
      const head = lines[d.line].trim().slice(0, 118);
      if (d.doc) { console.log(` L${d.line + 1} [${d.key}] ${d.kind} doc`); continue; }
      console.log(` L${d.line + 1} [${d.key}] ${d.kind} NODOC  ${head}`);
      if (d.kind === 'type' || d.kind === 'const') continue;
      let shown = 0;
      let base = -1;
      for (let i = d.line + 1; i <= d.endLine && shown < body; i++) {
        if (lines[i].trim()) {
          const ind = lines[i].length - lines[i].trimStart().length;
          if (base < 0) base = ind;
          console.log('      ' + ' '.repeat(Math.max(0, Math.min(ind - base, 12))) + lines[i].trim().slice(0, 118));
          shown++;
        }
      }
      if (d.endLine - d.line > body) console.log(`      … (+${d.endLine - d.line - body} lines)`);
    }
  }
}

/** Print one compact summary per file: size, the first lines and the names of its top-level declarations (what an author reads to write a header). */
function cmdSummary(files, firstLines) {
  for (const f of files) {
    const { sf, text } = load(f);
    const lines = text.split('\n');
    const head = lines.filter((l) => l.trim()).slice(0, firstLines).map((l) => l.trim().slice(0, 100));
    const names = collect(sf).filter((d) => !d.key.includes('.') && d.kind !== 'const').map((d) => d.key);
    const hasHeader = /^\s*(\/\*\*|\/\/)/.test(lines.find((l) => l.trim()) ?? '');
    console.log(`=== ${f} (${lines.length} lines)${hasHeader ? ' [has-comment]' : ''}`);
    for (const h of head) console.log('   | ' + h);
    console.log('   top: ' + names.slice(0, 30).join(', ') + (names.length > 30 ? ' …' : ''));
  }
}

/** Apply the map file; returns the number of unknown keys. */
function cmdApply(mapFile, dry) {
  let bad = 0;
  for (const [rel, entries] of Object.entries(parseMap(mapFile))) {
    const { sf, text } = load(rel);
    const lines = text.split('\n');
    const decls = collect(sf);
    const byKey = new Map(decls.map((d) => [d.key, d]));
    const edits = []; // { at, add: [lines] }
    let done = 0;
    const skipped = [];
    const unknown = Object.keys(entries).filter((k) => k !== '__file__' && !byKey.has(k));
    for (const [key, value] of Object.entries(entries)) {
      if (key === '__file__') {
        let at = 0;
        if (lines[0].startsWith('#!')) at = 1;
        edits.push({ at, add: jsdoc(value, '') });
        done++;
        continue;
      }
      const d = byKey.get(key);
      if (!d) continue;
      if (d.doc) { skipped.push(key); continue; }
      edits.push({ at: d.line, add: jsdoc(value, d.indent) });
      done++;
    }
    edits.sort((a, b) => b.at - a.at);
    for (const e of edits) lines.splice(e.at, 0, ...e.add);
    if (!dry && done) fs.writeFileSync(path.join(ROOT, rel), lines.join('\n'), 'utf8');
    let msg = `${rel}: inserted ${done}`;
    if (unknown.length) { msg += `  UNKNOWN KEYS: ${unknown.join(', ')}`; bad++; }
    if (skipped.length) msg += `  (already commented: ${skipped.join(', ')})`;
    console.log(msg);
  }
  return bad;
}

const [cmd, ...rest] = process.argv.slice(2);
const flag = (n) => rest.includes(n);
const args = rest.filter((a) => !a.startsWith('--') && !/^\d+$/.test(a));
if (cmd === 'keys') cmdKeys(args);
else if (cmd === 'summary') { const i = rest.indexOf('--head'); cmdSummary(args, i >= 0 ? Number(rest[i + 1]) : 4); }
else if (cmd === 'skeleton') {
  const i = rest.indexOf('--body');
  cmdSkeleton(args, i >= 0 ? Number(rest[i + 1]) : 8);
} else if (cmd === 'apply') process.exit(cmdApply(args[0], flag('--dry')) ? 1 : 0);
else { console.error('usage: docs_ts.mjs keys|skeleton|apply ...'); process.exit(2); }

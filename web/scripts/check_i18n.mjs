// The language layer's checker. Run by `npm run check:i18n` and at the start of `npm run build`.
// Numbered checks; exit 1 on any failure. Node strips the TypeScript types from the tables itself (Node 23.6+).
//   1. every language table has exactly the keys of the English gloss (en.ts): none missing, none extra
//   2. no string is empty
//   3. kn, te and hi carry the same {placeholders} (the English gloss is free: it may add a stage-only figure)
//   4. each table is in its own script: no Kannada in te or hi, no Telugu in kn or hi, no Devanagari in kn or te
//   5. no em dash and none of the words the project does not use, in any string
//   6. no Kannada, Telugu or Devanagari character anywhere in web/src outside web/src/i18n/ (one allowlisted line)
//   7. the role screens' tables (src/i18n/roles/en.ts, kn.ts, te.ts, hi.ts): the same keys and the same {placeholders}
//      as en, no empty string, each table in its own script only (and every string in it, so no table is half English),
//      no Indian script in en, no em dash, no banned word
//   8. English is a full farmer table too: every {placeholder} kn carries is in en (an English farmer is shown no less)
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const I18N = path.join(WEB, 'src', 'i18n')
const load = async (code) => (await import(path.join(I18N, code + '.ts'))).default
const en = await load('en')
const tables = { kn: await load('kn'), te: await load('te'), hi: await load('hi') }

const SCRIPT = { kn: /[ಀ-೿]/, te: /[ఀ-౿]/, hi: /[ऀ-ॿ]/ }
const ANY_INDIC = /[ऀ-ॿఀ-౿ಀ-೿]/
// Outside the tables only the brand may carry an Indian script: "Bele ಬೆಲೆ" in the page header and the tab title.
const ALLOW = [
  { file: 'App.tsx', line: '<div className="brand-name">Bele <span lang="kn">ಬೆಲೆ</span></div>' },
  { file: '../index.html', line: '<title>Bele | ಬೆಲೆ</title>' },
]
const BANNED = [/—/, /monopoly/i, /the trader sets the price/i, /debt lock/i, /no commission agent/i]

const fails = []
const fail = (n, msg) => fails.push(`check ${n}: ${msg}`)
const holes = (s) => new Set([...String(s).matchAll(/\{(\w+)\}/g)].map((m) => m[1]))
const keys = Object.keys(en)

// 1, 2
for (const [code, tb] of Object.entries(tables)) {
  for (const k of keys) if (!(k in tb)) fail(1, `${code}.ts is missing "${k}"`)
  for (const k of Object.keys(tb)) if (!(k in en)) fail(1, `${code}.ts has "${k}", which en.ts does not`)
  for (const [k, v] of Object.entries(tb)) if (typeof v !== 'string' || !v.trim()) fail(2, `${code}.${k} is empty`)
}
for (const [k, v] of Object.entries(en)) if (typeof v !== 'string' || !v.trim()) fail(2, `en.${k} is empty`)

// 3
for (const k of keys) {
  const ref = [...holes(tables.kn[k] ?? '')].sort().join(',')
  for (const code of ['te', 'hi']) {
    const got = [...holes(tables[code][k] ?? '')].sort().join(',')
    if (got !== ref) fail(3, `${code}.${k} has {${got}} but kn has {${ref}}`)
  }
}

// 4
for (const [code, tb] of Object.entries(tables)) {
  for (const [k, v] of Object.entries(tb)) {
    for (const [other, re] of Object.entries(SCRIPT)) if (other !== code && re.test(v)) fail(4, `${code}.${k} has ${other} script: ${v}`)
  }
}
for (const [k, v] of Object.entries(en)) if (ANY_INDIC.test(v)) fail(4, `en.${k} has an Indian script`)

// 8
for (const k of keys) {
  const need = [...holes(tables.kn[k] ?? '')].filter((h) => !holes(en[k]).has(h))
  if (need.length) fail(8, `en.${k} lacks {${need.join(',')}} that kn carries`)
}

// 5
for (const [code, tb] of Object.entries({ en, ...tables })) {
  for (const [k, v] of Object.entries(tb)) for (const re of BANNED) if (re.test(v)) fail(5, `${code}.${k} matches ${re}`)
}

// 6
const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((d) => {
  const p = path.join(dir, d.name)
  if (d.isDirectory()) return p === I18N ? [] : walk(p)
  return /\.(tsx?|css|html|json)$/.test(d.name) ? [p] : []
})
const files = [...walk(path.join(WEB, 'src')), path.join(WEB, 'index.html')]
for (const f of files) {
  const rel = path.relative(path.join(WEB, 'src'), f)
  fs.readFileSync(f, 'utf8').split('\n').forEach((line, i) => {
    if (!ANY_INDIC.test(line)) return
    if (ALLOW.some((a) => a.file === rel && line.trim() === a.line)) return
    fail(6, `${path.relative(WEB, f)}:${i + 1} has an Indian-script character outside src/i18n/: ${line.trim().slice(0, 90)}`)
  })
}

// 7
const ROLES = path.join(I18N, 'roles')
const ren = (await import(path.join(ROLES, 'en.ts'))).default
const rtables = {}
for (const code of ['kn', 'te', 'hi']) rtables[code] = (await import(path.join(ROLES, code + '.ts'))).default
for (const [code, tb] of Object.entries(rtables)) {
  for (const k of Object.keys(ren)) if (!(k in tb)) fail(7, `roles/${code}.ts is missing "${k}"`)
  for (const k of Object.keys(tb)) if (!(k in ren)) fail(7, `roles/${code}.ts has "${k}", which roles/en.ts does not`)
}
for (const [code, tb] of Object.entries({ en: ren, ...rtables })) {
  for (const [k, v] of Object.entries(tb)) {
    if (typeof v !== 'string' || !v.trim()) fail(7, `roles/${code}.${k} is empty`)
    for (const re of BANNED) if (re.test(v)) fail(7, `roles/${code}.${k} matches ${re}`)
  }
}
for (const [code, tb] of Object.entries(rtables)) {
  for (const k of Object.keys(ren)) {
    const a = [...holes(ren[k])].sort().join(','), b = [...holes(tb[k] ?? '')].sort().join(',')
    if (k in tb && a !== b) fail(7, `roles/${code}.${k} has {${b}} but roles/en has {${a}}`)
  }
  for (const [k, v] of Object.entries(tb)) {
    for (const [other, re] of Object.entries(SCRIPT)) if (other !== code && re.test(v)) fail(7, `roles/${code}.${k} has ${other} script: ${v}`)
    // a full table: every string with words is in its own script (a bare code such as IFSC is the same in every
    // language, and a string of {placeholders} only has no words)
    if (!SCRIPT[code].test(v) && v !== ren[k] && /[A-Za-z]/.test(v.replace(/\{\w+\}/g, ''))) fail(7, `roles/${code}.${k} has no ${code} script: ${v}`)
  }
}
for (const [k, v] of Object.entries(ren)) if (ANY_INDIC.test(v)) fail(7, `roles/en.${k} has an Indian script`)

if (fails.length) {
  console.error(`i18n check FAILED (${fails.length}):\n  ` + fails.join('\n  '))
  process.exit(1)
}
console.log(`i18n check passed: ${keys.length} keys x ${Object.keys(tables).length} languages + English (gloss and farmer table); role screens ${Object.keys(ren).length} keys x en/${Object.keys(rtables).join('/')}; ${files.length} files outside src/i18n/ hold no Indian script (${ALLOW.length} allowlisted brand lines)`)

// The farmer's language. Every string on the farmer's phone comes from one table per language (kn, te, hi, en). The
// English table is two things: the gloss under each label on the stage demo, and (when the server offers "en", as the
// prototype does with BELE_LANGS=kn,te,hi,en) a farmer language of its own. Which language a screen runs in:
//   * a lot that is already listed runs in the language it was listed in (case.lang; Kannada when it has none)
//   * before that, the language the farmer picked on the first screen (kept in this browser)
//   * a server that offers no languages (no `languages` in /api/meta) runs Kannada only, with no picker
import { createContext, useSyncExternalStore } from 'react'
import en, { type Key, type Table } from './en'
import kn from './kn'
import te from './te'
import hi from './hi'

export type { Key }
export type Lang = 'kn' | 'te' | 'hi' | 'en'
export type Vars = Record<string, string | number>

export const TABLES: Record<Lang, Table> = { kn, te, hi, en }
export const NAME_EN: Record<Lang, string> = { kn: 'Kannada', te: 'Telugu', hi: 'Hindi', en: 'English' }
export const isLang = (x: unknown): x is Lang => typeof x === 'string' && Object.prototype.hasOwnProperty.call(TABLES, x)

const fill = (s: string, v?: Vars) => (v ? s.replace(/\{(\w+)\}/g, (m, k: string) => (k in v ? String(v[k]) : m)) : s)
/** A string of the farmer's screen in `lang`. The English table may name `{language}` (English, on its own screen). */
/** English only: "1 day(s) old" reads as "1 day old", "3 day(s) old" as "3 days old", "money in 1 days" as "money in 1 day" */
const plural = (s: string) => (s.includes('day') ? s.replace(/\b1 day\(s\)/g, '1 day').replace(/day\(s\)/g, 'days').replace(/\b1 days\b/g, '1 day') : s)
export const t = (lang: Lang, k: Key, v?: Vars) => (lang === 'en' ? plural(fill(TABLES.en[k], { language: NAME_EN.en, ...v })) : fill(TABLES[lang][k], v))
/** The English gloss of the same string (stage demo only). `{language}` is the English name of `lang`. A screen that
 * already runs in English has no gloss: '' (callers show nothing). */
export const gloss = (lang: Lang, k: Key, v?: Vars) => (lang === 'en' ? '' : fill(en[k], { language: NAME_EN[lang], ...v }))

// ------------------------------------------------------------------ what the server offers

export type Offered = { code: Lang; name_en: string; native_checked: boolean; speech_lang: string }
type State = {
  /** /api/meta has answered (or failed) */
  ready: boolean
  /** 'none': the server sent no `languages` (Kannada only). 'unknown': /api/meta failed (offline). */
  offered: Offered[] | 'none' | 'unknown'
  defaultLang: Lang
  chosen: Lang | null
  crops: Record<string, Record<string, string>>
}
const LANG_AT = 'bele.lang'
const stored = (): Lang | null => { try { const x = localStorage.getItem(LANG_AT); return isLang(x) ? x : null } catch { return null } }
let state: State = { ready: false, offered: 'unknown', defaultLang: 'kn', chosen: stored(), crops: {} }
const watchers = new Set<() => void>()
const set = (s: Partial<State>) => { state = { ...state, ...s }; watchers.forEach((f) => f()) }
const subscribe = (f: () => void) => { watchers.add(f); return () => { watchers.delete(f) } }
export const useI18n = () => useSyncExternalStore(subscribe, () => state)

/** Read the languages out of /api/meta. A language the server offers but this screen has no table for is not shown. */
type MetaLang = { code?: unknown; name_en?: unknown; native_checked?: unknown; speech_lang?: unknown }
type Meta = { languages?: unknown; default_language?: unknown; crops?: Record<string, { kannada?: string; names?: Record<string, string> } | null> }
export function setMeta(meta: Meta | null) {
  const raw = Array.isArray(meta?.languages) ? (meta.languages as MetaLang[]) : undefined
  const offered: Offered[] | 'none' = raw
    ? raw.flatMap((l) => (isLang(l?.code) ? [{ code: l.code, name_en: String(l.name_en || NAME_EN[l.code]), native_checked: l.native_checked !== false, speech_lang: String(l.speech_lang || '') }] : []))
    : 'none'
  const crops: State['crops'] = {}
  for (const [k, v] of Object.entries(meta?.crops ?? {})) crops[k] = { ...(v?.kannada ? { kn: v.kannada } : {}), ...(v?.names ?? {}) }
  set({ ready: true, offered, defaultLang: isLang(meta?.default_language) ? meta.default_language : 'kn', crops })
}
/** /api/meta could not be read (no network): the farmer's stored choice is kept, nothing is asked. */
export const metaFailed = () => set({ ready: true })

const multi = (s: State = state): s is State & { offered: Offered[] } => Array.isArray(s.offered)

/** The language the farmer picked, as far as the server allows it. */
export function chosenLang(s: State = state): Lang {
  if (s.offered === 'none') return 'kn'
  if (s.chosen && (s.offered === 'unknown' || s.offered.some((o) => o.code === s.chosen))) return s.chosen
  return multi(s) && s.offered.some((o) => o.code === s.defaultLang) ? s.defaultLang : 'kn'
}
/** The first screen asks the language: only when the server offers more than one and none is picked yet. */
export const needsPick = (s: State = state) => s.ready && multi(s) && s.offered.length > 1 && !(s.chosen && s.offered.some((o) => o.code === s.chosen))
/** More than one language to choose from: the start screen shows the control to change it. */
export const canSwitch = (s: State = state) => multi(s) && s.offered.length > 1
export const offeredList = (s: State = state): Offered[] => (multi(s) ? s.offered : [])
export function choose(lang: Lang) {
  try { localStorage.setItem(LANG_AT, lang) } catch { /* private window: kept for this tab */ }
  set({ chosen: lang })
}
/** The language to send to the server. A server without languages is not sent one (it would ignore it). */
export const wire = (lang: Lang): Lang | undefined => (multi() ? lang : undefined)

/** A listed lot keeps the language it was listed in. */
export const lotLang = (c: { lang?: string | null } | null | undefined): Lang => (isLang(c?.lang) ? c.lang : 'kn')

/** A crop's name in `lang`: the table first (it is what the native check covers), then the server's name. */
export function cropName(crop: string | undefined | null, lang: Lang): string {
  if (!crop) return ''
  const k = ('crop_' + crop) as Key
  if (k in en) return t(lang, k)
  return state.crops[crop]?.[lang] ?? state.crops[crop]?.kn ?? crop
}

/** The language the phone screen below is running in (the lot's, or the farmer's choice). */
export const LangCtx = createContext<Lang>('kn')

// The role screens' language (buyer, transporter, and the role picker, which shows both side by side). English or
// Kannada, chosen on those screens and kept in this browser. The farmer's language layer (../index.ts) is separate.
import { useSyncExternalStore } from 'react'
import en, { type RKey, type RTable } from './en'
import kn from './kn'

export type { RKey }
export type RLang = 'en' | 'kn'
export const RTABLES: Record<RLang, RTable> = { en, kn }
export const RNAME: Record<RLang, string> = { en: 'English', kn: 'ಕನ್ನಡ' }

const fill = (s: string, v?: Record<string, string | number>) => (v ? s.replace(/\{(\w+)\}/g, (m, k: string) => (k in v ? String(v[k]) : m)) : s)
/** A role-screen string in `lang`, with its {placeholders} filled. */
export const tr = (lang: RLang, k: RKey, v?: Record<string, string | number>) => fill(RTABLES[lang][k], v)
/** "1 lot" / "3 lots", "1 village" / "2 villages" */
export const count = (lang: RLang, n: number, one: RKey, many: RKey) => (n === 1 ? tr(lang, one) : tr(lang, many, { n }))
/** dates read in the screen's language; numerals stay digits */
export const day = (lang: RLang, iso: string) => new Date(iso).toLocaleDateString(lang === 'kn' ? 'kn-IN' : 'en-IN', { weekday: 'short', day: 'numeric', month: 'short' })

const AT = 'bele.roleLang'
let now: RLang = (() => { try { return localStorage.getItem(AT) === 'kn' ? 'kn' : 'en' } catch { return 'en' } })()
const watchers = new Set<() => void>()
export function setRoleLang(l: RLang) {
  now = l
  try { localStorage.setItem(AT, l) } catch { /* private window: kept for this tab */ }
  watchers.forEach((f) => f())
}
export const useRoleLang = () => useSyncExternalStore((f) => { watchers.add(f); return () => { watchers.delete(f) } }, () => now)

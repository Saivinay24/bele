// The role screens' language (buyer, transporter, and the role picker). English, Kannada, Telugu or Hindi, chosen on
// those screens and kept in this browser. The farmer's language layer (../index.ts) is separate; a role screen
// borrows only its crop names (cropName).
import { useSyncExternalStore } from 'react'
import en, { type RKey, type RTable } from './en'
import kn from './kn'
import te from './te'
import hi from './hi'
import { placesIn } from '../places'

export type { RKey }
export type RLang = 'en' | 'kn' | 'te' | 'hi'
export const RLANGS: RLang[] = ['en', 'kn', 'te', 'hi']
export const RTABLES: Record<RLang, RTable> = { en, kn, te, hi }
export const RNAME: Record<RLang, string> = { en: 'English', kn: 'ಕನ್ನಡ', te: 'తెలుగు', hi: 'हिन्दी' }
export const isRLang = (x: unknown): x is RLang => typeof x === 'string' && (RLANGS as string[]).includes(x)
/** the locale dates are read in: the month and the weekday in the screen's language, numerals as digits */
export const RLOCALE: Record<RLang, string> = { en: 'en-IN', kn: 'kn-IN', te: 'te-IN', hi: 'hi-IN' }

const fill = (s: string, v?: Record<string, string | number>) => (v ? s.replace(/\{(\w+)\}/g, (m, k: string) => (k in v ? String(v[k]) : m)) : s)
/** A role-screen string in `lang`, with its {placeholders} filled. A yard or village in {mandi}, {near}, {village} or
 * {of} is shown in the script of the screen (../places.ts). */
export const tr = (lang: RLang, k: RKey, v?: Record<string, string | number>) => fill(RTABLES[lang][k], placesIn(lang, v))
/** "1 lot" / "3 lots", "1 village" / "2 villages" */
export const count = (lang: RLang, n: number, one: RKey, many: RKey) => (n === 1 ? tr(lang, one) : tr(lang, many, { n }))
/** dates read in the screen's language; numerals stay digits */
export const day = (lang: RLang, iso: string) => new Date(iso).toLocaleDateString(RLOCALE[lang], { weekday: 'short', day: 'numeric', month: 'short' })

const AT = 'bele.roleLang'
let now: RLang = (() => { try { const x = localStorage.getItem(AT); return isRLang(x) ? x : 'en' } catch { return 'en' } })()
const watchers = new Set<() => void>()
export function setRoleLang(l: RLang) {
  now = l
  try { localStorage.setItem(AT, l) } catch { /* private window: kept for this tab */ }
  watchers.forEach((f) => f())
}
/** the role screens' language right now, for code outside a component (an error line) */
export const roleLangNow = (): RLang => now
export const useRoleLang = () => useSyncExternalStore((f) => { watchers.add(f); return () => { watchers.delete(f) } }, () => now)

// What the farmer's own screens share: his language, a label with its English gloss (stage demo only), the screen
// frame with its back button, the quiet "prototype fallback" label, loading and error lines, and the icons.
import { useContext, useEffect, useState, useSyncExternalStore } from 'react'
import { api, keys } from './api'
import { gloss, LangCtx, t, type Key, type Vars } from './i18n'

export function useFT() {
  const lang = useContext(LangCtx)
  return { lang, tr: (k: Key, v?: Vars) => t(lang, k, v), gl: (k: Key, v?: Vars) => gloss(lang, k, v) }
}

/** A label in the farmer's language with the English gloss under it on the stage demo. */
export function L({ k, v }: { k: Key; v?: Vars }) {
  const { lang, tr, gl } = useFT()
  return <span className="lbl"><span lang={lang}>{tr(k, v)}</span>{keys.hasStage() && lang !== 'en' && <small className="gloss" lang="en">{gl(k, v)}</small>}</span>
}
export function T({ k, v }: { k: Key; v?: Vars }) {
  const { lang, tr } = useFT()
  return <span lang={lang}>{tr(k, v)}</span>
}

// ---- is the AI live on this server? Read once; every response also carries its own `mode`.
type Ai = { mode: 'live' | 'fallback' | 'unknown' }
let ai: Ai = { mode: 'unknown' }
let asked = false
const aiWatch = new Set<() => void>()
export function useAiMode(): Ai['mode'] {
  const v = useSyncExternalStore((f) => { aiWatch.add(f); return () => { aiWatch.delete(f) } }, () => ai)
  useEffect(() => {
    if (asked) return
    asked = true
    api.aiStatus().then((s) => { ai = { mode: s.mode === 'live' ? 'live' : 'fallback' }; aiWatch.forEach((f) => f()) }).catch(() => { asked = false })
  }, [])
  return v.mode
}

/** "Prototype fallback: no AI key on this server." Shown where an AI part ran on its rule path. */
export function FallbackTag({ mode }: { mode?: string | null }) {
  const server = useAiMode()
  const m = mode ?? server
  if (m !== 'fallback' || !keys.hasStage()) return null
  return <p className="fb-tag" role="note"><Spark size={14} /><L k="fallback_label" /></p>
}

export function Loading() {
  return <div className="working"><span className="dots"><i /><i /><i /></span><L k="loading" /></div>
}
/** A refused input (400, 422) in his language, as the sale screens say it (App.tsx act): the server's line is English
 * and names its fields ("quantity_qtl: Input should be less than or equal to 10000"); English keeps it in brackets */
export function errText(e: any, lang: string, tr: (k: Key, v?: Vars) => string): string {
  const refused = e?.status === 400 || e?.status === 422
  if (!refused) return String(e?.message || e)
  return lang === 'en' ? `${tr('err_check_input')} (${e?.message})` : tr('err_check_input')
}

export function ErrLine({ e }: { e: any }) {
  const { lang, tr } = useFT()
  if (!e) return null
  return <p className="stopped" role="alert" lang={lang}>{e?.missing ? <L k="not_here" /> : errText(e, lang, tr)}</p>
}

/** Load once on mount (and again when `dep` changes). */
export function useLoad<T>(f: () => Promise<T>, dep: unknown[] = []): { data: T | null; err: any; reload: () => void } {
  const [data, setData] = useState<T | null>(null)
  const [err, setErr] = useState<any>(null)
  const [n, setN] = useState(0)
  useEffect(() => {
    let live = true
    setErr(null)
    // a refused request leaves no older answer under its error (Prices kept the 20 quintal rows under a 99999 refusal)
    f().then((d) => { if (live) setData(d) }).catch((e) => { if (live) { setData(null); setErr(e) } })
    return () => { live = false }
  }, [n, ...dep]) // eslint-disable-line react-hooks/exhaustive-deps
  return { data, err, reload: () => setN((x) => x + 1) }
}

/** A farmer screen: title with a back button, a body that scrolls, an optional answer bar at the thumb. */
export function Pane({ title, back, children, foot, className }: { title: Key; back: () => void; children: React.ReactNode; foot?: React.ReactNode; className?: string }) {
  const { tr } = useFT()
  return (
    <div className={'screen pane-screen' + (className ? ' ' + className : '')}>
      <div className="pane-head">
        <button className="back" onClick={back} aria-label={tr('back')}><Back size={22} /></button>
        <h2><L k={title} /></h2>
      </div>
      <div className="pane">{children}</div>
      {foot && <div className="actions">{foot}</div>}
    </div>
  )
}

/** a date as the farmer reads it */
export const dayOf = (iso: string | null | undefined, lang: string) => {
  if (!iso) return ''
  const d = new Date(/^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso + 'T00:00:00' : iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString(lang + '-IN', { day: 'numeric', month: 'short', year: 'numeric' })
}
export const pct = (x: number | null | undefined, digits = 1) => (x == null ? '' : (Math.round(x * 100 * 10 ** digits) / 10 ** digits).toString())

// ---- icons (stroke, like icons.tsx)
type P = { size?: number }
const base = (size = 20) => ({ width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true })
export const Back = ({ size }: P) => <svg {...base(size)}><path d="M15 5l-7 7 7 7" /></svg>
export const HomeIcon = ({ size }: P) => <svg {...base(size)}><path d="M3.5 11L12 4l8.5 7" /><path d="M6 9.5V20h12V9.5" /><path d="M10 20v-5h4v5" /></svg>
export const SaleIcon = ({ size }: P) => <svg {...base(size)}><path d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v7a2.5 2.5 0 0 1-2.5 2.5H10l-4.5 4v-4A2.5 2.5 0 0 1 4 13.5z" /><path d="M9 10h6" /></svg>
export const AskIcon = ({ size }: P) => <svg {...base(size)}><circle cx="12" cy="12" r="8.5" /><path d="M9.6 9.4a2.5 2.5 0 1 1 3.4 2.3c-.7.3-1 .8-1 1.5v.6M12 16.8h.01" /></svg>
export const MeIcon = ({ size }: P) => <svg {...base(size)}><circle cx="12" cy="8" r="3.6" /><path d="M5 20c1-3.8 3.7-5.8 7-5.8s6 2 7 5.8" /></svg>
export const StepsIcon = ({ size }: P) => <svg {...base(size)}><path d="M8 6h12M8 12h12M8 18h12" /><circle cx="4" cy="6" r="1" /><circle cx="4" cy="12" r="1" /><circle cx="4" cy="18" r="1" /></svg>
export const ReceiptIcon = ({ size }: P) => <svg {...base(size)}><path d="M6 3h12v18l-3-2-3 2-3-2-3 2z" /><path d="M9 8h6M9 12h6M9 16h3" /></svg>
export const CameraIcon = ({ size }: P) => <svg {...base(size)}><path d="M4 8h3l1.5-2.5h7L17 8h3v11H4z" /><circle cx="12" cy="13.5" r="3.5" /></svg>
export const CalendarIcon = ({ size }: P) => <svg {...base(size)}><rect x="4" y="5.5" width="16" height="14.5" rx="2" /><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4" /></svg>
export const PlanIcon = ({ size }: P) => <svg {...base(size)}><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></svg>
export const AdvisorIcon = ({ size }: P) => <svg {...base(size)}><path d="M12 21c-4-3-7-6.5-7-10.5C5 6.4 8.1 3.5 12 3.5s7 2.9 7 7c0 4-3 7.5-7 10.5z" /><path d="M12 8v5M9.5 10.5h5" /></svg>
export const GaugeIcon = ({ size }: P) => <svg {...base(size)}><path d="M4 17a8 8 0 1 1 16 0" /><path d="M12 17l4-5" /></svg>
export const GainsIcon = ({ size }: P) => <svg {...base(size)}><circle cx="8" cy="9" r="3" /><circle cx="16" cy="9" r="3" /><path d="M3 20c.7-3 2.7-4.6 5-4.6s4.3 1.6 5 4.6M11 20c.7-3 2.7-4.6 5-4.6s4.3 1.6 5 4.6" /></svg>
export const BookIcon = ({ size }: P) => <svg {...base(size)}><path d="M5 4h10a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z" /><path d="M5 17a3 3 0 0 1 3-3h10" /></svg>
export const Spark = ({ size }: P) => <svg {...base(size)}><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5v5M12 16h.01" /></svg>
export const PrintIcon = ({ size }: P) => <svg {...base(size)}><path d="M7 9V4h10v5" /><rect x="4" y="9" width="16" height="7" rx="1.5" /><path d="M7 14h10v6H7z" /></svg>
export const Chev = ({ size }: P) => <svg {...base(size)}><path d="M9 5l7 7-7 7" /></svg>

// Small pieces the buyer's, the transporter's and the Cafe's screens share: the bottom tab bar (thumb reach on a
// phone), the "prototype fallback" label, a poll that runs only while the screen is on show, speak-or-type input,
// a photo with location and time, and the sample seal (scanned from a photo where the phone can, else pasted).
import { useCallback, useEffect, useRef, useState } from 'react'
import { asciiDigits } from './i18n/words'
import { useRecorder } from './recorder'
import { RLOCALE, roleLangNow, tr, type RKey, type RLang } from './i18n/roles'
import { Mic, Stop } from './icons'
import { keys } from './api'
import { roles, type AiLabel, type Rescan as RescanOut } from './apiRoles'

/** Re-read every `ms` while `on` (a hidden stage screen does not poll). */
export function usePoll(f: () => void, ms: number, on: boolean) {
  useEffect(() => { if (!on) return; f(); const t = setInterval(f, ms); return () => clearInterval(t) }, [f, ms, on])
}

/** Which tab a role screen is on, kept in this browser (a per-viewer convenience only). */
export function useTab<T extends string>(role: string, tabs: readonly T[], first: T): [T, (t: T) => void] {
  const at = 'bele.tab.' + role
  const [tab, setTab] = useState<T>(() => { try { const v = localStorage.getItem(at) as T; return tabs.includes(v) ? v : first } catch { return first } })
  // each tab he opens is a history entry, so the phone's Back button goes to the tab before, not out of Bele
  const set = (t: T) => { if (t !== tab) { try { window.history.pushState({ beleTab: t, beleRole: role }, '') } catch { /* */ } } setTab(t); try { localStorage.setItem(at, t) } catch { /* private window */ } }
  useEffect(() => {
    try { if (!window.history.state?.beleTab) { window.history.replaceState({ beleTab: first, beleRole: role }, ''); window.history.pushState({ beleTab: tab, beleRole: role }, '') } } catch { /* */ }
    const pop = (e: PopStateEvent) => {
      const t = e.state?.beleRole === role && tabs.includes(e.state?.beleTab) ? (e.state.beleTab as T) : first
      setTab(t)
      if (!e.state?.beleTab) { try { window.history.pushState({ beleTab: first, beleRole: role }, '') } catch { /* */ } }
    }
    window.addEventListener('popstate', pop)
    return () => window.removeEventListener('popstate', pop)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  return [tab, set]
}

export type Tab<T extends string> = { id: T; label: string; icon: (p: { size?: number }) => React.ReactElement; badge?: number }
/** The screen's sections as a tab bar held at the bottom edge, where a thumb reaches on a phone. */
export function RoleTabs<T extends string>({ tabs, tab, set, label }: { tabs: Tab<T>[]; tab: T; set: (t: T) => void; label: string }) {
  return (
    <nav className="rtabs" aria-label={label}>
      {tabs.map((t) => (
        <button key={t.id} className={tab === t.id ? 'on' : ''} aria-current={tab === t.id ? 'page' : undefined} onClick={() => { set(t.id); window.scrollTo?.({ top: 0 }) }}>
          <span className="rtab-ic" aria-hidden="true"><t.icon size={20} />{t.badge ? <span className="rtab-badge">{t.badge > 9 ? '9+' : t.badge}</span> : null}</span>
          <span className="rtab-l">{t.label}</span>
        </button>
      ))}
    </nav>
  )
}

/** "Prototype fallback: no AI key on this server." wherever a response says mode fallback. */
export function Fallback({ x, lang }: { x?: AiLabel | null; lang: RLang }) {
  if (!x || x.mode !== 'fallback' || !keys.hasStage()) return null
  return <p className="r-fallback">{tr(lang, 'r_fallback')}</p>
}

/** An answer the server gave as a refusal, said in its own words. */
export const Refusal = ({ msg }: { msg: string | null }) => (msg ? <p className="stopped" role="alert">{msg}</p> : null)

// Reject the whole value. Stripping characters can turn -5 or 1e5 into a different bid.
export function decimal(value: string, precision?: number) {
  const parts = value.split('.')
  const n = Number(value)
  return /^(?:\d+\.?\d*|\.\d+)$/.test(value) && Number.isFinite(n)
    && (precision == null || (parts[1]?.length ?? 0) <= precision) ? n : NaN
}
export const validDays = (value: string) => /^\d+$/.test(value) && Number(value) <= 60

export const paise = (p: number | null | undefined) => '₹' + ((p ?? 0) / 100).toLocaleString('en-IN', { maximumFractionDigits: 2 })
/** a plain date the server sent as 2026-12-16, read in the screen's language: "16 Dec 2026" */
export const dmy = (lang: RLang, iso: string | null | undefined) => {
  const d = new Date(String(iso ?? '').slice(0, 10) + 'T00:00:00')
  return Number.isNaN(d.getTime()) ? String(iso ?? '') : d.toLocaleDateString(RLOCALE[lang], { day: 'numeric', month: 'short', year: 'numeric' })
}
/** "{n} acres" in the screen's language; English has its singular ("1 acre", not "1 acres") */
export const acresOf = (lang: RLang, n: number | string) => (lang === 'en' && Number(n) === 1 ? '1 acre' : tr(lang, 'acres', { n }))
/** A deal's or a job's steps in one slim strip (the farmer's sale has the same): done, now, next. */
export function Steps({ label, names, now }: { label: string; names: string[]; now: number }) {
  return (
    <ol className="tracker in-card" aria-label={label}>
      {names.map((nm, i) => {
        const st = i < now ? 'done' : i === now ? 'now' : 'next'
        return <li key={i} className={'tk ' + st} aria-current={st === 'now' ? 'step' : undefined}><span className="tk-step"><span className="tk-dot" aria-hidden="true" /><span className="tk-name">{nm}</span></span></li>
      })}
    </ol>
  )
}
/** seconds as "15 sec" or "2 min" in the screen's language */
export const spanOf = (lang: RLang, s: number) => (s < 90 ? tr(lang, 'dur_s', { n: Math.round(s) }) : tr(lang, 'dur_m', { n: Math.round(s / 60) }))
export const rupees = (x: number | null | undefined) => '₹' + Math.round(x ?? 0).toLocaleString('en-IN')
// a refused input (400, 422) is said in the screen's language; the server's own line is English and names its fields
export const errText = (e: any) => {
  const refused = e?.status === 400 || e?.status === 422
  const l = roleLangNow()
  // a bid far from the market says so in his language, with the market figure (server code PRICE_FAR)
  if (e?.code === 'PRICE_FAR' && e?.data?.ref_per_qtl) return tr(l, 'bid_price_far', { ref: '₹' + Number(e.data.ref_per_qtl).toLocaleString('en-IN') })
  return refused && l !== 'en' ? tr(l, 'err_check_input') : String(e?.message || e)
}

/** Speak or type one sentence. `send` gets either the recording or the typed words. */
export function SpeakOrType({ lang, hint, busy, send }: { lang: RLang; hint: string; busy: boolean; send: (x: { audio?: Blob; text?: string }) => void }) {
  const rec = useRecorder()
  const [text, setText] = useState('')
  const toggle = async () => {
    if (!rec.on) return rec.start()
    const blob = await rec.stop()
    if (blob) send({ audio: blob })
  }
  return (
    <div className="r-say">
      <label className="r-say-text">{hint}
        <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} maxLength={400} />
      </label>
      <div className="r-row">
        <button className="btn r-main" disabled={busy || text.trim().length < 3} onClick={() => send({ text: text.trim() })}>{tr(lang, 'r_read_back')}</button>
        <button className={'r-mic' + (rec.on ? ' on' : '')} disabled={busy} onClick={toggle} aria-pressed={rec.on}>
          {rec.on ? <Stop size={20} /> : <Mic size={20} />}<span>{tr(lang, rec.on ? 'r_mic_stop' : 'r_mic')}</span>
        </button>
      </div>
      {rec.error && <p className="muted">{tr(lang, 'r_mic_none')}</p>}
    </div>
  )
}

export type Fix = { lat: number; lon: number; accuracy_m: number | null; at: string; typed?: boolean }
/** The phone's location now (Geolocation API). On the stage demo, where a laptop has no location near the lot,
 * the operator may type one; it is labelled as typed. */
export function useLocation() {
  const [fix, setFix] = useState<Fix | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const ask = useCallback(() => {
    setErr(null)
    if (!navigator.geolocation) { setErr('no_geo'); return }
    setBusy(true)
    navigator.geolocation.getCurrentPosition(
      (p) => { setFix({ lat: p.coords.latitude, lon: p.coords.longitude, accuracy_m: p.coords.accuracy ?? null, at: new Date(p.timestamp).toISOString() }); setBusy(false) },
      (e) => { setErr(e.code === 1 ? 'geo_denied' : 'geo_failed'); setBusy(false) },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 },
    )
  }, [])
  return { fix, setFix, err, busy, ask }
}

/** A photo from the camera (or the gallery where the phone offers it), with a small preview. */
export function PhotoPick({ lang, photo, set, label }: { lang: RLang; photo: Blob | null; set: (b: Blob | null) => void; label: string }) {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => { if (!photo) { setUrl(null); return } const u = URL.createObjectURL(photo); setUrl(u); return () => URL.revokeObjectURL(u) }, [photo])
  return (
    <div className="r-photo">
      <label className="r-file">
        <input type="file" accept="image/*" capture="environment" onChange={(e) => set(e.target.files?.[0] ?? null)} />
        <span>{photo ? tr(lang, 'r_photo_again') : label}</span>
      </label>
      {url && <img src={url} alt={tr(lang, 'r_photo_alt')} />}
    </div>
  )
}

declare global { interface Window { BarcodeDetector?: any } }
/** The sample seal: scanned from a photo of its QR code where this phone's browser can read one (BarcodeDetector),
 * otherwise pasted as text. Nothing is decided here: the server checks the seal. */
export function SealInput({ lang, value, set }: { lang: RLang; value: string; set: (s: string) => void }) {
  const [note, setNote] = useState<string | null>(null)
  const can = typeof window !== 'undefined' && typeof window.BarcodeDetector === 'function'
  const input = useRef<HTMLInputElement>(null)
  const scan = async (f: File | undefined) => {
    if (!f) return
    setNote(null)
    try {
      const bmp = await createImageBitmap(f)
      const found = await new window.BarcodeDetector({ formats: ['qr_code'] }).detect(bmp)
      if (found?.[0]?.rawValue) set(String(found[0].rawValue)); else setNote(tr(lang, 'r_seal_unread'))
    } catch { setNote(tr(lang, 'r_seal_unread')) }
    if (input.current) input.current.value = ''
  }
  return (
    <div className="r-seal">
      {can && <label className="r-file small">
        <input ref={input} type="file" accept="image/*" capture="environment" onChange={(e) => scan(e.target.files?.[0])} />
        <span>{tr(lang, 'r_seal_scan')}</span>
      </label>}
      <label>{tr(lang, can ? 'r_seal_or_paste' : 'r_seal_paste')}
        <textarea rows={2} value={value} spellCheck={false} onChange={(e) => set(e.target.value)} />
      </label>
      {note && <p className="muted">{note}</p>}
    </div>
  )
}

/** The words a server's rule key stands for, in the screen's language; an unknown one shows as sent. */
export const word = (lang: RLang, map: Record<string, RKey>, k: string | null | undefined) => (k && map[k] ? tr(lang, map[k]) : (k ?? '').replace(/_/g, ' '))

const RESULT: Record<string, RKey> = { match: 'rs_match', within_band: 'rs_within', dispute: 'rs_dispute', human_review: 'rs_review' }
/** Rescan the sample seal at pickup: the seal and his own meter reading go to the server, which verifies the seal
 * and compares the reading inside the published band. The result is evidence: the slip does not change. */
export function Rescan({ lang, who }: { lang: RLang; who: 'buyer' | 'transporter' }) {
  const [open, setOpen] = useState(false)
  const [seal, setSeal] = useState('')
  const [pct, setPct] = useState('')
  const [busy, setBusy] = useState(false)
  const [out, setOut] = useState<RescanOut | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const go = async () => {
    setBusy(true); setErr(null); setOut(null)
    try { setOut(await roles.rescan(who, seal.trim(), decimal(pct))) } catch (e) { setErr(errText(e)) }
    setBusy(false)
  }
  if (!open) return <button className="ghost r-left" onClick={() => setOpen(true)}>{tr(lang, 'rs_open')}</button>
  const ok = seal.trim().length >= 2 && decimal(pct) > 0 && decimal(pct) < 60
  return (
    <div className="r-card">
      <b>{tr(lang, 'rs_head')}</b>
      <p className="muted">{tr(lang, 'rs_sub')}</p>
      <SealInput lang={lang} value={seal} set={setSeal} />
      <div className="bid-form one"><label>{tr(lang, 'rs_meter')}<input inputMode="decimal" value={pct} onChange={(e) => setPct(asciiDigits(e.target.value))} /></label></div>
      <button className="btn r-main" disabled={busy || !ok} onClick={go}>{tr(lang, 'rs_send')}</button>
      <Refusal msg={err} />
      {out && <div className={'r-result r-' + out.result}>
        <b>{word(lang, RESULT, out.result)}</b>
        <span>{out.sealed_moisture_pct != null ? tr(lang, 'rs_numbers', { sealed: out.sealed_moisture_pct, now: out.rescan_moisture_pct, tol: out.tolerance_points }) : tr(lang, 'rs_unverified')}</span>
        <span className="muted">{tr(lang, 'rs_slip')}</span>
      </div>}
    </div>
  )
}

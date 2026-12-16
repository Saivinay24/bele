// Small pieces the buyer's, the transporter's and the Cafe's screens share: the bottom tab bar (thumb reach on a
// phone), the "prototype fallback" label, a poll that runs only while the screen is on show, speak-or-type input,
// a photo with location and time, and the sample seal (scanned from a photo where the phone can, else pasted).
import { useCallback, useEffect, useRef, useState } from 'react'
import { useRecorder } from './recorder'
import { tr, type RKey, type RLang } from './i18n/roles'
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
  const set = (t: T) => { setTab(t); try { localStorage.setItem(at, t) } catch { /* private window */ } }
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

export const paise = (p: number | null | undefined) => '₹' + Math.round((p ?? 0) / 100).toLocaleString('en-IN')
export const rupees = (x: number | null | undefined) => '₹' + Math.round(x ?? 0).toLocaleString('en-IN')
export const errText = (e: any) => String(e?.message || e)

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
    try { setOut(await roles.rescan(who, seal.trim(), Number(pct))) } catch (e) { setErr(errText(e)) }
    setBusy(false)
  }
  if (!open) return <button className="ghost r-left" onClick={() => setOpen(true)}>{tr(lang, 'rs_open')}</button>
  const ok = seal.trim().length >= 2 && Number(pct) > 0 && Number(pct) < 60
  return (
    <div className="r-card">
      <b>{tr(lang, 'rs_head')}</b>
      <p className="muted">{tr(lang, 'rs_sub')}</p>
      <SealInput lang={lang} value={seal} set={setSeal} />
      <div className="bid-form one"><label>{tr(lang, 'rs_meter')}<input inputMode="decimal" value={pct} onChange={(e) => setPct(e.target.value.replace(/[^0-9.]/g, ''))} /></label></div>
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

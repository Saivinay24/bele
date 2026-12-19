import { useEffect, useRef, useState } from 'react'
import { asciiDigits } from './i18n/words'
import { api, ApiError, keys } from './api'
import { useRecorder } from './recorder'
import { Check, Mic } from './icons'
import { chosenLang, gloss, t, useI18n, type Key, type Vars } from './i18n'

// Call Bele: the third channel, for a farmer with no smartphone. THE TELEPHONE LINE IS SIMULATED: this handset is
// drawn in the browser and talks to the same server as the app, over /api/call (same engine, same consent gates).
// What Bele says comes from the server in the farmer's language (src/bele/lang); this file only holds the handset's
// own labels (web/src/i18n, call channel block). The English under a label is the jury's gloss, stage demo only.

type Prompt = { text: string; en: string; lang: string; audio: string }
type CallState = {
  call_id: string; state: string; turn: number; prompt: Prompt; expects: 'pin' | 'keys' | 'speech' | 'keys_or_speech' | 'none'
  hold: { text: string; en: string; audio: string } | null; ended: boolean; end_reason: string | null; case_id?: string
}
type Line = { who: 'bele' | 'caller'; text: string; en?: string; lang?: string }

// the stage demo's sample farmer gets this PIN, shown on screen (BELE_DEMO=1 only)
export const SAMPLE_PIN = '2580'
const KEYPAD = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '*', '0', '#']

async function j<T>(r: Response): Promise<T> {
  const body = await r.json().catch(() => ({}))
  if (!r.ok) throw new ApiError(body?.error?.message || `request failed (${r.status})`, r.status, false, body?.error)
  return body as T
}
const bearer = (k: string) => ({ authorization: `Bearer ${k}` })
const personH = (): Record<string, string> => { const p = keys.person(); return p ? { 'x-bele-person': p.key } : {} }
const setPin = (pin: string, code?: string) =>
  fetch('/api/farmers/call-pin', { method: 'POST', headers: { 'content-type': 'application/json', ...personH() }, body: JSON.stringify(code ? { pin, code } : { pin }) }).then(j<any>)

export const PhoneIcon = ({ size = 22, down = false }: { size?: number; down?: boolean }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" style={down ? { transform: 'rotate(135deg)' } : undefined} aria-hidden="true">
    <path d="M5 4h3.5l1.5 4-2 1.5a11 11 0 0 0 6.5 6.5l1.5-2 4 1.5V19a1.5 1.5 0 0 1-1.5 1.5A16.5 16.5 0 0 1 3.5 5.5 1.5 1.5 0 0 1 5 4z" />
  </svg>
)

function useLang() {
  const i18n = useI18n()
  const lang = chosenLang(i18n)
  return { lang, tr: (k: Key, v?: Vars) => t(lang, k, v), gl: (k: Key, v?: Vars) => gloss(lang, k, v) }
}
function L({ k, v, stage }: { k: Key; v?: Vars; stage: boolean }) {
  const { lang, tr, gl } = useLang()
  return <span className="lbl"><span lang={lang}>{tr(k, v)}</span>{stage && <small className="gloss" lang="en">{gl(k, v)}</small>}</span>
}

// one audio element for the handset's earpiece
const ear: HTMLAudioElement | null = typeof Audio === 'function' ? new Audio() : null

/** The small control on the farmer's phone: set the call PIN with his person key. Changing it, or unlocking it after
 *  three wrong tries, needs a fresh one-time code to his own number (the SMS is simulated). */
export function SetPin({ close }: { close: () => void }) {
  const { lang } = useLang()
  const stage = keys.hasStage()
  const [pin, setPinV] = useState(''), [code, setCode] = useState(''), [phone, setPhone] = useState('')
  const [needCode, setNeedCode] = useState(false), [sent, setSent] = useState(false), [done, setDone] = useState(false)
  const [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null)
  const digits = (v: string, n: number) => asciiDigits(v).replace(/\D/g, '').slice(0, n)
  const save = async () => {
    setBusy(true); setErr(null)
    try { await setPin(pin, needCode ? code : undefined); setDone(true) } catch (e: any) {
      if (/already set|locked/i.test(String(e?.message)) || e?.code === 'CODE_NEEDED') setNeedCode(true)
      setErr(pinErr(e))
    } finally { setBusy(false) }
  }
  const send = async () => {
    setBusy(true); setErr(null)
    try {
      const r = await api.otp(phone); setSent(true)
      const c = String(r.simulated_sms || '').split('code is ')[1]?.slice(0, 6)
      if (c) setCode(c) // stage demo: the simulated SMS is shown, so the code is filled in
    } catch (e: any) { setErr(pinErr(e)) } finally { setBusy(false) }
  }
  // the server's refusals are English lines; a farmer reading Kannada, Telugu or Hindi was shown "choose a PIN that
  // is not one digit repeated, a run like 1234, ..." as it came. Each known refusal is said in his language
  const pinErr = (e: any): string => {
    const reason = e?.data?.reason
    if (e?.code === 'WEAK_PIN') return t(lang, 'call_pin_weak')
    if (e?.code === 'CODE_NEEDED') return t(lang, 'call_pin_code')
    if (e?.code === 'BAD_CODE' && ['wrong', 'expired', 'locked'].includes(reason)) return t(lang, ('otp_' + reason) as Key)
    if (e?.status === 400 || e?.status === 422) return t(lang, 'err_check_input')
    return lang === 'en' ? String(e?.message || 'failed') : t(lang, 'err_check_input')
  }
  return (
    <div className="pin-sheet" role="dialog" aria-label="Call PIN">
      <div className="pin-card">
        <h2><L k="call_pin_title" stage={stage} /></h2>
        <p className="muted" lang={lang}>{t(lang, 'call_pin_why')}</p>
        {done ? <p className="pin-ok"><Check size={18} /><L k="call_pin_saved" stage={stage} /></p> : <>
          <label className="field"><L k="call_pin_4" stage={stage} /><input type="password" inputMode="numeric" autoComplete="off" maxLength={4} value={pin} onChange={(e) => setPinV(digits(e.target.value, 4))} /></label>
          {needCode && <>
            <p className="muted"><L k="call_pin_code" stage={stage} /></p>
            <label className="field"><L k="mobile_number" stage={stage} /><input type="tel" inputMode="numeric" maxLength={10} value={phone} disabled={sent} onChange={(e) => setPhone(digits(e.target.value, 10))} /></label>
            {sent ? <label className="field"><L k="code_6" stage={stage} /><input inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(digits(e.target.value, 6))} /></label>
              : <button className="ghost" disabled={busy || !/^[6-9]\d{9}$/.test(phone)} onClick={send}><L k="send_code" stage={stage} /></button>}
          </>}
          {err && <p className="pin-err" role="alert" lang={lang}>{err}</p>}
          <button className="big yes" disabled={busy || pin.length !== 4 || (needCode && code.length !== 6)} onClick={save}><L k="call_pin_save" stage={stage} /></button>
        </>}
        <button className="ghost" onClick={close}><L k="call_pin_close" stage={stage} /></button>
      </div>
    </div>
  )
}

/** The simulated handset. */
export default function Call({ stage, voice }: { stage: boolean; voice: boolean }) {
  const { lang } = useLang()
  // leaving the handset (back to the app, another role, sign out) ends its sound
  useEffect(() => () => { try { ear?.pause() } catch { /* nothing playing */ } }, [])
  useEffect(() => { const h = () => { if (document.hidden) { try { ear?.pause() } catch { /* */ } } }; document.addEventListener('visibilitychange', h); return () => document.removeEventListener('visibilitychange', h) }, [])
  const [from, setFrom] = useState('')
  const [samplePin, setSamplePin] = useState<string | null>(null)
  const [call, setCall] = useState<CallState | null>(null)
  const [key, setKey] = useState('')
  const [buf, setBuf] = useState('')
  const [log, setLog] = useState<Line[]>([])
  const [busy, setBusy] = useState(false)
  const [listening, setListening] = useState(false)
  const [secs, setSecs] = useState(0)
  const [err, setErr] = useState<string | null>(null)
  const rec = useRecorder()
  const logEnd = useRef<HTMLDivElement>(null)

  // stage demo: the sample farmer's number is the caller id, and his call PIN is set (through the real route, with
  // the one-time code the simulated SMS shows) and shown, so the demo needs no typing
  useEffect(() => {
    if (!stage) return
    let off = false
    ;(async () => {
      try {
        const s = await fetch('/api/demo/session', { method: 'POST' }).then(j<any>)
        const phone: string = s.sample_farmer.phone
        if (!off) setFrom(phone)
        if (!keys.person()) await api.registerSample()
        if (keys.person()?.last4 !== phone.slice(-4)) return
        const o = await api.otp(phone)
        const code = String(o.simulated_sms || '').split('code is ')[1]?.slice(0, 6)
        await setPin(SAMPLE_PIN, code)
        if (!off) setSamplePin(SAMPLE_PIN)
      } catch { /* the stage controls are not on */ }
    })()
    return () => { off = true }
  }, [stage])

  const live = !!call && !call.ended
  useEffect(() => { if (!live) return; const i = window.setInterval(() => setSecs((s) => s + 1), 1000); return () => window.clearInterval(i) }, [live])
  useEffect(() => { logEnd.current?.scrollIntoView({ block: 'nearest' }) }, [log.length])

  const play = async (url: string, k = key) => {
    if (!voice || !ear) return
    try {
      const r = await fetch(url, { headers: bearer(k) })
      if (!r.ok) return
      ear.src = URL.createObjectURL(await r.blob())
      await ear.play()
    } catch { /* the caption is on screen */ }
  }
  const heard = (s: CallState, k = key) => {
    setCall(s); setBuf('')
    setLog((l) => [...l, { who: 'bele', text: s.prompt.text, en: s.prompt.en, lang: s.prompt.lang }])
    play(s.prompt.audio, k)
  }
  const fail = (e: any) => setErr(e?.message || 'failed')

  const dial = async () => {
    setErr(null); setBusy(true); setLog([]); setSecs(0)
    try {
      const s = await fetch('/api/call/start', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ from }) }).then(j<CallState & { call_key: string }>)
      setKey(s.call_key)
      heard(s, s.call_key)
    } catch (e) { fail(e) } finally { setBusy(false) }
  }
  const hangup = async () => {
    if (!call) return
    ear?.pause()
    try { setCall(await fetch(`/api/call/${call.call_id}/hangup`, { method: 'POST', headers: bearer(key) }).then(j<CallState>)) } catch (e) { fail(e) }
  }
  const sendKeys = async (digits: string) => {
    if (!call) return
    setBusy(true); setErr(null)
    setLog((l) => [...l, { who: 'caller', text: call.expects === 'pin' ? '•'.repeat(digits.length) : digits }])
    try { heard(await fetch(`/api/call/${call.call_id}/keys`, { method: 'POST', headers: { ...bearer(key), 'content-type': 'application/json' }, body: JSON.stringify({ digits, turn: call.turn }) }).then(j<CallState>)) }
    catch (e) { fail(e) } finally { setBusy(false) }
  }
  const press = (d: string) => {
    if (!live) { if (/\d/.test(d) && from.length < 10) setFrom((f) => f + d); return }
    if (busy || call!.expects === 'none') return
    if (call!.expects === 'pin') {
      const next = (buf + d).replace(/\D/g, '')
      if (next.length < 4) return setBuf(next)
      return sendKeys(next.slice(0, 4))
    }
    sendKeys(d)
  }
  const speech = async (body: FormData, said: string) => {
    if (!call) return
    setBusy(true); setListening(true); setErr(null)
    setLog((l) => [...l, { who: 'caller', text: said }])
    if (call.hold) play(call.hold.audio) // the hold line, so the caller never hears dead air while Bele listens
    body.append('turn', String(call.turn))
    try { heard(await fetch(`/api/call/${call.call_id}/speech`, { method: 'POST', headers: bearer(key), body }).then(j<CallState>)) }
    catch (e) { fail(e) } finally { setBusy(false); setListening(false) }
  }
  const talkStart = () => { if (live && !busy && call!.expects !== 'pin' && call!.expects !== 'none') rec.start() }
  const talkEnd = async () => {
    if (!rec.on) return
    const blob = await rec.stop()
    if (!blob) return
    const f = new FormData(); f.append('audio', blob, 'said.' + (/mp4/.test(blob.type) ? 'm4a' : 'webm'))
    speech(f, '(spoken)')
  }
  const sample = () => { const f = new FormData(); f.append('sample', '1'); speech(f, 'Sample caller: the sample lot (sample audio skipped)') }

  const mmss = `${String(Math.floor(secs / 60)).padStart(2, '0')}:${String(secs % 60).padStart(2, '0')}`
  const canTalk = live && !busy && (call!.expects === 'speech' || call!.expects === 'keys_or_speech')
  return (
    <section className="handset" aria-label="Call Bele">
      <div className="handset-ear" aria-hidden="true" />
      <div className="lcd" aria-live="polite">
        <div className="lcd-top">
          <span><L k="call_title" stage={stage} /></span>
          <span className="lcd-timer" lang="en">{live ? mmss : call?.ended ? <L k="call_ended" stage={false} /> : ''}</span>
        </div>
        {!call || call.ended ? (
          <div className="lcd-idle">
            <label className="lcd-from"><L k="call_from" stage={stage} />
              <input type="tel" inputMode="numeric" maxLength={10} value={from} onChange={(e) => setFrom(asciiDigits(e.target.value).replace(/\D/g, '').slice(0, 10))} />
            </label>
            {samplePin && <div className="lcd-note" lang="en">Stage demo: the sample farmer's call PIN is <b>{samplePin}</b></div>}
            {call?.ended && <div className="lcd-note" lang="en">Ended: {call.end_reason}</div>}
          </div>
        ) : (
          <div className="lcd-live">
            {listening && call.hold
              ? <div className="caption hold" role="status"><span className="dots"><i /><i /><i /></span><span lang={call.prompt.lang}>{call.hold.text}</span>{stage && <small lang="en">{call.hold.en}</small>}</div>
              : <div className="caption"><p lang={call.prompt.lang}>{call.prompt.text}</p>{stage && <small lang="en">{call.prompt.en}</small>}</div>}
            {call.expects === 'pin' && <div className="pin-dots" aria-label="PIN digits typed">{[0, 1, 2, 3].map((i) => <i key={i} className={i < buf.length ? 'on' : ''} />)}</div>}
          </div>
        )}
      </div>
      {err && <div className="handset-err" role="alert" lang="en">{err}</div>}
      <div className="handset-row">
        {live
          ? <button className="hk end" onClick={hangup} aria-label={t(lang, 'call_hangup')}><PhoneIcon down /><L k="call_hangup" stage={false} /></button>
          : <button className="hk dial" onClick={dial} disabled={busy || !/^[6-9]\d{9}$/.test(from)} aria-label={t(lang, 'call_dial')}><PhoneIcon /><L k="call_dial" stage={false} /></button>}
      </div>
      <div className="keypad" role="group" aria-label="Keypad">
        {KEYPAD.map((d) => <button key={d} className="kp" onClick={() => press(d)} disabled={live && (busy || call!.expects === 'none')} aria-label={`key ${d}`}>{d}</button>)}
      </div>
      <button className={'talk' + (rec.on ? ' on' : '')} disabled={!canTalk || !voice} onPointerDown={talkStart} onPointerUp={talkEnd} onPointerLeave={talkEnd}
        aria-label={t(lang, rec.on ? 'call_release' : 'call_talk')}>
        <Mic size={20} /><L k={busy && listening ? 'call_listening' : rec.on ? 'call_release' : 'call_talk'} stage={stage} />
      </button>
      {stage && live && call!.state === 'listing' && call!.expects === 'speech' &&
        <button className="demo-skip" lang="en" disabled={busy} onClick={sample}>Sample caller: say the sample lot (sample audio skipped)</button>}
      {stage && <button className="demo-skip" lang="en" disabled={busy} onClick={() => api.advance(720).catch(fail)}>Stage demo: skip the clock 12 hours</button>}
      {log.length > 0 && <div className="call-log" lang="en" aria-label="What was said on the call">
        {log.map((l, i) => <p key={i} className={l.who}><b>{l.who === 'bele' ? 'Bele' : 'Caller'}:</b> {l.who === 'bele' ? (stage ? l.en : <span lang={l.lang}>{l.text}</span>) : l.text}</p>)}
        <div ref={logEnd} />
      </div>}
      {!voice && <div className="lcd-note" lang="en">Voice is off on this server: Bele's words are shown as captions only.</div>}
    </section>
  )
}


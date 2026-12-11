import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { api, CROP_EN, CROP_KN, keys, rsPaise, type Case } from './api'
import { useRecorder } from './recorder'
import { Check, Mic, Play, Stop, Store } from './icons'

// The farmer's phone. Kannada is the interface; the small English line under each label is a gloss for the jury
// and is shown only on the stage demo (BELE_DEMO=1). Every agent message is spoken aloud by itself when voice is on.

type Props = { c: Case | null; voice: boolean; stage: boolean; act: (p: Promise<any>) => Promise<any>; onCreated: (c: Case) => void; onNew: () => void; refresh: () => void }

const SAMPLE = {
  transcript: 'ನನ್ನ ಹತ್ತಿರ ಇಪ್ಪತ್ತು ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ ಇದೆ, ಮುಂದಿನ ವಾರ ಸಿದ್ಧ. ಮಂಜುನಾಥ ಅವರಿಗೆ ಹದಿನೈದು ಸಾವಿರ ಬಾಕಿ ಇದೆ, ನೂರಕ್ಕೆ ಎರಡು ರೂಪಾಯಿ ಬಡ್ಡಿ, ನಾಲ್ಕು ತಿಂಗಳಿಂದ. ಅವರು ಕ್ವಿಂಟಾಲ್‌ಗೆ ಸಾವಿರದ ನಾನೂರ ಎಂಬತ್ತು ರೂಪಾಯಿ ಹೇಳಿದ್ದಾರೆ.',
  english: 'I have twenty quintals of maize, ready next week. I owe Manjunath fifteen thousand, at two rupees per hundred, for four months. He quoted me 1,480 rupees a quintal.',
  draft_lot: { crop: 'maize', quantity_qtl: 20, home_mandi: 'Davangere', village_cluster: 'Mayakonda', ready_date: null, reserve_price_per_qtl: null, moisture_pct: null, trader_quote_per_qtl: 1480 },
  draft_dues: { trader_id: 'T01', trader_name: 'Manjunath', principal_rupees: 15000, rate_pa: 0.24, days_outstanding: 120 },
  unconfirmed: [] as string[],
  typed: true,
}

// No microphone (an in-app browser, permission refused) or he would rather type: the same form, empty.
const BLANK = {
  transcript: '', english: '',
  draft_lot: { crop: 'maize', quantity_qtl: '', home_mandi: 'Davangere', village_cluster: 'Mayakonda', ready_date: null, reserve_price_per_qtl: null, moisture_pct: null, trader_quote_per_qtl: '' },
  draft_dues: null, unconfirmed: [] as string[], typed: true,
}

const calm = () => typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches
const audioCache = new Map<string, string>()

// One audio element for every spoken message. A phone browser only lets a page make sound from an element the
// person has started with a tap, so the first tap anywhere starts this one on a moment of silence; after that
// Bele's replies can speak by themselves.
const player: HTMLAudioElement | null = typeof Audio === 'function' ? new Audio() : null
let unlocked = false
function silence(): string {
  const n = 2400, b = new ArrayBuffer(44 + n * 2), v = new DataView(b)
  const str = (o: number, t: string) => { for (let i = 0; i < t.length; i++) v.setUint8(o + i, t.charCodeAt(i)) }
  str(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); str(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true)
  v.setUint16(22, 1, true); v.setUint32(24, 24000, true); v.setUint32(28, 48000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true)
  str(36, 'data'); v.setUint32(40, n * 2, true)
  return URL.createObjectURL(new Blob([b], { type: 'audio/wav' }))
}

// What the voice is doing, for the screen: a spoken reply takes about 10 seconds to make, and silence with nothing
// on screen looks broken. `blocked` is a reply the phone would not play because nothing has been tapped yet.
type Voice = { text: string | null; phase: 'idle' | 'preparing' | 'playing' | 'blocked' }
let voiceNow: Voice = { text: null, phase: 'idle' }
const watchers = new Set<() => void>()
const setVoice = (v: Voice) => { voiceNow = v; watchers.forEach((f) => f()) }
const useVoice = () => useSyncExternalStore((f) => { watchers.add(f); return () => { watchers.delete(f) } }, () => voiceNow)

// Messages are spoken one after another, in the order Bele said them. `turn` moves on whenever he answers or asks
// for one message himself: whatever was waiting or still being made for the earlier turn is dropped, so an old
// reply that arrives late can never talk over a newer one.
type Line = { text: string; id: string }
let queue: Line[] = []
let turn = 0
let pumpingFor = -1
const making = new Map<string, Promise<string>>()
const fetchVoice = (l: Line): Promise<string> => {
  const have = audioCache.get(l.text)
  if (have) return Promise.resolve(have)
  let p = making.get(l.text)
  if (!p) {
    p = api.tts(l.text, l.id).then((u) => { audioCache.set(l.text, u); return u }).finally(() => making.delete(l.text))
    making.set(l.text, p)
  }
  return p
}
let endPlay: (() => void) | null = null
if (player) for (const ev of ['ended', 'error']) player.addEventListener(ev, () => { endPlay?.() })

// If the speech service cannot answer (over its quota, or slow), the phone's own Kannada voice reads the message.
function sayOnPhone(text: string): Promise<void> {
  return new Promise((ok, no) => {
    const synth = typeof window !== 'undefined' ? window.speechSynthesis : undefined
    const kn = synth?.getVoices().find((x) => x.lang.toLowerCase().startsWith('kn'))
    if (!synth || !kn) return no(new Error('no Kannada voice on this phone'))
    const u = new SpeechSynthesisUtterance(text)
    u.voice = kn; u.lang = kn.lang; u.rate = 0.95
    u.onend = () => ok(); u.onerror = () => no(new Error('could not speak'))
    synth.cancel(); synth.speak(u)
  })
}

async function playOne(l: Line, mine: number): Promise<void> {
  setVoice({ text: l.text, phase: 'preparing' })
  let url: string
  try { url = await fetchVoice(l) } catch {
    if (mine !== turn) return
    setVoice({ text: l.text, phase: 'playing' })
    await sayOnPhone(l.text).catch(() => {})  // no voice at all: the text is on screen
    return
  }
  if (mine !== turn || !player) return
  player.pause()
  player.src = url
  const ended = new Promise<void>((ok) => { endPlay = ok })
  try { await player.play() } catch {
    // the phone refuses sound until he has tapped something: keep the message and say so on screen
    if (mine === turn) { queue = []; blockedFor = l.id; setVoice({ text: l.text, phase: 'blocked' }); throw new Error('blocked') }
    return
  }
  if (mine !== turn) return
  setVoice({ text: l.text, phase: 'playing' })
  await ended
}
async function pump() {
  if (pumpingFor === turn) return  // this turn's messages are already being worked through
  const mine = pumpingFor = turn
  try {
    while (queue.length && mine === turn) await playOne(queue.shift()!, mine)
    if (mine === turn) setVoice({ text: null, phase: 'idle' })
  } catch { /* blocked: the screen shows it */ } finally {
    if (pumpingFor === mine) pumpingFor = -1
  }
}
/** Stop whatever is being spoken or prepared (he has answered, or left the lot). */
function hush() {
  turn++; queue = []
  player?.pause(); endPlay?.(); endPlay = null
  if (typeof window !== 'undefined') window.speechSynthesis?.cancel()
  setVoice({ text: null, phase: 'idle' })
}
/** Bele's new messages, in order, after anything already being spoken. They are all sent to be made at once. */
function sayNext(lines: Line[]) {
  for (const l of lines) { queue.push(l); fetchVoice(l).catch(() => {}) }
  pump()
}
/** He asked to hear this one: it replaces whatever was playing. */
function sayNow(l: Line) { hush(); queue = [l]; pump() }

function unlockAudio() {
  if (unlocked || !player) return
  unlocked = true
  const waiting = voiceNow.phase === 'blocked' ? voiceNow.text : null
  if (voiceNow.phase === 'playing') return  // sound is already allowed and in use
  player.src = silence()
  player.play().then(() => { if (waiting && voiceNow.phase === 'blocked' && voiceNow.text === waiting) sayNow({ text: waiting, id: blockedFor }) }).catch(() => { unlocked = false })
}
let blockedFor = ''
// touchend and click as well as pointerdown: an iPhone counts the lift of the finger, not the touch, as the tap
if (typeof window !== 'undefined') for (const ev of ['pointerdown', 'pointerup', 'touchend', 'click', 'keydown']) window.addEventListener(ev, unlockAudio, { capture: true, passive: true })

/** Kannada label with an English gloss for the jury (stage demo only). */
function L({ kn, en }: { kn: string; en: string }) {
  return <span className="lbl"><span lang="kn">{kn}</span>{keys.hasStage() && <small className="gloss" lang="en">{en}</small>}</span>
}

function Speak({ text, id }: { text: string; id: string }) {
  const v = useVoice()
  const phase = v.text === text ? v.phase : 'idle'
  if (phase === 'preparing') return <button className="speak busy" onClick={hush} aria-label="ಧ್ವನಿ ಸಿದ್ಧವಾಗುತ್ತಿದೆ (preparing the voice; tap to stop)"><span className="dots"><i /><i /><i /></span><span lang="kn">ಧ್ವನಿ ಸಿದ್ಧವಾಗುತ್ತಿದೆ…</span></button>
  if (phase === 'playing') return <button className="speak on" onClick={hush} aria-label="ನಿಲ್ಲಿಸಿ (stop)"><Stop size={16} /><span lang="kn">ನಿಲ್ಲಿಸಿ</span></button>
  return <button className={'speak' + (phase === 'blocked' ? ' blocked' : '')} onClick={() => sayNow({ text, id })} aria-label={phase === 'blocked' ? 'ಕೇಳಲು ಒತ್ತಿ (tap to hear)' : 'ಮತ್ತೆ ಕೇಳಿ (hear this again)'}><Play size={16} /><span lang="kn">{phase === 'blocked' ? 'ಕೇಳಲು ಒತ್ತಿ' : 'ಮತ್ತೆ ಕೇಳಿ'}</span></button>
}

/** While a reply is being made into speech, or the phone is holding it back, the answer bar says so. */
function VoiceLine() {
  const v = useVoice()
  if (v.phase === 'preparing') return <div className="voice-line" role="status"><span className="dots"><i /><i /><i /></span><L kn="ಧ್ವನಿ ಸಿದ್ಧವಾಗುತ್ತಿದೆ…" en="Preparing the voice, about 10 seconds. The text is above." /></div>
  if (v.phase === 'blocked') return <button className="voice-line tap" onClick={() => v.text && sayNow({ text: v.text, id: blockedFor })}><Play size={16} /><L kn="ಕೇಳಲು ಒತ್ತಿ" en="Tap to hear Bele" /></button>
  return null
}

export default function Phone({ c, voice, stage, act, onCreated, onNew, refresh }: Props) {
  const [me, setMe] = useState(keys.person())
  // on the stage demo the sample farmer's number is registered through the real one-time-code route
  useEffect(() => { if (!me && stage) api.registerSample().then(() => setMe(keys.person())).catch(() => {}) }, [me, stage])
  // the server no longer knows this browser's number: show the one-time-code screen again
  useEffect(() => { const out = () => setMe(keys.person()); window.addEventListener('bele:signed-out', out); return () => window.removeEventListener('bele:signed-out', out) }, [])
  // On a phone-width screen the keyboard takes half the window. While a field has focus nothing stays pinned over it:
  // the conversation and the answer bar become one page that scrolls, and the field is brought to the middle.
  const [typing, setTyping] = useState(false)
  const leave = useRef<number | undefined>(undefined)
  const box = useRef<HTMLElement>(null)
  const isField = (t: EventTarget | null): t is HTMLElement => t instanceof HTMLElement && /^(INPUT|SELECT|TEXTAREA)$/.test(t.tagName)
  const onFocus = (e: React.FocusEvent) => {
    if (!isField(e.target) || !window.matchMedia('(max-width: 760px)').matches) return
    window.clearTimeout(leave.current)
    setTyping(true)
    const el = e.target
    window.setTimeout(() => { if (document.activeElement === el) el.scrollIntoView({ block: 'center' }) }, 320)
  }
  const onBlur = (e: React.FocusEvent) => {
    if (!isField(e.target)) return
    const el = e.target
    // wait out the tap that caused the blur, so the button under the finger does not move before the click lands
    leave.current = window.setTimeout(() => {
      if (isField(document.activeElement)) return
      setTyping(false)
      // back to the pinned layout: the phone fills the window again, with the field he left still in view
      window.requestAnimationFrame(() => { box.current?.scrollIntoView({ block: 'start' }); if (el.isConnected) el.scrollIntoView({ block: 'nearest' }) })
    }, 400)
  }
  useEffect(() => () => window.clearTimeout(leave.current), [])
  return (
    <section ref={box} className={'phone' + (typing ? ' typing' : '')} aria-label="Farmer's phone" onFocus={onFocus} onBlur={onBlur}>
      <div className="phone-bar">
        <span>{me ? `${me.name} · ••••${me.last4}` : 'ಬೆಲೆ'}</span>
        <span className="phone-net" title={me ? 'Mobile number checked by one-time code' : undefined}>{me ? <>OTP <Check size={14} /></> : '4G'}</span>
      </div>
      {c ? <Chat key={c.case_id} c={c} voice={voice} act={act} onNew={onNew} refresh={refresh} /> : me ? <Listing voice={voice} act={act} onCreated={onCreated} /> : stage ? <div className="screen"><div className="working"><span className="dots"><i /><i /><i /></span>Registering the sample farmer by one-time code</div></div> : <Register act={act} done={() => setMe(keys.person())} />}
    </section>
  )
}

/** Outside the stage demo a farmer proves his number with a one-time code before he can list. */
function Register({ act, done }: { act: Props['act']; done: () => void }) {
  const [phone, setPhone] = useState(''), [code, setCode] = useState(''), [name, setName] = useState(''), [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [known, setKnown] = useState(false)
  const digits = (v: string, n: number) => v.replace(/\D/g, '').slice(0, n)
  const phoneOk = /^[6-9]\d{9}$/.test(phone), codeOk = /^\d{6}$/.test(code), nameOk = known || name.trim().length >= 2
  const send = async () => { setBusy(true); const r = await act(api.otp(phone)); setBusy(false); if (r) { setKnown(!!r.registered); setSent(true) } }
  const verify = async () => { setBusy(true); const r = await act(api.verify(phone, code, name.trim() || undefined)); setBusy(false); if (r) done() }
  return (
    <div className="screen">
      <div className="thread">
        <div className="bubble agent">
          <p lang="kn">ನಮಸ್ಕಾರ. ಮೊದಲು ನಿಮ್ಮ ಮೊಬೈಲ್ ನಂಬರ್ ಖಚಿತ ಮಾಡಬೇಕು. ನಿಮ್ಮ ನಂಬರಿಗೆ ಒಂದು ಕೋಡ್ ಬರುತ್ತದೆ.</p>
          <p className="en" lang="en">Hello. First your mobile number is checked: a code is sent to it. (The SMS gateway is simulated in this prototype.)</p>
        </div>
        <div className="draft">
          <label className="field"><L kn="ಮೊಬೈಲ್ ನಂಬರ್ (10 ಅಂಕಿ)" en="Mobile number, 10 digits" /><input type="tel" inputMode="numeric" autoComplete="tel-national" maxLength={10} value={phone} disabled={sent} onChange={(e) => setPhone(digits(e.target.value, 10))} /></label>
          {sent && <label className="field"><L kn="ಕೋಡ್ (6 ಅಂಕಿ)" en="Code, 6 digits" /><input type="text" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(digits(e.target.value, 6))} /></label>}
          {sent && !known && <label className="field"><L kn="ಬ್ಯಾಂಕ್ ಖಾತೆಯಲ್ಲಿರುವ ಹೆಸರು" en="Name on the bank account" /><input autoComplete="name" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} /></label>}
        </div>
      </div>
      <div className="actions">
        {!sent
          ? <button className="big yes" disabled={busy || !phoneOk} onClick={send}><L kn="ಕೋಡ್ ಕಳಿಸಿ" en="Send the code" /></button>
          : <>
            <button className="big yes" disabled={busy || !codeOk || !nameOk} onClick={verify}><Check /><L kn="ಖಚಿತ ಮಾಡಿ" en="Verify" /></button>
            <button className="ghost" disabled={busy} onClick={() => { setSent(false); setCode('') }}><L kn="ನಂಬರ್ ಬದಲಿಸಿ" en="Change the number" /></button>
          </>}
      </div>
    </div>
  )
}

function Listing({ voice, act, onCreated }: { voice: boolean; act: Props['act']; onCreated: Props['onCreated'] }) {
  const rec = useRecorder()
  const [heard, setHeard] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [noDues, setNoDues] = useState(false)
  // the two decimal fields keep what he typed ("1." on the way to "1.5"); the number is worked out beside it
  const [typed, setTyped] = useState<{ rate?: string; months?: string }>({})
  const open = (h: any) => { setTyped({}); setNoDues(false); setHeard(h) }

  const stopAndSend = async () => {
    const blob = await rec.stop()
    if (!blob) return
    setBusy(true)
    const r = await act(api.listingVoice(blob, 'Davangere'))
    setBusy(false)
    // the form can only show a crop Bele sells. If none was heard, or one it does not handle, maize is put in for
    // real (what he sees selected is what is sent) and the field is marked for him to check.
    if (r?.draft_lot) open(CROP_EN[r.draft_lot.crop] ? { ...r, unconfirmed: r.unconfirmed || [] } : { ...r, draft_lot: { ...r.draft_lot, crop: 'maize' }, unconfirmed: [...new Set([...(r.unconfirmed || []), 'crop'])] })
  }

  const d = heard?.draft_dues
  const months = d?.days_outstanding != null ? Math.round(d.days_outstanding / 3) / 10 : ''
  const ratePm = d?.rate_pa != null ? Math.round(d.rate_pa * 10000 / 12) / 100 : ''
  const duesOk = !d || (Number(d.principal_rupees) > 0 && d.days_outstanding != null && d.days_outstanding !== '' && !Number.isNaN(d.days_outstanding) && !Number.isNaN(d.rate_pa))
  const qtyOk = Number(heard?.draft_lot.quantity_qtl) > 0
  const dec = (v: string) => v.replace(',', '.').replace(/[^0-9.]/g, '')

  const start = async () => {
    if (!heard) return
    setBusy(true)
    const num = (v: any) => (v === '' || v == null ? null : Number(v))
    const lot = { ...heard.draft_lot, crop: heard.draft_lot.crop || 'maize', quantity_qtl: Number(heard.draft_lot.quantity_qtl) || 0,
      moisture_pct: num(heard.draft_lot.moisture_pct), trader_quote_per_qtl: num(heard.draft_lot.trader_quote_per_qtl) }
    const r = await act(api.create({ lot, dues: d ? { ...d, principal_rupees: Number(d.principal_rupees), days_outstanding: Number(d.days_outstanding) } : null, utterance: heard.transcript }))
    setBusy(false)
    if (r?.case_id) onCreated(r)
  }

  // the voice check calls the quantity field "quantity"; correcting it must clear its highlight too
  const set = (k: string, v: any) => setHeard({ ...heard, draft_lot: { ...heard.draft_lot, [k]: v }, unconfirmed: heard.unconfirmed.filter((x: string) => x !== k && x !== (k === 'quantity_qtl' ? 'quantity' : k)) })
  const setDue = (k: string, v: any, clear?: string) => setHeard({ ...heard, draft_dues: { ...heard.draft_dues, [k]: v }, unconfirmed: heard.unconfirmed.filter((x: string) => x !== (clear ?? k)) })
  const flag = (k: string) => heard?.unconfirmed?.includes(k) ? ' unsure' : ''
  const draftAt = useRef<HTMLDivElement>(null)
  // scroll the conversation only, never the page around it
  useEffect(() => { const d = draftAt.current, t = d?.parentElement; if (heard && d && t) t.scrollTo({ top: d.offsetTop - t.offsetTop - 8, behavior: calm() ? 'auto' : 'smooth' }) }, [!!heard]) // eslint-disable-line react-hooks/exhaustive-deps
  const greeting = 'ನಮಸ್ಕಾರ. ಯಾವ ಬೆಳೆ, ಎಷ್ಟು, ಯಾವಾಗ ಸಿದ್ಧ, ಯಾರಿಗಾದರೂ ಬಾಕಿ ಇದೆಯೇ, ಮತ್ತು ನಿಮ್ಮ ವ್ಯಾಪಾರಿ ಯಾವ ಬೆಲೆ ಹೇಳಿದ್ದಾರೆ ಎಂದು ಹೇಳಿ.'

  return (
    <div className="screen">
      <div className="thread">
      <div className="bubble agent">
        <p lang="kn">{greeting}</p>
        <p className="en" lang="en">Hello. Tell me the crop, how much, when it is ready, whether you owe a trader, and what price your trader quoted.</p>
        {voice && <Speak text={greeting} id="" />}
      </div>
      {heard && (
        <>
          {heard.transcript && <div className="bubble farmer">
            <p lang="kn">{heard.transcript}</p>
            {heard.english && <p className="en" lang="en">{heard.english}</p>}
          </div>}
          <div className="draft" ref={draftAt}>
            <div className="draft-title">{heard.transcript ? <L kn="ನಾನು ಕೇಳಿಸಿಕೊಂಡಿದ್ದು ಇದು. ತಪ್ಪಿದ್ದರೆ ಸರಿಪಡಿಸಿ." en="This is what I heard. Fix anything wrong." /> : <L kn="ನಿಮ್ಮ ಬೆಳೆಯ ವಿವರ ತುಂಬಿ." en="Fill in your crop's details." />}</div>
            <label className={'field' + flag('crop')}><L kn="ಬೆಳೆ" en="Crop" />
              <select value={heard.draft_lot.crop || ''} onChange={(e) => set('crop', e.target.value)}>
                {Object.keys(CROP_EN).map((k) => <option key={k} value={k}>{CROP_KN[k]} · {CROP_EN[k]}</option>)}
              </select>
            </label>
            <label className={'field' + flag('quantity')}><L kn="ಕ್ವಿಂಟಾಲ್" en="Quintals" />
              <input inputMode="decimal" value={heard.draft_lot.quantity_qtl ?? ''} onChange={(e) => { set('quantity_qtl', dec(e.target.value)) }} />
            </label>
            <label className={'field' + flag('trader_quote_per_qtl')}><L kn="ನಿಮ್ಮ ವ್ಯಾಪಾರಿ ಹೇಳಿದ ಬೆಲೆ ₹" en="Your trader's quote, ₹ a quintal (if any)" />
              <input inputMode="decimal" value={heard.draft_lot.trader_quote_per_qtl ?? ''} onChange={(e) => set('trader_quote_per_qtl', dec(e.target.value))} />
            </label>
            {d ? (
              <div className="dues-box">
                <div className="dues-h"><L kn={`${d.trader_name} ಅವರಿಗೆ ಬಾಕಿ`} en={`Owed to ${d.trader_name}`} />
                  <button className="link" onClick={() => setNoDues(true)}><L kn="ಬಾಕಿ ಇಲ್ಲ" en="No dues" /></button>
                </div>
                <label className={'field' + flag('dues_rupees')}><L kn="ಮೊತ್ತ ₹" en="Amount ₹" />
                  <input inputMode="numeric" value={d.principal_rupees ?? ''} onChange={(e) => setDue('principal_rupees', e.target.value.replace(/\D/g, ''), 'dues_rupees')} /></label>
                <label className={'field' + flag('interest_rate')}><L kn="ನೂರಕ್ಕೆ ತಿಂಗಳ ಬಡ್ಡಿ ₹" en="Interest, ₹ per 100 per month" />
                  <input inputMode="decimal" value={typed.rate ?? ratePm} onChange={(e) => { const t = dec(e.target.value); setTyped({ ...typed, rate: t }); setDue('rate_pa', t === '' ? null : Number(t) * 12 / 100, 'interest_rate') }} /></label>
                <label className={'field' + flag('dues_months')}><L kn="ಎಷ್ಟು ತಿಂಗಳಿಂದ" en="For how many months" />
                  <input inputMode="decimal" value={typed.months ?? months} onChange={(e) => { const t = dec(e.target.value); setTyped({ ...typed, months: t }); setDue('days_outstanding', t === '' ? null : Math.round(Number(t) * 30), 'dues_months') }} /></label>
                {noDues && (
                  <div className="confirm-none">
                    <p lang="kn">ಯಾವ ವ್ಯಾಪಾರಿಗೂ ಬಾಕಿ ಇಲ್ಲ ಎಂದು ಬರೆದುಕೊಳ್ಳಲೇ? ನಾನು ಅದನ್ನು ನಿಮಗೆ ಓದಿ ಹೇಳುತ್ತೇನೆ.</p>
                    {keys.hasStage() && <p className="en" lang="en">Shall I note that you owe no trader anything? Bele will read that back to you.</p>}
                    <button className="link" onClick={() => { setHeard({ ...heard, draft_dues: null }); setNoDues(false); setTyped({}) }}><L kn="ಹೌದು, ಬಾಕಿ ಇಲ್ಲ" en="Yes, I owe nobody" /></button>
                    <button className="link" onClick={() => setNoDues(false)}><L kn="ಬೇಡ, ಬಾಕಿ ಇದೆ" en="No, keep it" /></button>
                  </div>
                )}
              </div>
            ) : (
              <div className={'dues-box none' + flag('dues')}>
                <div className="dues-h"><L kn="ಯಾವ ವ್ಯಾಪಾರಿಗೂ ಬಾಕಿ ಇಲ್ಲ" en="No dues to any trader" />
                  <button className="link" onClick={() => { setTyped({}); setHeard({ ...heard, draft_dues: { trader_id: 'T01', trader_name: 'Manjunath', principal_rupees: '', rate_pa: null, days_outstanding: null } }) }}><L kn="ಬಾಕಿ ಸೇರಿಸಿ" en="Add a debt" /></button>
                </div>
              </div>
            )}
            {heard.unconfirmed?.length > 0 && <p className="hint"><L kn="ಹಳದಿ ಬಣ್ಣದ ಜಾಗಗಳು ಸರಿಯಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ. ದಯವಿಟ್ಟು ನೋಡಿ." en="Highlighted fields were not clearly in the voice note. Please check them." /></p>}
          </div>
        </>
      )}
      </div>
      <div className="actions">
        {heard ? (
          <>
            <button className="big yes" disabled={busy || !qtyOk || !duesOk} onClick={start}><Check /> <span lang="kn">ಸರಿ, ಮುಂದುವರಿಸಿ</span>{keys.hasStage() && <small lang="en">Correct, go ahead</small>}</button>
            <button className="ghost" disabled={busy} onClick={() => open(null)}><L kn="ಮತ್ತೆ ಹೇಳುತ್ತೇನೆ" en="Start over" /></button>
          </>
        ) : (
          <>
            {voice && <button className={'mic' + (rec.on ? ' live' : '')} disabled={busy}
              onClick={rec.on ? stopAndSend : rec.start} aria-label={rec.on ? 'Stop and send voice note' : 'Record a voice note'}>
              {rec.on ? <Stop size={30} /> : <Mic size={30} />}
            </button>}
            {voice && <div className="mic-label">{busy ? <L kn="ಕೇಳುತ್ತಿದ್ದೇನೆ… ಸ್ವಲ್ಪ ಕಾಯಿರಿ" en="Listening to your note. This takes about 10 seconds" /> : rec.on ? <L kn="ಮುಗಿದ ಮೇಲೆ ಒತ್ತಿ" en="Tap to send" /> : <L kn="ಒತ್ತಿ, ಕನ್ನಡದಲ್ಲಿ ಹೇಳಿ" en="Tap and speak in Kannada" />}</div>}
            {voice && <p className="notice"><L kn="ನಿಮ್ಮ ಧ್ವನಿಯನ್ನು ಅರ್ಥ ಮಾಡಿಕೊಳ್ಳಲು ಗೂಗಲ್‌ನ ಧ್ವನಿ ಸೇವೆಗೆ ಕಳಿಸಲಾಗುತ್ತದೆ." en="Your voice note is sent to Google's speech service to be understood." /></p>}
            {rec.error && <p className="hint"><L kn="ಈ ಫೋನ್‌ನಲ್ಲಿ ಮೈಕ್ ಸಿಗುತ್ತಿಲ್ಲ. ಕೆಳಗೆ ಒತ್ತಿ, ಬರೆದು ತಿಳಿಸಿ." en="The microphone cannot be used here. Tap below and fill the form." /></p>}
            {!rec.on && !busy && <button className="ghost" onClick={() => open(BLANK)}><L kn="ಬರೆದು ತಿಳಿಸಿ" en="Fill the form instead" /></button>}
            {keys.hasStage() && !rec.on && <button className="ghost" lang="en" disabled={busy} onClick={() => open(SAMPLE)}>Use the sample farmer instead</button>}
          </>
        )}
      </div>
    </div>
  )
}

function Chat({ c, voice, act, onNew, refresh }: { c: Case; voice: boolean; act: Props['act']; onNew: () => void; refresh: () => void }) {
  const rec = useRecorder()
  const [heardNote, setHeardNote] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [sending, setSending] = useState<string | null>(null)
  const end = useRef<HTMLDivElement>(null)
  const spoken = useRef<number | null>(null)
  useEffect(() => hush, [])  // leaving this lot stops its voice

  const seen = new Set<string>()
  const lines = c.events.flatMap((e) => {
    if (e.type === 'said') return [{ who: e.actor === 'agent' ? 'agent' : 'farmer', kn: e.data.kn, en: e.actor === 'agent' ? e.data.en : '', seq: e.seq }]
    if (e.type === 'lot_drafted' && e.data.utterance) return [{ who: 'farmer', kn: e.data.utterance, en: '', seq: e.seq }]
    if (e.type === 'approval' && e.actor === 'farmer' && e.data.utterance) {
      const k = e.data.at + e.data.utterance // one spoken yes can grant two gates; show it once
      if (seen.has(k)) return []
      seen.add(k)
      return [{ who: 'farmer', kn: e.data.utterance, en: '', seq: e.seq }]
    }
    return []
  })
  const mine = keys.isFarmer(c.case_id)
  const lastAgent = [...lines].reverse().find((l) => l.who === 'agent')

  // a new message: what he just said stays in view with the start of Bele's reply under it (a long reply used to
  // push his own message off the top)
  useEffect(() => {
    const t = end.current?.parentElement
    if (!t) return
    const bubbles = t.querySelectorAll<HTMLElement>('.bubble')
    const last = bubbles[bubbles.length - 1], prev = bubbles[bubbles.length - 2]
    const from = last?.classList.contains('agent') && prev?.classList.contains('farmer') ? prev : last
    const top = sending || !from ? t.scrollHeight : from.offsetTop - t.offsetTop - 8
    t.scrollTo({ top, behavior: calm() ? 'auto' : 'smooth' })
  }, [lines.length, sending])
  // voice first: Bele's newest message is spoken by itself, once. If the speech service is busy the text stays.
  // When a reply brings two messages (the lender's answer, then the bid round) both are spoken, in order. On opening
  // a lot that is already under way only the newest is.
  useEffect(() => {
    if (!voice || !mine || !lastAgent) return
    const from = spoken.current
    if (from !== null && lastAgent.seq <= from) return
    spoken.current = lastAgent.seq
    const fresh = from === null ? [lastAgent] : lines.filter((l) => l.who === 'agent' && l.seq > from)
    sayNext(fresh.map((l) => ({ text: l.kn, id: c.case_id })))
  }, [voice, mine, lastAgent?.seq, c.case_id]) // eslint-disable-line react-hooks/exhaustive-deps

  // The next question's buttons appear where the last ones were. A second quick tap meant for the old question
  // (a double tap, an impatient thumb) would land on the new one and answer something he has not read: with a fast
  // reply, two taps 90 ms apart said yes to sharing the lot AND yes to telling the lender. New buttons stay off
  // for a moment after every answer.
  const arm = useRef<number | undefined>(undefined)
  const settle = () => { window.clearTimeout(arm.current); arm.current = window.setTimeout(() => setBusy(false), 900) }
  useEffect(() => () => window.clearTimeout(arm.current), [])
  // his answer is shown the moment he gives it, before Bele's reply comes back
  const reply = async (e: React.MouseEvent<HTMLElement> | null, body: any) => {
    const el = e?.currentTarget
    const said = (el?.querySelector('[lang="kn"]') ?? el)?.textContent?.trim().slice(0, 80) || null
    hush()  // he has answered: Bele stops talking
    setBusy(true); setSending(said)
    await act(api.reply(c.case_id, body))
    setSending(null); settle()
  }
  const voiceReply = async () => {
    const blob = await rec.stop()
    if (!blob) return
    hush()
    setBusy(true); setSending('ಧ್ವನಿ ಉತ್ತರ…')
    const r = await act(api.replyVoice(c.case_id, blob))
    setSending(null); settle()
    if (r?.heard) setHeardNote(r.heard.intent === 'unclear' || r.heard.intent === 'question'
      ? `"${r.heard.transcript}" ಎಂದು ಕೇಳಿಸಿತು. ಅರ್ಥವಾಗಲಿಲ್ಲ, ಹಾಗಾಗಿ ಏನೂ ಮಾಡಿಲ್ಲ. (Heard that; not sure what you meant, so nothing was done.)`
      : r.note ? `"${r.heard.transcript}" ಎಂದು ಕೇಳಿಸಿತು. (${r.note[0].toUpperCase() + r.note.slice(1)}.)` : null)
    else if (!r) setHeardNote('ಧ್ವನಿ ಸೇವೆ ಈಗ ಸಿಗುತ್ತಿಲ್ಲ. ಕೆಳಗಿನ ಗುಂಡಿ ಒತ್ತಿ. (The speech service is busy. Use the buttons below.)')
  }

  const p = mine ? c.pending : null
  // Stage demo only: the controls that skip a wait sit far below the phone on a small screen, so the same skip is
  // offered here while Bele is waiting on someone else. It moves the demo clock; it is not part of the product.
  const skip = !keys.hasStage() || !mine ? null
    : c.state === 'bidding' || c.state === 'match_window' ? { label: 'close the bids now', minutes: async () => 250 }
    : c.state === 'awaiting_funds' && c.funds?.due_at ? { label: "go to the buyer's pay-in day", minutes: async () => { const h = await api.health(); return Math.max(1, (Date.parse(c.funds.due_at) - Date.parse(h.now)) / 60000 + 1) } }
    : c.state === 'sell_arranging' || c.state === 'store_arranging' ? { label: 'go to the next day', minutes: async () => 720 }
    : null
  const skipNow = async () => { if (!skip) return; setBusy(true); await act(skip.minutes().then((m) => api.advance(m))); refresh(); setBusy(false) }
  // money that has actually left settlement, read from the slip or the loan (nothing is computed here)
  const moved: any[] = c.state === 'paid' && c.settlement?.paid_out ? c.settlement.payouts : c.state === 'stored' && c.loan?.paid_out ? c.loan.payouts ?? [] : []
  const paidToHim = moved.filter((x) => x.to === 'farmer').reduce((a, x) => a + x.paise, 0)
  const paidToTrader = moved.filter((x) => String(x.to).startsWith('trader:T')).reduce((a, x) => a + x.paise, 0)
  const trader = c.dues?.trader_name ?? ''
  const days = (n: number) => n ? { kn: `${n} ದಿನದಲ್ಲಿ ಹಣ`, en: `money in ${n} day${n === 1 ? '' : 's'}` } : { kn: 'ಅದೇ ದಿನ ಹಣ', en: 'money the same day' }
  const firstLine = (o: any) => [o.to_bank_paise ? `ಬ್ಯಾಂಕ್‌ಗೆ ${rsPaise(o.to_bank_paise)}` : '', o.to_trader_paise ? `ವ್ಯಾಪಾರಿಗೆ ಬಾಕಿ ${rsPaise(o.to_trader_paise)}` : '', o.truck_paise ? `ಲಾರಿಗೆ ${rsPaise(o.truck_paise)}` : ''].filter(Boolean).join(' · ')
  return (
    <div className="screen">
      <div className="thread">
        {lines.map((l) => (
          <div key={l.seq} className={'bubble ' + l.who}>
            <p lang="kn">{l.kn}</p>
            {l.en && keys.hasStage() && <p className="en" lang="en">{l.en}</p>}
            {l.who === 'agent' && voice && <Speak text={l.kn} id={c.case_id} />}
          </div>
        ))}
        {sending && <div className="bubble farmer sending"><p lang="kn">{sending}</p></div>}
        {sending && <div className="working"><span className="dots"><i /><i /><i /></span><L kn="ಕಳಿಸುತ್ತಿದ್ದೇನೆ" en="Sending" /></div>}
        {!mine && <p className="hint">This lot was listed from another phone. Only that farmer's phone can answer for it.</p>}
        {mine && !p && !c.terminal && c.state !== 'stored' && <div className="working"><span className="dots"><i /><i /><i /></span><L kn="ಕೆಲಸ ನಡೆಯುತ್ತಿದೆ" en="Bele is working on it" /></div>}
        <div ref={end} />
      </div>
      {heardNote && <p className="hint">{heardNote}</p>}
      <div className="actions">
        {voice && mine && <VoiceLine />}
        {p && p.kind !== 'waiting' && voice && (
          <div className="voice-row">
            <button className={'mic small' + (rec.on ? ' live' : '')} disabled={busy} onClick={rec.on ? voiceReply : rec.start} aria-label="Answer by voice">
              {rec.on ? <Stop size={20} /> : <Mic size={20} />}
            </button>
            <span>{rec.on ? <L kn="ಮುಗಿದ ಮೇಲೆ ಒತ್ತಿ" en="Tap to send" /> : <L kn="ಧ್ವನಿಯಲ್ಲಿ ಉತ್ತರಿಸಿ, ಅಥವಾ ಕೆಳಗೆ ಒತ್ತಿ" en="Answer by voice, or tap below" />}</span>
          </div>
        )}
        {p?.kind === 'consent' && (
          <div className="row">
            <button className="big yes" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}><Check /><span lang="kn">ಹೌದು</span>{keys.hasStage() && <small lang="en">Yes, it is right. Ask buyers</small>}</button>
            <button className="big no" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><span lang="kn">ಬೇಡ</span>{keys.hasStage() && <small lang="en">No</small>}</button>
          </div>
        )}
        {p?.kind === 'tell_trader' && (
          <div className="row even">
            <button className="big even" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}><span lang="kn">ಹೌದು, ಅವರನ್ನು ಕೇಳಿ</span>{keys.hasStage() && <small lang="en">Yes, ask {p.trader_name}</small>}</button>
            <button className="big even" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><span lang="kn">ಬೇಡ, ಹೇಳಬೇಡಿ</span>{keys.hasStage() && <small lang="en">No, do not tell him</small>}</button>
          </div>
        )}
        {p?.kind === 'dues_dispute' && (
          <div className="choices">
            <button className="choice" disabled={busy} onClick={(e) => reply(e, { intent: 'choose_option', option: 1 })}>
              <span className="n">1</span><span className="who"><span lang="kn">ನಾನು ಹೇಳಿದ ಮೊತ್ತ</span>{keys.hasStage() && <small lang="en">My figure; the rest is written as disputed</small>}</span><span className="amt">{rsPaise(p.mine_paise)}</span>
            </button>
            <button className="choice" disabled={busy} onClick={(e) => reply(e, { intent: 'choose_option', option: 2 })}>
              <span className="n">2</span><span className="who"><span lang="kn">{p.trader_name} ಹೇಳಿದ ಮೊತ್ತ</span>{keys.hasStage() && <small lang="en">His figure</small>}</span><span className="amt">{rsPaise(p.his_paise)}</span>
            </button>
          </div>
        )}
        {p?.kind === 'choose' && (
          <div className="choices">
            {p.options.map((o) => (
              <button key={o.n} className={'choice' + (p.recommended === 'sell_now' && o.n === 1 ? ' rec' : '')} disabled={busy}
                onClick={(e) => reply(e, { intent: 'choose_option', option: o.n })}>
                <span className="n">{o.n}</span>
                <span className="who"><span lang="kn">{(o as any).buyer_name_kn || o.buyer_name}</span>{keys.hasStage() && (o as any).buyer_name_kn !== o.buyer_name && <small>{o.buyer_name}</small>}<small><span lang="kn">{days(o.payment_delay_days).kn}</span>{o.below_reserve ? ' · ನಿಮ್ಮ ಕನಿಷ್ಠಕ್ಕಿಂತ ಕಡಿಮೆ' : ''}{firstLine(o) ? ` · ${firstLine(o)}` : ''}</small>{(o as any).buyer_standing?.won > 0 && <small className="standing" lang="kn">ಹಿಂದೆ {(o as any).buyer_standing.won} ಸಲದಲ್ಲಿ {(o as any).buyer_standing.paid_on_time} ಸಲ ಹೇಳಿದ ದಿನವೇ ಹಣ ಕೊಟ್ಟಿದ್ದಾರೆ{keys.hasStage() ? ` · paid on the day ${(o as any).buyer_standing.paid_on_time} of ${(o as any).buyer_standing.won}` : ''}</small>}</span>
                <span className="amt">{rsPaise(o.in_hand_paise)}<small lang="kn">ನಿಮ್ಮ ಕೈಗೆ</small>{keys.hasStage() && <small lang="en">in your hand</small>}</span>
              </button>
            ))}
            {p.store && (
              <button className="choice store" disabled={busy} onClick={(e) => reply(e, { intent: 'store' })}>
                <span className="n"><Store size={16} /></span>
                <span className="who"><span lang="kn">ಗೋದಾಮಿನಲ್ಲಿ ಇಟ್ಟು ಸಾಲ ಪಡೆಯಿರಿ</span>{keys.hasStage() && <small lang="en">Store and take a loan of {rsPaise(p.store.amount_paise)}</small>}</span>
                <span className="amt">{rsPaise(p.store.to_farmer_paise)}<small lang="kn">ಈಗ ನಿಮ್ಮ ಕೈಗೆ</small>{keys.hasStage() && <small lang="en">in your hand now</small>}</span>
              </button>
            )}
          </div>
        )}
        {p?.kind === 'confirm' && p.action === 'sell' && (
          <>
            <div className="confirm-card">
              <b lang="kn">{(p.option as any).buyer_name_kn || p.option.buyer_name}</b>
              <span className="amt">{rsPaise(p.option.in_hand_paise)}<small lang="kn">ನಿಮ್ಮ ಕೈಗೆ, {days(p.option.payment_delay_days).kn}</small></span>
              {firstLine(p.option) && <small>{firstLine(p.option)}</small>}
            </div>
            <div className="row">
              <button className="big yes" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}><Check /><span lang="kn">ಹೌದು, ಪಕ್ಕಾ ಮಾಡಿ</span>{keys.hasStage() && <small lang="en">Yes, confirm this sale</small>}</button>
              <button className="big no" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><span lang="kn">ಬೇಡ, ಹಿಂದೆ</span>{keys.hasStage() && <small lang="en">No, go back</small>}</button>
            </div>
          </>
        )}
        {p?.kind === 'confirm' && p.action === 'store' && (p.store.farmer_said_yes
          ? <p className="wait-note" lang="kn">ನಿಮ್ಮ ಒಪ್ಪಿಗೆ ದಾಖಲಾಗಿದೆ. ಜನ್‌ಎಐ ಕೆಫೆ ಸಹಾಯಕರು ಸಾಕ್ಷಿ ಸಹಿ ಮಾಡಿದ ತಕ್ಷಣ ಸಾಲ ಬರುತ್ತದೆ.{keys.hasStage() && <small lang="en">Your yes is recorded. The loan starts as soon as the JanAI Cafe operator signs as witness.</small>}</p>
          : (
            <>
              <div className="confirm-card">
                <b lang="kn">ಗೋದಾಮು ಮತ್ತು ಸಾಲ {rsPaise(p.store.amount_paise)}</b>
                <span className="amt">{rsPaise(p.store.to_farmer_paise)}<small lang="kn">ಈಗ ನಿಮ್ಮ ಕೈಗೆ</small></span>
                {p.store.to_trader_paise > 0 && <small lang="kn">ವ್ಯಾಪಾರಿಗೆ ಬಾಕಿ {rsPaise(p.store.to_trader_paise)}</small>}
              </div>
              <div className="row">
                <button className="big yes" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}><Check /><span lang="kn">ಹೌದು, ಪಕ್ಕಾ ಮಾಡಿ</span>{keys.hasStage() && <small lang="en">Yes, store and borrow</small>}</button>
                <button className="big no" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><span lang="kn">ಬೇಡ, ಹಿಂದೆ</span>{keys.hasStage() && <small lang="en">No, go back</small>}</button>
              </div>
            </>
          ))}
        {p?.kind === 'waiting' && (
          <>
            <p className="wait-note" lang="kn">{p.for === 'buyer_money' ? 'ಖರೀದಿದಾರರ ಹಣಕ್ಕಾಗಿ ಕಾಯುತ್ತಿದ್ದೇನೆ. ಹಣ ಬರುವವರೆಗೆ ಲಾರಿ ಬರುವುದಿಲ್ಲ.' : 'ಹಣ ಬಂದಿದೆ. ಲಾರಿ ಬರುತ್ತಿದೆ; ಲೋಡ್ ಮಾಡುವ ಮೊದಲು ತೂಕ ಮತ್ತು ತೇವಾಂಶ ನೋಡುತ್ತೇವೆ.'}
              {keys.hasStage() && <small lang="en">{p.for === 'buyer_money' ? 'Waiting for the buyer to pay in. No truck comes until his money is in.' : 'The money is in. The truck is coming; weight and moisture are read at your farm before loading.'}</small>}</p>
            {p.can_cancel && <button className="ghost danger" disabled={busy} onClick={(e) => reply(e, { intent: 'cancel' })}><L kn="ಮಾರಾಟ ರದ್ದು ಮಾಡಿ" en="Cancel this sale" /></button>}
          </>
        )}
        {(p?.kind === 'payout' || p?.kind === 'loan_payout') && (
          <>
            {p.held && <p className="wait-note" lang="kn">ಹಣ ತಡೆಹಿಡಿಯಲಾಗಿದೆ. ಯಾರಿಗೂ ಕಳಿಸಿಲ್ಲ.{keys.hasStage() && <small lang="en">The money is held. Nothing has been paid to anyone.</small>}</p>}
            <div className="row">
              <button className="big yes" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}>
                <Check /><span lang="kn">ಹೌದು, ಕಳಿಸಿ</span>
                {keys.hasStage() && <small lang="en">Yes, send {rsPaise(p.to_farmer_paise ?? p.amount_paise ?? 0)} to my account{p.to_trader_paise ? ` and ${rsPaise(p.to_trader_paise)} to ${trader || 'the trader'}` : ''}{p.still_owed_paise ? `. ${rsPaise(p.still_owed_paise)} stays owed` : ''}</small>}
              </button>
              {!p.held && <button className="big no" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><span lang="kn">ಬೇಡ, ತಡೆಹಿಡಿಯಿರಿ</span>{keys.hasStage() && <small lang="en">No, hold it</small>}</button>}
            </div>
          </>
        )}
        {mine && paidToHim > 0 && (
          <div className="done-card" role="status">
            <span className="done-tick"><Check size={22} /></span>
            <span className="amt">{rsPaise(paidToHim)}</span>
            <span className="done-what"><span lang="kn">{c.state === 'stored' ? 'ಬೆಳೆ ಗೋದಾಮಿನಲ್ಲಿ ಸುರಕ್ಷಿತ. ' : ''}ನಿಮ್ಮ ಖಾತೆಗೆ ಜಮೆಯಾಗಿದೆ</span>{keys.hasStage() && <small lang="en">{c.state === 'stored' ? 'Crop is in the warehouse. Loan money is in your account' : 'Paid into your account'}</small>}</span>
            {paidToTrader > 0 && <span className="done-what"><span lang="kn">ವ್ಯಾಪಾರಿಗೆ ಬಾಕಿ {rsPaise(paidToTrader)}</span>{keys.hasStage() && <small lang="en">{trader || 'The trader'} was paid {rsPaise(paidToTrader)} first</small>}</span>}
          </div>
        )}
        {skip && <button className="demo-skip" lang="en" disabled={busy} onClick={skipNow}>Demo only: {skip.label}</button>}
        {c.terminal && <button className="ghost" onClick={onNew}><L kn="ಇನ್ನೊಂದು ಬೆಳೆ ಮಾರಿ" en="Sell another lot" /></button>}
      </div>
    </div>
  )
}

import { useEffect, useRef, useState } from 'react'
import { api, CROP_EN, CROP_KN, keys, rsPaise, type Case } from './api'
import { useRecorder } from './recorder'
import { Check, Mic, Play, Stop, Store } from './icons'

// The farmer's phone. Kannada is the interface; the small English line under each label is a gloss for the jury
// and is shown only on the stage demo (BELE_DEMO=1). Every agent message is spoken aloud by itself when voice is on.

type Props = { c: Case | null; voice: boolean; stage: boolean; act: (p: Promise<any>) => Promise<any>; onCreated: (c: Case) => void; onNew: () => void }

const SAMPLE = {
  transcript: 'ನನ್ನ ಹತ್ತಿರ ಇಪ್ಪತ್ತು ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ ಇದೆ, ಮುಂದಿನ ವಾರ ಸಿದ್ಧ. ಮಂಜುನಾಥ ಅವರಿಗೆ ಹದಿನೈದು ಸಾವಿರ ಬಾಕಿ ಇದೆ, ನೂರಕ್ಕೆ ಎರಡು ರೂಪಾಯಿ ಬಡ್ಡಿ, ನಾಲ್ಕು ತಿಂಗಳಿಂದ. ಅವರು ಕ್ವಿಂಟಾಲ್‌ಗೆ ಸಾವಿರದ ನಾನೂರ ಎಂಬತ್ತು ರೂಪಾಯಿ ಹೇಳಿದ್ದಾರೆ.',
  english: 'I have twenty quintals of maize, ready next week. I owe Manjunath fifteen thousand, at two rupees per hundred, for four months. He quoted me 1,480 rupees a quintal.',
  draft_lot: { crop: 'maize', quantity_qtl: 20, home_mandi: 'Davangere', village_cluster: 'Mayakonda', ready_date: null, reserve_price_per_qtl: null, moisture_pct: null, trader_quote_per_qtl: 1480 },
  draft_dues: { trader_id: 'T01', trader_name: 'Manjunath', principal_rupees: 15000, rate_pa: 0.24, days_outstanding: 120 },
  unconfirmed: [] as string[],
  typed: true,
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
function unlockAudio() {
  if (unlocked || !player) return
  unlocked = true
  player.src = silence()
  player.play().catch(() => { unlocked = false })
}
if (typeof window !== 'undefined') for (const ev of ['pointerdown', 'touchend', 'keydown']) window.addEventListener(ev, unlockAudio, { capture: true, passive: true })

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

async function say(text: string, id: string) {
  let url = audioCache.get(text)
  if (!url) {
    try { url = await api.tts(text, id); audioCache.set(text, url) } catch { return sayOnPhone(text) }
  }
  if (!player) return
  player.pause()
  player.src = url
  await player.play()
}

/** Kannada label with an English gloss for the jury (stage demo only). */
function L({ kn, en }: { kn: string; en: string }) {
  return <span className="lbl"><span lang="kn">{kn}</span>{keys.hasStage() && <small className="gloss">{en}</small>}</span>
}

function Speak({ text, id }: { text: string; id: string }) {
  const [busy, setBusy] = useState(false)
  const play = async () => { setBusy(true); try { await say(text, id) } catch { /* voice off or busy: the text is on screen */ } finally { setBusy(false) } }
  return <button className={'speak' + (busy ? ' busy' : '')} onClick={play} aria-label="ಮತ್ತೆ ಕೇಳಿ (hear this again)"><Play size={16} /><span lang="kn">ಮತ್ತೆ ಕೇಳಿ</span></button>
}

export default function Phone({ c, voice, stage, act, onCreated, onNew }: Props) {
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
      {c ? <Chat c={c} voice={voice} act={act} onNew={onNew} /> : me ? <Listing voice={voice} act={act} onCreated={onCreated} /> : stage ? <div className="screen"><div className="working"><span className="dots"><i /><i /><i /></span>Registering the sample farmer by one-time code</div></div> : <Register act={act} done={() => setMe(keys.person())} />}
    </section>
  )
}

/** Outside the stage demo a farmer proves his number with a one-time code before he can list. */
function Register({ act, done }: { act: Props['act']; done: () => void }) {
  const [phone, setPhone] = useState(''), [code, setCode] = useState(''), [name, setName] = useState(''), [sent, setSent] = useState(false)
  return (
    <div className="screen">
      <div className="bubble agent">
        <p lang="kn">ನಮಸ್ಕಾರ. ಮೊದಲು ನಿಮ್ಮ ಮೊಬೈಲ್ ನಂಬರ್ ಖಚಿತ ಮಾಡಬೇಕು. ನಿಮ್ಮ ನಂಬರಿಗೆ ಒಂದು ಕೋಡ್ ಬರುತ್ತದೆ.</p>
        <p className="en">Hello. First your mobile number is checked: a code is sent to it. (The SMS gateway is simulated in this prototype.)</p>
      </div>
      <div className="draft">
        <label className="field"><L kn="ಮೊಬೈಲ್ ನಂಬರ್" en="Mobile number" /><input inputMode="numeric" value={phone} onChange={(e) => setPhone(e.target.value)} /></label>
        {sent && <label className="field"><L kn="ಕೋಡ್" en="Code" /><input inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} /></label>}
        {sent && <label className="field"><L kn="ಬ್ಯಾಂಕ್ ಖಾತೆಯಲ್ಲಿರುವ ಹೆಸರು" en="Name on the bank account" /><input value={name} onChange={(e) => setName(e.target.value)} /></label>}
      </div>
      <div className="actions">
        {!sent
          ? <button className="big yes" onClick={async () => { if (await act(api.otp(phone))) setSent(true) }}><L kn="ಕೋಡ್ ಕಳಿಸಿ" en="Send the code" /></button>
          : <button className="big yes" onClick={async () => { if (await act(api.verify(phone, code, name))) done() }}><Check /><L kn="ಖಚಿತ ಮಾಡಿ" en="Verify" /></button>}
      </div>
    </div>
  )
}

function Listing({ voice, act, onCreated }: { voice: boolean; act: Props['act']; onCreated: Props['onCreated'] }) {
  const rec = useRecorder()
  const [heard, setHeard] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [noDues, setNoDues] = useState(false)

  const stopAndSend = async () => {
    const blob = await rec.stop()
    if (!blob) return
    setBusy(true)
    const r = await act(api.listingVoice(blob, 'Davangere'))
    setBusy(false)
    // the form can only show a crop Bele sells. If none was heard, or one it does not handle, maize is put in for
    // real (what he sees selected is what is sent) and the field is marked for him to check.
    if (r) setHeard(CROP_EN[r.draft_lot?.crop] ? r : { ...r, draft_lot: { ...r.draft_lot, crop: 'maize' }, unconfirmed: [...new Set([...(r.unconfirmed || []), 'crop'])] })
  }

  const d = heard?.draft_dues
  const months = d?.days_outstanding != null ? Math.round(d.days_outstanding / 3) / 10 : ''
  const ratePm = d?.rate_pa != null ? Math.round(d.rate_pa * 10000 / 12) / 100 : ''
  const duesOk = !d || (Number(d.principal_rupees) > 0 && d.days_outstanding != null && d.days_outstanding !== '')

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

  const set = (k: string, v: any) => setHeard({ ...heard, draft_lot: { ...heard.draft_lot, [k]: v }, unconfirmed: heard.unconfirmed.filter((x: string) => x !== k) })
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
        <p className="en">Hello. Tell me the crop, how much, when it is ready, whether you owe a trader, and what price your trader quoted.</p>
        {voice && <Speak text={greeting} id="" />}
      </div>
      {heard && (
        <>
          <div className="bubble farmer">
            <p lang="kn">{heard.transcript}</p>
            {heard.english && <p className="en">{heard.english}</p>}
          </div>
          <div className="draft" ref={draftAt}>
            <div className="draft-title"><L kn="ನಾನು ಕೇಳಿಸಿಕೊಂಡಿದ್ದು ಇದು. ತಪ್ಪಿದ್ದರೆ ಸರಿಪಡಿಸಿ." en="This is what I heard. Fix anything wrong." /></div>
            <label className={'field' + flag('crop')}><L kn="ಬೆಳೆ" en="Crop" />
              <select value={heard.draft_lot.crop || ''} onChange={(e) => set('crop', e.target.value)}>
                {Object.keys(CROP_EN).map((k) => <option key={k} value={k}>{CROP_KN[k]} · {CROP_EN[k]}</option>)}
              </select>
            </label>
            <label className={'field' + flag('quantity')}><L kn="ಕ್ವಿಂಟಾಲ್" en="Quintals" />
              <input inputMode="decimal" value={heard.draft_lot.quantity_qtl ?? ''} onChange={(e) => { set('quantity_qtl', e.target.value) }} />
            </label>
            <label className={'field' + flag('trader_quote_per_qtl')}><L kn="ನಿಮ್ಮ ವ್ಯಾಪಾರಿ ಹೇಳಿದ ಬೆಲೆ ₹" en="Your trader's quote, ₹ a quintal (if any)" />
              <input inputMode="decimal" value={heard.draft_lot.trader_quote_per_qtl ?? ''} onChange={(e) => set('trader_quote_per_qtl', e.target.value)} />
            </label>
            {d ? (
              <div className="dues-box">
                <div className="dues-h"><L kn={`${d.trader_name} ಅವರಿಗೆ ಬಾಕಿ`} en={`Owed to ${d.trader_name}`} />
                  <button className="link" onClick={() => setNoDues(true)}><L kn="ಬಾಕಿ ಇಲ್ಲ" en="No dues" /></button>
                </div>
                <label className={'field' + flag('dues_rupees')}><L kn="ಮೊತ್ತ ₹" en="Amount ₹" />
                  <input inputMode="numeric" value={d.principal_rupees ?? ''} onChange={(e) => setDue('principal_rupees', e.target.value, 'dues_rupees')} /></label>
                <label className={'field' + flag('interest_rate')}><L kn="ನೂರಕ್ಕೆ ತಿಂಗಳ ಬಡ್ಡಿ ₹" en="Interest, ₹ per 100 per month" />
                  <input inputMode="decimal" value={ratePm} onChange={(e) => setDue('rate_pa', e.target.value === '' ? null : Number(e.target.value) * 12 / 100, 'interest_rate')} /></label>
                <label className={'field' + flag('dues_months')}><L kn="ಎಷ್ಟು ತಿಂಗಳಿಂದ" en="For how many months" />
                  <input inputMode="decimal" value={months} onChange={(e) => setDue('days_outstanding', e.target.value === '' ? null : Math.round(Number(e.target.value) * 30), 'dues_months')} /></label>
                {noDues && (
                  <div className="confirm-none">
                    <p lang="kn">ಯಾವ ವ್ಯಾಪಾರಿಗೂ ಬಾಕಿ ಇಲ್ಲ ಎಂದು ಬರೆದುಕೊಳ್ಳಲೇ? ನಾನು ಅದನ್ನು ನಿಮಗೆ ಓದಿ ಹೇಳುತ್ತೇನೆ.</p>
                    {keys.hasStage() && <p className="en">Shall I note that you owe no trader anything? Bele will read that back to you.</p>}
                    <button className="link" onClick={() => { setHeard({ ...heard, draft_dues: null }); setNoDues(false) }}><L kn="ಹೌದು, ಬಾಕಿ ಇಲ್ಲ" en="Yes, I owe nobody" /></button>
                    <button className="link" onClick={() => setNoDues(false)}><L kn="ಬೇಡ, ಬಾಕಿ ಇದೆ" en="No, keep it" /></button>
                  </div>
                )}
              </div>
            ) : (
              <div className={'dues-box none' + flag('dues')}>
                <div className="dues-h"><L kn="ಯಾವ ವ್ಯಾಪಾರಿಗೂ ಬಾಕಿ ಇಲ್ಲ" en="No dues to any trader" />
                  <button className="link" onClick={() => setHeard({ ...heard, draft_dues: { trader_id: 'T01', trader_name: 'Manjunath', principal_rupees: '', rate_pa: null, days_outstanding: null } })}><L kn="ಬಾಕಿ ಸೇರಿಸಿ" en="Add a debt" /></button>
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
            <button className="big yes" disabled={busy || !heard.draft_lot.quantity_qtl || !duesOk} onClick={start}><Check /> <span lang="kn">ಸರಿ, ಮುಂದುವರಿಸಿ</span>{keys.hasStage() && <small>Correct, go ahead</small>}</button>
            <button className="ghost" onClick={() => setHeard(null)}><L kn="ಮತ್ತೆ ಹೇಳುತ್ತೇನೆ" en="Start over" /></button>
          </>
        ) : (
          <>
            <button className={'mic' + (rec.on ? ' live' : '')} disabled={busy}
              onClick={rec.on ? stopAndSend : rec.start} aria-label={rec.on ? 'Stop and send voice note' : 'Record a voice note'}>
              {rec.on ? <Stop size={30} /> : <Mic size={30} />}
            </button>
            <div className="mic-label">{busy ? <L kn="ಕೇಳುತ್ತಿದ್ದೇನೆ… ಸ್ವಲ್ಪ ಕಾಯಿರಿ" en="Listening to your note. This takes about 10 seconds" /> : rec.on ? <L kn="ಮುಗಿದ ಮೇಲೆ ಒತ್ತಿ" en="Tap to send" /> : <L kn="ಒತ್ತಿ, ಕನ್ನಡದಲ್ಲಿ ಹೇಳಿ" en="Tap and speak in Kannada" />}</div>
            <p className="notice"><L kn="ನಿಮ್ಮ ಧ್ವನಿಯನ್ನು ಅರ್ಥ ಮಾಡಿಕೊಳ್ಳಲು ಗೂಗಲ್‌ನ ಧ್ವನಿ ಸೇವೆಗೆ ಕಳಿಸಲಾಗುತ್ತದೆ." en="Your voice note is sent to Google's speech service to be understood." /></p>
            {rec.error && <p className="hint">{rec.error}</p>}
            {keys.hasStage() && <button className="ghost" onClick={() => setHeard(SAMPLE)}>Use the sample farmer instead</button>}
          </>
        )}
      </div>
    </div>
  )
}

function Chat({ c, voice, act, onNew }: { c: Case; voice: boolean; act: Props['act']; onNew: () => void }) {
  const rec = useRecorder()
  const [heardNote, setHeardNote] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [sending, setSending] = useState<string | null>(null)
  const end = useRef<HTMLDivElement>(null)
  const spoken = useRef<number>(-1)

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
  useEffect(() => {
    if (!voice || !mine || !lastAgent || lastAgent.seq <= spoken.current) return
    spoken.current = lastAgent.seq
    say(lastAgent.kn, c.case_id).catch(() => {})
  }, [voice, mine, lastAgent?.seq, c.case_id]) // eslint-disable-line react-hooks/exhaustive-deps

  // his answer is shown the moment he gives it, before Bele's reply comes back
  const reply = async (e: React.MouseEvent<HTMLElement> | null, body: any) => {
    const el = e?.currentTarget
    const said = (el?.querySelector('[lang="kn"]') ?? el)?.textContent?.trim().slice(0, 80) || null
    setBusy(true); setSending(said)
    await act(api.reply(c.case_id, body))
    setSending(null); setBusy(false)
  }
  const voiceReply = async () => {
    const blob = await rec.stop()
    if (!blob) return
    setBusy(true); setSending('ಧ್ವನಿ ಉತ್ತರ…')
    const r = await act(api.replyVoice(c.case_id, blob))
    setSending(null); setBusy(false)
    if (r?.heard) setHeardNote(r.heard.intent === 'unclear' || r.heard.intent === 'question'
      ? `"${r.heard.transcript}" ಎಂದು ಕೇಳಿಸಿತು. ಅರ್ಥವಾಗಲಿಲ್ಲ, ಹಾಗಾಗಿ ಏನೂ ಮಾಡಿಲ್ಲ. (Heard that; not sure what you meant, so nothing was done.)`
      : r.note ? `"${r.heard.transcript}" ಎಂದು ಕೇಳಿಸಿತು. (${r.note[0].toUpperCase() + r.note.slice(1)}.)` : null)
    else if (!r) setHeardNote('ಧ್ವನಿ ಸೇವೆ ಈಗ ಸಿಗುತ್ತಿಲ್ಲ. ಕೆಳಗಿನ ಗುಂಡಿ ಒತ್ತಿ. (The speech service is busy. Use the buttons below.)')
  }

  const p = mine ? c.pending : null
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
            {l.en && keys.hasStage() && <p className="en">{l.en}</p>}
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
            <button className="big yes" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}><Check /><span lang="kn">ಹೌದು</span>{keys.hasStage() && <small>Yes, it is right. Ask buyers</small>}</button>
            <button className="big no" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><span lang="kn">ಬೇಡ</span>{keys.hasStage() && <small>No</small>}</button>
          </div>
        )}
        {p?.kind === 'tell_trader' && (
          <div className="row even">
            <button className="big even" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}><span lang="kn">ಹೌದು, ಅವರನ್ನು ಕೇಳಿ</span>{keys.hasStage() && <small>Yes, ask {p.trader_name}</small>}</button>
            <button className="big even" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><span lang="kn">ಬೇಡ, ಹೇಳಬೇಡಿ</span>{keys.hasStage() && <small>No, do not tell him</small>}</button>
          </div>
        )}
        {p?.kind === 'dues_dispute' && (
          <div className="choices">
            <button className="choice" disabled={busy} onClick={(e) => reply(e, { intent: 'choose_option', option: 1 })}>
              <span className="n">1</span><span className="who"><span lang="kn">ನಾನು ಹೇಳಿದ ಮೊತ್ತ</span>{keys.hasStage() && <small>My figure; the rest is written as disputed</small>}</span><span className="amt">{rsPaise(p.mine_paise)}</span>
            </button>
            <button className="choice" disabled={busy} onClick={(e) => reply(e, { intent: 'choose_option', option: 2 })}>
              <span className="n">2</span><span className="who"><span lang="kn">{p.trader_name} ಹೇಳಿದ ಮೊತ್ತ</span>{keys.hasStage() && <small>His figure</small>}</span><span className="amt">{rsPaise(p.his_paise)}</span>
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
                <span className="amt">{rsPaise(o.in_hand_paise)}<small lang="kn">ನಿಮ್ಮ ಕೈಗೆ</small>{keys.hasStage() && <small>in your hand</small>}</span>
              </button>
            ))}
            {p.store && (
              <button className="choice store" disabled={busy} onClick={(e) => reply(e, { intent: 'store' })}>
                <span className="n"><Store size={16} /></span>
                <span className="who"><span lang="kn">ಗೋದಾಮಿನಲ್ಲಿ ಇಟ್ಟು ಸಾಲ ಪಡೆಯಿರಿ</span>{keys.hasStage() && <small>Store and take a loan of {rsPaise(p.store.amount_paise)}</small>}</span>
                <span className="amt">{rsPaise(p.store.to_farmer_paise)}<small lang="kn">ಈಗ ನಿಮ್ಮ ಕೈಗೆ</small>{keys.hasStage() && <small>in your hand now</small>}</span>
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
              <button className="big yes" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}><Check /><span lang="kn">ಹೌದು, ಪಕ್ಕಾ ಮಾಡಿ</span>{keys.hasStage() && <small>Yes, confirm this sale</small>}</button>
              <button className="big no" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><span lang="kn">ಬೇಡ, ಹಿಂದೆ</span>{keys.hasStage() && <small>No, go back</small>}</button>
            </div>
          </>
        )}
        {p?.kind === 'confirm' && p.action === 'store' && (p.store.farmer_said_yes
          ? <p className="wait-note" lang="kn">ನಿಮ್ಮ ಒಪ್ಪಿಗೆ ದಾಖಲಾಗಿದೆ. ಜನ್‌ಎಐ ಕೆಫೆ ಸಹಾಯಕರು ಸಾಕ್ಷಿ ಸಹಿ ಮಾಡಿದ ತಕ್ಷಣ ಸಾಲ ಬರುತ್ತದೆ.{keys.hasStage() && <small>Your yes is recorded. The loan starts as soon as the JanAI Cafe operator signs as witness.</small>}</p>
          : (
            <>
              <div className="confirm-card">
                <b lang="kn">ಗೋದಾಮು ಮತ್ತು ಸಾಲ {rsPaise(p.store.amount_paise)}</b>
                <span className="amt">{rsPaise(p.store.to_farmer_paise)}<small lang="kn">ಈಗ ನಿಮ್ಮ ಕೈಗೆ</small></span>
                {p.store.to_trader_paise > 0 && <small lang="kn">ವ್ಯಾಪಾರಿಗೆ ಬಾಕಿ {rsPaise(p.store.to_trader_paise)}</small>}
              </div>
              <div className="row">
                <button className="big yes" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}><Check /><span lang="kn">ಹೌದು, ಪಕ್ಕಾ ಮಾಡಿ</span>{keys.hasStage() && <small>Yes, store and borrow</small>}</button>
                <button className="big no" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><span lang="kn">ಬೇಡ, ಹಿಂದೆ</span>{keys.hasStage() && <small>No, go back</small>}</button>
              </div>
            </>
          ))}
        {p?.kind === 'waiting' && (
          <>
            <p className="wait-note" lang="kn">{p.for === 'buyer_money' ? 'ಖರೀದಿದಾರರ ಹಣಕ್ಕಾಗಿ ಕಾಯುತ್ತಿದ್ದೇನೆ. ಹಣ ಬರುವವರೆಗೆ ಲಾರಿ ಬರುವುದಿಲ್ಲ.' : 'ಹಣ ಬಂದಿದೆ. ಲಾರಿ ಬರುತ್ತಿದೆ; ಲೋಡ್ ಮಾಡುವ ಮೊದಲು ತೂಕ ಮತ್ತು ತೇವಾಂಶ ನೋಡುತ್ತೇವೆ.'}
              {keys.hasStage() && <small>{p.for === 'buyer_money' ? 'Waiting for the buyer to pay in. No truck comes until his money is in.' : 'The money is in. The truck is coming; weight and moisture are read at your farm before loading.'}</small>}</p>
            {p.can_cancel && <button className="ghost danger" disabled={busy} onClick={(e) => reply(e, { intent: 'cancel' })}><L kn="ಮಾರಾಟ ರದ್ದು ಮಾಡಿ" en="Cancel this sale" /></button>}
          </>
        )}
        {(p?.kind === 'payout' || p?.kind === 'loan_payout') && (
          <>
            {p.held && <p className="wait-note" lang="kn">ಹಣ ತಡೆಹಿಡಿಯಲಾಗಿದೆ. ಯಾರಿಗೂ ಕಳಿಸಿಲ್ಲ.{keys.hasStage() && <small>The money is held. Nothing has been paid to anyone.</small>}</p>}
            <div className="row">
              <button className="big yes" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}>
                <Check /><span lang="kn">ಹೌದು, ಕಳಿಸಿ</span>
                {keys.hasStage() && <small>Yes, send {rsPaise(p.to_farmer_paise ?? p.amount_paise ?? 0)} to my account{p.to_trader_paise ? ` and ${rsPaise(p.to_trader_paise)} to ${trader || 'the trader'}` : ''}{p.still_owed_paise ? `. ${rsPaise(p.still_owed_paise)} stays owed` : ''}</small>}
              </button>
              {!p.held && <button className="big no" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><span lang="kn">ಬೇಡ, ತಡೆಹಿಡಿಯಿರಿ</span>{keys.hasStage() && <small>No, hold it</small>}</button>}
            </div>
          </>
        )}
        {mine && paidToHim > 0 && (
          <div className="done-card" role="status">
            <span className="done-tick"><Check size={22} /></span>
            <span className="amt">{rsPaise(paidToHim)}</span>
            <span className="done-what"><span lang="kn">{c.state === 'stored' ? 'ಬೆಳೆ ಗೋದಾಮಿನಲ್ಲಿ ಸುರಕ್ಷಿತ. ' : ''}ನಿಮ್ಮ ಖಾತೆಗೆ ಜಮೆಯಾಗಿದೆ</span>{keys.hasStage() && <small>{c.state === 'stored' ? 'Crop is in the warehouse. Loan money is in your account' : 'Paid into your account'}</small>}</span>
            {paidToTrader > 0 && <span className="done-what"><span lang="kn">ವ್ಯಾಪಾರಿಗೆ ಬಾಕಿ {rsPaise(paidToTrader)}</span>{keys.hasStage() && <small>{trader || 'The trader'} was paid {rsPaise(paidToTrader)} first</small>}</span>}
          </div>
        )}
        {c.terminal && <button className="ghost" onClick={onNew}><L kn="ಇನ್ನೊಂದು ಬೆಳೆ ಮಾರಿ" en="Sell another lot" /></button>}
      </div>
    </div>
  )
}

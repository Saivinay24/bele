import { useContext, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { asciiDigits } from './i18n/words'
import { api, CROP_EN, keys, profile, rs, rsPaise, type Case, type HarvestMachines } from './api'
import { useRecorder } from './recorder'
import { SetPin } from './Call'
import { Check, Harvester, Lang as LangIcon, Mic, Play, Stop, Store } from './icons'
import { canSwitch, chosenLang, choose, cropName, gloss, LangCtx, lotLang, needsPick, offeredList, t, TABLES, useI18n, wire, type Key, type Lang, type Offered, type Vars } from './i18n'
import { FarmerHome, TabBar, type View } from './FarmerHome'
import { SalesPane } from './MySales'
import { FarmerSignIn, OnboardFarmer } from './LoginFarmer'
import FarmerSteps from './FarmerSteps'
import FarmerBids, { BidsCard } from './FarmerBids'
import { SaleTracker, WaitNote } from './SaleTracker'
import { Chev } from './FarmerKit'
import FarmerReceipt from './FarmerReceipt'
import FarmerHonesty from './FarmerHonesty'
import FarmerAsk from './FarmerAsk'
import { FarmerAgenda, FarmerPlans } from './FarmerAgenda'
import FarmerAdvisor from './FarmerAdvisor'
import { FarmerGains, FarmerStatement } from './FarmerRecords'
import FarmerProfile from './FarmerProfile'
import { DealPane, OutlookPane, PricesPane, VisitRequests } from './FarmerDeal'

// The farmer's phone. It runs in the farmer's language (web/src/i18n: one table per language); the small English
// line under each label is a gloss for the jury and is shown only on the stage demo (BELE_DEMO=1). A listed lot keeps
// the language it was listed in. Every agent message is spoken aloud by itself when voice is on.

type Props = {
  c: Case | null; voice: boolean; stage: boolean; act: (p: Promise<any>) => Promise<any>; onCreated: (c: Case) => void; onNew: () => void; refresh: () => void
  /** harvest machines are on for this server (/api/meta features.harvest_machines) */
  machines?: boolean
  /** he signed out on his profile screen */
  signOut?: () => void
}

// The sample lot is the same in every language (20 quintal maize, owes Manjunath 15,000 at 2 per hundred for four
// months, quoted 1,480); only the transcript he "said" is in his language.
// the listing form's number bands, the same as src/bele/constants.py (LOT_QTL_MIN/MAX, LOT_QTL_HARD_MIN/MAX,
// LOT_ACRES_MAX) and the API's price ceiling; a truck load is the 70 quintal of the deal level
const QTY_USUAL_MIN = 2, QTY_USUAL_MAX = 500, QTY_HARD_MIN = 0.5, QTY_HARD_MAX = 10000, ACRES_MAX = 500, PRICE_MAX = 100000, PRICE_USUAL_MIN = 200, TRUCK_QTL = 70
const sample = (lang: Lang) => ({ ...SAMPLE, transcript: t(lang, 'sample_transcript') })
const SAMPLE = {
  transcript: '',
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
/** the empty form, with his base mandi and village from his profile (onboarding) when he gave them */
const blank = () => { const p = profile.get(); return p ? { ...BLANK, draft_lot: { ...BLANK.draft_lot, home_mandi: p.mandi || 'Davangere', village_cluster: p.village || 'Mayakonda' } } : BLANK }

/** an ISO day (yyyy-mm-dd) out of what the lot carries, or '' (a date field shows only that form) */
const isoDay = (v: unknown) => (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}/.test(v) ? v.slice(0, 10) : '')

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
type Line = { text: string; id: string; lang: Lang }
let queue: Line[] = []
let turn = 0
let pumpingFor = -1
const making = new Map<string, Promise<string>>()
const fetchVoice = (l: Line): Promise<string> => {
  const have = audioCache.get(l.text)
  if (have) return Promise.resolve(have)
  let p = making.get(l.text)
  if (!p) {
    p = api.tts(l.text, l.id, wire(l.lang)).then((u) => { audioCache.set(l.text, u); return u }).finally(() => making.delete(l.text))
    making.set(l.text, p)
  }
  return p
}
let endPlay: (() => void) | null = null
if (player) for (const ev of ['ended', 'error']) player.addEventListener(ev, () => { endPlay?.() })

// If the speech service cannot answer (over its quota, or slow), the phone's own voice for the lot's language reads
// the message.
function sayOnPhone(text: string, lang: Lang): Promise<void> {
  return new Promise((ok, no) => {
    const synth = typeof window !== 'undefined' ? window.speechSynthesis : undefined
    const own = synth?.getVoices().find((x) => x.lang.toLowerCase().startsWith(lang))
    if (!synth || !own) return no(new Error('no voice for this language on this phone'))
    const u = new SpeechSynthesisUtterance(text)
    u.voice = own; u.lang = own.lang; u.rate = 0.95
    u.onend = () => ok(); u.onerror = () => no(new Error('could not speak'))
    synth.cancel(); synth.speak(u)
  })
}

// How long a reply waits for the server's voice before the phone's own voice reads it. Audio already made (cached)
// comes back well inside this; anything slower keeps being made in the background for the next "hear again".
const VOICE_WAIT_MS = 900
const phoneVoice = (lang: Lang) => { try { return window.speechSynthesis?.getVoices().some((x) => x.lang.toLowerCase().startsWith(lang)) ?? false } catch { return false } }

async function playOne(l: Line, mine: number): Promise<void> {
  setVoice({ text: l.text, phase: 'preparing' })
  let url: string | null = null
  const made = fetchVoice(l).then((u) => u, () => null)
  url = audioCache.get(l.text) ?? (phoneVoice(l.lang) ? await Promise.race([made, new Promise<null>((ok) => window.setTimeout(() => ok(null), VOICE_WAIT_MS))]) : await made)
  if (!url) {
    if (mine !== turn) return
    setVoice({ text: l.text, phase: 'playing' })
    await sayOnPhone(l.text, l.lang).catch(() => {})  // no voice at all: the text is on screen
    return
  }
  if (mine !== turn || !player) return
  player.pause()
  player.src = url
  const ended = new Promise<void>((ok) => { endPlay = ok })
  try { await player.play() } catch {
    // the phone refuses sound until he has tapped something: keep the message and say so on screen
    if (mine === turn) { queue = []; blockedFor = l.id; blockedLang = l.lang; setVoice({ text: l.text, phase: 'blocked' }); throw new Error('blocked') }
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
// One voice for the whole app, and only while the farmer's screen is the one he is looking at. The role screens stay
// mounted (hidden) after "Change role", and the sale they hold keeps polling: without this gate a new message was read
// aloud while he was on the buyer's screen, with nothing on screen to say where the voice came from (17 Dec 2026).
let audible = true
/** Stop the voice now and drop everything waiting. Called on every screen, tab or role change, on sign out, and when
 * the page is hidden. */
export function stopVoice() { hush() }
/** The farmer's screen is in front (true) or not (false: nothing is read aloud until it is again). */
export function setVoiceAudible(on: boolean) { audible = on; if (!on) hush() }
if (typeof document !== 'undefined') {
  document.addEventListener('visibilitychange', () => { if (document.hidden) hush() })
  window.addEventListener('pagehide', () => hush())
}
// What was last read aloud on each lot, kept for the life of the page: opening My sale again does not read an old
// message a second time. `justListed` is the one lot whose first question is read on opening (he has just listed it).
const lastRead = new Map<string, number>()
let justListed: string | null = null

/** Bele's new messages, in order, after anything already being spoken. They are all sent to be made at once. */
function sayNext(lines: Line[]) {
  if (!audible || (typeof document !== 'undefined' && document.hidden)) return
  for (const l of lines) { queue.push(l); fetchVoice(l).catch(() => {}) }
  pump()
}
/** He asked to hear this one: it replaces whatever was playing. */
function sayNow(l: Line) { hush(); if (!audible) return; queue = [l]; pump() }

function unlockAudio() {
  if (unlocked || !player) return
  unlocked = true
  const waiting = voiceNow.phase === 'blocked' ? voiceNow.text : null
  if (voiceNow.phase === 'playing') return  // sound is already allowed and in use
  player.src = silence()
  player.play().then(() => { if (waiting && voiceNow.phase === 'blocked' && voiceNow.text === waiting) sayNow({ text: waiting, id: blockedFor, lang: blockedLang }) }).catch(() => { unlocked = false })
}
let blockedFor = ''
let blockedLang: Lang = 'kn'
// touchend and click as well as pointerdown: an iPhone counts the lift of the finger, not the touch, as the tap
if (typeof window !== 'undefined') for (const ev of ['pointerdown', 'pointerup', 'touchend', 'click', 'keydown']) window.addEventListener(ev, unlockAudio, { capture: true, passive: true })

/** The screen's string for `k`, and the language it runs in. */
function useT() {
  const lang = useContext(LangCtx)
  return { lang, tr: (k: Key, v?: Vars) => t(lang, k, v), gl: (k: Key, v?: Vars) => gloss(lang, k, v) }
}
/** A label in the farmer's language with its English gloss for the jury (stage demo only). */
function L({ k, v }: { k: Key; v?: Vars }) {
  const { lang, tr, gl } = useT()
  return <span className="lbl"><span lang={lang}>{tr(k, v)}</span>{keys.hasStage() && lang !== 'en' && <small className="gloss" lang="en">{gl(k, v)}</small>}</span>
}
/** Just the string, marked with its language (no gloss). */
function T({ k, v }: { k: Key; v?: Vars }) {
  const { lang, tr } = useT()
  return <span lang={lang}>{tr(k, v)}</span>
}

function Speak({ text, id }: { text: string; id: string }) {
  const v = useVoice()
  const { lang, tr } = useT()
  const phase = v.text === text ? v.phase : 'idle'
  if (phase === 'preparing') return <button className="speak busy" onClick={hush} aria-label={tr('aria_voice_preparing')}><span className="dots"><i /><i /><i /></span><span lang={lang}>{tr('voice_preparing')}</span></button>
  if (phase === 'playing') return <button className="speak on" onClick={hush} aria-label={tr('aria_stop')}><Stop size={16} /><span lang={lang}>{tr('stop')}</span></button>
  return <button className={'speak' + (phase === 'blocked' ? ' blocked' : '')} onClick={() => sayNow({ text, id, lang })} aria-label={phase === 'blocked' ? tr('aria_tap_to_hear') : tr('aria_hear_again')}><Play size={16} /><span lang={lang}>{phase === 'blocked' ? tr('tap_to_hear') : tr('hear_again')}</span></button>
}

/** While a reply is being made into speech, or the phone is holding it back, the answer bar says so. */
function VoiceLine() {
  const v = useVoice()
  const { lang } = useT()
  if (v.phase === 'preparing') return <div className="voice-line" role="status"><span className="dots"><i /><i /><i /></span><L k="voice_preparing" /></div>
  if (v.phase === 'blocked') return <button className="voice-line tap" onClick={() => v.text && sayNow({ text: v.text, id: blockedFor, lang: blockedFor ? blockedLang : lang })}><Play size={16} /><L k="tap_to_hear" /></button>
  return null
}

/** The first screen: his language, each written in its own script. Nothing on it needs English to be read. */
function Picker({ offered, current, pick }: { offered: Offered[]; current: Lang | null; pick: (l: Lang) => void }) {
  return (
    <div className="screen">
      <div className="lang-pick" role="group" aria-label={offered.map((o) => TABLES[o.code].self_name).join(' / ')}>
        <span className="lang-pick-icon" aria-hidden="true"><LangIcon size={34} /></span>
        {offered.map((o) => (
          <button key={o.code} className={'big lang-btn' + (o.code === current ? ' on' : '')} onClick={() => pick(o.code)}>
            <span lang={o.code}>{TABLES[o.code].self_name}</span>
            {keys.hasStage() && <small lang="en">{o.name_en}</small>}
            {!o.native_checked && <span className="lang-tag" lang="en">native check pending</span>}
          </button>
        ))}
      </div>
    </div>
  )
}

export default function Phone({ c, voice, stage, act, onCreated, onNew, refresh, machines = false, signOut }: Props) {
  const [me, setMe] = useState(keys.person())
  // which of his screens is open. A lot under way opens on the sale; otherwise his home.
  const [view, setView] = useState<View>(() => (c ? 'sale' : 'home'))
  const [hasProfile, setHasProfile] = useState(() => !!profile.get())
  // what he said or typed on Home that needs the form (a debt, a doubt, a correction): the form opens with it filled in
  const [draft, setDraft] = useState<any>(null)
  const had = useRef(!!c)
  useEffect(() => { if (c && !had.current) setView('sale'); had.current = !!c }, [c])
  const i18n = useI18n()
  const [picking, setPicking] = useState(false)
  const [pinOpen, setPinOpen] = useState(false) // the call PIN, for Call Bele
  // the language is asked before anything else, the mobile number included
  const pickFirst = needsPick(i18n)
  const asked = (!c && pickFirst) || (picking && (!c || view !== 'sale'))
  // his sale runs in the language the lot was listed in; his other screens in the language he picked
  const lang = c && view === 'sale' ? lotLang(c) : chosenLang(i18n)
  const pick = (l: Lang) => {
    choose(l); setPicking(false)
    // a farmer who is already registered: the server keeps his language too
    if (keys.person() && wire(l)) act(api.setLang(l))
  }
  // on the stage demo the sample farmer's number is registered through the real one-time-code route (after the
  // language is picked, so he is registered in it)
  // after he signs out on the stage, the presenter can sign in a new farmer by his own number (the code is shown on
  // screen) or take the sample farmer again with one tap
  const [ownNumber, setOwnNumber] = useState(false)
  const useSample = () => { setOwnNumber(false); api.registerSample().then(() => setMe(keys.person())).catch(() => {}) }
  useEffect(() => { if (!me && stage && !ownNumber && !pickFirst && i18n.ready) api.registerSample().then(() => setMe(keys.person())).catch(() => {}) }, [me, stage, ownNumber, pickFirst, i18n.ready])
  // the sample farmer of the stage demo lives at Mayakonda near Davangere: no onboarding for him
  // a farmer who has sold on Bele before (another phone, or a cleared browser): his mandi and village are on his last
  // lot, so he is not asked "about you" again
  useEffect(() => {
    if (!me || hasProfile) return
    let live = true
    api.myCases().then((xs) => (xs[0] ? api.get(xs[0].case_id) : null)).then((x) => {
      if (live && x?.lot?.home_mandi && x.lot.village_cluster) { profile.set({ mandi: x.lot.home_mandi, village: x.lot.village_cluster }); setHasProfile(true) }
    }).catch(() => {})
    return () => { live = false }
  }, [me, hasProfile])
  useEffect(() => { if (me && stage && !profile.get()) { profile.set({ mandi: 'Davangere', village: 'Mayakonda' }); setHasProfile(true) } }, [me, stage])
  // a farmer who signs in on a phone that does not hold his lot (signed out, a new phone): his newest sale that is
  // still under way opens, straight from the server. Once per sign-in, so "new sale" still gives him an empty form.
  const fetched = useRef<string | null>(null)
  useEffect(() => {
    const who = me ? me.name + me.last4 : null
    if (!who || c || fetched.current === who) return
    fetched.current = who
    api.myCases().then((xs) => { const live = xs.find((x) => !x.terminal) ?? xs[0]; if (live) return api.get(live.case_id).then((x) => { had.current = true; onCreated(x) }) }).catch(() => {})
  }, [me, c]) // eslint-disable-line react-hooks/exhaustive-deps
  // the phone's Back button: every screen he opens is a history entry, so Back goes to the screen before, not out
  // of Bele. Home is the floor (one entry is kept under it so the first Back from Home stays on Home).
  const go = (v: View) => {
    if (v !== view) { hush(); try { window.history.pushState({ bele: v }, '') } catch { /* history not available */ } }
    setView(v); box.current?.querySelector('.pane, .thread')?.scrollTo?.({ top: 0 })
  }
  useEffect(() => {
    try { if (!window.history.state?.bele) { window.history.replaceState({ bele: 'home' }, ''); window.history.pushState({ bele: 'home' }, '') } } catch { /* history not available */ }
    const pop = (e: PopStateEvent) => {
      const v = (e.state?.bele ?? 'home') as View
      hush()  // Back is a screen change like any other: the voice of the screen he left stops
      setView(v)
      if (v === 'home' && !e.state?.bele) { try { window.history.pushState({ bele: 'home' }, '') } catch { /* */ } }
    }
    window.addEventListener('popstate', pop)
    return () => window.removeEventListener('popstate', pop)
  }, [])
  const home = () => go('home')
  useEffect(() => {
    const pickLang = () => { if (view === 'sale') go('home'); setPicking(true) }
    window.addEventListener('bele:pick-lang', pickLang)
    return () => window.removeEventListener('bele:pick-lang', pickLang)
  })
  const out = () => { hush(); keys.signOut(); setOwnNumber(true); setMe(null); setHasProfile(false); setView('home'); signOut?.() }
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
  // a field that is removed while it has focus (Enter on the typed sale line swaps the box for the read-back) fires no
  // blur, so the layout stayed in typing mode with the tab bar hidden for good. While typing, check that a field
  // still has focus; once none has, leave typing mode as a blur would.
  useEffect(() => {
    if (!typing) return
    const t = window.setInterval(() => { if (!isField(document.activeElement)) { window.clearTimeout(leave.current); setTyping(false) } }, 700)
    return () => window.clearInterval(t)
  }, [typing])
  return (
    <LangCtx value={lang}>
    <section ref={box} className={'phone' + (typing ? ' typing' : '')} aria-label="Farmer's phone" onFocus={onFocus} onBlur={onBlur}>
      {/* the green bar only names the phone on the stage (five screens side by side) and before he signs in. Signed in,
          his name is in Me, the language is in the header, the call PIN in Me: nothing here he needs every day */}
      {(stage || !me) && <div className="phone-bar">
        <span>{me ? `${me.name} · ••••${me.last4}` : <T k="brand" />}</span>
        {(!c || view !== 'sale') && !asked && canSwitch(i18n) && <button className="lang-chip" onClick={() => setPicking(true)} aria-label={t(lang, 'change_language')}><LangIcon size={14} /><span lang={lang}>{TABLES[lang].self_name}</span></button>}
      </div>}
      {asked ? <Picker offered={offeredList(i18n)} current={i18n.chosen} pick={pick} />
        : !i18n.ready && !me ? <div className="screen" />
        : !me ? (stage && !ownNumber ? <div className="screen"><div className="working"><span className="dots"><i /><i /><i /></span>Registering the sample farmer by one-time code</div></div> : <FarmerSignIn act={act} sample={stage ? useSample : undefined} done={() => { setOwnNumber(false); setMe(keys.person()); setHasProfile(!!profile.get()) }} />)
        : !hasProfile ? <OnboardFarmer done={() => setHasProfile(true)} />
        : view === 'sale' ? (c ? <><SaleLangNote c={c} now={chosenLang(i18n)} /><Chat go={go} openDeal={() => go('deal')} openBids={() => go('bids')} openLot={onCreated} key={c.case_id} c={c} voice={voice} act={act} onNew={onNew} refresh={refresh} machines={machines} /></> : <Listing voice={voice} act={act} onCreated={onCreated} initial={draft} taken={() => setDraft(null)} />)
        : view === 'sales' ? <SalesPane current={c} back={home} open={(x) => { onCreated(x); go('sale') }} sellMore={home} />
        : view === 'steps' && c ? <FarmerSteps c={c} back={home} />
        : view === 'receipt' && c ? <FarmerReceipt c={c} back={home} />
        : view === 'deal' && c ? <DealPane c={c} back={home} />
        : view === 'bids' && c ? <FarmerBids c={c} back={() => go('sale')} toSale={() => go('sale')} />
        : view === 'prices' ? <PricesPane c={c} back={home} />
        : view === 'outlook' ? <OutlookPane c={c} back={home} />
        : view === 'agenda' ? <FarmerAgenda back={home} />
        : view === 'plans' ? <FarmerPlans c={c} back={home} />
        : view === 'advisor' ? <FarmerAdvisor back={home} />
        : view === 'ask' ? <FarmerAsk back={home} />
        : view === 'honesty' ? <FarmerHonesty back={home} />
        : view === 'gains' ? <FarmerGains back={home} />
        : view === 'statement' ? <FarmerStatement back={home} />
        : view === 'profile' ? <FarmerProfile back={home} signOut={out} act={act} setPin={() => setPinOpen(true)} />
        : <FarmerHome c={c} name={me.name} go={go} openLot={(x) => { onCreated(x); go('sale') }} start={{ voice, act, created: (x) => { had.current = true; onCreated(x); go('bids') }, review: (x) => { justListed = x.case_id; had.current = true; onCreated(x); go('sale') }, toForm: (d) => { setDraft(d ?? blank()); if (c) onNew(); had.current = false; go('sale') } }} />}
      {me && hasProfile && !asked && <TabBar view={view === 'sale' || view === 'sales' ? 'sales' : view === 'ask' || view === 'profile' ? view : 'home'} go={go} turn={!!c && !c.terminal && !!c.pending && c.pending.kind !== 'waiting'} />}
      {pinOpen && <SetPin close={() => setPinOpen(false)} />}
    </section>
    </LangCtx>
  )
}

/** the one lender the prototype's Cafe has registered (T01 in /api/meta traders); a debt is always owed to a registered trader */
const LENDER = { trader_id: 'T01', trader_name: 'Manjunath' }

// `fix`: the same form, opened on a lot he said no to at the read-back. It saves onto that lot instead of listing anew
type Fix = { save: (body: { lot: any; dues: any; utterance?: string }) => Promise<any>; cancel: () => void }
function Listing({ voice, act, onCreated, initial, taken, fix }: { voice: boolean; act: Props['act']; onCreated: Props['onCreated']; initial?: any; taken?: () => void; fix?: Fix }) {
  const { lang, tr, gl } = useT()
  const rec = useRecorder()
  const [heard, setHeard] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [noDues, setNoDues] = useState(false)
  // the two decimal fields keep what he typed ("1." on the way to "1.5"); the number is worked out beside it
  const [typed, setTyped] = useState<{ rate?: string; months?: string }>({})
  // a crop outside the list (the voice model may say "other" or "unknown") is never kept: the select would show Maize
  // while the lot still carried the unknown crop, and the server refused it. Every way into the form passes through here
  // A debt with no lender name (the "I owe a trader" button on Home) had no box to type one in and the server refused
  // the empty name, so the sale could never be listed: the debt goes to the lender the Cafe registered, as "Add a
  // debt" below does, and its empty figures are marked for him to fill in
  const open = (h: any) => {
    setTyped({}); setNoDues(false)
    if (h?.draft_dues && !String(h.draft_dues.trader_name ?? '').trim()) {
      const blank = (v: any) => v == null || v === ''
      h = { ...h, draft_dues: { ...h.draft_dues, ...LENDER },
        unconfirmed: [...new Set([...(h.unconfirmed || []), ...(blank(h.draft_dues.principal_rupees) ? ['dues_rupees'] : []), ...(blank(h.draft_dues.days_outstanding) ? ['dues_months'] : [])])] }
    }
    setHeard(h?.draft_lot && !CROP_EN[h.draft_lot.crop] ? { ...h, draft_lot: { ...h.draft_lot, crop: 'maize' }, unconfirmed: [...new Set([...(h.unconfirmed || []), 'crop'])] } : h)
  }
  // what he said or typed on Home comes in already filled
  useEffect(() => { if (initial) { open({ unconfirmed: [], draft_dues: null, ...initial }); taken?.() } }, [initial]) // eslint-disable-line react-hooks/exhaustive-deps

  const stopAndSend = async () => {
    const blob = await rec.stop()
    if (!blob) return
    setBusy(true)
    const r = await act(api.listingVoice(blob, profile.get()?.mandi || 'Davangere', wire(lang)))
    setBusy(false)
    // the form can only show a crop Bele sells. If none was heard, or one it does not handle, maize is put in for
    // real (what he sees selected is what is sent) and the field is marked for him to check.
    if (r?.draft_lot) open({ ...r, unconfirmed: r.unconfirmed || [] })
  }

  const d = heard?.draft_dues
  const months = d?.days_outstanding != null ? Math.round(d.days_outstanding / 3) / 10 : ''
  const ratePm = d?.rate_pa != null ? Math.round(d.rate_pa * 10000 / 12) / 100 : ''
  const duesOk = !d || (Number(d.principal_rupees) > 0 && d.days_outstanding != null && d.days_outstanding !== '' && !Number.isNaN(d.days_outstanding) && !Number.isNaN(d.rate_pa))
  const qtyOk = Number(heard?.draft_lot.quantity_qtl) > 0
  // one decimal point only: "1.2.3" was kept as typed, read as no number, and greyed the button with no reason
  const dec = (v: string) => { const t = asciiDigits(v).replace(',', '.').replace(/[^0-9.]/g, ''); const i = t.indexOf('.'); return i < 0 ? t : t.slice(0, i + 1) + t.slice(i + 1).replace(/\./g, '') }

  // the numbers a slip of the finger produces are refused here with a reason in his language; a believable but
  // unusual quantity is asked back once and then taken on his second tap (src/bele/constants.py: LOT_QTL_*)
  const [ask, setAsk] = useState<{ key: string; msg: string } | null>(null)
  const [refuse, setRefuse] = useState<string | null>(null)
  const start = async () => {
    if (!heard) return
    const q = Number(heard.draft_lot.quantity_qtl) || 0
    const ac = Number(heard.draft_lot.acres) || 0
    const tq = Number(heard.draft_lot.trader_quote_per_qtl) || 0
    const no = q > QTY_HARD_MAX ? tr('qty_too_big', { max: QTY_HARD_MAX.toLocaleString('en-IN') }) : q < QTY_HARD_MIN ? tr('qty_too_small')
      : ac > ACRES_MAX ? tr('acres_too_big', { max: ACRES_MAX }) : tq > PRICE_MAX ? tr('price_too_big') : null
    setRefuse(no)
    if (no) { setAsk(null); return }
    if ((q > QTY_USUAL_MAX || q < QTY_USUAL_MIN) && ask?.key !== `q:${q}`) {
      setAsk({ key: `q:${q}`, msg: q > QTY_USUAL_MAX ? tr('qty_ask_big', { n: Math.ceil(q / TRUCK_QTL), qty: q.toLocaleString('en-IN') }) : tr('qty_ask_small', { qty: q }) })
      return
    }
    // a quote far below any mandi price is most often a price per kg: asked back once, never changed for him
    if (tq > 0 && tq < PRICE_USUAL_MIN && ask?.key !== `p:${tq}`) {
      setAsk({ key: `p:${tq}`, msg: tr('price_ask_small', { p: tq.toLocaleString('en-IN'), q: (tq * 100).toLocaleString('en-IN') }) })
      return
    }
    setAsk(null)
    setBusy(true)
    const num = (v: any) => (v === '' || v == null ? null : Number(v))
    const lot = { ...heard.draft_lot, crop: heard.draft_lot.crop || 'maize', quantity_qtl: Number(heard.draft_lot.quantity_qtl) || 0,
      moisture_pct: num(heard.draft_lot.moisture_pct), trader_quote_per_qtl: num(heard.draft_lot.trader_quote_per_qtl) }
    // acres are typed, never heard (D12): sent only when he filled them in
    const acres = num(heard.draft_lot.acres)
    if (acres && acres > 0) lot.acres = acres; else delete lot.acres
    const dues = d ? { ...d, principal_rupees: Number(d.principal_rupees), days_outstanding: Number(d.days_outstanding) } : null
    if (fix) { await fix.save({ lot, dues, utterance: heard.transcript || '' }); setBusy(false); return }
    const r = await act(api.create({ lot, dues, utterance: heard.transcript, ...(wire(lang) ? { lang } : {}) }))
    setBusy(false)
    if (r?.case_id) { justListed = r.case_id; onCreated(r) }
  }

  // the voice check calls the quantity field "quantity"; correcting it must clear its highlight too
  const set = (k: string, v: any) => setHeard({ ...heard, draft_lot: { ...heard.draft_lot, [k]: v }, unconfirmed: heard.unconfirmed.filter((x: string) => x !== k && x !== (k === 'quantity_qtl' ? 'quantity' : k)) })
  const setDue = (k: string, v: any, clear?: string) => setHeard({ ...heard, draft_dues: { ...heard.draft_dues, [k]: v }, unconfirmed: heard.unconfirmed.filter((x: string) => x !== (clear ?? k)) })
  const flag = (k: string) => heard?.unconfirmed?.includes(k) ? ' unsure' : ''
  const draftAt = useRef<HTMLDivElement>(null)
  // scroll the conversation only, never the page around it
  useEffect(() => { const d = draftAt.current, t = d?.parentElement; if (heard && d && t) t.scrollTo({ top: d.offsetTop - t.offsetTop - 8, behavior: calm() ? 'auto' : 'smooth' }) }, [!!heard]) // eslint-disable-line react-hooks/exhaustive-deps
  const greeting = tr('greeting')

  return (
    <div className="screen">
      <div className="thread">
      {!fix && <div className="bubble agent">
        <p lang={lang}>{greeting}</p>
        {keys.hasStage() && lang !== 'en' && <p className="en" lang="en">Hello. Tell me the crop, how much, when it is ready, whether you owe a trader, and what price your trader quoted.</p>}
        {voice && <Speak text={greeting} id="" />}
      </div>}
      {fix && <div className="bubble agent"><p lang={lang}>{tr('fix_lot_title')}</p></div>}
      {heard && (
        <>
          {heard.transcript && <div className="bubble farmer">
            <p lang={lang}>{heard.transcript}</p>
            {keys.hasStage() && lang !== 'en' && heard.english && <p className="en" lang="en">{heard.english}</p>}
          </div>}
          <div className="draft" ref={draftAt}>
            <div className="draft-title">{heard.transcript ? <L k="heard_fix" /> : <L k="fill_details" />}</div>
            <label className={'field' + flag('crop')}><L k="crop" />
              <select value={heard.draft_lot.crop || ''} onChange={(e) => set('crop', e.target.value)}>
                {Object.keys(CROP_EN).map((k) => <option key={k} value={k} lang={lang}>{cropName(k, lang)}{lang === 'en' ? '' : ` · ${CROP_EN[k]}`}</option>)}
              </select>
            </label>
            <label className={'field' + flag('quantity')}><L k="quintals" />
              <input inputMode="decimal" value={heard.draft_lot.quantity_qtl ?? ''} onChange={(e) => { set('quantity_qtl', dec(e.target.value)) }} />
            </label>
            <label className="field"><L k="acres_field" />
              <input inputMode="decimal" value={heard.draft_lot.acres ?? ''} onChange={(e) => set('acres', dec(e.target.value))} />
            </label>
            <label className="field"><L k="harvest_date" />
              <input type="date" value={isoDay(heard.draft_lot.ready_date)} onChange={(e) => set('ready_date', e.target.value || null)} />
            </label>
            <label className={'field' + flag('trader_quote_per_qtl')}><L k="trader_quote" />
              <input inputMode="decimal" value={heard.draft_lot.trader_quote_per_qtl ?? ''} onChange={(e) => set('trader_quote_per_qtl', dec(e.target.value))} />
            </label>
            {d ? (
              <div className="dues-box">
                <div className="dues-h"><L k="owed_to" v={{ name: d.trader_name }} />
                  <button className="link" onClick={() => setNoDues(true)}><L k="no_dues_link" /></button>
                </div>
                <label className={'field' + flag('dues_rupees')}><L k="amount" />
                  <input inputMode="numeric" value={d.principal_rupees ?? ''} onChange={(e) => setDue('principal_rupees', asciiDigits(e.target.value).replace(/\D/g, ''), 'dues_rupees')} /></label>
                <label className={'field' + flag('interest_rate')}><L k="interest" />
                  <input inputMode="decimal" value={typed.rate ?? ratePm} onChange={(e) => { const t = dec(e.target.value); setTyped({ ...typed, rate: t }); setDue('rate_pa', t === '' ? null : Number(t) * 12 / 100, 'interest_rate') }} /></label>
                <label className={'field' + flag('dues_months')}><L k="months" />
                  <input inputMode="decimal" value={typed.months ?? months} onChange={(e) => { const t = dec(e.target.value); setTyped({ ...typed, months: t }); setDue('days_outstanding', t === '' ? null : Math.round(Number(t) * 30), 'dues_months') }} /></label>
                {noDues && (
                  <div className="confirm-none">
                    <p lang={lang}>{tr('confirm_none_q')}</p>
                    {keys.hasStage() && lang !== 'en' && <p className="en" lang="en">{gl('confirm_none_q')}</p>}
                    <button className="link" onClick={() => { setHeard({ ...heard, draft_dues: null }); setNoDues(false); setTyped({}) }}><L k="yes_no_dues" /></button>
                    <button className="link" onClick={() => setNoDues(false)}><L k="no_keep_dues" /></button>
                  </div>
                )}
              </div>
            ) : (
              <div className={'dues-box none' + flag('dues')}>
                <div className="dues-h"><L k="no_dues_any" />
                  <button className="link" onClick={() => { setTyped({}); setHeard({ ...heard, draft_dues: { ...LENDER, principal_rupees: '', rate_pa: null, days_outstanding: null } }) }}><L k="add_debt" /></button>
                </div>
              </div>
            )}
            {heard.unconfirmed?.length > 0 && <p className="hint"><L k="unsure_hint" /></p>}
          </div>
        </>
      )}
      </div>
      <div className="actions">
        {heard ? (
          <>
            {(refuse || ask) && <p className={refuse ? 'stopped' : 'hint ask-back'} role="alert" lang={lang}>{refuse || ask?.msg}</p>}
            {/* a grey button says why: the quantity, or a figure of the debt, is still empty */}
            {!busy && !(refuse || ask) && (!qtyOk || !duesOk) && <p className="hint" role="status" lang={lang}>{tr('form_fill_hint')}</p>}
            <button className="big yes" disabled={busy || !qtyOk || !duesOk} onClick={start}><Check /> <T k="go_ahead" />{keys.hasStage() && <small lang="en">{gl('go_ahead')}</small>}</button>
            <button className="ghost" disabled={busy} onClick={() => (fix ? fix.cancel() : open(null))}>{fix ? <L k="back_to_sale" /> : <L k="start_over" />}</button>
          </>
        ) : (
          <>
            {voice && <button className={'mic' + (rec.on ? ' live' : '')} disabled={busy}
              onClick={rec.on ? stopAndSend : rec.start} aria-label={rec.on ? tr('aria_mic_stop') : tr('aria_mic_record')}>
              {rec.on ? <Stop size={30} /> : <Mic size={30} />}
            </button>}
            {voice && <div className="mic-label">{busy ? <L k="listening" /> : rec.on ? <L k="tap_to_send" /> : <L k="tap_speak" />}</div>}
            {voice && <p className="notice"><L k="voice_notice" /></p>}
            {rec.error && <p className="hint"><L k="no_mic" /></p>}
            {!rec.on && !busy && <button className="ghost" onClick={() => open(blank())}><L k="fill_form" /></button>}
            {keys.hasStage() && !rec.on && <button className="ghost" lang="en" disabled={busy} onClick={() => open(sample(lang))}>Use the sample farmer instead</button>}
          </>
        )}
      </div>
    </div>
  )
}

/** He switched language while a sale is open: the sale stays in the language it was listed in (every message on it
 * was written and spoken in that language), and the screen says so in the language he just picked. */
function SaleLangNote({ c, now }: { c: Case; now: Lang }) {
  const was = lotLang(c)
  if (was === now) return null
  return <p className="note quiet" role="status" lang={now}>{t(now, 'sale_lang_kept', { lot: TABLES[was].self_name, now: TABLES[now].self_name })}</p>
}

function Chat({ go, openDeal, openBids, openLot, c, voice, act, onNew, refresh, machines }: { go: (v: View) => void; openDeal: () => void; openBids: () => void; openLot: (c: Case) => void; c: Case; voice: boolean; act: Props['act']; onNew: () => void; refresh: () => void; machines: boolean }) {
  // the lot's own language (the provider above is set from c.lang)
  const { lang, tr, gl } = useT()
  const [wgNet, setWgNet] = useState('')  // weigh first: the net weight he reads off the weighbridge slip
  const rec = useRecorder()
  const [heardNote, setHeardNote] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [sending, setSending] = useState<string | null>(null)
  // he said no at the read-back: the form opens on this lot so he can put it right (POST /api/cases/{id}/lot)
  const [fixing, setFixing] = useState(false)
  // by tap or by voice, a no at the read-back opens the form once per no (the case file marks it consent_declined)
  const declined = (c.events ?? []).reduce((a: number, e: any) => (e.type === 'consent_declined' ? e.seq : e.type === 'lot_corrected' ? 0 : a), 0)
  useEffect(() => { if (declined) setFixing(true) }, [declined])
  const end = useRef<HTMLDivElement>(null)
  const spoken = useRef<number | null>(null)
  useEffect(() => hush, [])  // leaving this lot stops its voice

  const seen = new Set<string>()
  const lines = c.events.flatMap((e) => {
    // a line in the farmer's language is `text` (servers with the language layer) or `kn` (Kannada only, before it)
    if (e.type === 'said') return [{ who: e.actor === 'agent' ? 'agent' : 'farmer', kn: (e.data?.text ?? e.data?.kn) as string, en: e.actor === 'agent' ? e.data?.en : '', seq: e.seq }]
    if (e.type === 'lot_drafted' && e.data?.utterance) return [{ who: 'farmer', kn: e.data?.utterance, en: '', seq: e.seq }]
    if (e.type === 'approval' && e.actor === 'farmer' && e.data?.utterance) {
      const k = e.data?.at + e.data?.utterance // one spoken yes can grant two gates; show it once
      if (seen.has(k)) return []
      seen.add(k)
      return [{ who: 'farmer', kn: e.data?.utterance, en: '', seq: e.seq }]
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
    const from = spoken.current ?? lastRead.get(c.case_id) ?? null
    if (from !== null && lastAgent.seq <= from) { spoken.current = from; return }
    spoken.current = lastAgent.seq
    lastRead.set(c.case_id, lastAgent.seq)
    if (from === null) {
      // the first time this page shows the lot: nothing old is read by itself. Only the question of a lot he has
      // just listed is, since he is waiting for it. Every message stays readable with its own button
      if (justListed !== c.case_id) return
      justListed = null
    }
    const fresh = from === null ? [lastAgent] : lines.filter((l) => l.who === 'agent' && l.seq > from)
    sayNext(fresh.map((l) => ({ text: l.kn, id: c.case_id, lang })))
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
    const said = (el?.querySelector(`[lang="${lang}"]`) ?? el)?.textContent?.trim().slice(0, 80) || null
    hush()  // he has answered: Bele stops talking
    setBusy(true); setSending(said)
    await act(api.reply(c.case_id, body))
    setSending(null); settle()
  }
  const voiceReply = async () => {
    const blob = await rec.stop()
    if (!blob) return
    hush()
    setBusy(true); setSending(tr('voice_reply_sending'))
    const r = await act(api.replyVoice(c.case_id, blob))
    setSending(null); settle()
    if (r?.heard) setHeardNote(r.heard.intent === 'unclear' || r.heard.intent === 'question'
      ? tr('heard_unclear', { said: r.heard.transcript })
      : r.note ? tr('heard_note', { said: r.heard.transcript, note: r.note[0].toUpperCase() + r.note.slice(1) }) : null)
    else if (!r) setHeardNote(tr('voice_busy'))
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
  const days = (n: number) => (n ? tr('days_money', { n }) : tr('same_day_money'))
  // an offer for part of the lot says so: "for 400 of 700 quintal" (first by price a quintal, less money in all)
  const partOf = (o: any) => (c?.lot && Number(o.quantity_qtl) > 0 && Number(o.quantity_qtl) < c.lot.quantity_qtl ? tr('opt_part', { q: o.quantity_qtl, total: c.lot.quantity_qtl }) : '')
  const firstLine = (o: any) => [o.to_bank_paise ? tr('to_bank', { amt: rsPaise(o.to_bank_paise) }) : '', o.to_trader_paise ? tr('to_trader_due', { amt: rsPaise(o.to_trader_paise) }) : '', o.truck_paise ? tr('to_truck', { amt: rsPaise(o.truck_paise) }) : ''].filter(Boolean).join(' · ')
  // a buyer's name as the farmer reads it: in his language (servers with the language layer), or in Kannada (before)
  const localName = (o: any): string => o.buyer_name_local ?? o.buyer_name_kn ?? o.buyer_name
  if (fixing && p?.kind === 'consent' && c.lot) {
    const initial = { transcript: '', draft_lot: { ...c.lot }, draft_dues: c.dues ? { ...c.dues } : null, unconfirmed: [] }
    const save = async (b: any) => { const r = await act(api.correct(c.case_id, b)); if (r) { setFixing(false); refresh() } }
    return <Listing voice={voice} act={act} onCreated={() => {}} initial={initial} fix={{ save, cancel: () => setFixing(false) }} />
  }
  return (
    <div className="screen">
      {mine && <SaleTracker c={c} go={go} />}
      <div className="thread">
        {lines.map((l) => (
          <div key={l.seq} className={'bubble ' + l.who}>
            <p lang={lang}>{l.kn}</p>
            {l.en && keys.hasStage() && lang !== 'en' && <p className="en" lang="en">{l.en}</p>}
            {l.who === 'agent' && voice && <Speak text={l.kn} id={c.case_id} />}
          </div>
        ))}
        {sending && <div className="bubble farmer sending"><p lang={lang}>{sending}</p></div>}
        {sending && <div className="working"><span className="dots"><i /><i /><i /></span><L k="sending" /></div>}
        {!mine && <p className="hint">This lot was listed from another phone. Only that farmer's phone can answer for it.</p>}
        {mine && <BidsCard c={c} open={openBids} follow onClosed={refresh} />}
        {mine && (c as any).rest && (
          <div className="rest-card" lang={lang}>
            <p>{(c as any).rest.rest_case_id ? tr('rest_listed', { rest: (c as any).rest.rest_qtl }) : tr('rest_note', { all: (c as any).rest.listed_qtl, sold: (c as any).rest.sold_qtl, rest: (c as any).rest.rest_qtl })}</p>
            <button className="btn-rest" disabled={busy} onClick={async () => { setBusy(true); const x = await act((c as any).rest.rest_case_id ? api.get((c as any).rest.rest_case_id) : api.rest(c.case_id)); setBusy(false); if (x?.case_id) openLot(x) }}>
              {(c as any).rest.rest_case_id ? tr('rest_open') : tr('rest_sell', { rest: (c as any).rest.rest_qtl })}
            </button>
          </div>
        )}
        {mine && c.state !== 'bidding' && !c.terminal && c.events.some((e) => e.type === 'ranked') && <button className="bids-link" onClick={openBids}><L k="bd_title" /><Chev size={16} /></button>}
        {mine && !p && !c.terminal && c.state !== 'stored' && c.state !== 'bidding' && <div className="working"><span className="dots"><i /><i /><i /></span><L k="working" /></div>}
        <div ref={end} />
      </div>
      {mine && <VisitRequests c={c} openDeal={openDeal} compact />}
      {mine && machines && <HarvestCard c={c} act={act} refresh={refresh} />}
      {heardNote && <p className="hint">{heardNote}</p>}
      <div className="actions">
        {voice && mine && <VoiceLine />}
        {p && p.kind !== 'waiting' && p.kind !== 'weigh' && voice && (
          <div className="voice-row">
            <button className={'mic small' + (rec.on ? ' live' : '')} disabled={busy} onClick={rec.on ? voiceReply : rec.start} aria-label={tr('aria_answer_voice')}>
              {rec.on ? <Stop size={20} /> : <Mic size={20} />}
            </button>
            <span>{rec.on ? <L k="tap_to_send" /> : <L k="voice_or_tap" />}</span>
          </div>
        )}
        {p?.kind === 'consent' && (
          <div className="row">
            <button className="big yes" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}><Check /><T k="yes" />{keys.hasStage() && <small lang="en">{gl('yes')}</small>}</button>
            <button className="big no" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><T k="no" />{keys.hasStage() && <small lang="en">{gl('no')}</small>}</button>
          </div>
        )}
        {p?.kind === 'tell_trader' && (
          <div className="row even">
            <button className="big even" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}><T k="yes_ask_trader" v={{ name: p.trader_name }} />{keys.hasStage() && <small lang="en">{gl('yes_ask_trader', { name: p.trader_name })}</small>}</button>
            <button className="big even" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><T k="no_dont_tell" />{keys.hasStage() && <small lang="en">{gl('no_dont_tell')}</small>}</button>
          </div>
        )}
        {p?.kind === 'dues_dispute' && (
          <div className="choices">
            <button className="choice" disabled={busy} onClick={(e) => reply(e, { intent: 'choose_option', option: 1 })}>
              <span className="n">1</span><span className="who"><T k="my_figure" />{keys.hasStage() && <small lang="en">{gl('my_figure')}</small>}</span><span className="amt">{rsPaise(p.mine_paise)}</span>
            </button>
            <button className="choice" disabled={busy} onClick={(e) => reply(e, { intent: 'choose_option', option: 2 })}>
              <span className="n">2</span><span className="who"><T k="his_figure" v={{ name: p.trader_name }} />{keys.hasStage() && <small lang="en">{gl('his_figure', { name: p.trader_name })}</small>}</span><span className="amt">{rsPaise(p.his_paise)}</span>
            </button>
          </div>
        )}
        {p?.kind === 'choose' && (
          <div className="choices">
            {p.options.map((o) => (
              <button key={o.n} className={'choice' + (p.recommended === 'sell_now' && o.n === 1 ? ' rec' : '')} disabled={busy}
                onClick={(e) => reply(e, { intent: 'choose_option', option: o.n })}>
                <span className="n">{o.n}</span>
                <span className="who"><span lang={lang}>{localName(o)}</span>{keys.hasStage() && localName(o) !== o.buyer_name && <small>{o.buyer_name}</small>}{partOf(o) && <small lang={lang}>{partOf(o)}</small>}<small><span lang={lang}>{days(o.payment_delay_days)}</span>{o.below_reserve ? ` · ${tr('below_min')}` : ''}{firstLine(o) ? ` · ${firstLine(o)}` : ''}</small>{(o as any).buyer_standing?.won > 0 && <small className="standing" lang={lang}>{tr('standing', { won: (o as any).buyer_standing.won, paid: (o as any).buyer_standing.paid_on_time })}{keys.hasStage() ? ` · ${gl('standing', { won: (o as any).buyer_standing.won, paid: (o as any).buyer_standing.paid_on_time })}` : ''}</small>}</span>
                <span className="amt">{rsPaise(o.in_hand_paise)}<small lang={lang}>{tr('in_your_hand')}</small>{keys.hasStage() && <small lang="en">{gl('in_your_hand')}</small>}</span>
              </button>
            ))}
            {p.store && (
              <button className="choice store" disabled={busy} onClick={(e) => reply(e, { intent: 'store' })}>
                <span className="n"><Store size={16} /></span>
                <span className="who"><T k="store_loan" v={{ amt: rsPaise(p.store.amount_paise) }} />{keys.hasStage() && <small lang="en">{gl('store_loan', { amt: rsPaise(p.store.amount_paise) })}</small>}</span>
                <span className="amt">{rsPaise(p.store.to_farmer_paise)}<small lang={lang}>{tr('in_hand_now')}</small>{keys.hasStage() && <small lang="en">{gl('in_hand_now')}</small>}</span>
              </button>
            )}
          </div>
        )}
        {p?.kind === 'confirm' && p.action === 'sell' && (
          <>
            <div className="confirm-card">
              <b lang={lang}>{localName(p.option)}</b>
              <span className="amt">{rsPaise(p.option.in_hand_paise)}<small lang={lang}>{tr('in_hand_with_days', { days: days(p.option.payment_delay_days) })}</small></span>
              {firstLine(p.option) && <small lang={lang}>{firstLine(p.option)}</small>}
            </div>
            <div className="row">
              <button className="big yes" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}><Check /><T k="yes_confirm_sale" />{keys.hasStage() && <small lang="en">{gl('yes_confirm_sale')}</small>}</button>
              <button className="big no" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><T k="no_back" />{keys.hasStage() && <small lang="en">{gl('no_back')}</small>}</button>
            </div>
          </>
        )}
        {p?.kind === 'confirm' && p.action === 'store' && (p.store.farmer_said_yes
          ? <p className="wait-note" lang={lang}>{tr('store_recorded')}{keys.hasStage() && <small lang="en">{gl('store_recorded')}</small>}</p>
          : (
            <>
              <div className="confirm-card">
                <b lang={lang}>{tr('store_and_loan', { amt: rsPaise(p.store.amount_paise) })}</b>
                <span className="amt">{rsPaise(p.store.to_farmer_paise)}<small lang={lang}>{tr('in_hand_now')}</small></span>
                {p.store.to_trader_paise > 0 && <small lang={lang}>{tr('to_trader_due', { amt: rsPaise(p.store.to_trader_paise) })}</small>}
              </div>
              <div className="row">
                <button className="big yes" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}><Check /><T k="yes_confirm_store" />{keys.hasStage() && <small lang="en">{gl('yes_confirm_store')}</small>}</button>
                <button className="big no" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><T k="no_back" />{keys.hasStage() && <small lang="en">{gl('no_back')}</small>}</button>
              </div>
            </>
          ))}
        {p?.kind === 'weigh' && (() => {
          const both = p.farmer_here && p.buyer_here
          const net = Number(asciiDigits(wgNet).replace(',', '.'))
          const at = new Date(p.arrive_by).toLocaleString(lang + '-IN', { weekday: 'short', hour: 'numeric', minute: '2-digit' })
          const send = () => { if (net > 0) { reply(null, { intent: 'weight', net_qtl: Math.round(net * 100) / 100 }); setWgNet('') } }
          return (
            <>
              <div className="confirm-card">
                <b lang={lang}>{p.buyer_name}</b>
                <span className="amt">{rsPaise(p.price_per_qtl * 100)}<small lang={lang}>{tr('wg_about', { rate: rsPaise(p.price_per_qtl * 100), amt: rsPaise(p.estimated_gross_paise) })}</small></span>
              </div>
              {!p.farmer_here && (
                <button className="big yes" disabled={busy} onClick={(e) => reply(e, { intent: 'here' })}><Check /><T k="wg_here" />{keys.hasStage() && <small lang="en">{gl('wg_here')}</small>}</button>
              )}
              {!both && (
                <p className="wait-note" lang={lang} role="status">
                  {p.farmer_here ? tr('wg_you_here') : tr('wg_wait_buyer', { buyer: p.buyer_name, at })}
                  {p.buyer_here ? ' ' + tr('wg_buyer_here', { buyer: p.buyer_rep || p.buyer_name }) : ''}
                </p>
              )}
              {both && p.mismatches > 0 && p.farmer_entered == null && <p className="wait-note late" lang={lang} role="alert">{tr('wg_mismatch')}</p>}
              {both && p.slip && p.farmer_entered == null && (
                <form className="wg-form" onSubmit={(e) => { e.preventDefault(); send() }}>
                  <label lang={lang}>{tr('wg_type')}
                    <input inputMode="decimal" value={wgNet} onChange={(e) => setWgNet(e.target.value)} aria-describedby="wg-slip" />
                  </label>
                  <button className="big yes" type="submit" disabled={busy || !(net > 0)}><Check /><T k="wg_send" />{keys.hasStage() && <small lang="en">{gl('wg_send')}</small>}</button>
                </form>
              )}
              {both && p.slip && <small id="wg-slip" className="wg-slip" lang={lang}>{tr('wg_slip_sim', { q: p.slip.net_qtl })}</small>}
              {both && <p className="wait-note" lang={lang} role="status">{tr('wg_cut_now')}</p>}
              {both && p.farmer_entered != null && <p className="wait-note" lang={lang} role="status">{tr('wg_sent', { q: p.farmer_entered })}</p>}
              {p.can_cancel && <button className="ghost danger" disabled={busy} onClick={(e) => reply(e, { intent: 'cancel' })}><L k="cancel_sale" /></button>}
            </>
          )
        })()}
        {p?.kind === 'waiting' && (
          <>
            <WaitNote c={c} what={p.for === 'buyer_money' ? 'buyer_money' : 'truck'} />
            {p.can_cancel && <button className="ghost danger" disabled={busy} onClick={(e) => reply(e, { intent: 'cancel' })}><L k="cancel_sale" /></button>}
          </>
        )}
        {(p?.kind === 'payout' || p?.kind === 'loan_payout') && (
          <>
            {p.held && <p className="wait-note" lang={lang}>{tr('money_held')}{keys.hasStage() && <small lang="en">{gl('money_held')}</small>}</p>}
            <div className="row">
              <button className="big yes" disabled={busy} onClick={(e) => reply(e, { intent: 'yes' })}>
                <Check /><T k="yes_send" />
                {keys.hasStage() && <small lang="en">Yes, send {rsPaise(p.to_farmer_paise ?? p.amount_paise ?? 0)} to my account{p.to_trader_paise ? ` and ${rsPaise(p.to_trader_paise)} to ${trader || 'the trader'}` : ''}{p.still_owed_paise ? `. ${rsPaise(p.still_owed_paise)} stays owed` : ''}</small>}
              </button>
              {!p.held && <button className="big no" disabled={busy} onClick={(e) => reply(e, { intent: 'no' })}><T k="no_hold" />{keys.hasStage() && <small lang="en">{gl('no_hold')}</small>}</button>}
            </div>
          </>
        )}
        {mine && paidToHim > 0 && (
          <div className="done-card" role="status">
            <span className="done-tick"><Check size={22} /></span>
            <span className="amt">{rsPaise(paidToHim)}</span>
            <span className="done-what"><span lang={lang}>{c.state === 'stored' ? tr('stored_safe') : ''}{tr('paid_in')}</span>{keys.hasStage() && <small lang="en">{c.state === 'stored' ? 'Crop is in the warehouse. Loan money is in your account' : 'Paid into your account'}</small>}</span>
            {paidToTrader > 0 && <span className="done-what"><span lang={lang}>{tr('to_trader_due', { amt: rsPaise(paidToTrader) })}</span>{keys.hasStage() && <small lang="en">{trader || 'The trader'} was paid {rsPaise(paidToTrader)} first</small>}</span>}
          </div>
        )}
        {mine && paidToHim > 0 && c.state === 'paid' && <p className="wait-note done" lang={lang} role="status">{tr('cf_paid')}</p>}
        {skip && <button className="demo-skip" lang="en" disabled={busy} onClick={skipNow}>Demo only: {skip.label}</button>}
        {c.terminal && <button className="ghost" onClick={onNew}><L k="sell_another" /></button>}
      </div>
    </div>
  )
}

// The harvest machine: a step of the same sale, offered on his own lot until it is loaded. A closed card he opens
// himself, so it never takes the place of the answer bar, the voice or the question Bele is waiting on. The hire is
// agreed here and paid by him straight to the machine owner: it is not taken from the sale (decision D6).
const HV_OFF = new Set(['settling', 'awaiting_payout_ok', 'awaiting_loan_payout_ok', 'paid', 'stopped', 'stored', 'store_arranging'])
const HV_KIND: Record<string, Key> = { combine_harvester: 'hv_combine', thresher: 'hv_thresher', maize_sheller: 'hv_sheller' }
const HV_LIVE: Record<string, Key> = { requested: 'hv_requested', accepted: 'hv_accepted', declined: 'hv_declined', done: 'hv_done' }

function HarvestCard({ c, act, refresh }: { c: Case; act: Props['act']; refresh: () => void }) {
  const { lang, tr } = useT()
  const [open, setOpen] = useState(false)
  const [hm, setHm] = useState<HarvestMachines | null>(null)
  // a server without harvest machines: the card is not offered at all (nothing he could do with it)
  const [missing, setMissing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [date, setDate] = useState('')
  const [acres, setAcres] = useState('')
  const loaded = c.events.some((e) => e.type === 'picked_up') || !!c.truck?.picked_up
  const hv = c.harvest && c.harvest.status !== 'cancelled' ? c.harvest : null
  useEffect(() => {
    api.harvestMachines(c.case_id).then((x) => {
      setHm(x)
      setDate((d) => d || isoDay(x.harvest_date) || isoDay(c.lot?.ready_date))
      setAcres((a) => a || (x.acres ?? c.lot?.acres ?? '') + '')
    }).catch((e) => { if (e?.missing) setMissing(true) })
  }, [c.case_id]) // eslint-disable-line react-hooks/exhaustive-deps
  // the list is asked for again when he changes the date (machines free on that day)
  useEffect(() => {
    if (!open || !date || date === isoDay(hm?.harvest_date)) return
    api.harvestMachines(c.case_id, date, Number(acres) || null).then(setHm).catch(() => {})
  }, [open, date]) // eslint-disable-line react-hooks/exhaustive-deps
  if (c.terminal || HV_OFF.has(c.state) || loaded || (missing && !hv)) return null

  const day = (iso: string) => new Date(isoDay(iso) + 'T00:00:00').toLocaleDateString(lang + '-IN', { day: 'numeric', month: 'short' })
  const ac = Number(acres)
  const book = async (id: string) => {
    setBusy(true)
    const r = await act(api.bookHarvest({ lot: c.case_id, machine_id: id, date, acres: ac }))
    setBusy(false)
    if (r?.booking_id) { setOpen(false); refresh() }
  }
  const cancel = async () => {
    if (!hv?.booking_id) return
    setBusy(true); await act(api.cancelHarvest(hv.booking_id, c.case_id)); setBusy(false); refresh()
  }
  const live = hv && hv.status !== 'declined'
  const name = hv?.machine?.name ?? ''
  return (
    <div className={'hv-card' + (open ? ' open' : '') + (live ? ' live' : '')}>
      {live ? (
        <div className="hv-status">
          <span className="hv-icon" aria-hidden="true"><Harvester size={20} /></span>
          <span className="hv-line"><L k={HV_LIVE[hv.status]} v={{ name, date: hv.date ? day(hv.date) : '' }} /></span>
          {(hv.status === 'requested' || hv.status === 'accepted') && <button className="link" disabled={busy} onClick={cancel}><L k="hv_cancel" /></button>}
        </div>
      ) : <>
        {hv?.status === 'declined' && <p className="hv-declined"><L k="hv_declined" v={{ name }} /></p>}
        <button className="hv-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
          <span className="hv-icon" aria-hidden="true"><Harvester size={20} /></span>
          <L k="hv_title" />
          <span className="hv-chev" aria-hidden="true" />
        </button>
      </>}
      {open && !live && (
        <div className="hv-body">
          <div className="hv-fields">
            <label className="field"><L k="harvest_date" /><input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
            <label className="field"><L k="acres_field" /><input inputMode="decimal" value={acres} onChange={(e) => setAcres(asciiDigits(e.target.value).replace(',', '.').replace(/[^0-9.]/g, ''))} /></label>
          </div>
          {!hm ? <div className="working"><span className="dots"><i /><i /><i /></span></div>
            : hm.machines.length === 0 ? <p className="hv-none"><L k="hv_none" /></p>
            : <ul className="hv-list">
              {hm.machines.map((m) => {
                const est = ac > 0 ? m.rate_rupees_per_acre * ac : m.est_hire_rupees
                return (
                  <li key={m.machine_id}>
                    <span className="hv-what"><b>{m.name}</b><L k={HV_KIND[m.kind] ?? 'hv_combine'} v={{ km: Math.round(m.distance_km), rate: m.rate_rupees_per_acre.toLocaleString('en-IN') }} />
                      {est != null && <span className="hv-est"><L k="hv_est" v={{ amt: rs(est).slice(1) }} /></span>}</span>
                    <button className="btn" disabled={busy || !date || !(ac > 0)} onClick={() => book(m.machine_id)}><span lang={lang}>{tr('hv_book')}</span></button>
                  </li>
                )
              })}
            </ul>}
          <p className="hv-pay"><L k="hv_pay_note" /></p>
        </div>
      )}
    </div>
  )
}

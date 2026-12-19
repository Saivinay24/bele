// The farmer's first action on Home: say or type what he wants to sell. Bele reads it back in one line and his Yes
// lists the lot and sends it to buyers in one step; he lands on the Bids page. Anything Bele is not sure of (a debt,
// a quantity with no crop, a figure the voice check doubts) opens the full form with what was understood filled in.
import { lazy, Suspense, useState } from 'react'
import { api, CROP_EN, profile, type Case } from './api'
import { cropName, wire, type Lang } from './i18n'
import { asciiDigits, BAG, KG, OWES, QTY_AT, TONNE } from './i18n/words'
import { L, useFT } from './FarmerKit'
import { useRecorder } from './recorder'
import { Check, Mic, Stop } from './icons'

const Send = ({ size = 20 }: { size?: number }) => <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12h13M13 6l6 6-6 6" /></svg>
// the live call pulls in the WebRTC client; it loads only when Home shows the card, not with the first page
const CallBele = lazy(() => import('./CallBele').then((m) => ({ default: m.CallBele })))

// the same bands as the listing form (src/bele/constants.py LOT_QTL_*)
const USUAL_MIN = 2, USUAL_MAX = 500, HARD_MIN = 0.5, HARD_MAX = 10000, TRUCK_QTL = 70
const LANGS: Lang[] = ['en', 'kn', 'te', 'hi']
// other everyday words for a crop, beside its name in the four tables
const ALSO: Record<string, string[]> = {
  maize: ['corn', 'makka', 'jola', 'mekke'], onion: ['eerulli', 'pyaz', 'ullipaya'], tomato: ['tamatar'], potato: ['aloo', 'alu'],
  ragi: ['finger millet'], tur: ['tur', 'toor', 'togari', 'arhar', 'kandi', 'red gram'],
}
const NO_DUES = /\bno (dues?|debt|loan)\b|\bowe (nothing|no)\b/i

/** What a typed line says: the crop (by any of its names), the first figure as quintals (a tonne is 10, a kg is 0.01; bags are asked), and whether
 * it speaks of a debt. Nothing is guessed: a missing crop or figure comes back null and the form is opened. */
export function readSale(text: string): { crop: string | null; qty: number | null; owes: boolean } {
  const s = asciiDigits(text).toLowerCase()
  let crop: string | null = null
  for (const k of Object.keys(CROP_EN)) {
    const names = [...LANGS.map((l) => cropName(k, l)), CROP_EN[k], ...(ALSO[k] ?? [])].filter(Boolean).map((x) => x.toLowerCase())
    if (names.some((n) => s.includes(n))) { crop = k; break }
  }
  const m = QTY_AT.exec(s) ?? /(-\s*)?(\d[\d,]*(?:\.\d+)?)/.exec(s)
  const n = m && !m[1] ? Number(m[2].replace(/,/g, '')) : NaN
  // bags without a weight, or a minus sign, are not read as a quantity: the form asks instead of guessing
  const unit = KG.test(s) ? 0.01 : TONNE.test(s) ? 10 : BAG.test(s) ? NaN : 1
  const qty = Number.isFinite(n) && n > 0 && Number.isFinite(unit) ? Math.round(n * unit * 100) / 100 : null
  return { crop, qty, owes: OWES.test(s) && !NO_DUES.test(s) }
}

type Draft = { transcript: string; english?: string; draft_lot: any; draft_dues: any; unconfirmed: string[] }

export function FarmerStart({ voice, act, created, review, toForm }: { voice: boolean; act: (p: Promise<any>) => Promise<any>; created: (c: Case) => void; review: (c: Case) => void; toForm: (d: Draft | null) => void }) {
  const { lang, tr } = useFT()
  const rec = useRecorder()
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [d, setD] = useState<Draft | null>(null)
  const [miss, setMiss] = useState(false)
  const [asked, setAsked] = useState<number | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const p = profile.get()
  const base = () => ({ crop: 'maize', quantity_qtl: '' as any, home_mandi: p?.mandi || 'Davangere', village_cluster: p?.village || 'Mayakonda', ready_date: null, reserve_price_per_qtl: null, moisture_pct: null, trader_quote_per_qtl: null })

  /** a draft Bele is sure of is read back; anything else goes to the form with what was understood */
  const take = (x: Draft, sure: boolean) => {
    setMiss(false); setAsked(null); setNote(null)
    if (sure && CROP_EN[x.draft_lot.crop] && Number(x.draft_lot.quantity_qtl) > 0 && !x.draft_dues) setD(x)
    else toForm(x)
  }
  const typed = (line: string = text) => {
    const r = readSale(line)
    if (!r.crop || !r.qty) { if (!r.crop && !r.qty) { setMiss(true); return } toForm({ transcript: line.trim(), draft_lot: { ...base(), crop: r.crop || 'maize', quantity_qtl: r.qty ?? '' }, draft_dues: null, unconfirmed: [r.crop ? 'quantity' : 'crop'] }); return }
    take({ transcript: line.trim(), draft_lot: { ...base(), crop: r.crop, quantity_qtl: r.qty }, draft_dues: null, unconfirmed: [] }, !r.owes)
  }
  /** a sale heard on a live call: the server's checked draft, or (no model) the same typed-line reader over his words */
  const called = (r: any) => {
    if (r?.draft_lot) { take({ ...r, draft_lot: { ...base(), ...r.draft_lot }, unconfirmed: r.unconfirmed || [] }, (r.unconfirmed || []).length === 0); return }
    typed(String(r?.transcript || ''))
  }
  const spoken = async () => {
    const blob = await rec.stop()
    if (!blob) return
    setBusy(true)
    const r = await act(api.listingVoice(blob, p?.mandi || 'Davangere', wire(lang)))
    setBusy(false)
    if (!r?.draft_lot) { setMiss(true); return }
    take({ ...r, unconfirmed: r.unconfirmed || [] }, (r.unconfirmed || []).length === 0)
  }
  const yes = async () => {
    if (!d) return
    const q = Number(d.draft_lot.quantity_qtl)
    if (q > HARD_MAX) { setNote(tr('qty_too_big', { max: HARD_MAX.toLocaleString('en-IN') })); return }
    if (q < HARD_MIN) { setNote(tr('qty_too_small')); return }
    if ((q > USUAL_MAX || q < USUAL_MIN) && asked !== q) { setAsked(q); setNote(q > USUAL_MAX ? tr('qty_ask_big', { n: Math.ceil(q / TRUCK_QTL), qty: q.toLocaleString('en-IN') }) : tr('qty_ask_small', { qty: q })); return }
    setBusy(true)
    const lot = { ...d.draft_lot, quantity_qtl: q }
    const r = await act(api.create({ lot, dues: null, utterance: d.transcript, ...(wire(lang) ? { lang } : {}) }))
    // a debt Bele already holds for him (an advance or a lender's claim written down at the Cafe) is put on the lot
    // by the server. The line he said yes to here told him he owes nothing, so that yes cannot be spent on it: he is
    // taken to the sale, where Bele reads the debt to him and waits for his own yes or no
    if (r?.case_id && (r.dues || (r.pending?.gates ?? []).some((g: string) => g !== 'share_lot'))) { setBusy(false); review(r); return }
    // his Yes here is the yes to "ask buyers": the read-back named the crop, the quantity and that he owes nothing
    const v: Case | null = r?.case_id ? (await act(api.reply(r.case_id, { intent: 'yes' }))) ?? r : null
    setBusy(false)
    if (v?.case_id) created(v)
  }

  if (d) return (
    <section className="start-card readback" aria-live="polite">
      <p className="start-heard" lang={lang}>{tr('hs_readback', { qty: Number(d.draft_lot.quantity_qtl).toLocaleString('en-IN'), crop: cropName(d.draft_lot.crop, lang) })}</p>
      {note && <p className="hint" role="alert" lang={lang}>{note}</p>}
      <button className="big yes" disabled={busy} onClick={yes}><Check /><L k="hs_yes" /></button>
      <div className="start-row">
        <button className="ghost" disabled={busy} onClick={() => toForm(d)}><L k="hs_change" /></button>
        <button className="ghost" disabled={busy} onClick={() => toForm({ ...d, draft_dues: { trader_id: 'T01', trader_name: '', principal_rupees: '', rate_pa: null, days_outstanding: null } })}><L k="hs_owe" /></button>
      </div>
    </section>
  )
  // One card, half the old height: the call is the one big button; typing and the voice note share one field (the
  // mic sits inside it, as in any chat app); the form is a quiet link. Recording swaps the field for a "listening" bar.
  return (
    <section className="start-card compact">
      <b className="start-title"><L k="hs_title" /></b>
      <Suspense fallback={null}><CallBele onDraft={called} /></Suspense>
      <form className="type-row" onSubmit={(e) => { e.preventDefault(); if (text.trim()) typed() }}>
        {rec.on || busy
          ? <span className="type-live" role="status" lang={lang}><span className="vcall-dot" aria-hidden="true" />{busy ? tr('listening') : tr('tap_to_send')}</span>
          : <input lang={lang} value={text} maxLength={160} enterKeyHint="go" aria-label={tr(voice ? 'hs_or_type' : 'hs_type')} placeholder={tr('hs_example')} onChange={(e) => { setText(e.target.value); setMiss(false) }} />}
        {voice && !text.trim() && <button type="button" className={'type-mic' + (rec.on ? ' live' : '')} disabled={busy} onClick={rec.on ? spoken : rec.start} aria-label={rec.on ? tr('aria_mic_stop') : tr('aria_mic_record')}>
          {rec.on ? <Stop size={20} /> : <Mic size={20} />}
        </button>}
        {(!voice || text.trim()) && <button className="type-send" disabled={busy || !text.trim()} aria-label={tr('hs_go')}><Send size={20} /></button>}
      </form>
      {rec.error && <p className="hint"><L k="hs_no_mic" /></p>}
      {miss && <p className="hint" role="alert" lang={lang}>{tr('hs_miss', { example: tr('hs_example') })}</p>}
      <button className="link" disabled={busy} onClick={() => toForm(null)}><L k="fill_form" /></button>
    </section>
  )
}

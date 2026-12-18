// The deal lock on the buyer's screen (docs/levels/DEAL_CONTRACT.md, section 19 of the discussion context).
//   * DealLot: one lot near him. Ask for a field visit, wait for the farmer, mark the crop seen, then a binding bid
//     whose earnest deposit is stated before he confirms, then the deposit through the payment sheet.
//   * PaySheet: one sheet for the deposit and for every load. The sale's own virtual account, the exact amount (no
//     amount field: no part payment, no balance later), the methods the server allows for that amount with their
//     limits and reasons, then the UTR and the ledger line.
//   * MyDeals: GET /api/deal/buyer. Bid and deposit state, loads and what is due next, walk away with the cost first,
//     the shared ledger.
// Every control calls the server; a refusal is shown in the server's own words.
import { useId, useCallback, useEffect, useState } from 'react'
import { asciiDigits } from './i18n/words'
import { CROP_EN, type NearbyLot, type VirtualAccount } from './api'
import { cropName } from './i18n'
import { place } from './i18n/places'
import { day, RTABLES, tr, type RKey, type RLang } from './i18n/roles'
import { decimal, validDays, paise as rsPaise, errText, Refusal, spanOf, Steps, usePoll } from './RoleBits'
import { useOnce } from './RoleKit'
import { useProto } from './SaleTracker'
import { roles, type Proposal, type DealMethod, type DealPaid, type DealQuote, type DealRow } from './apiRoles'
import { Check, Truck } from './icons'

const crop = (lang: RLang, c: string) => (lang === 'en' ? CROP_EN[c] ?? c : cropName(c, lang))
/** The deposit rule comes from the server as an English sentence ("5% of the bid value (price x quantity), at least
 * Rs 1,000; ..."). On a screen in another language its two figures are worded from the table. */
const ruleIn = (lang: RLang, rule: string) => {
  if (lang === 'en') return rule
  const pct = /(\d+(?:\.\d+)?)\s*%/.exec(rule || '')?.[1], min = /Rs\.?\s*([\d,]+)/.exec(rule || '')?.[1]
  return pct && min ? tr(lang, 'dl_rule_short', { pct, min: '₹' + min }) : pct ? pct + '%' : ''
}
// ---- what the server words in English, worded from the screen's table in another language (English keeps the
// server's own sentence, which carries the citation)
const has = (k: string): k is RKey => k in RTABLES.en
const methodName = (lang: RLang, m: DealMethod) => (lang !== 'en' && has('pm_' + m.method) ? tr(lang, ('pm_' + m.method) as RKey) : m.label)
const methodNote = (lang: RLang, m: DealMethod) => {
  const k = 'pn_' + m.limit_code, a = m.limit_paise ?? []
  if (lang === 'en' || !m.limit_code || !has(k)) return m.limit_note
  return m.limit_code === 'cash' ? tr(lang, k, { ban: rsPaise(a[0]), amt: rsPaise(a[1]) }) : tr(lang, k, { amt: rsPaise(a[0] ?? 0) })
}
const methodReason = (lang: RLang, m: DealMethod) => {
  const k = 'pr_' + m.reason_code
  return lang === 'en' || !m.reason_code || !has(k) ? m.reason ?? '' : tr(lang, k, { amt: rsPaise(m.reason_paise ?? 0) })
}
const WHO: Record<string, RKey> = { you: 'who_you', buyer: 'who_buyer', 'deposit held in the sale account': 'who_earnest', 'the sale account': 'who_va', 'the farmer': 'who_farmer' }
/** a ledger line's party: "you", "the sale account", "paid out to ..." */
const who = (lang: RLang, x: string) => (lang === 'en' ? x : WHO[x] ? tr(lang, WHO[x]) : /^paid out to /.test(x) ? tr(lang, 'who_payout') : x)
/** the reason a deposit came back, as the server writes it (levels/deal/ledger.py back and back_all) */
const WHY = ['farmer_cancelled', 'standby_done', 'asked_again', 'not_chosen', 'delivered', 'replaced', 'stopped']
/** a ledger line's note off English: its reason, its reference and its load number */
const lineNote = (lang: RLang, note: string | null | undefined) => {
  if (lang === 'en' || !note) return note ?? ''
  const ref = /\bref (\S+?)(?:,|$)/.exec(note)?.[1], load = /\bload (\d+)/.exec(note)?.[1]
  const why = WHY.find((w) => note.startsWith(w.replace(/_/g, ' ')))
  return [why ? tr(lang, ('why_' + why) as RKey) : '', ref ? tr(lang, 'note_ref', { ref }) : '', load ? tr(lang, 'note_load', { n: load }) : ''].filter(Boolean).join(', ')
}
const bankName = (lang: RLang, b: unknown) => (lang === 'en' ? String(b ?? '').replace(/\s*\((simulated|test)\)/i, '') : tr(lang, 'bank_partner'))
const area = (lang: RLang, a: string) => { const m = /^near (.+)$/.exec(a || ''); return m ? tr(lang, 'near', { mandi: m[1] }) : a }
const n = (x: number) => Number(x).toLocaleString('en-IN')

// The deposit before he confirms comes from GET /api/deal/quote, the same earnest function the bid uses, so the
// figure on the review step is the one the bid will ask for. If the bid's answer still differs, the pay sheet says so.

/** His deal rows by lot id, re-read every 3 seconds while his screen is on show. */
export function useDealRows(on: boolean) {
  const [rows, setRows] = useState<DealRow[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const reload = useCallback(() => { roles.dealRows().then((r) => { setRows(Array.isArray(r) ? r : []); setErr(null) }).catch((e) => setErr(e?.missing ? null : errText(e))) }, [])
  usePoll(reload, 3000, on)
  const byLot: Record<string, DealRow> = Object.fromEntries((rows ?? []).map((r) => [r.lot_id, r]))
  return { rows, byLot, err, reload }
}
export type DealRows = ReturnType<typeof useDealRows>

const VTAG: Record<string, RKey> = { requested: 'tag_visit_requested', allowed: 'tag_visit_allowed', refused: 'tag_visit_refused', done: 'tag_visit_done' }
/** the small tag on a nearby lot: where his field visit stands */
export const VisitTag = ({ lang, row }: { lang: RLang; row?: DealRow }) => (row?.visit ? <span className={'tag s-visit-' + row.visit.status}>{tr(lang, VTAG[row.visit.status])}</span> : null)

// ---------------------------------------------------------------- one lot: visit, binding bid, deposit

type BidLot = Pick<NearbyLot, 'lot_id' | 'state' | 'quantity_qtl'>
export function DealLot({ lang, lot, proposed, row, mandis, home, reload }: { lang: RLang; lot: BidLot; proposed?: Proposal; row?: DealRow; mandis: string[]; home?: string; reload: () => void }) {
  const [busy, once] = useOnce()
  const [err, setErr] = useState<string | null>(null)
  const [pay, setPay] = useState<Payable | null>(null)
  const [change, setChange] = useState(false)
  const open = lot.state === 'open_for_bids'
  const v = row?.visit
  const call = (f: () => Promise<any>) => once(async () => { setErr(null); try { await f(); reload() } catch (e) { setErr(errText(e)) } })
  return (
    <div className="deal-lot">
      {!v && <>
        <p className="muted">{tr(lang, 'dl_visit_why')}</p>
        <button className="btn r-main" disabled={busy} onClick={() => call(() => roles.askVisit(lot.lot_id))}>{tr(lang, 'dl_visit_ask')}</button>
      </>}
      {v?.status === 'requested' && <p className="note quiet">{tr(lang, 'dl_visit_requested')}</p>}
      {v?.status === 'refused' && <p className="stopped">{tr(lang, 'dl_visit_refused')}</p>}
      {v?.status === 'allowed' && <>
        <p className="note">{tr(lang, 'dl_visit_allowed', { village: v.village_cluster ?? '' })}</p>
        <button className="btn r-main" disabled={busy} onClick={() => call(() => roles.visitDone(lot.lot_id))}><Check size={18} />{tr(lang, 'dl_visit_seen')}</button>
      </>}
      {v?.status === 'done' && <>
        <p className="r-ok">{tr(lang, 'dl_visit_done', { village: v.village_cluster ?? '' })}</p>
        {row?.bid && <BidState lang={lang} row={row} openPay={setPay} />}
        {open && (!row?.bid || change) && <BidForm key={proposed ? [proposed.price_per_qtl, proposed.quantity_qtl].join('/') : lot.lot_id} proposed={proposed} lang={lang} lot={lot} mandis={mandis} home={home} placed={(p) => { setChange(false); reload(); setPay(p) }} />}
        {open && row?.bid && !change && row.bid.status !== 'deposit_due' && <button className="ghost" onClick={() => setChange(true)}>{tr(lang, 'bid_replace')}</button>}
        {!open && !row?.bid && <p className="muted">{tr(lang, 'nb_coming_note')}</p>}
      </>}
      <Refusal msg={err} />
      {pay && <PaySheet lang={lang} p={pay} close={() => { setPay(null); reload() }} />}
    </div>
  )
}

function BidState({ lang, row, openPay }: { lang: RLang; row: DealRow; openPay: (p: Payable) => void }) {
  const b = row.bid!, d = row.deposit
  return (
    <ul className="r-facts">
      <li><span>{tr(lang, 'md_bid', { p: '₹' + n(b.price_per_qtl), q: b.quantity_qtl })}</span><b>{tr(lang, ('bs_' + b.status) as RKey)}</b></li>
      {d && <li><span>{tr(lang, 'md_dep', { amt: rsPaise(d.amount_paise) })}</span><b>{tr(lang, ('ds_' + d.state) as RKey)}</b></li>}
      {d?.state === 'due' && <li className="r-act"><button className="btn r-main" onClick={() => openPay({ what: 'deposit', reference: d.reference, amount_paise: d.amount_paise, account: row.virtual_account })}>{tr(lang, 'pay_head_deposit')}</button></li>}
    </ul>
  )
}

/** The binding bid: price, quantity, delivery mandi and the truck; pay-in days folded away. Review states that it is
 * binding and what the deposit is; only then does Confirm send it. */
function BidForm({ lang, lot, proposed, mandis, home, placed }: { lang: RLang; lot: BidLot; proposed?: Proposal; mandis: string[]; home?: string; placed: (p: Payable | null) => void }) {
  const [busy, once] = useOnce()
  const truckGroup = useId()
  const [f, setF] = useState({
    price: String(proposed?.price_per_qtl ?? ''), qty: String(proposed?.quantity_qtl ?? lot.quantity_qtl),
    mandi: home && mandis.includes(home) ? home : mandis[0] ?? '',
    days: String(proposed?.payment_delay_days ?? 2), own: proposed?.pickup_by_buyer ?? null,
  })
  const [review, setReview] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const price = decimal(f.price), qty = decimal(f.qty, 3), days = Number(f.days)
  const ok = price > 0 && qty > 0 && qty <= lot.quantity_qtl && f.mandi && f.own !== null && validDays(f.days)
  const dec = (s: string) => asciiDigits(s).replace(',', '.')
  const [quote, setQuote] = useState<DealQuote | null>(null)
  const est = quote?.deposit_paise ?? 0
  const toReview = () => once(async () => {
    setErr(null); setQuote(null); setReview(true)
    try { setQuote(await roles.quote(lot.lot_id, price, qty, f.mandi)) } catch (e) { setErr(errText(e)) }
  })
  const confirm = () => once(async () => {
    setErr(null)
    try {
      const r = await roles.dealBid(lot.lot_id, { mandi: f.mandi, price_per_qtl: price, quantity_qtl: qty, payment_delay_days: days, pickup_by_buyer: !!f.own })
      const d = r.deposit
      if (d && d.amount_paise > 0) placed({ what: 'deposit', reference: d.reference, amount_paise: d.amount_paise, account: d.virtual_account, estimate: est })
      else { setReview(false); placed(null) }
    } catch (e) { setErr(errText(e)) }
  })
  const truck = (own: boolean, k: RKey, line: RKey) => (
    <label className={'truck-opt' + (f.own === own ? ' on' : '')}>
      <input type="radio" name={truckGroup} checked={f.own === own} onChange={() => setF({ ...f, own })} />
      <span><b>{tr(lang, k)}</b><span className="muted">{tr(lang, line)}</span></span>
    </label>
  )
  if (review) return (
    <div className="r-confirm deal-review" role="alertdialog" aria-label={tr(lang, 'dl_bid_head')}>
      <b>{tr(lang, 'dl_bid_head')}</b>
      <ul className="r-facts">
        <li><span>{tr(lang, 'f_price')}</span><b>₹{n(price)}</b></li>
        <li><span>{tr(lang, 'dl_qty')}</span><b>{n(qty)}</b></li>
        <li><span>{tr(lang, 'f_mandi')}</span><b>{place(lang, f.mandi)}</b></li>
        <li><span>{tr(lang, 'f_days')}</span><b>{days}</b></li>
        <li><span>{tr(lang, 'truck_q')}</span><b>{tr(lang, f.own ? 'truck_own' : 'truck_bele')}</b></li>
      </ul>
      <p>{tr(lang, 'dl_binding')}</p>
      {quote ? <p><b>{tr(lang, 'dl_deposit_will', { amt: rsPaise(quote.deposit_paise), total: rsPaise(quote.loads.reduce((sum, load) => sum + load.amount_paise, 0)), rule: ruleIn(lang, quote.rule) })}</b></p>
        : !err && <p className="muted" role="status">{tr(lang, 'dl_quoting')}</p>}
      {quote && quote.loads.length > 1 && <p>{tr(lang, 'dl_loads_quote', { k: quote.loads.length, list: quote.loads.map((l) => `${n(l.quantity_qtl)} q ${rsPaise(l.amount_paise)}`).join(', ') })}</p>}
      <p className="muted">{tr(lang, 'dl_deposit_walk')}</p>
      <Refusal msg={err} />
      <div className="r-row">
        <button className="btn r-main" disabled={busy || !quote} onClick={confirm}><Check size={18} />{tr(lang, 'dl_confirm')}</button>
        <button className="ghost" disabled={busy} onClick={() => setReview(false)}>{tr(lang, 'dl_edit')}</button>
      </div>
    </div>
  )
  return (
    <div className="deal-bid">
      <b>{tr(lang, 'dl_bid_head')}</b>
      <div className="bid-form">
        <label>{tr(lang, 'f_price')}<input inputMode="decimal" value={f.price} onChange={(e) => setF({ ...f, price: dec(e.target.value) })} /></label>
        <label>{tr(lang, 'dl_qty')}<input inputMode="decimal" value={f.qty} onChange={(e) => setF({ ...f, qty: dec(e.target.value) })} /></label>
        <label className="wide">{tr(lang, 'f_mandi')}
          <select value={f.mandi} onChange={(e) => setF({ ...f, mandi: e.target.value })}>{mandis.map((m) => <option key={m} value={m}>{place(lang, m)}</option>)}</select>
        </label>
      </div>
      <fieldset className="truck-choice">
        <legend><Truck size={16} /> {tr(lang, 'truck_q')}</legend>
        {truck(false, 'truck_bele', 'truck_bele_line')}
        {truck(true, 'truck_own', 'truck_own_line')}
      </fieldset>
      <details className="terms"><summary>{tr(lang, 'dl_more')}</summary>
        <div className="bid-form one"><label>{tr(lang, 'f_days')}<input inputMode="numeric" value={f.days} onChange={(e) => setF({ ...f, days: asciiDigits(e.target.value) })} /></label></div>
      </details>
      <p className="muted">{tr(lang, 'dl_tap_only')}</p>
      {!validDays(f.days) && <p className="hint">{tr(lang, 'f_days')} (0-60)</p>}
      {((f.price && !(price > 0)) || !(qty > 0)) && <p className="hint">{tr(lang, 'err_check_input')}</p>}
      <button className="btn r-main" disabled={!ok || busy} onClick={toReview}>{tr(lang, 'dl_review')}</button>
      {/* the button stays grey until the truck is chosen: say so (the question's own words, no new string) */}
      {price > 0 && qty > 0 && f.own === null && <p className="hint" role="status">{tr(lang, 'truck_q')}</p>}
      {qty > lot.quantity_qtl && <p className="hint" role="status">{tr(lang, 'dl_qty_max', { q: n(lot.quantity_qtl) })}</p>}
    </div>
  )
}

// ---------------------------------------------------------------- the payment sheet

export type Payable = { what: 'deposit' | 'load'; reference: string; amount_paise: number; account: VirtualAccount; n?: number; of?: number; estimate?: number }

export function PaySheet({ lang, p, close }: { lang: RLang; p: Payable; close: () => void }) {
  const [ms, setMs] = useState<DealMethod[] | null>(null)
  const [pick, setPick] = useState<string | null>(null)
  const [busy, once] = useOnce()
  const [err, setErr] = useState<string | null>(null)
  const [done, setDone] = useState<DealPaid | null>(null)
  const [line, setLine] = useState<DealRow['ledger'][number] | null>(null)
  useEffect(() => { roles.methods(p.reference).then((x) => setMs(x.methods)).catch((e) => setErr(errText(e))) }, [p.reference])
  const go = () => once(async () => {
    if (!pick) return
    setErr(null)
    try {
      const r = await roles.pay({ reference: p.reference, method: pick, amount_paise: p.amount_paise })
      setDone(r)
      const rows = await roles.dealRows().catch(() => [] as DealRow[])
      setLine(rows.flatMap((x) => x.ledger).find((l) => (l.note ?? '').includes(p.reference)) ?? null)
    } catch (e) { setErr(errText(e)) }
  })
  const a = p.account
  return (
    <div className="sheet-back" onClick={close}>
      <section className="sheet pay-sheet" role="dialog" aria-modal="true" aria-label={tr(lang, p.what === 'deposit' ? 'pay_head_deposit' : 'pay_head_load', { n: p.n ?? 1, of: p.of ?? 1 })} onClick={(e) => e.stopPropagation()}>
        <div className="sheet-h"><b>{tr(lang, p.what === 'deposit' ? 'pay_head_deposit' : 'pay_head_load', { n: p.n ?? 1, of: p.of ?? 1 })}</b><button className="ghost" onClick={close}>{tr(lang, 'pay_close')}</button></div>
        <div className="pay-amt"><span className="muted">{tr(lang, 'pay_amount')}</span><b>{rsPaise(p.amount_paise)}</b><small>{tr(lang, 'pay_full_only')}</small></div>
        {p.estimate != null && p.estimate !== p.amount_paise && <p className="note">{tr(lang, 'dl_server_deposit', { amt: rsPaise(p.amount_paise) })}</p>}
        <div className="pay-va">
          <b>{tr(lang, 'pay_to')}</b>
          <ul className="r-facts">
            <li><span>{tr(lang, 'pay_acno')}</span><b className="mono">{a.account_no}</b></li>
            <li><span>{tr(lang, 'pay_ifsc')}</span><b className="mono">{a.ifsc}</b></li>
            <li><span>{tr(lang, 'pay_benef')}</span><b>{a.beneficiary}</b></li>
            <li><span>{tr(lang, 'pay_bankname')}</span><b>{bankName(lang, a.bank)}</b></li>
          </ul>
        </div>
        {done ? (
          <div className="pay-done" role="status">
            <p className="r-ok"><Check size={18} /> {tr(lang, 'pay_done', { amt: rsPaise(p.amount_paise), utr: done.utr })}</p>
            <p>{tr(lang, done.what === 'deposit' ? 'pay_done_deposit' : 'pay_done_load')}</p>
            {line && <div className="ledger-line"><b>{tr(lang, ('lg_' + line.what) as RKey)}</b><span>{rsPaise(line.amount_paise)} · {who(lang, line.from)} → {who(lang, line.to)}</span><small className="muted">{lineNote(lang, line.note)}</small></div>}
            <button className="btn r-main" onClick={close}>{tr(lang, 'pay_close')}</button>
          </div>
        ) : <>
          <fieldset className="pay-methods">
            <legend>{tr(lang, 'pay_method')}</legend>
            {!ms && !err && <p className="muted">{tr(lang, 'loading')}</p>}
            {(ms ?? []).map((m) => (
              <label key={m.method} className={'pay-m' + (pick === m.method ? ' on' : '') + (m.available ? '' : ' off')}>
                <input type="radio" name="pay-method" disabled={!m.available} checked={pick === m.method} onChange={() => setPick(m.method)} />
                <span><b>{methodName(lang, m)}</b>{!m.available && <span className="pay-off">{tr(lang, 'pay_not_avail')}: {methodReason(lang, m)}</span>}<small className="muted">{methodNote(lang, m)}</small></span>
              </label>
            ))}
          </fieldset>
          <Refusal msg={err} />
          {!pick && ms && <p className="muted">{tr(lang, 'pay_pick')}</p>}
          <button className="btn r-main" disabled={busy || !pick} onClick={go}>{tr(lang, 'pay_go', { amt: rsPaise(p.amount_paise) })}</button>
        </>}
      </section>
    </div>
  )
}

// ---------------------------------------------------------------- my deals

export function MyDeals({ lang, d }: { lang: RLang; d: DealRows }) {
  const [pay, setPay] = useState<Payable | null>(null)
  return (
    <div className="role-block">
      <h3>{tr(lang, 'md_head')}</h3>
      <Refusal msg={d.err} />
      {d.rows === null ? <p className="muted">{tr(lang, 'loading')}</p> : d.rows.length === 0 ? <p className="muted">{tr(lang, 'md_none')}</p>
        : d.rows.map((r) => <DealCard key={r.lot_id} lang={lang} r={r} openPay={setPay} reload={d.reload} />)}
      {pay && <PaySheet lang={lang} p={pay} close={() => { setPay(null); d.reload() }} />}
    </div>
  )
}

function DealCard({ lang, r, openPay, reload }: { lang: RLang; r: DealRow; openPay: (p: Payable) => void; reload: () => void }) {
  const [busy, once] = useOnce()
  const [asking, setAsking] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [walked, setWalked] = useState<number | null>(null)
  const nx = r.next
  const load = nx?.what === 'pay_load' ? r.loads.find((x) => x.reference === nx.reference) : undefined
  // where the deal is, as six steps; a bid that lost or was walked away from has no strip
  const proto = useProto()
  const st = r.bid?.status
  const delivered = r.loads.length > 0 && r.loads.every((x) => x.state === 'delivered')
  const moving = r.loads.some((x) => x.state === 'truck_booked' || x.state === 'picked_up' || x.state === 'paid') && !delivered
  const step = st === 'released' || st === 'forfeited' || st === 'standby' ? null
    : delivered ? 6 : st === 'won' ? (nx?.what === 'pay_load' ? 3 : 4) : st === 'in_round' ? 2 : r.visit?.status === 'done' ? 1 : 0
  const sample = !!(r as any).farmer_simulated && !!proto?.stand_in
  const closes = r.round_closes_at
  const late = st === 'in_round' && !!closes && Date.now() - Date.parse(closes) > 45000
  const walk = () => once(async () => {
    setErr(null)
    try { const w = await roles.walk(r.lot_id); setWalked(w.forfeited_paise); setAsking(false); reload() } catch (e) { setErr(errText(e)) }
  })
  return (
    <div className="lot deal-card">
      <div className="lot-h"><b>{tr(lang, 'qtl_crop', { qtl: r.quantity_qtl, crop: crop(lang, r.crop) })}</b><span className="muted">{area(lang, r.area)}</span></div>
      {r.visit && <div className="won-line"><VisitTag lang={lang} row={r} />{r.visit.village_cluster && <span>{tr(lang, r.bid?.status === 'won' ? 'w_village' : 'w_village_visit', { village: r.visit.village_cluster })}</span>}</div>}
      {step !== null && <Steps label={tr(lang, 'dt_label')} now={step} names={(['dt_visit', 'dt_bid', 'dt_chosen', 'dt_pay', 'dt_truck', 'dt_delivered'] as RKey[]).map((k) => tr(lang, k))} />}
      <ul className="r-facts">
        {r.bid && <li><span>{tr(lang, 'md_bid', { p: '₹' + n(r.bid.price_per_qtl), q: r.bid.quantity_qtl })}</span><b>{tr(lang, ('bs_' + r.bid.status) as RKey)}{(r as any).farmer_simulated && <span className="snap-tag sample-tag">{tr(lang, 'sample_farmer')}</span>}</b></li>}
        {r.deposit && <li><span>{tr(lang, 'md_dep', { amt: rsPaise(r.deposit.amount_paise) })}</span><b>{tr(lang, ('ds_' + r.deposit.state) as RKey)}</b></li>}
        {r.loads.map((x) => <li key={x.n}><span>{tr(lang, 'md_load', { n: x.n, of: x.of, q: x.quantity_qtl, amt: rsPaise(x.amount_paise) })}</span><b>{tr(lang, ('ls_' + x.state) as RKey)}</b></li>)}
      </ul>
      <div className="deal-next">
        {nx?.what === 'pay_deposit' && nx.amount_paise != null && <><b>{tr(lang, 'md_next_deposit', { amt: rsPaise(nx.amount_paise) })}</b>
          <button className="btn r-main" onClick={() => openPay({ what: 'deposit', reference: nx.reference!, amount_paise: nx.amount_paise!, account: r.virtual_account })}>{tr(lang, 'md_pay')}</button></>}
        {nx?.what === 'pay_load' && nx.amount_paise != null && <><b>{tr(lang, 'md_next_load', { amt: rsPaise(nx.amount_paise), when: nx.due_at ? `${day(lang, nx.due_at)} ${nx.due_at.slice(11, 16)}` : '' })}</b>
          <button className="btn r-main" onClick={() => openPay({ what: 'load', reference: nx.reference!, amount_paise: nx.amount_paise!, account: r.virtual_account, n: load?.n, of: load?.of })}>{tr(lang, 'md_pay')}</button></>}
        {(!nx || nx.what === 'wait') && <span className="muted" role="status">{
          late ? tr(lang, 'md_wait_long')
            : st === 'in_round' && closes ? (sample ? tr(lang, 'md_wait_round', { time: closes.slice(11, 16), t: spanOf(lang, 30) }) : `${tr(lang, 'md_next_wait')} ${tr(lang, 'l_close', { time: closes.slice(11, 16) })}`)
            : delivered && r.deposit?.state === 'released' ? tr(lang, 'md_done')
            : moving && proto?.pickup_seconds ? tr(lang, 'md_wait_truck', { t: spanOf(lang, proto.pickup_seconds + 30) })
            : tr(lang, 'md_next_wait')}</span>}
      </div>
      <p className="muted small">{tr(lang, 'md_account', { ac: r.virtual_account.account_no, ifsc: r.virtual_account.ifsc })}</p>
      {walked != null && <p className="note">{tr(lang, 'md_walked', { amt: rsPaise(walked) })}</p>}
      {r.can_walk && !asking && <button className="ghost danger r-left" onClick={() => setAsking(true)}>{tr(lang, 'md_walk')}</button>}
      {r.can_walk && asking && (
        <div className="r-confirm" role="alertdialog" aria-label={tr(lang, 'md_walk')}>
          <b>{tr(lang, 'md_walk_cost', { amt: rsPaise(r.walk_costs_paise) })}</b>
          <div className="r-row">
            <button className="btn danger-btn" disabled={busy} onClick={walk}>{tr(lang, 'md_walk_yes', { amt: rsPaise(r.walk_costs_paise) })}</button>
            <button className="ghost" disabled={busy} onClick={() => setAsking(false)}>{tr(lang, 'md_walk_no')}</button>
          </div>
        </div>
      )}
      <Refusal msg={err} />
      <details className="terms">
        <summary>{tr(lang, 'md_ledger')} ({r.ledger.length})</summary>
        {r.ledger.length === 0 ? <p className="muted">{tr(lang, 'md_ledger_none')}</p> : (
          <ul className="deal-ledger">
            {r.ledger.map((x, i) => (
              <li key={i}>
                <span className="dlg-what"><b>{tr(lang, ('lg_' + x.what) as RKey)}</b><b>{rsPaise(x.amount_paise)}</b></span>
                <span>{who(lang, x.from)} → {who(lang, x.to)}</span>
                <small className="muted">{day(lang, x.at)} {x.at.slice(11, 16)}{lineNote(lang, x.note) ? ` · ${lineNote(lang, x.note)}` : ''}</small>
              </li>
            ))}
          </ul>
        )}
      </details>
    </div>
  )
}

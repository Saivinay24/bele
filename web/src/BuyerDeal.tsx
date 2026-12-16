// The deal lock on the buyer's screen (docs/levels/DEAL_CONTRACT.md, section 19 of the discussion context).
//   * DealLot: one lot near him. Ask for a field visit, wait for the farmer, mark the crop seen, then a binding bid
//     whose earnest deposit is stated before he confirms, then the deposit through the payment sheet.
//   * PaySheet: one sheet for the deposit and for every load. The sale's own virtual account, the exact amount (no
//     amount field: no part payment, no balance later), the methods the server allows for that amount with their
//     limits and reasons, then the UTR and the ledger line.
//   * MyDeals: GET /api/deal/buyer. Bid and deposit state, loads and what is due next, walk away with the cost first,
//     the shared ledger.
// Every control calls the server; a refusal is shown in the server's own words.
import { useCallback, useEffect, useState } from 'react'
import { CROP_EN, rsPaise, type NearbyLot, type VirtualAccount } from './api'
import { cropName } from './i18n'
import { day, tr, type RKey, type RLang } from './i18n/roles'
import { errText, Refusal, usePoll } from './RoleBits'
import { useOnce } from './RoleKit'
import { roles, type DealMethod, type DealPaid, type DealQuote, type DealRow } from './apiRoles'
import { Check, Truck } from './icons'

const crop = (lang: RLang, c: string) => (lang === 'kn' ? cropName(c, 'kn') : CROP_EN[c] ?? c)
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

export function DealLot({ lang, lot, row, mandis, home, reload }: { lang: RLang; lot: NearbyLot; row?: DealRow; mandis: string[]; home?: string; reload: () => void }) {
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
        {open && (!row?.bid || change) && <BidForm lang={lang} lot={lot} mandis={mandis} home={home} placed={(p) => { setChange(false); reload(); setPay(p) }} />}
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
function BidForm({ lang, lot, mandis, home, placed }: { lang: RLang; lot: NearbyLot; mandis: string[]; home?: string; placed: (p: Payable | null) => void }) {
  const [busy, once] = useOnce()
  const [f, setF] = useState({ price: '', qty: String(lot.quantity_qtl), mandi: home && mandis.includes(home) ? home : mandis[0] ?? '', days: '2', own: null as boolean | null })
  const [review, setReview] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const price = Number(f.price), qty = Number(f.qty), days = Number(f.days)
  const ok = price > 0 && qty > 0 && qty <= lot.quantity_qtl && f.mandi && f.own !== null && Number.isInteger(days) && days >= 0
  const dec = (s: string) => s.replace(',', '.').replace(/[^0-9.]/g, '')
  const [quote, setQuote] = useState<DealQuote | null>(null)
  const est = quote?.deposit_paise ?? 0
  const toReview = () => once(async () => {
    setErr(null); setQuote(null); setReview(true)
    try { setQuote(await roles.quote(lot.lot_id, price, qty)) } catch (e) { setErr(errText(e)) }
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
      <input type="radio" name={'dtruck-' + lot.lot_id} checked={f.own === own} onChange={() => setF({ ...f, own })} />
      <span><b>{tr(lang, k)}</b><span className="muted">{tr(lang, line)}</span></span>
    </label>
  )
  if (review) return (
    <div className="r-confirm deal-review" role="alertdialog" aria-label={tr(lang, 'dl_bid_head')}>
      <b>{tr(lang, 'dl_bid_head')}</b>
      <ul className="r-facts">
        <li><span>{tr(lang, 'f_price')}</span><b>₹{n(price)}</b></li>
        <li><span>{tr(lang, 'dl_qty')}</span><b>{n(qty)}</b></li>
        <li><span>{tr(lang, 'f_mandi')}</span><b>{f.mandi}</b></li>
        <li><span>{tr(lang, 'truck_q')}</span><b>{tr(lang, f.own ? 'truck_own' : 'truck_bele')}</b></li>
      </ul>
      <p>{tr(lang, 'dl_binding')}</p>
      {quote ? <p><b>{tr(lang, 'dl_deposit_will', { amt: rsPaise(quote.deposit_paise), total: '₹' + n(Math.round(price * qty)), rule: quote.rule })}</b></p>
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
          <select value={f.mandi} onChange={(e) => setF({ ...f, mandi: e.target.value })}>{mandis.map((m) => <option key={m}>{m}</option>)}</select>
        </label>
      </div>
      <fieldset className="truck-choice">
        <legend><Truck size={16} /> {tr(lang, 'truck_q')}</legend>
        {truck(false, 'truck_bele', 'truck_bele_line')}
        {truck(true, 'truck_own', 'truck_own_line')}
      </fieldset>
      <details className="terms"><summary>{tr(lang, 'dl_more')}</summary>
        <div className="bid-form one"><label>{tr(lang, 'f_days')}<input inputMode="numeric" value={f.days} onChange={(e) => setF({ ...f, days: e.target.value.replace(/\D/g, '').slice(0, 2) })} /></label></div>
      </details>
      <p className="muted">{tr(lang, 'dl_tap_only')}</p>
      <button className="btn r-main" disabled={!ok || busy} onClick={toReview}>{tr(lang, 'dl_review')}</button>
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
            <li><span>{tr(lang, 'pay_bankname')}</span><b>{String(a.bank).replace(/\s*\((simulated|test)\)/i, '')}</b></li>
          </ul>
        </div>
        {done ? (
          <div className="pay-done" role="status">
            <p className="r-ok"><Check size={18} /> {tr(lang, 'pay_done', { amt: rsPaise(p.amount_paise), utr: done.utr })}</p>
            <p>{tr(lang, done.what === 'deposit' ? 'pay_done_deposit' : 'pay_done_load')}</p>
            {line && <div className="ledger-line"><b>{tr(lang, ('lg_' + line.what) as RKey)}</b><span>{rsPaise(line.amount_paise)} · {line.from} → {line.to}</span><small className="muted">{line.note}</small></div>}
            <button className="btn r-main" onClick={close}>{tr(lang, 'pay_close')}</button>
          </div>
        ) : <>
          <fieldset className="pay-methods">
            <legend>{tr(lang, 'pay_method')}</legend>
            {!ms && !err && <p className="muted">{tr(lang, 'loading')}</p>}
            {(ms ?? []).map((m) => (
              <label key={m.method} className={'pay-m' + (pick === m.method ? ' on' : '') + (m.available ? '' : ' off')}>
                <input type="radio" name="pay-method" disabled={!m.available} checked={pick === m.method} onChange={() => setPick(m.method)} />
                <span><b>{m.label}</b>{!m.available && <span className="pay-off">{tr(lang, 'pay_not_avail')}: {m.reason}</span>}<small className="muted">{m.limit_note}</small></span>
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
  const walk = () => once(async () => {
    setErr(null)
    try { const w = await roles.walk(r.lot_id); setWalked(w.forfeited_paise); setAsking(false); reload() } catch (e) { setErr(errText(e)) }
  })
  return (
    <div className="lot deal-card">
      <div className="lot-h"><b>{tr(lang, 'qtl_crop', { qtl: r.quantity_qtl, crop: crop(lang, r.crop) })}</b><span className="muted">{area(lang, r.area)}</span></div>
      {r.visit && <div className="won-line"><VisitTag lang={lang} row={r} />{r.visit.village_cluster && <span>{tr(lang, 'w_village', { village: r.visit.village_cluster })}</span>}</div>}
      <ul className="r-facts">
        {r.bid && <li><span>{tr(lang, 'md_bid', { p: '₹' + n(r.bid.price_per_qtl), q: r.bid.quantity_qtl })}</span><b>{tr(lang, ('bs_' + r.bid.status) as RKey)}</b></li>}
        {r.deposit && <li><span>{tr(lang, 'md_dep', { amt: rsPaise(r.deposit.amount_paise) })}</span><b>{tr(lang, ('ds_' + r.deposit.state) as RKey)}</b></li>}
        {r.loads.map((x) => <li key={x.n}><span>{tr(lang, 'md_load', { n: x.n, of: x.of, q: x.quantity_qtl, amt: rsPaise(x.amount_paise) })}</span><b>{tr(lang, ('ls_' + x.state) as RKey)}</b></li>)}
      </ul>
      <div className="deal-next">
        {nx?.what === 'pay_deposit' && nx.amount_paise != null && <><b>{tr(lang, 'md_next_deposit', { amt: rsPaise(nx.amount_paise) })}</b>
          <button className="btn r-main" onClick={() => openPay({ what: 'deposit', reference: nx.reference!, amount_paise: nx.amount_paise!, account: r.virtual_account })}>{tr(lang, 'md_pay')}</button></>}
        {nx?.what === 'pay_load' && nx.amount_paise != null && <><b>{tr(lang, 'md_next_load', { amt: rsPaise(nx.amount_paise), when: nx.due_at ? `${day(lang, nx.due_at)} ${nx.due_at.slice(11, 16)}` : '' })}</b>
          <button className="btn r-main" onClick={() => openPay({ what: 'load', reference: nx.reference!, amount_paise: nx.amount_paise!, account: r.virtual_account, n: load?.n, of: load?.of })}>{tr(lang, 'md_pay')}</button></>}
        {(!nx || nx.what === 'wait') && <span className="muted">{tr(lang, 'md_next_wait')}</span>}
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
                <span>{x.from} → {x.to}</span>
                <small className="muted">{day(lang, x.at)} {x.at.slice(11, 16)}{x.note ? ` · ${x.note}` : ''}</small>
              </li>
            ))}
          </ul>
        )}
      </details>
    </div>
  )
}

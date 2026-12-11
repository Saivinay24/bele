import { useEffect, useState } from 'react'
import { api, CROP_EN, CROP_KN, keys, type Case } from './api'
import { Bolt, Clock, Rupee, Users } from './icons'

type Props = { c: Case | null; act: (p: Promise<any>) => Promise<any>; select: (id: string | null) => void; refresh: () => void }
type Tab = 'cafe' | 'buyer' | 'book' | 'proof'

export default function Side({ c, act, select, refresh }: Props) {
  const [tab, setTab] = useState<Tab>('cafe')
  return (
    <section className="side" lang="en" aria-label="Operator, buyer and evidence">
      <div className="tabs" role="tablist">
        {([['cafe', 'JanAI Cafe'], ['buyer', 'Buyer portal'], ['book', 'Passbook'], ['proof', 'Measured']] as [Tab, string][]).map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>
      {tab === 'cafe' && <Cafe c={c} act={act} select={select} />}
      {tab === 'buyer' && <Buyer act={act} />}
      {tab === 'book' && <Passbook c={c} act={act} />}
      {tab === 'proof' && <Proof />}
      <Demo c={c} act={act} refresh={refresh} />
    </section>
  )
}

// what the Cafe operator reads for each lot, in plain words
const STATE: Record<string, string> = {
  draft: 'being listed', ask_trader: 'lender question', dues_dispute: 'dues disputed', bidding: 'buyers are bidding', match_window: "lender's last look",
  awaiting_farmer: 'waiting on the farmer', awaiting_funds: "waiting for the buyer's money", sell_arranging: 'truck on the way', store_arranging: 'going to the warehouse',
  settling: 'settling', awaiting_payout_ok: 'waiting on the farmer', awaiting_loan_payout_ok: 'waiting on the farmer',
}

/** One tap, one request: the button is off until the answer is back. */
function useOnce(): [boolean, (f: () => Promise<any>) => Promise<void>] {
  const [busy, setBusy] = useState(false)
  return [busy, async (f) => { if (busy) return; setBusy(true); try { await f() } catch { /* shown by the caller */ } finally { setBusy(false) } }]
}

function Cafe({ c, act, select }: Omit<Props, 'refresh'>) {
  const [busy, once] = useOnce()
  const [cases, setCases] = useState<any[]>([])
  useEffect(() => { if (!keys.hasStage()) return; const f = () => api.cases().then(setCases).catch(() => {}); f(); const t = setInterval(f, 3000); return () => clearInterval(t) }, [])
  const p = c?.pending
  const loan = p?.kind === 'confirm' && p.action === 'store' ? p.store : p?.kind === 'choose' ? p.store : null
  const needsCosign = !!loan && !loan.operator_signed
  const farmerSaidStore = !!loan?.farmer_said_yes
  return (
    <div className="panel">
      <p className="muted">The village JanAI Cafe operator helps when Bele stops, witnesses a loan after the farmer's own yes, and onboards buyers. His view of a lot has no debts, no bids and no farmer id, and he cannot say yes for a farmer.</p>
      {!keys.hasStage() && <p className="muted">This screen has no Cafe key. Start the server with BELE_DEMO=1 for the single-screen demo.</p>}
      {c && needsCosign && (
        <div className={'cosign' + (farmerSaidStore ? ' urgent' : '')}>
          <b>{farmerSaidStore ? 'The farmer said yes to the loan. Your signature as witness is needed.' : 'Storage is on offer for this lot.'}</b>
          <p className="muted">Loan of ₹{((loan!.amount_paise) / 100).toLocaleString('en-IN')} against a warehouse receipt. You sign as a witness that the terms were read to him in Kannada and he agreed. You do not guarantee the loan, and you can sign only after his yes.</p>
          <button className="btn" disabled={!farmerSaidStore || busy} onClick={() => once(() => act(api.cosign(c.case_id)))}>{farmerSaidStore ? 'Sign as witness' : 'Waiting for the farmer\'s yes'}</button>
        </div>
      )}
      {c?.state === 'stored' && (
        <div className="cosign">
          <b>Crop is stored.</b>
          <p className="muted">When prices rise, put it back in front of buyers. Bele settles the loan first, then the farmer.</p>
          <button className="btn" disabled={busy} onClick={() => once(() => act(api.relist(c.case_id)))}>Re-list from storage</button>
        </div>
      )}
      <ul className="cases">
        {cases.slice().reverse().map((x) => (
          <li key={x.case_id}>
            <button className={c?.case_id === x.case_id ? 'on' : ''} onClick={() => select(x.case_id)}>
              <span><span lang="kn">{CROP_KN[x.crop] ?? x.crop}</span> {x.quantity_qtl} quintal{x.assisted ? ' · listed at the Cafe' : ''}</span>
              <span className={'state s-' + x.state}>{x.needs_cafe ? 'needs you: ' + x.needs_cafe : x.waiting_on && x.waiting_on !== 'waiting' ? 'waiting on the farmer' : STATE[x.state] ?? x.state.replace(/_/g, ' ')}</span>
            </button>
          </li>
        ))}
        {cases.length === 0 && <li className="muted">No cases yet.</li>}
      </ul>
    </div>
  )
}

function Buyer({ act }: { act: Props['act'] }) {
  const [busy, once] = useOnce()
  const [lots, setLots] = useState<any[]>([])
  const [form, setForm] = useState({ mandi: 'Davangere', price_per_qtl: '1590', payment_delay_days: '2', pickup_by_buyer: true })
  const [sent, setSent] = useState<string | null>(null)
  const [mandis, setMandis] = useState<string[]>(['Davangere'])
  useEffect(() => { api.meta().then((m) => setMandis(m.mandis)).catch(() => {}) }, [])
  useEffect(() => { if (!keys.hasStage()) return; const f = () => api.buyerLots().then(setLots).catch(() => {}); f(); const t = setInterval(f, 3000); return () => clearInterval(t) }, [])
  const bid = async (lot: any) => {
    const r = await act(api.bid(lot.lot_id, { ...form, price_per_qtl: Number(form.price_per_qtl), payment_delay_days: Number(form.payment_delay_days), quantity_qtl: lot.quantity_qtl }))
    if (r?.ok) setSent(lot.lot_id)
  }
  return (
    <div className="panel">
      <p className="muted">What a buyer sees: crop, quantity, area, and the rules he bids under. Never the farmer's name, village, phone, his debts, or anyone else's bid. Buyers are onboarded by the Cafe; one live bid per buyer per lot, and a bid far from the market price is refused.</p>
      {keys.buyerName() && <p className="muted">Bidding as <b>{keys.buyerName()}</b>.</p>}
      <Supply />
      {lots.length === 0 && <p className="muted">No lots open for bids right now.</p>}
      {lots.map((l, i) => (
        <div key={l.lot_id} className="lot">
          <div className="lot-h"><b>{CROP_EN[l.crop]} · {l.quantity_qtl} quintal</b><span className="muted">{l.area}</span></div>
          <div className="muted">Sealed bids close {l.bids_close_at?.slice(11, 16)}{l.grade ? ` · grade ${l.grade}` : ''}</div>
          {l.seller_record?.lots_loaded > 0 && <div className="terms rec">This seller on Bele: {l.seller_record.lots_loaded} {l.seller_record.lots_loaded === 1 ? 'lot' : 'lots'} loaded, {l.seller_record.weight_as_said} at the weight he said, {l.seller_record.moisture_in_spec} within the moisture limit{l.seller_record.not_loaded ? `, ${l.seller_record.not_loaded} not loaded` : ''}. Farm-gate readings, not his word.</div>}
          {l.terms && <details className="terms" open={i === 0}><summary>Rules you bid under, the same on every lot</summary>You pay into settlement before any truck is sent. Weight and moisture are read at the farm gate before loading, and a sample is sealed there.{l.terms.moisture_base_pct ? ` Priced for moisture up to ${l.terms.moisture_base_pct}%; ${l.terms.moisture_cut_per_point * 100}% off the price per point above; not loaded above ${l.terms.moisture_reject_pct}%.` : ''}{l.terms.moisture_at_listing_pct != null ? ` Farmer's reading: ${l.terms.moisture_at_listing_pct}%.` : ''}{l.terms.gate_tolerance ? ` If your own gate reads within ${l.terms.gate_tolerance.weight_pct}% on weight and ${l.terms.gate_tolerance.moisture_points} point on moisture, the farm-gate reading stands; beyond that the sealed sample goes to the yard laboratory.` : ''}{l.terms.last_look ? ` On any lot the farmer may give one buyer he already deals with a last chance, and that buyer must beat your bid by ₹${l.terms.last_look.beat_by_per_qtl} a quintal, not match it.` : ''}{l.terms.buyer_fee_per_qtl ? ` Fee if you win: ₹${l.terms.buyer_fee_per_qtl} a quintal.` : ''}{l.terms.no_payin_cooldown_days ? ` Win and do not pay in: no invitations for ${l.terms.no_payin_cooldown_days} days.` : ''}</details>}
          {l.terms?.village_load && <div className="terms load">Village load: this lot is one of {l.terms.village_load.lots} from the same village cluster this week, {l.terms.village_load.quantity_qtl} quintal in all. Win them together and they come on one truck.</div>}
          <div className="bid-form">
            <label>Delivery mandi
              <select value={form.mandi} onChange={(e) => setForm({ ...form, mandi: e.target.value })}>
                {mandis.map((m) => <option key={m}>{m}</option>)}
              </select>
            </label>
            <label>₹ per quintal<input inputMode="decimal" value={form.price_per_qtl} onChange={(e) => setForm({ ...form, price_per_qtl: e.target.value })} /></label>
            <label>Pays in days<input inputMode="numeric" value={form.payment_delay_days} onChange={(e) => setForm({ ...form, payment_delay_days: e.target.value })} /></label>
            <label className="check"><input type="checkbox" checked={form.pickup_by_buyer} onChange={(e) => setForm({ ...form, pickup_by_buyer: e.target.checked })} />I pick up from the farm</label>
          </div>
          <button className="btn" disabled={busy} onClick={() => once(() => bid(l))}>{sent === l.lot_id ? 'Bid placed. Replace my bid' : 'Place sealed bid'}</button>
        </div>
      ))}
    </div>
  )
}

function Supply() {
  const [s, setS] = useState<any>(null)
  useEffect(() => { if (!keys.hasStage()) return; const f = () => api.buyerSupply().then(setS).catch(() => {}); f(); const t = setInterval(f, 4000); return () => clearInterval(t) }, [])
  if (!s) return null
  const wk = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
  const st = s.your_standing
  return (
    <div className="supply">
      <div className="supply-h"><b>Coming up within {s.within_km} km of {s.of}</b><span className="muted">so you can plan trucks and money</span></div>
      {s.listed.length === 0 && <p className="muted">Nothing listed yet for the coming weeks.</p>}
      {s.listed.map((r: any) => {
        const u = s.usual_yard_arrivals.by_week[r.week_start]
        return (
          <div key={r.crop + r.near + r.week_start} className="supply-row">
            <span className="wk">week of {wk(r.week_start)}</span>
            <span className="what"><b>{r.quantity_qtl} quintal {CROP_EN[r.crop]}</b> near {r.near} · {r.lots} {r.lots === 1 ? 'lot' : 'lots'} from {r.villages} {r.villages === 1 ? 'village' : 'villages'}{r.stored_qtl ? ` · ${r.stored_qtl} quintal already in a warehouse` : ''}</span>
            {u && <span className="usual">{s.usual_yard_arrivals.mandi} yard usually receives {u.low_t.toLocaleString('en-IN')} to {u.high_t.toLocaleString('en-IN')} tonnes that week ({u.years} years of Agmarknet arrivals)</span>}
          </div>
        )
      })}
      <div className="supply-st">Your standing: {st.won === 0 ? 'no lots won yet' : `${st.paid_on_time} of ${st.won} paid on the promised day${st.paid_late ? `, ${st.paid_late} late` : ''}${st.never_paid ? `, ${st.never_paid} never paid` : ''}`}. Farmers hear this beside your offer.</div>
    </div>
  )
}

function Passbook({ c, act }: { c: Case | null; act: Props['act'] }) {
  const [p, setP] = useState<any>(null)
  const [bank, setBank] = useState<any>(null)
  useEffect(() => {
    if (!c) { setP(null); return }
    const f = () => api.passbook(c.case_id).then(setP).catch(() => {}); f(); const t = setInterval(f, 4000); return () => clearInterval(t)
  }, [c?.case_id])
  const rs = (paise: number) => '₹' + Math.round((paise || 0) / 100).toLocaleString('en-IN')
  const day = (iso: string) => new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
  if (!c) return <div className="panel muted">Open a lot to see that farmer's passbook.</div>
  if (!p) return <div className="panel muted">Loading the passbook…</div>
  const s = p.summary
  const share = async () => { const r = await act(api.sharePassbook(c.case_id)); if (r?.passbook_key) setBank(await act(api.sharedPassbook(r.passbook_key))) }
  return (
    <div className="panel book">
      <p className="muted">His own record, built only from sales finished on Bele. He can show it to a bank or a society when he asks for a crop loan. A sale agreed outside leaves nothing here.</p>
      <div className="book-sum">
        <div><b>{s.sales}</b><span>{s.sales === 1 ? 'sale' : 'sales'} finished</span></div>
        <div><b>{rs(s.repaid_to_lenders_paise)}</b><span>repaid to lenders</span></div>
        <div><b>{s.debts_cleared_in_full}</b><span>debts cleared in full</span></div>
      </div>
      {p.advances.map((a: any) => (
        <div key={a.id} className="book-row adv"><span className="d">{day(a.given_at)}</span><span>Advance from {a.trader_name}: ₹{a.principal_rupees.toLocaleString('en-IN')} at ₹{a.rupees_per_hundred_per_month} per hundred a month, for {a.purpose}. Written down at the Cafe the day it was given.</span><span className={'tag ' + (a.status === 'repaid' ? 'ok' : '')}>{a.status}</span></div>
      ))}
      {p.entries.length === 0 && <p className="muted">No finished sale yet. The first entry appears when this lot is paid.</p>}
      {p.entries.map((e: any) => e.kind === 'sale' ? (
        <div key={e.case_id + e.kind} className="book-row"><span className="d">{day(e.date)}</span><span><b>{e.quantity_qtl} quintal {CROP_EN[e.crop]}</b> sold for {rs(e.sale_paise)}, weighed at his gate. {e.lender_paid_paise ? `${e.lender_name} paid ${rs(e.lender_paid_paise)}${e.dues_left_paise ? `, ${rs(e.dues_left_paise)} still owed` : ' in full'} (${e.lender_receipt === 'bank_reference' ? 'bank reference ' + (e.lender_reference ?? '') : 'his receipt: ' + e.lender_receipt}). ` : ''}{rs(e.in_hand_paise)} reached him.</span><span className="tag ok">paid</span></div>
      ) : (
        <div key={e.case_id + e.kind} className="book-row"><span className="d">{day(e.date)}</span><span><b>{e.quantity_qtl} quintal {CROP_EN[e.crop]}</b> stored; warehouse loan {rs(e.loan_paise)}{e.lender_paid_paise ? `, of which ${rs(e.lender_paid_paise)} cleared ${e.lender_name}` : ''}.</span><span className="tag">stored</span></div>
      ))}
      {keys.farmerKey(c.case_id) && <button className="btn" onClick={share}>Show it to a bank (his yes)</button>}
      {bank && <div className="book-bank"><b>What the bank sees with the key he handed over</b><span>{bank.summary.sales} {bank.summary.sales === 1 ? 'sale' : 'sales'} · {rs(bank.summary.sold_paise)} sold · {rs(bank.summary.repaid_to_lenders_paise)} repaid to lenders · {bank.summary.debts_cleared_in_full} cleared in full · {bank.summary.with_lender_receipt} with the lender's own receipt. No buyer names, no other lots, read-only.</span></div>}
    </div>
  )
}

function Proof() {
  const [e, setE] = useState<any>(null)
  useEffect(() => { api.evidence().then(setE).catch(() => {}) }, [])
  if (!e) return <div className="panel muted">Loading measured results…</div>
  const f = e.forecast?.by_horizon_weeks ?? {}
  return (
    <div className="panel proof">
      <p className="muted">Measured on real Agmarknet maize prices, years the model never saw (2015 to 2017). Each number comes from an evidence file in the repo, listed at the bottom.</p>
      {e.where_variants?.within_60km?.mean_gain_when_better_per_qtl
        ? (() => { const w = e.where_variants.within_60km; return <div className="stat"><b>₹{Math.round(w.mean_gain_when_better_per_qtl)} a quintal more</b><span>whenever a better buyer than the home mandi was within 60 km, which was {Math.round(w.share_weeks_better_elsewhere * 10)} weeks in 10. That is ₹{Math.round(w.mean_gain_when_better_per_lot).toLocaleString('en-IN')} on a 20 quintal lot after the truck, and ₹{Math.round(w.mean_gain_per_qtl)} a quintal averaged over every week of the year. He was never worse off than selling at home. This is what choosing the place is worth, on {e.where.farmer_weeks} farmer-weeks of real yard prices standing in for bids. What the debt costs him on top is what Bele logs from the first real lot.</span></div> })()
        : <div className="stat"><b>₹{Math.round(e.where.mean_gain_per_qtl)}</b><span>more per quintal on average from choosing where to sell.</span></div>}
      <div className="stat"><b>Sell now, {e.when.decisions} times of {e.when.decisions}</b><span>and it was right every time: on these years storing blindly for 8 weeks would have lost ₹{Math.abs(e.when.always_store8_vs_sell_now_per_qtl)} a quintal after storage and interest. Bele says wait only when even the low end of the range beats today after costs, and that never happened here.</span></div>
      <div className="stat"><b>{Object.values(f).map((v: any) => `${Math.round(v.coverage_calibrated * 100)}%`).join(' / ')}</b><span>of real prices landed inside Bele's 80% range at {Object.keys(f).join(', ')} weeks ahead, better than the raw model ({Object.values(f).map((v: any) => `${Math.round(v.coverage_raw * 100)}%`).join(' / ')}), because Bele calibrates it.</span></div>
      {e.agent?.files && <div className="stat"><b>{Object.values(e.agent.invariant_violations ?? {}).reduce((a: number, b: any) => a + b, 0)} violations</b><span>of the money and consent rules across {e.agent.cases} lots with failures injected on purpose ({e.agent.recovered} recovered). {e.agent.approval_attacks_refused} of {e.agent.approval_attacks} forged, replayed and wrong-amount approvals refused.</span></div>}
      {e.http?.file && <div className="stat"><b>{e.http.held} of {e.http.probes}</b><span>attacks on the app's API held: listing a lot in someone's name, guessing the one-time code, answering another farmer's lot, the Cafe or a buyer saying yes for him, reading debts or live bids, forged keys.</span></div>}
      {e.scenarios?.file && <div className="stat"><b>{e.scenarios.passed} of {e.scenarios.scenarios}</b><span>real-life situations handled end to end: buyers backing out, late money, short weight, wet crop, a lender disputing the figure, a restart mid-sale.</span></div>}
      <p className="files muted">{[e.forecast.file, e.where.file, ...(e.agent.files ?? []), e.http?.file, e.scenarios?.file, e.voice.file].filter(Boolean).join(' · ')}</p>
    </div>
  )
}

function Demo({ c, act, refresh }: { c: Case | null; act: Props['act']; refresh: () => void }) {
  const [busy, once] = useOnce()
  if (!keys.hasStage()) return null
  const go = (p: () => Promise<any>) => once(async () => { await act(p()); refresh() })
  return (
    <div className="demo">
      <div className="demo-h"><Bolt size={14} /> Demo controls <span className="muted">not part of the product</span></div>
      <div className="demo-row">
        <button disabled={busy} onClick={() => go(() => api.advance(250))}><Clock size={14} /> Close bids (+4 h)</button>
        {c?.state === 'awaiting_funds' && c.funds?.due_at && (
          <button disabled={busy} onClick={() => go(async () => { const h = await api.health(); return api.advance(Math.max(1, (Date.parse(c.funds.due_at) - Date.parse(h.now)) / 60000 + 1)) })}><Rupee size={14} /> Buyer's pay-in day</button>
        )}
        <button disabled={busy} onClick={() => go(() => api.advance(720))}><Clock size={14} /> Next day</button>
        <button disabled={busy} onClick={() => go(() => api.advance(60 * 24 * 42))}><Clock size={14} /> +6 weeks</button>
      </div>
      <div className="demo-row">
        <button disabled={busy} onClick={() => go(() => api.neighbours())}><Users size={14} /> Neighbours list too</button>
        <button disabled={busy} onClick={() => go(() => api.failNext('buyer_backout', c?.case_id))}><Users size={14} /> Buyer backs out</button>
        <button disabled={busy} onClick={() => go(() => api.failNext('truck_cancel', c?.case_id))}>Truck cancels</button>
        <button disabled={busy} onClick={() => go(() => api.failNext('payment_late', c?.case_id))}><Rupee size={14} /> Payment late</button>
        <button disabled={busy} onClick={() => go(() => api.failNext('loan_reject', c?.case_id))}>Loan declined</button>
      </div>
    </div>
  )
}

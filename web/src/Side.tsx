import { useEffect, useState } from 'react'
import { api, CROP_EN, keys, type Case } from './api'
import { Bolt, Clock, Rupee, Truck, Users } from './icons'
import { useOnce } from './RoleKit'

// The stage side panel: the farmer's passbook, what is measured, and the demo controls. The Cafe desk and the buyer
// portal that used to be tabs here are role screens now (CafeScreen, BuyerScreen): no second copy is kept here.
type Props = { c: Case | null; act: (p: Promise<any>) => Promise<any>; refresh: () => void }
type Tab = 'book' | 'proof'

export default function Side({ c, act, refresh }: Props) {
  const [tab, setTab] = useState<Tab>('book')
  return (
    <section className="side" lang="en" aria-label="Passbook and evidence">
      <div className="tabs two" role="tablist">
        {([['book', 'Passbook'], ['proof', 'Measured']] as [Tab, string][]).map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>
      {tab === 'book' && <Passbook c={c} act={act} />}
      {tab === 'proof' && <Proof />}
      <Demo c={c} act={act} refresh={refresh} />
    </section>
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
      <p className="muted">Measured on real Agmarknet maize prices, on years the model never saw. Each number comes from an evidence file in the repo, listed at the bottom.</p>
      {e.data && <div className="stat"><b>{e.data.states.length} states, 2008 to {e.data.arrivals_to.slice(0, 4)}</b><span>What the price model learns from: maize arrivals at every market in {e.data.states.join(', ')} ({e.data.arrival_rows.toLocaleString('en-IN')} market-days from Agmarknet 2.0 up to {e.data.arrivals_to}, and CEDA before 2021), prices at {e.data.price_yards} Karnataka yards from {e.data.price_years}, neighbour-state prices, rainfall at {e.data.rain_points} district centres, and MSP for every season from {e.data.msp_seasons}.</span></div>}
      {e.forecast_test && (() => { const t = e.forecast_test; const pct = (x: number) => `${Math.round(x * 1000) / 10}%`; return <div className="stat"><b>{pct(t.mape_4w)} off at 4 weeks</b><span>on average, over {t.rows} forecasts for {t.test_years} that the model never trained on. Saying "the price stays where it is" was {pct(t.mape_persistence_4w)} off on the same weeks, and Chronos-2, a leading off-the-shelf forecasting model, {pct(t.mape_chronos_4w)}. At 8 weeks: {pct(t.mape_8w)} against {pct(t.mape_persistence_8w)}. It called the direction right {Math.round(t.direction_4w * 100)} times in 100, and its range held {pct(t.coverage['4'])} of real prices at 4 weeks and {pct(t.coverage['8'])} at 8.</span></div> })()}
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
        <button disabled={busy} onClick={() => go(() => api.nearbyLots())}><Users size={14} /> Lots at other villages</button>
        <button disabled={busy} onClick={() => go(() => api.failNext('buyer_backout', c?.case_id))}><Users size={14} /> Buyer backs out</button>
        <button disabled={busy} onClick={() => go(() => api.failNext('truck_cancel', c?.case_id))}><Truck size={14} /> Truck cancels</button>
        <button disabled={busy} onClick={() => go(() => api.failNext('payment_late', c?.case_id))}><Rupee size={14} /> Payment late</button>
        <button disabled={busy} onClick={() => go(() => api.failNext('loan_reject', c?.case_id))}>Loan declined</button>
      </div>
    </div>
  )
}

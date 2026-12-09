import { useEffect, useState } from 'react'
import { api, CROP_EN, CROP_KN, keys, type Case } from './api'
import { Bolt, Clock, Rupee, Users } from './icons'

type Props = { c: Case | null; act: (p: Promise<any>) => Promise<any>; select: (id: string | null) => void; refresh: () => void }
type Tab = 'cafe' | 'buyer' | 'proof'

export default function Side({ c, act, select, refresh }: Props) {
  const [tab, setTab] = useState<Tab>('cafe')
  return (
    <section className="side" aria-label="Operator, buyer and evidence">
      <div className="tabs" role="tablist">
        {([['cafe', 'JanAI Cafe'], ['buyer', 'Buyer portal'], ['proof', 'Measured']] as [Tab, string][]).map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>
      {tab === 'cafe' && <Cafe c={c} act={act} select={select} />}
      {tab === 'buyer' && <Buyer act={act} />}
      {tab === 'proof' && <Proof />}
      <Demo c={c} act={act} refresh={refresh} />
    </section>
  )
}

function Cafe({ c, act, select }: Omit<Props, 'refresh'>) {
  const [cases, setCases] = useState<any[]>([])
  useEffect(() => { const f = () => api.cases().then(setCases).catch(() => {}); f(); const t = setInterval(f, 3000); return () => clearInterval(t) }, [])
  const p = c?.pending
  const needsCosign = p?.kind === 'choose' && p.store && !p.store.operator_signed
  const farmerSaidStore = c?.approvals.some((a) => a.by === 'farmer' && a.gate === 'store_and_pledge')
  return (
    <div className="panel">
      <p className="muted">The village JanAI Cafe operator sees every case, co-signs any loan, and can step in when Bele stops. The Cafe cannot say yes for a farmer.</p>
      {!keys.hasStage() && <p className="muted">This screen has no Cafe key. Start the server with BELE_DEMO=1 for the single-screen demo.</p>}
      {c && needsCosign && (
        <div className={'cosign' + (farmerSaidStore ? ' urgent' : '')}>
          <b>{farmerSaidStore ? 'The farmer chose to store. Your co-sign is needed.' : 'Storage is on offer for this lot.'}</b>
          <p className="muted">Loan of ₹{((p.store!.amount_paise) / 100).toLocaleString('en-IN')} against a warehouse receipt. Bele will not pledge a farmer's crop on his word alone.</p>
          <button className="btn" onClick={() => act(api.cosign(c.case_id))}>Co-sign the loan</button>
        </div>
      )}
      {c?.state === 'stored' && (
        <div className="cosign">
          <b>Crop is stored.</b>
          <p className="muted">When prices rise, put it back in front of buyers. Bele settles the loan first, then the farmer.</p>
          <button className="btn" onClick={() => act(api.relist(c.case_id))}>Re-list from storage</button>
        </div>
      )}
      <ul className="cases">
        {cases.slice().reverse().map((x) => (
          <li key={x.case_id}>
            <button className={c?.case_id === x.case_id ? 'on' : ''} onClick={() => select(x.case_id)}>
              <span><span lang="kn">{CROP_KN[x.crop] ?? x.crop}</span> {x.quantity_qtl} qtl{x.has_dues ? ' · owes trader' : ''}</span>
              <span className={'state s-' + x.state}>{x.waiting_on ? 'waiting on ' + (x.waiting_on === 'choose' ? 'his choice' : x.waiting_on.replace('_', ' ')) : x.state.replace(/_/g, ' ')}</span>
            </button>
          </li>
        ))}
        {cases.length === 0 && <li className="muted">No cases yet.</li>}
      </ul>
    </div>
  )
}

function Buyer({ act }: { act: Props['act'] }) {
  const [lots, setLots] = useState<any[]>([])
  const [form, setForm] = useState({ mandi: 'Davangere', price_per_qtl: '1590', payment_delay_days: '2', pickup_by_buyer: true })
  const [sent, setSent] = useState<string | null>(null)
  const [mandis, setMandis] = useState<string[]>(['Davangere'])
  useEffect(() => { api.meta().then((m) => setMandis(m.mandis)).catch(() => {}) }, [])
  useEffect(() => { const f = () => api.buyerLots().then(setLots).catch(() => {}); f(); const t = setInterval(f, 3000); return () => clearInterval(t) }, [])
  const bid = async (lot: any) => {
    const r = await act(api.bid(lot.lot_id, { ...form, price_per_qtl: Number(form.price_per_qtl), payment_delay_days: Number(form.payment_delay_days), quantity_qtl: lot.quantity_qtl }))
    if (r?.ok) setSent(lot.lot_id)
  }
  return (
    <div className="panel">
      <p className="muted">What a buyer sees: crop, quantity, area. Never the farmer's name, village, phone, his debts, or anyone else's bid. Buyers are onboarded by the Cafe; one live bid per buyer per lot, and a bid far from the market price is refused.</p>
      {keys.buyerName() && <p className="muted">Bidding as <b>{keys.buyerName()}</b>.</p>}
      {lots.length === 0 && <p className="muted">No lots open for bids right now.</p>}
      {lots.map((l) => (
        <div key={l.lot_id} className="lot">
          <div className="lot-h"><b>{CROP_EN[l.crop]} · {l.quantity_qtl} quintal</b><span className="muted">{l.area}</span></div>
          <div className="muted">Sealed bids close {l.bids_close_at?.slice(11, 16)}</div>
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
          <button className="btn" onClick={() => bid(l)}>{sent === l.lot_id ? 'Bid placed. Replace my bid' : 'Place sealed bid'}</button>
        </div>
      ))}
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
      <div className="stat"><b>+₹{Math.round(e.where.mean_gain_per_qtl)}</b><span>more per quintal on average by ranking take-home across nearby mandis instead of selling at the home mandi ({Math.round(e.where.share_weeks_better_elsewhere * 100)}% of {e.where.farmer_weeks} farmer-weeks had a better option). Median +₹{Math.round(e.where.median_gain_per_qtl)}.</span></div>
      <div className="stat"><b>{e.when.store_decisions} {e.when.store_decisions === 1 ? 'wait' : 'waits'}</b><span>advised in {e.when.decisions} decisions{e.when.store_decisions > 0
        ? `; ${e.when.store_decisions - e.when.store_decisions_that_lost_money} paid off, averaging +₹${e.when.mean_gain_when_bele_said_wait_per_qtl}/qtl after storage and interest.`
        : ': on these years waiting never cleared the bar after the same selling costs, storage and interest.'} Always storing for 8 weeks would have lost ₹{Math.abs(e.when.always_store8_vs_sell_now_per_qtl)}/qtl, so the value is refusing a bad wait.</span></div>
      <div className="stat"><b>{Object.values(f).map((v: any) => `${Math.round(v.coverage_calibrated * 100)}%`).join(' / ')}</b><span>of real prices landed inside the 80% range at {Object.keys(f).join(', ')} weeks ahead. The raw model alone landed {Object.values(f).map((v: any) => `${Math.round(v.coverage_raw * 100)}%`).join(' / ')}, so Bele calibrates it.</span></div>
      {e.agent?.files && <div className="stat"><b>{Object.values(e.agent.invariant_violations ?? {}).reduce((a: number, b: any) => a + b, 0)} violations</b><span>of the money and consent rules across {e.agent.cases} simulated lots over {e.agent.seeds} seeds with injected failures ({e.agent.recovered} recovered). {e.agent.approval_attacks_refused}/{e.agent.approval_attacks} bad approvals refused inside the agent ({Object.entries(e.agent.attack_mix ?? {}).map(([k, v]) => `${v} ${k.replace('_', ' ')}`).join(', ')}).</span></div>}
      {e.http?.file && <div className="stat"><b>{e.http.held}/{e.http.probes}</b><span>attacks on the live HTTP API held: reading or answering another farmer's lot, the Cafe or a buyer saying yes for him, forged keys, absurd bids, demo controls without the demo key.</span></div>}
      {e.voice?.file && <div className="stat"><b>{e.voice.lots_fully_correct} lots</b><span>heard fully right from phone-quality Kannada voice notes (synthetic speech, 8 kHz with noise). Crop right in {e.voice.field_counts?.crop}, quantity in {e.voice.field_counts?.quantity}. {e.voice.wrong_fields_flagged_by_checker} of {e.voice.wrong_fields} wrong fields were flagged by the checks, so the read-back before consent is the defence.{e.voice.errors ? ` Partial run: ${e.voice.errors} of ${e.voice.n} notes errored (Gemini overloaded or over quota), rerun pending.` : ''}</span></div>}
      <p className="files muted">{[e.forecast.file, e.where.file, ...(e.agent.files ?? []), e.http?.file, e.voice.file].filter(Boolean).join(' · ')}</p>
    </div>
  )
}

function Demo({ c, act, refresh }: { c: Case | null; act: Props['act']; refresh: () => void }) {
  if (!keys.hasStage()) return null
  const go = async (p: Promise<any>) => { await act(p); refresh() }
  return (
    <div className="demo">
      <div className="demo-h"><Bolt size={14} /> Demo controls <span className="muted">not part of the product</span></div>
      <div className="demo-row">
        <button onClick={() => go(api.advance(250))}><Clock size={14} /> Close bids (+4 h)</button>
        <button onClick={() => go(api.advance(720))}><Clock size={14} /> Next day</button>
        <button onClick={() => go(api.advance(60 * 24 * 42))}><Clock size={14} /> +6 weeks</button>
      </div>
      <div className="demo-row">
        <button onClick={() => go(api.failNext('buyer_backout', c?.case_id))}><Users size={14} /> Buyer backs out</button>
        <button onClick={() => go(api.failNext('truck_cancel', c?.case_id))}>Truck cancels</button>
        <button onClick={() => go(api.failNext('payment_late', c?.case_id))}><Rupee size={14} /> Payment late</button>
        <button onClick={() => go(api.failNext('loan_reject', c?.case_id))}>Loan declined</button>
      </div>
    </div>
  )
}

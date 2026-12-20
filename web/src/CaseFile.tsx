import { CROP_EN, rs, rsPaise, type Case, type Ranked } from './api'
import { cropName, lotLang, NAME_EN } from './i18n'
import { Shield, Truck } from './icons'

const STEPS: { key: string; label: string; states: string[] }[] = [
  { key: 'heard', label: 'Heard and agreed', states: ['draft', 'ask_trader', 'dues_dispute'] },
  { key: 'bids', label: 'Buyers bid', states: ['bidding', 'match_window'] },
  { key: 'choice', label: 'Farmer chooses', states: ['awaiting_farmer'] },
  { key: 'weigh', label: 'Both at the field, weighbridge', states: ['weighing'] },
  { key: 'funds', label: 'Buyer pays in', states: ['awaiting_funds'] },
  { key: 'move', label: 'Truck or warehouse', states: ['sell_arranging', 'store_arranging', 'stored'] },
  { key: 'money', label: 'Slip and his yes', states: ['settling', 'awaiting_payout_ok', 'awaiting_loan_payout_ok'] },
  { key: 'paid', label: 'Paid', states: ['paid'] },
]

const DEDUCTION_LABEL: Record<string, string> = {
  transport: 'Truck', commission: 'Commission', weighment: 'Weighing loss', waiting_for_payment: 'Waiting for payment', spoilage_on_road: 'Spoilage on the road', spoilage_while_waiting: 'Spoilage while waiting',
}

export default function CaseFile({ c }: { c: Case | null }) {
  if (!c) return (
    <section className="casefile empty" lang="en">
      <h1>Every rupee, before he says yes.</h1>
      <p>When a farmer lists a lot, this is where you watch Bele work: his debt read back and confirmed, buyers bidding, the buyer's money in before any truck, the crop weighed at his gate, and the exact slip of who gets paid what.</p>
      <p className="muted">Speak a voice note on the phone, or use the sample farmer.</p>
    </section>
  )

  const at = STEPS.findIndex((s) => s.states.includes(c.state))
  // the lot runs in the language it was listed in (Kannada on a server without the language layer)
  const lang = lotLang(c)
  return (
    <section className="casefile" lang="en" aria-label="Case file">
      <div className="cf-head">
        <div>
          <div className="cf-crop"><span lang={lang}>{cropName(c.lot?.crop, lang)}</span> {c.lot?.quantity_qtl} quintal</div>
          <div className="muted">{CROP_EN[c.lot?.crop ?? '']} from {c.lot?.village_cluster}, near {c.lot?.home_mandi} · case {c.case_id}</div>
          <div className="muted">Language: {NAME_EN[lang]}</div>
        </div>
        {c.dues && (() => {
          const traderPaid = [...(c.loan?.payouts ?? []), ...(c.settlement?.paid_out ? c.settlement.payouts : [])]
            .filter((p: any) => p.to.startsWith('trader:T')).reduce((a: number, p: any) => a + p.paise, 0)
          const cleared = traderPaid > 0 && !(c.settlement?.dues_carried_forward_paise > 0)
          return (
            <div className={'dues-card' + (cleared ? ' cleared' : '')}>
              <div className="muted">{cleared ? `Paid to ${c.dues.trader_name}` : `Owes ${c.dues.trader_name}`}</div>
              <b>{cleared ? rsPaise(traderPaid) : rs(c.dues.principal_rupees)}</b>
              <div className="muted">{cleared ? 'paid before the farmer' : c.dues.agreed_total_rupees != null ? 'total agreed after the lender disputed it' : `${c.dues.rate_pa != null ? `₹${Math.round(c.dues.rate_pa * 10000 / 12) / 100} per 100 a month` : 'rate not said: ₹2 per 100 a month used, read back to him'} · ${Math.round(c.dues.days_outstanding / 3) / 10} months`}</div>
              <div className="muted">{c.last_look === 'allowed' ? (c.trader_dues?.agrees ? 'lender told, figure confirmed by him' : c.trader_dues ? `lender told; his book says ₹${(c.trader_dues.total_paise / 100).toLocaleString('en-IN')}` : 'lender may be told') : c.last_look === 'declined' ? 'farmer said: do not tell the lender' : 'lender not contacted'}{c.trader_receipt ? ` · receipt: ${c.trader_receipt.acknowledged ? c.trader_receipt.kind + ' payment' : 'not yet acknowledged, bank ref ' + c.trader_receipt.utr}` : ''}</div>
            </div>
          )
        })()}
      </div>

      <ol className="track">
        {STEPS.map((s, i) => (
          <li key={s.key} className={i < at || c.state === 'paid' ? 'done' : i === at ? 'now' : ''}>
            <span className="dot" />{s.label}
          </li>
        ))}
      </ol>
      {c.state === 'stopped' && <div className="stopped">Bele stopped and handed this back: {c.stop_reason}</div>}
      {c.state === 'stored' && <div className="note">Crop is in the warehouse and the trader is cleared. Bele will re-list it when the price is right.</div>}
      {c.assisted_by && <div className="note">Listed on the JanAI Cafe's device ({c.assisted_by}). Every yes still came from the farmer's own key, issued to his verified number.</div>}
      {c.state === 'weighing' && c.weighing && <div className="note">Weigh first. Sale agreed at {rs(c.weighing.price_per_qtl)} a quintal with {c.weighing.buyer_name}; nothing is asked on the farmer's estimate. The crop is cut only once the buyer (or his man) is at the field and both have tapped here ({c.weighing.here?.farmer ? 'farmer here' : 'farmer not yet'}, {c.weighing.here?.buyer ? 'buyer here' : 'buyer not yet'}). {c.weighing.slip ? `Weighbridge slip ${c.weighing.slip.slip_no} (simulated): net ${c.weighing.slip.net_qtl} quintal. Each side types it; the total is fixed only when both match.` : `The buyer must arrive by ${new Date(c.weighing.arrive_by).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })} or his deposit goes to the farmer.`}</div>}
      {c.state === 'awaiting_funds' && c.weighing?.agreed_qtl != null && <div className="note">Both typed {c.weighing.agreed_qtl} quintal from the weighbridge slip. The buyer owes {rsPaise(c.funds?.amount_paise ?? 0)} on that weight; the lorry leaves only once it is in the sale account.</div>}
      {c.state === 'awaiting_funds' && c.weighing?.agreed_qtl == null && <div className="note">Sale agreed. No truck is booked until the buyer's money is in settlement{c.funds?.due_at ? ` (he promised it by ${new Date(c.funds.due_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })})` : ''}. The crop is still on the farm and the farmer can cancel.</div>}
      {c.payout_held && <div className="stopped">The farmer said no at the slip. The money is held in settlement, nobody has been paid, and the Cafe has been told.</div>}
      {c.recommendation?.village_load && <div className="note load">Village load: {c.recommendation.village_load.lots} lots of this crop from his village cluster are on offer together, {c.recommendation.village_load.quantity_qtl} quintal in all. Buyers were told the size of the load, not who is in it. If the lots ride one truck to {c.recommendation.village_load.buyer_name}, his truck costs ₹{(c.recommendation.village_load.shared_truck_gain_paise / 100).toLocaleString('en-IN')} less than the ₹{(c.recommendation.village_load.truck_paise / 100).toLocaleString('en-IN')} he was told, and that much more reaches him. Each farmer still chooses alone.</div>}
      {c.recommendation?.trader_quote && <div className="note">His own trader quoted ₹{c.recommendation.trader_quote.trader_quote_per_qtl.toLocaleString('en-IN')} a quintal (₹{Math.round(c.recommendation.trader_quote.trader_quote_take_home_per_qtl).toLocaleString('en-IN')} in hand after his trip). Best offer here leaves ₹{Math.round(c.recommendation.trader_quote.best_take_home_per_qtl).toLocaleString('en-IN')}: a gap of ₹{Math.round(c.recommendation.trader_quote.gap_per_qtl)} a quintal. Logged per lot; this is how the cost of the debt tie gets measured. The bids here are simulated.</div>}

      {(c.state === 'bidding' || c.state === 'match_window') && <Bidding c={c} />}
      {c.ranking.length > 0 && <Ladder rows={c.ranking} qty={c.lot?.quantity_qtl ?? 0} />}
      {c.recommendation?.ranges?.length > 0 && <WaitOrSell r={c.recommendation} />}
      {c.loan?.paid_out && c.ranking.length > 0 && c.state !== 'stored' && (
        <div className="note">Selling from storage. The warehouse loan is repaid from this sale first, then the farmer is paid.</div>
      )}
      {c.settlement && <Slip s={c.settlement} truck={c.truck} />}
      {c.loan && <Loan loan={c.loan} wh={c.warehouse} />}
      <Log c={c} />
    </section>
  )
}

function Bidding({ c }: { c: Case }) {
  const rounds = c.events.filter((e) => e.type === 'bids_invited')
  const round = rounds[rounds.length - 1]
  const since = round?.seq ?? 0
  const bids = c.events.filter((e) => e.type === 'bid_received' && e.seq > since).length
  const match = c.events.filter((e) => e.type === 'match_offered' && e.seq > since).pop()
  return (
    <div className="block">
      <div className="block-head">
        <h2>{match ? `${c.dues?.trader_name ?? 'The trader'} gets a last look` : 'Sealed bids are coming in'}</h2>
        <span className="muted">
          {match
            ? `He can match the best bid's take-home (₹${match.data.best_price} a quintal delivered at the home mandi) until ${match.data.closes_at.slice(11, 16)}. If he does, his dues are netted off at that price; if not, the farmer sells to the best bidder and still pays him first.`
            : `Sent to ${round?.data.invited?.length ?? 0} buyers within ${round?.data.radius_km ?? 60} km. ${bids} bid${bids === 1 ? '' : 's'} in so far. Closes at ${round?.data.closes_at?.slice(11, 16)}. No buyer sees the farmer's name, village, debts, or another buyer's bid.`}
        </span>
      </div>
    </div>
  )
}

function Ladder({ rows, qty }: { rows: Ranked[]; qty: number }) {
  const top = rows.slice(0, 6)
  const hi = Math.max(...top.map((r) => r.price_per_qtl))
  const lo = Math.min(...top.map((r) => r.net_per_qtl))
  const floor = Math.floor((lo - (hi - lo) * 0.6 - 20) / 10) * 10
  const x = (v: number) => ((v - floor) / (hi - floor)) * 100
  return (
    <div className="block">
      <div className="block-head">
        <h2>The take-home ladder</h2>
        <span className="muted">Ranked by take-home: price minus the truck, the weighing loss and what waiting for payment costs him. The bold figure is the cash per quintal after the truck; what reaches his hand after his lender is on his phone and in the line below.</span>
      </div>
      <div className="ladder">
        {top.map((r, i) => {
          let cursor = r.net_per_qtl
          return (
            <div key={r.bid_id} className={'rung' + (i === 0 ? ' best' : '')}>
              <div className="rung-who">
                <b>{r.buyer_name}</b>
                <span className="muted">{r.mandi} · {r.distance_km} km · {r.payment_delay_days ? `paid in ${r.payment_delay_days} day${r.payment_delay_days === 1 ? '' : 's'}` : 'paid same day'}{r.pickup_by_buyer ? ' · buyer picks up' : ''}</span>
              </div>
              <div className="bar" role="img" aria-label={`Offered ${rs(r.price_per_qtl)}, keeps ${rs(r.net_per_qtl)} per quintal`}>
                <div className="keep" style={{ width: x(r.net_per_qtl) + '%' }} />
                {Object.entries(r.deductions).filter(([, v]) => v > 0.5).map(([k, v]) => {
                  const left = x(cursor); cursor += v
                  return <div key={k} className={'cut ' + k} style={{ left: left + '%', width: (x(cursor) - left) + '%' }} title={`${DEDUCTION_LABEL[k] ?? k}: ${rs(v)}`} />
                })}
                <div className="offer-tick" style={{ left: x(r.price_per_qtl) + '%' }} />
              </div>
              <div className="rung-num">
                <b>{rs(r.cash_per_qtl ?? r.net_per_qtl)}</b><span className="muted">of {rs(r.price_per_qtl)}{r.below_reserve ? ' · below his minimum' : ''}</span>
              </div>
            </div>
          )
        })}
      </div>
      <div className="legend">
        <span><i className="sw keep" />Reaches the farmer</span>
        {['transport', 'commission', 'weighment', 'waiting_for_payment'].map((k) => <span key={k}><i className={'sw ' + k} />{DEDUCTION_LABEL[k]}</span>)}
        <span className="muted">Scale starts at {rs(floor)}. Best option: {rs((top[0].cash_paise ?? top[0].net_per_qtl * qty * 100) / 100)} for the lot after the truck{top[0].to_trader_paise || top[0].to_bank_paise ? `, ${rs(((top[0].to_trader_paise ?? 0) + (top[0].to_bank_paise ?? 0)) / 100)} to his lender first, ${rs((top[0].in_hand_paise ?? 0) / 100)} in his hand` : ''}.</span>
      </div>
    </div>
  )
}

function WaitOrSell({ r }: { r: any }) {
  const ranges: any[] = r.ranges ?? []
  const vals = [r.best_now_per_qtl, ...ranges.flatMap((g) => [g.low, g.high])]
  const lo = Math.min(...vals) * 0.98, hi = Math.max(...vals) * 1.02
  const y = (v: number) => 100 - ((v - lo) / (hi - lo)) * 100
  const store = r.action === 'store'
  return (
    <div className="block">
      <div className="block-head">
        <h2>{store ? 'Waiting looks worth it' : 'Sell now'}</h2>
        <span className="muted">{r.reason ? r.reason[0].toUpperCase() + r.reason.slice(1) : null}</span>
      </div>
      {ranges.length > 0 && (
        <div className="wait">
          <div className="wait-chart">
            <div className="now-line" style={{ top: `calc(${y(r.best_now_per_qtl) / 100} * (100% - 22px))` }}><span>Take-home today {rs(r.best_now_per_qtl)}</span></div>
            {ranges.map((g) => (
              <div key={g.horizon_days} className="range-col">
                <div className="range" style={{ top: y(g.high) + '%', height: (y(g.low) - y(g.high)) + '%' }}>
                  <div className="mid" style={{ top: ((g.high - g.mid) / (g.high - g.low)) * 100 + '%' }} />
                </div>
                <div className="range-lab">{Math.round(g.horizon_days / 7)} weeks</div>
              </div>
            ))}
          </div>
          <div className="wait-text">
            {ranges.map((g) => (
              <p key={g.horizon_days}><b>In {Math.round(g.horizon_days / 7)} weeks</b>: {rs(g.low)} to {rs(g.high)} at the mandi, most likely {rs(g.mid)}. On past years this kind of range held {Math.round(g.measured_coverage * 100)}% of the time.</p>
            ))}
            {r.storage_cost != null && (
              <p><b>After costs</b>: warehouse rent {rs(r.storage_cost)}, weight loss about {rs(r.shrink_cost ?? 0)}, loan interest {rs(r.loan_interest)}{r.sale_cost != null ? ` and the same selling costs as today (truck, weighing, waiting for payment) ${rs(r.sale_cost)}` : ''} per quintal leave {rs(r.low)} to {rs(r.high)} at {Math.round(r.horizon_days / 7)} weeks, against {rs(r.best_now_per_qtl)} take-home today.</p>
            )}
            <p className="muted">Bele says wait only when even the low end, after costs, beats today's best by {rs(r.min_gain_per_qtl ?? 50)} a quintal. A likely gain is not enough if the farmer could end up worse off. Forecast: {r.forecast?.model}, price history to {r.forecast?.as_of}.</p>
          </div>
        </div>
      )}
    </div>
  )
}

function Slip({ s, truck }: { s: any; truck: any }) {
  return (
    <div className="block slip">
      <div className="block-head">
        <h2>Settlement slip</h2>
        <span className={'pill ' + (s.balanced ? 'ok' : 'off')}><Shield size={14} /> {s.balanced ? 'Every paisa accounted for' : 'Does not balance'}</span>
      </div>
      <table>
        <tbody>
          {s.declared_gross_paise != null && s.buyer_refund_paise > 0 && <tr><td>Buyer paid in before the truck</td><td className="num">{rsPaise(s.declared_gross_paise)}</td><td className="muted">for the quantity the farmer said</td></tr>}
          {s.buyer_refund_paise > 0 && <tr><td>Back to the buyer</td><td className="num">{rsPaise(s.buyer_refund_paise)}</td><td className="muted">weighed {s.weighed_qtl} of {s.declared_qtl} quintal{s.moisture_cut_pct ? `, moisture cut ${Math.round(s.moisture_cut_pct * 1000) / 10}% by the table shown before bidding` : ''}</td></tr>}
          <tr><td>Sale value</td><td className="num">{rsPaise(s.gross_paise)}</td><td className="muted">weighed at the farm gate; money was in before the truck</td></tr>
          {s.payouts.map((p: any, i: number) => (
            <tr key={i} className={p.to === 'farmer' ? 'farmer' : ''}>
              <td>{p.to === 'farmer' ? 'To the farmer' : p.to === 'trader:lender' ? 'Warehouse loan repaid to the bank' : p.to.startsWith('trader') ? 'To the trader he owes' : p.to.startsWith('transport') ? 'To the truck' : p.to}</td>
              <td className="num">{rsPaise(p.paise)}</td><td className="muted">{p.reason}</td>
            </tr>
          ))}
          {s.dues_carried_forward_paise > 0 && <tr><td>Dues still owed</td><td className="num">{rsPaise(s.dues_carried_forward_paise)}</td><td className="muted">carried forward, told to the farmer first</td></tr>}
          {s.disputed_by_lender_paise > 0 && <tr><td>Claimed by the lender, disputed</td><td className="num">{rsPaise(s.disputed_by_lender_paise)}</td><td className="muted">not paid by Bele; between the farmer and him</td></tr>}
          {s.told_in_hand_paise != null && s.told_in_hand_paise !== s.farmer_paise && <tr><td>He was told when he chose</td><td className="num">{rsPaise(s.told_in_hand_paise)}</td><td className="muted">the difference is the weighing and moisture above, read to him before his yes</td></tr>}
        </tbody>
      </table>
      {truck && <p className="muted"><Truck size={14} /> {truck.vehicle}{truck.shared_with?.length ? `, shared with ${truck.shared_with.length} other lot(s)` : ''}</p>}
    </div>
  )
}

function Loan({ loan, wh }: { loan: any; wh: any }) {
  return (
    <div className="block slip">
      <div className="block-head"><h2>Warehouse and loan</h2></div>
      <table><tbody>
        {wh && <tr><td>Warehouse receipt</td><td className="num">{wh.ewr_no}</td><td className="muted">{wh.warehouse}, slot {wh.slot}</td></tr>}
        {loan.approved === false
          ? <tr><td>Loan</td><td className="num">declined</td><td className="muted">{loan.reason}</td></tr>
          : <tr><td>Loan against the receipt</td><td className="num">{rsPaise(loan.amount_paise ?? 0)}</td><td className="muted">{loan.lender} at {Math.round((loan.rate_pa ?? 0) * 1000) / 10}% a year</td></tr>}
        {loan.payouts?.map((p: any, i: number) => (
          <tr key={i}><td>{p.to === 'farmer' ? 'To the farmer' : 'To the trader he owes'}</td><td className="num">{rsPaise(p.paise)}</td><td className="muted">{p.reason}</td></tr>
        ))}
      </tbody></table>
    </div>
  )
}

const ACTOR = (a: string) => a === 'agent' ? 'Bele' : a === 'farmer' ? 'Farmer' : a === 'operator' ? 'Cafe' : a.replace(/^(buyer|trader|system):/, '')

function Log({ c }: { c: Case }) {
  const ev = [...c.events].reverse().filter((e) => e.type !== 'plan')
  return (
    <details className="block log">
      <summary><h2>Everything that happened</h2><span className="muted">{c.events.length} events, append-only</span></summary>
      <ul>
        {ev.map((e) => (
          <li key={e.seq}>
            <span className="t">{e.at.slice(11, 16)}</span>
            <span className="a">{ACTOR(e.actor)}</span>
            <span className="e">{e.type.replace(/_/g, ' ')}</span>
            {e.simulated && <span className="sim-tag">simulated</span>}
          </li>
        ))}
      </ul>
    </details>
  )
}

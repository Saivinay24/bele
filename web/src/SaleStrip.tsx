// Stage only: "One sale, five roles". Where the open lot is for each party, in one line, read from the case the
// stage already holds (its events and its state). The step being waited on names the role, and that name is a button
// to jump to the role's screen. Tolerant of any missing field: an older case simply lights fewer steps.
import type { Case } from './api'
import { ROLE_SHORT, ROLE_WAITING, type Role } from './RoleKit'

type Step = { key: string; label: string; done: boolean; who: Role; note?: string; skip?: boolean }

const has = (c: Case, type: string) => (c.events ?? []).some((e) => e.type === type)
const last = (c: Case, type: string) => [...(c.events ?? [])].reverse().find((e) => e.type === type)

export function saleSteps(c: Case): Step[] {
  const st = c.state
  const paid = st === 'paid'
  const listed = has(c, 'bids_invited') || !['draft', 'ask_trader', 'dues_dispute'].includes(st)
  // bids after the latest round (a buyer who backs out sends the lot back out to bid)
  const round = last(c, 'bids_invited')?.seq ?? 0
  const bids = (c.events ?? []).filter((e) => e.type === 'bid_received' && e.seq > round).length
  const chose = has(c, 'farmer_chose') && !['bidding', 'match_window', 'awaiting_farmer'].includes(st)
  const funds = has(c, 'funds_received') || !!c.funds?.received || ['sell_arranging', 'settling', 'awaiting_payout_ok', 'paid'].includes(st)
  const booked = last(c, 'truck_booked')
  const own = booked?.data?.booking_id === 'BUYER-PICKUP' || c.truck?.booking_id === 'BUYER-PICKUP'
  // the truck on the lot now: an acceptance before a cancel and rebook belongs to the booking that was cancelled
  const accepted = (last(c, 'truck_accepted')?.seq ?? -1) > (booked?.seq ?? -1) || !!c.truck?.transporter_name
  const cancelledAfter = (last(c, 'truck_cancelled')?.seq ?? -1) > (booked?.seq ?? -1)
  const truck = !!booked && !cancelledAfter
  const picked = has(c, 'picked_up') || !!c.truck?.picked_up
  const payouts: any[] = c.settlement?.payouts ?? []
  const toLender = payouts.filter((p) => String(p.to ?? '').startsWith('trader')).reduce((a, p) => a + (p.paise ?? 0), 0)
  const lenderPaid = !!c.settlement?.paid_out && toLender > 0
  const noLender = !c.dues && !!c.settlement && toLender === 0
  // the harvest machine, a step of the same sale: shown only when the lot has a live booking (requested, accepted or
  // done). Its hire is paid straight to the machine owner, outside the slip, so nothing below depends on it.
  const hv = c.harvest && ['requested', 'accepted', 'done'].includes(c.harvest.status) ? c.harvest : null
  const harvest: Step[] = hv ? [{ key: 'harvest', label: 'Harvest booked', done: hv.status !== 'requested', who: 'machine',
    note: hv.status === 'requested' ? 'requested' : hv.status === 'done' ? 'harvested' : 'accepted' }] : []
  return [
    { key: 'listed', label: 'Farmer listed', done: listed, who: 'farmer' },
    ...harvest,
    { key: 'bids', label: 'Buyers bid (sealed)', done: chose || (bids > 0 && !['bidding', 'match_window'].includes(st)), who: 'buyer', note: bids > 0 && !chose ? `${bids} in` : undefined },
    { key: 'chose', label: 'Farmer chose', done: chose || funds, who: 'farmer' },
    { key: 'funds', label: 'Buyer paid in', done: funds, who: 'buyer', note: funds ? 'simulated' : undefined },
    { key: 'truck', label: own ? "Buyer's own vehicle" : accepted ? 'Transporter accepted' : 'Truck booked', done: truck || picked, who: own ? 'buyer' : 'transporter', note: truck && !own && !accepted && !picked ? 'standby, simulated: transporter can accept' : undefined },
    { key: 'picked', label: 'Picked up at the farm gate', done: picked, who: own ? 'buyer' : 'transporter' },
    { key: 'lender', label: noLender ? 'No lender to pay' : 'Lender paid first', done: lenderPaid || (noLender && paid), who: 'farmer', skip: noLender },
    { key: 'farmer', label: 'Farmer paid', done: paid, who: 'farmer' },
  ]
}

export default function SaleStrip({ c, go }: { c: Case | null; go: (r: Role) => void }) {
  if (!c) return null
  const steps = saleSteps(c)
  const next = steps.findIndex((s) => !s.done)
  const stopped = c.state === 'stopped'
  return (
    <section className="sale-strip" lang="en" aria-label="One sale, five roles">
      <div className="sale-strip-h"><b>One sale, five roles</b><span className="muted">{stopped ? 'Bele stopped this lot and handed it to the Cafe.' : next === -1 ? 'Every party has done its part.' : `Waiting on the ${ROLE_WAITING[steps[next].who]}.`}</span></div>
      <ol className="sale-steps" style={{ '--steps': steps.length } as React.CSSProperties}>
        {steps.map((s, i) => (
          <li key={s.key} className={s.done ? 'done' : i === next && !stopped ? 'now' : ''}>
            <span className="lbl">{s.label}</span>
            {s.note && <span className="muted">{s.note}</span>}
            {i === next && !stopped && <button className="who" onClick={() => go(s.who)}>{ROLE_SHORT[s.who]}</button>}
          </li>
        ))}
      </ol>
    </section>
  )
}

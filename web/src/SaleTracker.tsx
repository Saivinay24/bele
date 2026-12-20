// A sale's steps in one slim strip, like the tracking line of a parcel: where it is now, when it got there, and a
// tap on a step opens that step's screen. The farmer's strip sits on top of My sale and on the Home card.
import { useEffect, useState } from 'react'
import { type Case } from './api'
import { type Key } from './i18n'
import { type View } from './FarmerHome'
import { useFT } from './FarmerKit'
import { Check } from './icons'

const STEPS: { k: Key; to: View }[] = [
  { k: 'tk_listed', to: 'sale' }, { k: 'tk_bids', to: 'bids' }, { k: 'tk_choose', to: 'sale' }, { k: 'tk_pays', to: 'deal' },
  { k: 'tk_truck', to: 'sale' }, { k: 'tk_weighed', to: 'sale' }, { k: 'tk_money', to: 'statement' },
]
const AT: Record<string, number> = {
  draft: 0, ask_trader: 0, dues_dispute: 0, bidding: 1, match_window: 1, awaiting_farmer: 2, awaiting_funds: 3, sell_arranging: 4,
  settling: 5, awaiting_payout_ok: 5, paid: 7,
}
// the event that opens each step, for its time
const OPENS = ['lot_drafted', 'bids_invited', 'ranked', 'approval', 'truck_booked', 'picked_up', 'paid_out']
// weigh first: weighed at the weighbridge with both there BEFORE the buyer pays, and the lorry leaves after his money
const STEPS_WF: { k: Key; to: View }[] = [
  { k: 'tk_listed', to: 'sale' }, { k: 'tk_bids', to: 'bids' }, { k: 'tk_choose', to: 'sale' }, { k: 'tk_weighed', to: 'sale' },
  { k: 'tk_pays', to: 'deal' }, { k: 'tk_truck', to: 'sale' }, { k: 'tk_money', to: 'statement' },
]
const AT_WF: Record<string, number> = { ...AT, weighing: 3, awaiting_funds: 4, sell_arranging: 5, settling: 5, awaiting_payout_ok: 6 }
const OPENS_WF = ['lot_drafted', 'bids_invited', 'ranked', 'harvest_scheduled', 'funds_requested', 'truck_booked', 'paid_out']
/** this sale is weighed first (BELE_WEIGH_FIRST): its harvest was scheduled on the case file */
export const weighFirst = (c: Case | null): boolean => !!c && (c.state === 'weighing' || c.events.some((e) => e.type === 'harvest_scheduled'))

/** the step a sale is on (7 when the money is in), or null for a lot off the selling path (stored, stopped) */
export const saleStep = (c: Case | null): number | null => {
  const at = weighFirst(c) ? AT_WF : AT
  return c && c.state in at ? at[c.state] : null
}

export function SaleTracker({ c, go }: { c: Case | null; go: (v: View) => void }) {
  const { lang, tr } = useFT()
  const now = saleStep(c)
  if (!c || now === null) return null
  const wf = weighFirst(c)
  const when = (i: number) => {
    const type = (wf ? OPENS_WF : OPENS)[i]
    const e = [...c.events].reverse().find((x) => x.type === type)
    return e?.at ? new Date(e.at).toLocaleTimeString(lang + '-IN', { hour: 'numeric', minute: '2-digit' }) : ''
  }
  return (
    <ol className="tracker" aria-label={tr('tk_label')}>
      {(wf ? STEPS_WF : STEPS).map((s, i) => {
        const state = i < now ? 'done' : i === now ? 'now' : 'next'
        const t = i <= now ? when(Math.min(i, 6)) : ''
        return (
          <li key={s.k} className={'tk ' + state} aria-current={state === 'now' ? 'step' : undefined}>
            <button onClick={() => go(s.to)} disabled={state === 'next'}>
              <span className="tk-dot" aria-hidden="true">{state === 'done' ? <Check size={11} /> : null}</span>
              <span className="tk-name" lang={lang}>{tr(s.k)}</span>
              {state === 'now' && t && <small className="tk-time">{t}</small>}
            </button>
          </li>
        )
      })}
    </ol>
  )
}

// ---------------------------------------------------------------- waits that say what for and how long

export type Proto = { round_seconds: number | null; payin_seconds: number | null; pickup_seconds: number | null; stand_in: boolean } | null
let protoAsked: Promise<Proto> | null = null
/** the server's prototype timings (GET /api/meta), read once */
export const proto = (): Promise<Proto> => (protoAsked ??= fetch('/api/meta').then((r) => r.json()).then((m) => (m?.prototype ?? null) as Proto).catch(() => null))


export function useProto(): Proto {
  const [p, setP] = useState<Proto>(null)
  useEffect(() => { let live = true; proto().then((x) => { if (live) setP(x) }); return () => { live = false } }, [])
  return p
}
/** seconds as "15 sec" or "2 min", in the screen's language */
export const span = (tr: (k: Key, v?: Record<string, string | number>) => string, s: number) => (s < 90 ? tr('dur_s', { n: Math.round(s) }) : tr('dur_m', { n: Math.round(s / 60) }))

/** What he is waiting for, how long it usually takes on this server, what comes next and where he will see it; past
 * twice that time it says so (the stop button is right under it). */
export function WaitNote({ c, what }: { c: Case; what: 'buyer_money' | 'truck' }) {
  const { lang, tr } = useFT()
  const p = useProto()
  const [, tick] = useState(0)
  useEffect(() => { const t = window.setInterval(() => tick((x) => x + 1), 1000); return () => window.clearInterval(t) }, [])
  const usual = what === 'buyer_money' ? p?.payin_seconds : p?.pickup_seconds
  const since = [...c.events].reverse().find((e) => e.type === (what === 'buyer_money' ? 'approval' : 'truck_booked'))?.at
  const waited = since ? (Date.now() - Date.parse(since)) / 1000 : 0
  const late = !!usual && waited > usual * 2 + 20
  return (
    <p className={'wait-note' + (late ? ' late' : '')} lang={lang} role="status">
      {tr(what === 'buyer_money' ? (weighFirst(c) ? 'wg_wait_money' : 'wait_money') : 'wait_truck')}
      {usual ? ' ' + tr('wait_eta', { t: span(tr, usual) }) : ''}
      {' '}{late ? tr('wait_long') : tr(what === 'buyer_money' ? 'wait_money_next' : 'wait_truck_next')}
    </p>
  )
}

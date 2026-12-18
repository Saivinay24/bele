// The farmer's bids: a card in his sale chat and on his home while a sealed round is open, and a page that lists
// every bid as it comes in (GET /api/cases/{cid}/bids, his lot key only). Each bid is shown as the money that reaches
// his hand; the figures are the server's own. No buyer can open this: sealed means buyers never see each other.
import { useEffect, useRef, useState } from 'react'
import { api, rsPaise, type Case } from './api'
import { Chev, ErrLine, L, Loading, Pane, useFT } from './FarmerKit'
import { Check } from './icons'

export type Bids = {
  state: string
  round: { number: number; open: boolean; opened_at: string; closes_at: string | null; now: string } | null
  invited: number; bids_in: number; bids_total: number; best_in_hand_paise: number | null
  bids: { bid_id: string; buyer_name: string; buyer_name_local: string; price_per_qtl: number; quantity_qtl: number; in_hand_paise: number; truck_paise: number; payment_delay_days: number; arrived_at: string; simulated: boolean }[]
  outcome: { state: string; chosen_bid_id: string | null } | null
}

const GavelIcon = ({ size = 22 }: { size?: number }) => <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 20h9" /><path d="M13.5 4.5l6 6" /><path d="M11 7l6 6" /><path d="M14 10l-8.5 8.5" /><path d="M10 3.5l-3 3 3.5 3.5 3-3z" /></svg>
const clock = (iso: string, lang: string) => new Date(iso).toLocaleTimeString(lang + '-IN', { hour: 'numeric', minute: '2-digit' })

/** Reads the bids every few seconds while the round is open (and once more when the lot moves on). The countdown runs
 * on the server's clock: the phone only counts the seconds since the last answer. */
function useBids(c: Case | null) {
  const [data, setData] = useState<Bids | null>(null)
  const [err, setErr] = useState<any>(null)
  const [got, setGot] = useState(0)
  const [tick, setTick] = useState(0)
  const id = c?.case_id
  const seq = c?.events.length ? c.events[c.events.length - 1].seq : -1
  const open = data?.round?.open ?? c?.state === 'bidding'
  useEffect(() => {
    if (!id) return
    let live = true
    const read = () => api.bids(id).then((d) => { if (live) { setData(d); setGot(Date.now()); setErr(null) } }).catch((e) => { if (live) setErr(e) })
    read()
    const t = open ? window.setInterval(read, 1500) : 0  // a 30 second round: each bid, and the close, within a second or two
    return () => { live = false; window.clearInterval(t) }
  }, [id, seq, open])
  useEffect(() => { if (!open) return; const t = window.setInterval(() => setTick((x) => x + 1), 1000); return () => window.clearInterval(t) }, [open])
  void tick
  const left = data?.round?.open && data.round.closes_at ? Math.max(0, Math.round((Date.parse(data.round.closes_at) - Date.parse(data.round.now)) / 1000 - (Date.now() - got) / 1000)) : null
  return { data, err, left }
}

const mmss = (s: number) => (s >= 3600 ? `${Math.floor(s / 3600)}:${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}` : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`)

/** The card: how many bids are in, the best money in hand so far, when the round closes. One tap opens the page. */
export function BidsCard({ c, open, follow, onClosed }: { c: Case | null; open: () => void; follow?: boolean; onClosed?: () => void }) {
  const { lang } = useFT()
  const { data, left } = useBids(c && c.state === 'bidding' ? c : null)
  const box = useRef<HTMLButtonElement>(null)
  const shown = !!c && c.state === 'bidding' && !!data?.round
  // in the chat the card is the newest thing: bring it into view when it appears and each time a bid comes in
  useEffect(() => { if (follow && shown) box.current?.scrollIntoView({ block: 'center', behavior: 'smooth' }) }, [follow, shown, data?.bids_in])
  // the round has closed on the server while this screen still shows it open: read the lot again now, not at the next poll
  const closed = !!c && c.state === 'bidding' && !!data?.round && !data.round.open
  useEffect(() => { if (closed) onClosed?.() }, [closed]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!shown || !data?.round) return null
  return (
    <button ref={box} className="bids-card" onClick={open}>
      <span className="tile-icon" aria-hidden="true"><GavelIcon size={24} /></span>
      <span className="bids-what">
        <b><L k="bd_count" v={{ n: data.bids_in, total: data.invited }} /></b>
        {data.best_in_hand_paise != null ? <span><L k="bd_best" v={{ amt: rsPaise(data.best_in_hand_paise) }} /></span> : <span><L k="bd_none" /></span>}
        {data.round.closes_at && <small lang={lang}><L k="bd_closes" v={{ time: clock(data.round.closes_at, lang) }} />{left != null && <> · <span className="bids-left"><L k="bd_left" v={{ t: mmss(left) }} /></span></>}</small>}
      </span>
      <Chev size={20} />
    </button>
  )
}

/** The page: every bid as it arrives, best first; after the round, the outcome. */
export default function FarmerBids({ c, back, toSale }: { c: Case; back: () => void; toSale: () => void }) {
  const { lang } = useFT()
  const { data, err, left } = useBids(c)
  const r = data?.round
  // he watched the round close: the next thing is his choice, so he is taken to it (a round that was already closed
  // when he opened this page stays on the page, with its button)
  const sawOpen = useRef(false)
  useEffect(() => {
    if (r?.open) sawOpen.current = true
    else if (r && sawOpen.current && c.state !== 'bidding') { sawOpen.current = false; toSale() }
  }, [r?.open, c.state]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Pane title="bd_title" back={back} foot={r && !r.open ? <button className="big yes" onClick={toSale}><L k="bd_go_sale" /></button> : undefined}>
      <p className="pane-sub"><L k="bd_sub" /></p>
      <ErrLine e={err} />
      {!data && !err && <Loading />}
      {data && r && (
        <section className="card bids-head">
          <b><L k="bd_count" v={{ n: data.bids_in, total: data.invited }} /></b>
          {r.open && r.closes_at && <p className="muted"><L k="bd_closes" v={{ time: clock(r.closes_at, lang) }} />{left != null && <> · <span className="bids-left"><L k="bd_left" v={{ t: mmss(left) }} /></span></>}</p>}
          {/* done, next, when, where: what his Yes did and where the bids will show */}
          {r.open && r.closes_at && <p className="confirm-line" role="status"><Check size={16} /><L k="cf_asked" v={{ n: data.invited, time: clock(r.closes_at, lang) }} /></p>}
          {!r.open && <p className="muted"><L k="bd_closed" /></p>}
        </section>
      )}
      {data && data.bids.length === 0 && <p className="muted"><L k="bd_none" /></p>}
      <ol className="bids-list">
        {(data?.bids ?? []).map((b, i) => (
          <li key={b.bid_id} className={'card bid-row' + (i === 0 ? ' best' : '') + (data?.outcome?.chosen_bid_id === b.bid_id ? ' chosen' : '')}>
            <div className="bid-top"><b lang={lang}>{b.buyer_name_local}</b>{b.simulated && <span className="snap-tag"><L k="bd_sim" /></span>}</div>
            <div className="bid-money"><L k="bd_in_hand" v={{ amt: rsPaise(b.in_hand_paise) }} /></div>
            <small className="muted"><L k="bd_price" v={{ price: '₹' + Math.round(b.price_per_qtl).toLocaleString('en-IN') }} /> · <L k="q_short" v={{ n: b.quantity_qtl }} /> · <L k="bd_at" v={{ time: clock(b.arrived_at, lang) }} /></small>
            {data?.outcome?.chosen_bid_id === b.bid_id && <small className="bid-chosen"><L k="bd_chosen" /></small>}
          </li>
        ))}
      </ol>
    </Pane>
  )
}

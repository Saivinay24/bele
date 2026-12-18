// The farmer's home on his phone: his sale first (the big card at the top), then every screen of his as a tile, and a
// tab bar at the thumb (home, sale, ask, me). Every word comes from his language table.
import { useEffect, useState } from 'react'
import { api, type Case } from './api'
import { cropName, type Key } from './i18n'
import { VisitRequests } from './FarmerDeal'
import { BidsCard } from './FarmerBids'
import { AdvisorIcon, AskIcon, BookIcon, CalendarIcon, Chev, HomeIcon, L, MeIcon, PlanIcon, ReceiptIcon, SaleIcon, StepsIcon, useFT } from './FarmerKit'

import { FarmerStart } from './FarmerStart'
import { SaleTracker } from './SaleTracker'

type StartProps = Parameters<typeof FarmerStart>[0]
export type View = 'home' | 'sale' | 'steps' | 'receipt' | 'quality' | 'agenda' | 'plans' | 'advisor' | 'ask' | 'honesty' | 'gains' | 'statement' | 'profile' | 'prices' | 'outlook' | 'deal' | 'bids'

const ic = (size = 22) => ({ width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true })
const RupeeIcon = ({ size }: { size?: number }) => <svg {...ic(size)}><path d="M7 5h10M7 9.5h10M9 5c4.5 0 6 1.6 6 3.5S13.5 12 9 12h-1l7 7" /></svg>
const PinIcon = ({ size }: { size?: number }) => <svg {...ic(size)}><path d="M12 21s-6-5.6-6-10.5a6 6 0 0 1 12 0C18 15.4 12 21 12 21z" /><circle cx="12" cy="10.5" r="2.2" /></svg>

// The photo quality check is hidden (section 19: quality is the buyer's field visit, then the weighbridge slip and the
// moisture reading at pickup); one roadmap line says so. Prices and the outlook are screens he opens when he wants.
const TrendIcon = ({ size }: { size?: number }) => <svg {...ic(size)}><path d="M3 17l5-5 4 3 8-8" /><path d="M15 7h5v5" /></svg>
// His sale is the one big card. Everything else is a small option under it: first what belongs to the sale he has
// (money, steps, receipt), then the things he can open any day (prices, outlook, store or sell, advice, crops, sales).
const TILES: { v: View; k: Key; Icon: (p: { size?: number }) => React.ReactElement; needsCase?: boolean; dealOnly?: boolean }[] = [
  { v: 'deal', k: 'home_deal', Icon: RupeeIcon, needsCase: true, dealOnly: true },
  { v: 'steps', k: 'home_steps', Icon: StepsIcon, needsCase: true },
  { v: 'receipt', k: 'home_receipt', Icon: ReceiptIcon, needsCase: true },
  { v: 'prices', k: 'home_prices', Icon: PinIcon },
  { v: 'outlook', k: 'home_outlook', Icon: TrendIcon },
  { v: 'plans', k: 'home_plans', Icon: PlanIcon },
  { v: 'advisor', k: 'home_advisor', Icon: AdvisorIcon },
  { v: 'agenda', k: 'home_agenda', Icon: CalendarIcon },
  { v: 'statement', k: 'home_statement', Icon: BookIcon },
]

export function FarmerHome({ c, name, go, openLot, start }: { c: Case | null; name: string; go: (v: View) => void; openLot?: (c: Case) => void; start?: StartProps }) {
  const { lang, tr } = useFT()
  const mine = !!c
  // the deal tile only on a server with the deal lock (/api/meta features.deal_lock)
  const [deal, setDeal] = useState(false)
  useEffect(() => { api.meta().then((m) => setDeal(!!m?.features?.deal_lock)).catch(() => {}) }, [])
  // his other open sales (a lot sold in part leaves the rest as a sale of its own): one line each, a tap opens it
  const [others, setOthers] = useState<Case[]>([])
  useEffect(() => {
    let live = true
    api.myCases().then((xs) => Promise.all(xs.filter((x) => !x.terminal && x.case_id !== c?.case_id).slice(0, 4).map((x) => api.get(x.case_id)))).then((cs) => { if (live) setOthers(cs) }).catch(() => {})
    return () => { live = false }
  }, [c?.case_id])
  const sale: Key = !c ? 'home_sale_none' : c.terminal || c.state === 'stored' ? 'home_sale_done' : c.pending && c.pending.kind !== 'waiting' ? 'home_sale_wait' : 'home_sale_live'
  return (
    <div className="screen pane-screen">
      <div className="pane home">
        <h2 className="hello"><L k="home_hello" v={{ name }} /></h2>
        {/* no sale under way: the one big action is to say or type what he wants to sell */}
        {start && (!c || c.terminal) && <FarmerStart {...start} />}
        {c && <button className={'sale-card' + (c?.pending && c.pending.kind !== 'waiting' ? ' wait' : '')} onClick={() => go('sale')}>
          <span className="tile-icon" aria-hidden="true"><SaleIcon size={30} /></span>
          <span className="sale-what">
            <b><L k="nav_sale" /></b>
            {c?.lot && <span lang={lang}>{cropName(c.lot.crop, lang)} · {tr('q_short', { n: c.lot.quantity_qtl })}</span>}
            <L k={sale} />
          </span>
          <Chev size={20} />
        </button>}
        {c && !c.terminal && <SaleTracker c={c} go={go} />}
        <BidsCard c={c} open={() => go('bids')} />
        {openLot && others.map((o) => (
          <button key={o.case_id} className="other-sale" onClick={() => openLot(o)}>
            <span><L k="home_other_sale" /></span>
            {o.lot && <b lang={lang}>{cropName(o.lot.crop, lang)} · {tr('q_short', { n: o.lot.quantity_qtl })}</b>}
            <Chev size={18} />
          </button>
        ))}
        <VisitRequests c={c} openDeal={() => go('deal')} />
        <p className="opts-h"><L k="home_more" /></p>
        <div className="opts">
          {TILES.filter((x) => (!x.dealOnly || deal) && (!x.needsCase || mine)).map(({ v, k, Icon }) => (
            <button key={v} className="opt" onClick={() => go(v)}>
              <span className="opt-icon" aria-hidden="true"><Icon size={20} /></span>
              <L k={k} />
            </button>
          ))}
        </div>
        <p className="proto-line muted small"><L k="proto_line" /></p>
      </div>
    </div>
  )
}

/** The bar at his thumb. Hidden while the keyboard is up. */
export function TabBar({ view, go, turn }: { view: View; go: (v: View) => void; turn?: boolean }) {
  const tabs: { v: View; k: Key; Icon: (p: { size?: number }) => React.ReactElement }[] = [
    { v: 'home', k: 'nav_home', Icon: HomeIcon }, { v: 'sale', k: 'nav_sale', Icon: SaleIcon },
    { v: 'ask', k: 'nav_ask', Icon: AskIcon }, { v: 'profile', k: 'nav_me', Icon: MeIcon },
  ]
  const { lang, tr } = useFT()
  return (
    <nav className="tabbar" aria-label={tr('nav_home')}>
      {tabs.map(({ v, k, Icon }) => (
        <button key={v} aria-current={view === v ? 'page' : undefined} className={view === v ? 'on' : ''} onClick={() => go(v)}>
          <Icon size={22} /><span lang={lang}>{tr(k)}</span>
          {/* his turn: a dot on My sale, read out as "Bele needs your answer" */}
          {v === 'sale' && turn && view !== 'sale' && <span className="tab-dot" role="status" aria-label={tr('home_sale_wait')} />}
        </button>
      ))}
    </nav>
  )
}


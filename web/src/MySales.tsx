// His sales, one list for Home and for the My sales tab: the ones under way first (his turn marked), then the finished
// ones under "Earlier sales". A tap opens that sale, so a farmer with two lots going can move between them. Read from
// his own lots on the server (GET /api/farmer/cases), so the list is the same on any phone he signs in on.
import { useEffect, useState } from 'react'
import { api, type Case } from './api'
import { cropName, type Key } from './i18n'
import { Chev, L, Pane, SaleIcon, useFT } from './FarmerKit'

const FETCH_MAX = 12 // the newest lots read in full; an older history stays on the server
export const saleKey = (c: Case): Key => (c.terminal || c.state === 'stored' ? 'home_sale_done' : c.pending && c.pending.kind !== 'waiting' ? 'home_sale_wait' : 'home_sale_live')
const done = (c: Case) => c.terminal || c.state === 'stored'

function useSales(current: Case | null) {
  const [rows, setRows] = useState<Case[] | null>(null)
  useEffect(() => {
    let live = true
    api.myCases().then((xs) => Promise.all(xs.slice(0, FETCH_MAX).map((x) => (current && x.case_id === current.case_id ? current : api.get(x.case_id)))))
      .then((cs) => { if (live) setRows(cs.filter(Boolean)) }).catch(() => { if (live) setRows([]) })
    return () => { live = false }
  }, [current?.case_id, current?.state, current?.pending?.kind]) // eslint-disable-line react-hooks/exhaustive-deps
  return rows
}

function Row({ c, open, now }: { c: Case; open: (c: Case) => void; now: boolean }) {
  const { lang, tr } = useFT()
  const k = saleKey(c)
  return (
    <button className={'sale-row' + (k === 'home_sale_wait' ? ' wait' : '') + (done(c) ? ' done' : '')} onClick={() => open(c)} aria-current={now ? 'true' : undefined}>
      <span className="sale-row-icon" aria-hidden="true"><SaleIcon size={22} /></span>
      <span className="sale-row-what">
        <b lang={lang}>{c.lot ? `${cropName(c.lot.crop, lang)} · ${tr('q_short', { n: c.lot.quantity_qtl })}` : tr('nav_sale')}</b>
        <span className="sale-row-state" lang={lang}>{k === 'home_sale_wait' && <i className="dot" aria-hidden="true" />}{tr(k)}</span>
      </span>
      <Chev size={18} />
    </button>
  )
}

/** Home: the sales under way, and a link to the full list when there are earlier ones. */
export function MySales({ current, open, all }: { current: Case | null; open: (c: Case) => void; all: () => void }) {
  const rows = useSales(current)
  if (!rows) return null
  const going = rows.filter((c) => !done(c))
  const earlier = rows.length - going.length
  return (
    <section className="my-sales" aria-labelledby="my-sales-h">
      <div className="my-sales-h"><h3 id="my-sales-h"><L k="nav_sale" /></h3>{earlier > 0 && <button className="link" onClick={all}><L k="sales_all" /></button>}</div>
      {going.length === 0
        ? (earlier > 0 ? null : <p className="muted small"><L k="home_sales_none" /></p>)
        : going.map((c) => <Row key={c.case_id} c={c} open={open} now={c.case_id === current?.case_id} />)}
      {/* the newest finished sale stays on Home under the open ones, so a sale he just finished does not vanish from
          the screen when another lot is still open (all of them: See all my sales) */}
      {rows.filter(done).slice(0, going.length === 0 ? 2 : 1).map((c) => <Row key={c.case_id} c={c} open={open} now={false} />)}
    </section>
  )
}

/** The My sales tab: every sale, the ones under way first, then the earlier ones. */
export function SalesPane({ current, open, back, sellMore }: { current: Case | null; open: (c: Case) => void; back: () => void; sellMore: () => void }) {
  const rows = useSales(current)
  const going = (rows ?? []).filter((c) => !done(c))
  const earlier = (rows ?? []).filter(done)
  return (
    <Pane title="nav_sale" back={back}>
      {!rows ? <div className="working"><span className="dots"><i /><i /><i /></span></div> : <>
        {going.length > 0 && <section className="my-sales"><h3><L k="sales_now" /></h3>{going.map((c) => <Row key={c.case_id} c={c} open={open} now={c.case_id === current?.case_id} />)}</section>}
        {rows.length === 0 && <p className="muted"><L k="home_sales_none" /></p>}
        <button className="big even sales-new" onClick={sellMore}><L k="sales_new" /></button>
        {earlier.length > 0 && <section className="my-sales"><h3><L k="sales_earlier" /></h3>{earlier.map((c) => <Row key={c.case_id} c={c} open={open} now={false} />)}</section>}
      </>}
    </Pane>
  )
}

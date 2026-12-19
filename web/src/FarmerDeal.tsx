// The deal lock on the farmer's phone (docs/levels/DEAL_CONTRACT.md), and his two planning screens.
//   * VisitRequests: a buyer asks to see his field; he allows or says no. Shown on his home and on his sale.
//   * DealPane: GET /api/deal/case/{cid}. Deposits held, the chosen buyer and his deposit, the standby, the loads and
//     their state, a deposit forfeited to him, and the ledger line by line in his language.
//   * PricesPane: GET /api/farmer/prices. Mandis near him ranked by net to hand after truck hire, opened when HE wants.
//   * OutlookPane: GET /api/farmer/outlook. The calibrated 4 and 8 week ranges with their coverage, and the month by
//     month observed history, labelled "history, not a forecast".
// Every figure comes from the server; an error is shown as the server said it.
import { useCallback, useEffect, useRef, useState } from 'react'
import { asciiDigits } from './i18n/words'
import { api, CROP_EN, keys, offline, profile, rs, rsPaise, type Case, type DealCase } from './api'
import { cropName, type Key } from './i18n'
import { place } from './i18n/places'
import { dayOf, ErrLine, L, Loading, Pane, useFT, useLoad } from './FarmerKit'
import { Check } from './icons'

const KIND: Record<string, Key> = { trader: 'kind_trader', fpo: 'kind_fpo', processor: 'kind_processor', bulk: 'kind_bulk', retailer: 'kind_retailer' }
const VS: Record<string, Key> = { requested: 'vs_requested', allowed: 'vs_allowed', refused: 'vs_refused', done: 'vs_done' }
const DEP: Record<string, Key> = { due: 'dep_due', held: 'dep_held', released: 'dep_released', forfeited: 'dep_forfeited', to_farmer: 'dep_to_farmer' }
const LD: Record<string, Key> = { not_due: 'ld_not_due', due: 'ld_due', paid: 'ld_paid', truck_booked: 'ld_truck_booked', picked_up: 'ld_picked_up', delivered: 'ld_delivered' }

/** The deal view of his lot, re-read every few seconds while it is on screen. */
function useDeal(c: Case | null, ms = 4000) {
  const [d, setD] = useState<DealCase | null>(null)
  const [err, setErr] = useState<any>(null)
  const id = c?.case_id ?? null
  const mine = !!id && keys.isFarmer(id)
  const request = useRef(0)
  const load = useCallback(() => {
    if (!id || !mine) return
    const seq = ++request.current
    return api.dealCase(id).then((x) => {
      if (seq === request.current) { setD(x); setErr(null) }
    }).catch((e) => { if (seq === request.current) setErr(e) })
  }, [id, mine])
  useEffect(() => {
    setD(null); setErr(null)
    let timer: number
    let live = true
    const poll = async () => {
      await load()
      if (live) timer = window.setTimeout(poll, ms)
    }
    poll()
    return () => { live = false; request.current++; window.clearTimeout(timer) }
  }, [load, ms])
  return { d, err, load }
}

/** Buyers who asked to see his field and wait for his answer. A separate link opens any unpaid part slip. */
export function VisitRequests({ c, compact, openDeal }: { c: Case | null; compact?: boolean; openDeal: () => void }) {
  const { lang, tr } = useFT()
  const { d, load } = useDeal(c)
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState<any>(null)
  const waiting = (d?.deal_lock ? d.visits ?? [] : []).filter((v) => v.status === 'requested' && v.visit_id && !v.simulated)
  const part = d?.parts?.find(p => p.state === 'awaiting_yes')
  if (!c || (!waiting.length && !part)) return null
  const answer = async (vid: string, allow: boolean) => {
    setBusy(vid); setErr(null)
    try { await api.answerVisit(c.case_id, vid, allow); load() } catch (e: any) { setErr(offline(e) ? new Error(tr('offline')) : e) } finally { setBusy(null) }
  }
  return (
    <section className={'card visit-ask' + (compact ? ' compact' : '')} aria-live="polite">
      {part && <button className="btn" onClick={openDeal}><L k="home_deal" /> · {rsPaise(part.farmer_paise)}</button>}
      {waiting.length > 0 && <b><L k="vr_head" /></b>}
      {waiting.map((v) => (
        <div key={v.visit_id!} className="visit-row">
          <p lang={lang}>{tr('vr_line', { name: (v as any).buyer_name_local ?? v.buyer_name, kind: tr(KIND[v.buyer_kind] ?? 'kind_trader') })}</p>
          <div className="row">
            <button className="big yes" disabled={!!busy} onClick={() => answer(v.visit_id!, true)}><Check /><L k="vr_allow" /></button>
            <button className="big no" disabled={!!busy} onClick={() => answer(v.visit_id!, false)}><L k="vr_refuse" /></button>
          </div>
        </div>
      ))}
      {waiting.length > 0 && !compact && <p className="muted"><L k="vr_note" /></p>}
      <ErrLine e={err} />
    </section>
  )
}

/** His sale's money as the bank partner holds it: deposits, his buyer, the standby, the loads, the ledger. */
export function DealPane({ c, back }: { c: Case; back: () => void }) {
  const { lang, tr } = useFT()
  const { d, err, load } = useDeal(c, 5000)
  const [sending, setSending] = useState(false)
  const [failure, setFailure] = useState<unknown>(null)
  const pending = d?.parts?.find(p => p.state === 'awaiting_yes')
  const release = async () => {
    if (!pending || sending) return
    setSending(true); setFailure(null)
    try { await api.releasePart(c.case_id, pending.farmer_paise); await load() }
    catch (e) { setFailure(e) } finally { setSending(false) }
  }
  const va = d?.virtual_account
  return (
    <Pane title="home_deal" back={back}>
      <p className="pane-sub"><L k="dl_sub" /></p>
      <ErrLine e={err} />
      {!d && !err && <Loading />}
      {d && !d.deal_lock && <p className="muted"><L k="dl_off" /></p>}
      {d?.deal_lock && <>
        {d.parts?.map((part, i) => (
          <section className="card" key={i}>
            <b><L k="part_sale" v={{ name: (part as any).buyer_name_local ?? part.buyer_name, q: part.weighed_qtl, n: part.loads.length, of: part.of }} /></b>
            <p><L k="st_sold" /> {rsPaise(part.gross_paise)}</p>
            {part.payouts.map((p, j) => p.to === 'transporter' || p.to.startsWith('trader:') ?
              <p key={j}><L k={p.to === 'transporter' ? 'to_truck' : 'to_trader_due'} v={{ amt: rsPaise(p.paise) }} /></p> : null)}
            <p><L k="part_dues" v={{ amt: rsPaise(part.dues_carried_forward_paise) }} /></p>
            <b><L k={part.state === 'paid' ? 'paid_in' : 'in_your_hand'} /> {rsPaise(part.farmer_paise)}</b>
            {part === pending && <>
              <button className="big yes" disabled={sending || !!err} onClick={release}><Check /><L k="part_release" v={{ amt: rsPaise(part.farmer_paise) }} /></button>
              <ErrLine e={failure} />
            </>}
          </section>
        ))}
        {va && <div className="card deal-va">
          <b lang={lang}>{tr('dl_account', { ac: va.account_no, ifsc: va.ifsc })}</b>
          <small className="muted">{va.beneficiary}</small>
        </div>}
        {!!d.forfeits_to_you_paise && <p className="note good"><L k="dl_forfeit" v={{ amt: rsPaise(d.forfeits_to_you_paise) }} /></p>}
        {d.buyer && <p className="deal-line"><L k="dl_buyer" v={{ name: d.buyer.name, amt: rsPaise(d.buyer.deposit_paise), state: tr(DEP[d.buyer.deposit_state] ?? 'dep_held') }} /></p>}
        {d.standby && <p className="deal-line muted"><L k="dl_standby" v={{ name: d.standby.name }} /></p>}
        {!d.buyer && <p className="deal-line"><L k="dl_held" v={{ n: d.deposits_held ?? 0 }} /></p>}
        {(d.loads ?? []).length > 0 && <section className="card">
          <b><L k="dl_loads" /></b>
          <ul className="deal-list">
            {d.loads!.map((x) => (
              <li key={x.n} className={'ls-' + x.state}>
                <span lang={lang}>{tr('dl_load', { n: x.n, of: x.of, q: x.quantity_qtl, amt: rsPaise(x.amount_paise) })}</span>
                <small lang={lang}>{tr(LD[x.state] ?? 'ld_due')}{x.paid_at ? ` · ${dayOf(x.paid_at, lang)}` : ''}</small>
              </li>
            ))}
          </ul>
        </section>}
        {(d.visits ?? []).length > 0 && <section className="card">
          <b><L k="dl_visits" /></b>
          <ul className="deal-list">
            {d.visits!.map((v, i) => (
              <li key={v.visit_id ?? i}>
                <span lang={lang}>{(v as any).buyer_name_local ?? v.buyer_name}</span>
                <small lang={lang}>{tr(VS[v.status] ?? 'vs_requested')}</small>
              </li>
            ))}
          </ul>
        </section>}
        <section className="card">
          <b><L k="dl_ledger" /></b>
          {(d.ledger ?? []).length === 0 ? <p className="muted"><L k="dl_none" /></p> : (
            <ul className="deal-list ledger">
              {d.ledger!.map((x, i) => (
                <li key={i}>
                  <span lang={lang}>{x.text || x.en || `${x.from} → ${x.to}`}{keys.hasStage() && x.en && x.text ? <small className="gloss" lang="en">{x.en}</small> : null}</span>
                  <small>{dayOf(x.at, lang)} {new Date(x.at).toLocaleTimeString(lang + '-IN', { hour: '2-digit', minute: '2-digit' })}</small>
                </li>
              ))}
            </ul>
          )}
        </section>
      </>}
    </Pane>
  )
}

function CropPick({ crop, set }: { crop: string; set: (c: string) => void }) {
  const { lang } = useFT()
  return (
    <label className="field"><L k="crop" />
      <select value={crop} onChange={(e) => set(e.target.value)}>
        {Object.keys(CROP_EN).map((k) => <option key={k} value={k} lang={lang}>{cropName(k, lang)}</option>)}
      </select>
    </label>
  )
}

/** Where his crop fetches the most after truck hire, from the price snapshot. He opens it; nothing is pushed. */
export function PricesPane({ c, back }: { c: Case | null; back: () => void }) {
  const { lang, tr } = useFT()
  const mandi = profile.get()?.mandi || c?.lot?.home_mandi || 'Davangere'
  const [crop, setCrop] = useState(c?.lot?.crop || 'maize')
  const [qty, setQty] = useState(String(c?.lot?.quantity_qtl ?? ''))
  const [ask, setAsk] = useState({ crop, qty: Number(qty) || 0 })
  const { data, err } = useLoad(() => (ask.qty > 0 ? api.farmerPrices(ask.crop, ask.qty, mandi) : Promise.resolve(null)), [ask.crop, ask.qty])
  return (
    <Pane title="home_prices" back={back}>
      <p className="pane-sub"><L k="pz_sub" /></p>
      <div className="card form-row">
        <CropPick crop={crop} set={(x) => { setCrop(x); setAsk({ crop: x, qty: Number(qty) || 0 }) }} />
        <label className="field"><L k="quintals" /><input inputMode="decimal" value={qty} onChange={(e) => setQty(asciiDigits(e.target.value).replace(',', '.').replace(/[^0-9.]/g, ''))} /></label>
        <button className="big even" disabled={!(Number(qty) > 0)} onClick={() => setAsk({ crop, qty: Number(qty) })}><L k="pz_show" /></button>
      </div>
      <ErrLine e={err} />
      {ask.qty > 0 && !data && !err && <Loading />}
      {data && <>
        {data.as_of && <p className="muted"><L k="pz_asof" v={{ date: dayOf(data.as_of, lang), days: data.age_days ?? 0 }} /></p>}
        {data.rows.length === 0 ? <p className="muted" lang={lang}>{lang === 'en' ? data.note || tr('pz_none') : tr('pz_none')}</p> : (
          <ol className="price-rows">
            {data.rows.map((r) => (
              <li key={r.market}>
                <span className="pr-what"><b lang={lang}>{place(lang, r.market)}</b><small lang={lang}>{tr('pz_line', { p: rs(r.price_per_qtl), f: rs(r.freight_per_qtl), km: Math.round(r.distance_km) })}</small></span>
                <span className="pr-hand"><b lang={lang}>{tr('pz_hand', { amt: rs(r.net_to_hand_rupees) })}</b>{r.estimate && <small className="est" lang={lang}>{tr('pz_est')}</small>}</span>
              </li>
            ))}
          </ol>
        )}
        {/* the server's note is an English sentence: in his own language the same two facts are the date line above and
            this line about the truck figure */}
        {data.rows.length > 0 && (lang === 'en' ? data.note && <p className="muted" lang="en">{data.note}</p> : <p className="muted" lang={lang}>{tr('rc_freight_note')}</p>)}
      </>}
    </Pane>
  )
}

/** The calibrated ranges and the month by month history, for timing planting or harvest. */
export function OutlookPane({ c, back }: { c: Case | null; back: () => void }) {
  const { lang, tr } = useFT()
  const mandi = profile.get()?.mandi || c?.lot?.home_mandi || 'Davangere'
  const [crop, setCrop] = useState(c?.lot?.crop || 'maize')
  const { data, err } = useLoad(() => api.farmerOutlook(crop, mandi), [crop])
  const month = (m: number) => new Date(2000, m - 1, 1).toLocaleDateString(lang + '-IN', { month: 'long' })
  const empty = data && data.forecast.length === 0 && data.seasonal.length === 0
  const drivers = data && String(data.source?.forecast ?? '').includes('driver model')
  // the move from this week's price to the most likely price, in plain words; within 2% is "about the same"
  const move = (mid: number) => {
    if (!data?.today) return null
    const d = mid - data.today
    if (Math.abs(d) < 0.02 * data.today) return { cls: 'same', text: tr('ol_same') }
    const amt = rs(Math.round(Math.abs(d) / 10) * 10)
    return d > 0 ? { cls: 'up', text: tr('ol_up', { d: amt }) } : { cls: 'down', text: tr('ol_down', { d: amt }) }
  }
  return (
    <Pane title="home_outlook" back={back}>
      <div className="card"><CropPick crop={crop} set={setCrop} /></div>
      <ErrLine e={err} />
      {!data && !err && <Loading />}
      {empty && <p className="muted"><L k="ol_none" /></p>}
      {data && !empty && <>
        {data.today != null && <section className="card ol-today">
          <span lang={lang}>{tr('ol_today', { mandi: place(lang, data.mandi) })}</span>
          <b>{rs(data.today)}</b>
          {data.as_of && <small lang={lang}>{tr('ol_today_sub', { date: dayOf(data.as_of, lang) })}</small>}
        </section>}
        {data.forecast.map((f) => {
          const m = move(f.mid)
          return (
            <section key={f.weeks} className="card ol-ahead">
              <span className="ol-when" lang={lang}>{tr('ol_in', { w: f.weeks })}</span>
              <div className="ol-mid"><b lang={lang}>{tr('ol_about', { p: rs(f.mid) })}</b>{m && <em className={'ol-move ' + m.cls} lang={lang}>{m.text}</em>}</div>
              <span lang={lang}>{tr('ol_between', { low: rs(f.low), high: rs(f.high) })}</span>
              <small lang={lang}>{tr('ol_right', { k: Math.floor(f.held_out_coverage * 10) })}</small>
            </section>
          )
        })}
        {data.forecast.length > 0 && <p className="ol-note muted" lang={lang}>{tr(drivers ? 'ol_made' : 'ol_made_old')} {tr('ol_sub')}</p>}
        {data.seasonal.length > 0 && <details className="card ol-past">
          <summary lang={lang}>{tr('ol_past')}</summary>
          <ul className="deal-list season">
            {data.seasonal.map((s) => (
              <li key={s.month}>
                <span lang={lang}>{month(s.month)}</span>
                <small lang={lang}>{tr('ol_month', { low: rs(s.low), high: rs(s.high), mid: rs(s.median), years: s.years })}</small>
              </li>
            ))}
          </ul>
        </details>}
      </>}
    </Pane>
  )
}

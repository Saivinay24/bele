// His agenda (docs/levels/RETENTION.md): crops standing in the field, their phase, Bele's next step and the alerts.
// And the plans: sell part now and store the rest (figures from the sale's own rule), and the floor guarantee quote,
// under a clear PLAN label. An alert only tells; a plan moves no money.
import { useState } from 'react'
import { asciiDigits } from './i18n/words'
import { api, CROP_EN, keys, offline, profile, rs, type Case } from './api'
import { cropName, type Key } from './i18n'
import { place } from './i18n/places'
import { dayOf, ErrLine, L, Loading, Pane, useFT, useLoad } from './FarmerKit'

const PHASE: Record<string, Key> = { growing: 'phase_growing', pre_harvest: 'phase_pre_harvest', selling: 'phase_selling', stored: 'phase_stored', done: 'phase_done' }
const NEXT: Record<string, Key> = { weekly_check: 'next_weekly_check', daily_price_watch: 'next_daily_price_watch', list_the_lot: 'next_list_the_lot', follow_the_sale: 'next_follow_the_sale', daily_storage_watch: 'next_daily_storage_watch' }
const MANDIS = ['Davangere', 'Harihara', 'Honnali', 'Shimoga', 'Shikaripura', 'H.B. Halli', 'Harappana Halli']
// the server takes a harvest day from 30 days ago to 120 days ahead (levels/retention): the picker offers only those
const inDays = (n: number) => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }

export function FarmerAgenda({ back }: { back: () => void }) {
  const { lang, tr } = useFT()
  const { data: a, err, reload } = useLoad(() => api.agenda())
  const [open, setOpen] = useState(false)
  const [crop, setCrop] = useState('maize'), [acres, setAcres] = useState(''), [date, setDate] = useState(inDays(30))
  const [mandi, setMandi] = useState(profile.get()?.mandi || 'Davangere')
  const [busy, setBusy] = useState(false), [e2, setE2] = useState<any>(null)
  const save = async () => {
    setBusy(true); setE2(null)
    try { await api.addCrop({ crop, acres: Number(acres), harvest_date: date, home_mandi: mandi, village_cluster: profile.get()?.village || undefined }); setOpen(false); setAcres(''); reload() }
    catch (e: any) { setE2(offline(e) ? new Error(tr('offline')) : e) } finally { setBusy(false) }
  }
  const items: any[] = a?.items ?? []
  return (
    <Pane title="home_agenda" back={back}>
      <p className="pane-sub"><L k="ag_sub" /></p>
      <ErrLine e={err} />
      {!a && !err && <Loading />}
      {a && items.length === 0 && <p className="muted"><L k="ag_none" /></p>}
      {items.map((it) => {
        const sc = it.standing_crop
        return (
          <section key={it.item} className={'card ag-item ph-' + it.phase}>
            <div className="ag-head">
              <b lang={lang}>{cropName(it.crop, lang)}</b>
              <span className={'phase ph-' + it.phase} lang={lang}>{tr(PHASE[it.phase] ?? 'phase_selling')}</span>
            </div>
            {sc && <p className="muted"><L k="ag_harvest_on" v={{ date: dayOf(sc.harvest_date, lang), acres: sc.acres }} /></p>}
            {it.next_action && NEXT[it.next_action.what] && <p><L k="ag_next" v={{ what: tr(NEXT[it.next_action.what]), when: dayOf(it.next_action.when, lang) }} /></p>}
            {(it.alerts ?? []).slice().reverse().map((al: any, i: number) => (
              <div key={i} className="alert-line">
                <small className="muted">{dayOf(al.day, lang)}</small>
                <p lang={lang}>{al.said}</p>
                {keys.hasStage() && al.said_en && <small className="gloss" lang="en">{al.said_en}</small>}
              </div>
            ))}
          </section>
        )
      })}
      {!open ? <button className="big even" onClick={() => setOpen(true)}><L k="ag_add" /></button> : (
        <div className="card">
          <label className="field"><L k="crop" /><select value={crop} onChange={(e) => setCrop(e.target.value)}>{Object.keys(CROP_EN).map((k) => <option key={k} value={k}>{cropName(k, lang)}</option>)}</select></label>
          <label className="field"><L k="ag_acres" /><input inputMode="decimal" value={acres} onChange={(e) => setAcres(asciiDigits(e.target.value).replace(',', '.').replace(/[^0-9.]/g, ''))} /></label>
          <label className="field"><L k="ag_harvest" /><input type="date" value={date} min={inDays(-30)} max={inDays(120)} onChange={(e) => setDate(e.target.value)} /></label>
          <label className="field"><L k="login_mandi" /><select value={mandi} onChange={(e) => setMandi(e.target.value)}>{MANDIS.map((m) => <option key={m} value={m}>{place(lang, m)}</option>)}</select></label>
          <ErrLine e={e2} />
          <button className="big yes" disabled={busy || !(Number(acres) > 0) || !date} onClick={save}><L k="ag_save" /></button>
        </div>
      )}
    </Pane>
  )
}

export function FarmerPlans({ c, back }: { c: Case | null; back: () => void }) {
  const { lang, tr } = useFT()
  const [crop, setCrop] = useState(c?.lot?.crop || 'maize')
  const [qty, setQty] = useState(String(c?.lot?.quantity_qtl || 20))
  const mandi = c?.lot?.home_mandi || profile.get()?.mandi || 'Davangere'
  const [ask, setAsk] = useState({ crop, qty: Number(qty) })
  const { data: sp, err: e1 } = useLoad(() => api.split(ask.crop, ask.qty, mandi), [ask.crop, ask.qty])
  const { data: g, err: e2 } = useLoad(() => api.guarantee(ask.crop, ask.qty), [ask.crop, ask.qty])
  const f = sp?.figures
  return (
    <Pane title="home_plans" back={back}>
      <p className="plan-banner" role="note"><b lang={lang}>{tr('plan_tag')}</b><L k="pl_sub" /></p>
      <div className="card">
        <label className="field"><L k="crop" /><select value={crop} onChange={(e) => setCrop(e.target.value)}>{Object.keys(CROP_EN).map((k) => <option key={k} value={k}>{cropName(k, lang)}</option>)}</select></label>
        <label className="field"><L k="pl_qty" /><input inputMode="decimal" value={qty} onChange={(e) => setQty(asciiDigits(e.target.value).replace(',', '.').replace(/[^0-9.]/g, ''))} /></label>
        <button className="btn" disabled={!(Number(qty) > 0)} onClick={() => setAsk({ crop, qty: Number(qty) })}><span lang={lang}>{tr('pl_show')}</span></button>
      </div>

      <section className="card">
        <h3><L k="pl_split" /> <span className="tag t-plan" lang={lang}>{tr('plan_tag')}</span> <span className="tag t-est" lang={lang}>{tr('estimate_tag')}</span></h3>
        <ErrLine e={e1} />
        {!sp && !e1 && <Loading />}
        {sp && (sp.with_split?.action === 'split' && f ? <>
          <p><L k="pl_split_line" v={{ sell: f.sell_now_qtl, now: rs(f.sell_now_rupees), store: f.store_qtl, days: f.store_horizon_days, low: rs(f.store_part_rupees_after_costs?.low ?? 0), high: rs(f.store_part_rupees_after_costs?.high ?? 0) }} /></p>
          {f.loan_now_rupees != null && <p className="muted"><L k="pl_loan" v={{ loan: rs(f.loan_now_rupees) }} /></p>}
        </> : <p><L k="pl_split_none" /></p>)}
        {sp?.best_now?.price?.as_of && <p className="muted small">{Math.round((Date.now() - Date.parse(sp.best_now.price.as_of)) / 86400000) <= 0 ? <L k="rc_mandis_latest" v={{ date: dayOf(sp.best_now.price.as_of, lang) }} /> : <L k="rc_mandis_when" v={{ date: dayOf(sp.best_now.price.as_of, lang), days: Math.round((Date.now() - Date.parse(sp.best_now.price.as_of)) / 86400000) }} />}</p>}
        <p className="muted small"><L k="pl_not_built" /></p>
      </section>

      <section className="card">
        <h3><L k="pl_guarantee" /> <span className="tag t-plan" lang={lang}>{tr('plan_tag')}</span></h3>
        <ErrLine e={e2} />
        {!g && !e2 && <Loading />}
        {g && (g.eligible && g.quote ? <>
          <p><L k="pl_guarantee_line" v={{ floor: rs(g.quote.floor_per_qtl), qty: g.quote.covered_qtl, avg: rs(g.price?.average_per_qtl ?? 0) }} /></p>
          <p><L k="pl_guarantee_how" v={{ loan: rs(g.quote.carried_out_as?.loan_rupees ?? 0) }} /></p>
          {g.price?.from && <p className="muted small"><L k="pl_price_dates" v={{ from: dayOf(g.price.from, lang), to: dayOf(g.price.to, lang) }} /></p>}
        </> : (g.refusals ?? []).map((r: any) => {
          const code = typeof r === 'string' ? r : r?.code
          const k = ('pl_ref_' + code) as Key
          return <p key={code}>{['pl_ref_NOT_STORABLE', 'pl_ref_NO_SALE_ON_APP', 'pl_ref_LAST_SALE_NOT_CLOSED', 'pl_ref_NO_PRICE_HISTORY'].includes(k) ? <L k={k} /> : String(r?.message ?? code)}</p>
        }))}
        <p className="muted"><L k="pl_guarantee_plan" /></p>
      </section>
    </Pane>
  )
}

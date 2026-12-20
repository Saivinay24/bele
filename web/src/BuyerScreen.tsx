// The buyer's screen. The buyer is mostly a village trader or an aggregator who collects lots from many farmers and
// takes them on to the yards, so his screen opens on his working view: the lots near him, nearest first (how far, how
// much, when it is harvested, what a truck to him costs), each with the sealed bid form and where he could sell it.
// Then his won lots, what is coming up by week, and what he needs this week. English or Kannada (kept in this browser).
// He never sees the farmer's name, village, phone, debts or anyone else's bid: the server does not send them. The
// village of a lot reaches him only on a won lot, because the farmer chose him.
import { useCallback, useEffect, useState } from 'react'
import { api, CROP_EN, keys, type HarvestMachines, type NearbyLot, type Won, type WonWeigh } from './api'
import { cropName } from './i18n'
import { place } from './i18n/places'
import { count, day, RLOCALE, tr, useRoleLang, type RKey, type RLang } from './i18n/roles'
import { NotHere, RoleHead, useOnce } from './RoleKit'
import { RoleSignIn } from './Login'
import { Bolt, Harvester, Leaf, Person, Rupee, Truck } from './icons'
import { KIND } from './MachineScreen'
import { BuyerAgentView, BuyerIdentity, BuyerNeedVoice, BuyerPrices, BuyerTodayPrices, HeldPayment } from './BuyerAgent'
import { DealLot, MyDeals, useDealRows, VisitTag, type DealRows } from './BuyerDeal'
import { asciiDigits } from './i18n/words'
import { paise as rsPaise, decimal, validDays, acresOf, RoleTabs, useTab } from './RoleBits'
import { roles, type BuyerMoney } from './apiRoles'

type Act = (p: Promise<any>) => Promise<any>
type Props = { stage: boolean; active: boolean; act: Act }

/** A crop's name in the screen's language: from the farmer's tables (cropName), English from CROP_EN. */
const crop = (lang: RLang, c: string) => (lang === 'en' ? CROP_EN[c] ?? c : cropName(c, lang))
/** "near Davangere" from the server, read in the screen's language */
const area = (lang: RLang, a: string) => { const m = /^near (.+)$/.exec(a || ''); return m ? tr(lang, 'near', { mandi: m[1] }) : a }
const n = (x: number) => Number(x).toLocaleString('en-IN')
/** buyer kinds as the screens name them (decision D11); the server's kinds stay trader, fpo, processor, bulk, retailer */
export const KIND_LABEL: Record<string, RKey> = { trader: 'kind_trader', fpo: 'kind_fpo', processor: 'kind_processor', bulk: 'kind_bulk', retailer: 'kind_retailer' }
const dateOf = (iso: string) => new Date(iso.slice(0, 10) + 'T00:00:00')
/** "22 Dec" in the screen's language */
const plainDate = (lang: RLang, iso: string) => dateOf(iso).toLocaleDateString(RLOCALE[lang], { day: 'numeric', month: 'short' })
/** whole days from today to an ISO date (negative: past). `today` is the server's date (its clock is the one the
 * stage demo advances); only a server that does not send it falls back to this browser's clock. */
const daysTo = (iso: string, today?: string | null) => {
  const t = today ? dateOf(today) : new Date(); t.setHours(0, 0, 0, 0)
  return Math.round((dateOf(iso).getTime() - t.getTime()) / 86_400_000)
}
/** "tomorrow", "in 4 days", "ready now", "was 2 days ago"; "harvested" once the machine booking is done */
const whenHarvest = (lang: RLang, iso: string, today?: string | null, done = false) => {
  const d = daysTo(iso, today)
  if (done && d <= 0) return tr(lang, 'nb_harvested')
  return d < -1 ? tr(lang, 'nb_ago', { n: -d }) : d === -1 ? tr(lang, 'nb_yesterday') : d === 0 ? tr(lang, 'nb_ready') : d === 1 ? tr(lang, 'nb_tomorrow') : tr(lang, 'nb_in_days', { n: d })
}
/** the server's note as a sentence (it starts in lower case) */
export const cap = (s?: string | null) => (s ? s[0].toUpperCase() + s.slice(1) : '')

/** Re-read every `ms` while this screen is the one on show (a hidden stage screen does not poll). */
function usePoll(f: () => void, ms: number, on: boolean) {
  useEffect(() => { if (!on) return; f(); const t = setInterval(f, ms); return () => clearInterval(t) }, [f, ms, on])
}

export default function BuyerScreen({ stage, active, act }: Props) {
  const lang = useRoleLang()
  const [, bump] = useState(0)
  const has = keys.has('buyer')
  const [me, setMe] = useState<any>(null)
  const [refused, setRefused] = useState<string | null>(null)
  useEffect(() => {
    if (!has) return
    api.buyerMe().then((m) => { setMe(m); setRefused(null) }).catch((e) => { if (e?.status === 401 && !stage) { keys.set('buyer', ''); bump((x) => x + 1) } else if (e?.status === 401 || e?.status === 403) setRefused(e.message) })
  }, [has, stage])
  const forget = () => { keys.set('buyer', ''); setMe(null); setRefused(null); bump((x) => x + 1) }

  if (!has) return (
    <section className="role-screen" lang={lang} aria-label="Buyer">
      <RoleHead role="buyer" title={tr(lang, 'role_buyer')} />
      {stage ? <NotHere lang={lang} /> : <RoleSignIn role="buyer" lang={lang} done={() => bump((x) => x + 1)} />}
    </section>
  )
  const name = me?.name || keys.buyerName()
  const kind = me?.kind && KIND_LABEL[me.kind] ? tr(lang, KIND_LABEL[me.kind]) : ''
  return (
    <section className="role-screen r-tabbed" lang={lang} aria-label="Buyer">
      <RoleHead role="buyer" title={tr(lang, 'role_buyer')} who={name ? <>{tr(lang, 'b_as', { name })}{kind && <> · {kind}</>}</> : undefined} />
      {refused ? <>
        <p className="stopped" role="alert">{refused}</p>
        {!stage && <button className="btn" onClick={forget}>{tr(lang, 'key_forget')}</button>}
      </> : <BuyerTabs lang={lang} active={active} act={act} me={me} />}
    </section>
  )
}

const BTABS = ['lots', 'agent', 'won', 'prices', 'me'] as const
/** His screen in five parts, one on show at a time, picked from the bar at the bottom edge (thumb reach). */
function BuyerTabs({ lang, active, act, me }: { lang: RLang; active: boolean; act: Act; me: any }) {
  const [tab, setTab] = useTab('buyer', BTABS, 'lots')
  const [needsBump, setNeedsBump] = useState(0)
  // harvest machines are switched off unless the server says otherwise (features.harvest_machines)
  const [machines, setMachines] = useState(false)
  // the deal lock (field visit, binding bid with a deposit, full payment per load) when the server has it on
  const [dealLock, setDealLock] = useState(false)
  useEffect(() => { api.meta().then((m) => { setMachines(!!m?.features?.harvest_machines); setDealLock(!!m?.features?.deal_lock) }).catch(() => {}) }, [])
  const deals = useDealRows(active && dealLock && (tab === 'lots' || tab === 'won' || tab === 'agent'))
  const crops: string[] = me?.crops ?? []
  return <>
    <div className="r-pane" hidden={tab !== 'lots'}><BuyerTodayPrices lang={lang} crops={crops} home={me?.mandi} open={() => setTab('prices')} /><Near lang={lang} active={active && tab === 'lots'} act={act} home={me?.mandi} deals={dealLock ? deals : null} /></div>
    <div className="r-pane" hidden={tab !== 'agent'}>
      <BuyerNeedVoice lang={lang} done={() => setNeedsBump((x) => x + 1)} />
      <BuyerCallMe lang={lang} />
      <Needs lang={lang} act={act} crops={crops} bump={needsBump} posted={() => setNeedsBump((x) => x + 1)} />
      <BuyerAgentView deals={dealLock ? deals : null} lang={lang} active={active && tab === 'agent'} act={act} bump={needsBump} />
    </div>
    <div className="r-pane" hidden={tab !== 'won'}>
      {dealLock && <MyDeals lang={lang} d={deals} />}
      <WonLots lang={lang} active={active && tab === 'won'} act={act} machines={machines} deal={dealLock} />
    </div>
    <div className="r-pane" hidden={tab !== 'prices'}>
      {tab === 'prices' && <BuyerPrices lang={lang} crops={crops} home={me?.mandi} />}
    </div>
    <div className="r-pane" hidden={tab !== 'me'}>
      {tab === 'me' && <BuyerIdentity lang={lang} />}
      <div className="role-block">
        <h3>{tr(lang, 'fold_supply')}</h3>
        <Supply lang={lang} active={active && tab === 'me'} />
      </div>
      <p className="muted">{tr(lang, 'b_never')} {tr(lang, 'b_rules')}</p>
    </div>
    <RoleTabs label={tr(lang, 'role_buyer')} tab={tab} set={setTab} tabs={[
      { id: 'lots', label: tr(lang, 'bt_lots'), icon: Leaf },
      { id: 'agent', label: tr(lang, 'bt_agent'), icon: Bolt },
      { id: 'won', label: tr(lang, dealLock ? 'bt_deals' : 'bt_won'), icon: Truck, badge: (deals.rows ?? []).filter((r) => r.next && r.next.what !== 'wait').length },
      { id: 'prices', label: tr(lang, 'bt_prices'), icon: Rupee },
      { id: 'me', label: tr(lang, 'bt_me'), icon: Person },
    ]} />
  </>
}

function Supply({ lang, active }: { lang: RLang; active: boolean }) {
  const [s, setS] = useState<any>(null)
  const f = useCallback(() => { api.buyerSupply().then(setS).catch(() => {}) }, [])
  usePoll(f, 4000, active)
  if (!s) return null
  const wk = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString(RLOCALE[lang], { day: 'numeric', month: 'short' })
  const st = s.your_standing ?? { won: 0 }
  const standing = st.won === 0 ? tr(lang, 'st_none')
    : [tr(lang, 'st_some', { ontime: st.paid_on_time, won: st.won }), st.paid_late ? tr(lang, 'st_late', { n: st.paid_late }) : '', st.never_paid ? tr(lang, 'st_never', { n: st.never_paid }) : ''].filter(Boolean).join(', ')
  return (
    <div className="supply">
      <div className="supply-h"><b>{tr(lang, 's_head', { km: s.within_km, mandi: s.of })}</b><span className="muted">{tr(lang, 's_sub')}</span></div>
      {(s.listed ?? []).length === 0 && <p className="muted">{tr(lang, 's_none')}</p>}
      {(s.listed ?? []).map((r: any) => {
        const u = s.usual_yard_arrivals?.by_week?.[r.week_start]
        return (
          <div key={r.crop + r.near + r.week_start} className="supply-row">
            <span className="wk">{tr(lang, 'week_of', { date: wk(r.week_start) })}</span>
            <span className="what"><b>{tr(lang, 'qtl_crop', { qtl: r.quantity_qtl, crop: crop(lang, r.crop) })}</b> {tr(lang, 'near', { mandi: r.near })} · {tr(lang, 's_lots', { lots: count(lang, r.lots, 'one_lot', 'n_lots'), villages: count(lang, r.villages, 'one_village', 'n_villages') })}{r.stored_qtl ? ` · ${tr(lang, 's_stored', { qtl: r.stored_qtl })}` : ''}</span>
            {u && r.crop === 'maize' && <span className="usual">{tr(lang, 's_usual', { mandi: s.usual_yard_arrivals.mandi, low: n(u.low_t), high: n(u.high_t), years: u.years })}</span>}
          </div>
        )
      })}
      <div className="supply-st">{tr(lang, 'st_line', { s: standing })}</div>
    </div>
  )
}

/** What I need this week: crop, quintals, week. No price field, on purpose: farmers hear needs only as a count of
 * buyers by kind, and his price stays sealed in his bid. */
function Needs({ lang, act, crops, bump = 0, posted }: { lang: RLang; act: Act; crops: string[]; bump?: number; posted?: () => void }) {
  const [busy, once] = useOnce()
  const [mine, setMine] = useState<any[]>([])
  const weeks = (() => {
    const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - ((d.getDay() + 6) % 7))
    return [0, 1, 2, 3].map((i) => { const w = new Date(d); w.setDate(d.getDate() + 7 * i); return w })
  })()
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  const [form, setForm] = useState({ crop: '', quantity_qtl: '100', week: iso(weeks[0]) })
  const load = () => api.needs().then(setMine).catch(() => {})
  useEffect(() => { load() }, [bump])
  // the form opens on maize when he buys it (the Cafe's default crop order put onion first)
  useEffect(() => { setForm((f) => ({ ...f, crop: f.crop || (crops.includes('maize') ? 'maize' : crops[0] ?? '') })) }, [crops.join(',')])
  if (crops.length === 0) return null
  const wk = (s: string) => new Date(s + 'T00:00:00').toLocaleDateString(RLOCALE[lang], { day: 'numeric', month: 'short' })
  const quantity = decimal(form.quantity_qtl)
  const valid = quantity > 0 && quantity <= 10000
  const post = () => once(async () => { const r = await act(api.postNeed({ crop: form.crop, quantity_qtl: quantity, week: form.week })); if (r?.need_id) { load(); posted?.() } })
  const close = (id: number) => once(async () => { await act(api.closeNeed(id)); load(); posted?.() })
  return (
    <div className="supply needs">
      <div className="supply-h"><b>{tr(lang, 'n_head')}</b><span className="muted">{tr(lang, 'n_sub')}</span></div>
      <div className="bid-form">
        <label>{tr(lang, 'f_crop')}
          <select value={form.crop} onChange={(e) => setForm({ ...form, crop: e.target.value })}>
            {crops.map((c) => <option key={c} value={c}>{crop(lang, c)}</option>)}
          </select>
        </label>
        <label>{tr(lang, 'f_quintal')}<input inputMode="decimal" value={form.quantity_qtl} onChange={(e) => setForm({ ...form, quantity_qtl: asciiDigits(e.target.value) })} /></label>
        <label>{tr(lang, 'f_week')}
          <select value={form.week} onChange={(e) => setForm({ ...form, week: e.target.value })}>
            {weeks.map((w, i) => <option key={iso(w)} value={iso(w)}>{i === 0 ? tr(lang, 'this_week') : wk(iso(w))}</option>)}
          </select>
        </label>
      </div>
      {!valid && <p className="hint">{tr(lang, 'f_quintal')} (&gt; 0, ≤ 10,000)</p>}
      <button className="btn" disabled={busy || !form.crop || !valid} onClick={post}>{tr(lang, 'n_post')}</button>
      <p className="muted">{tr(lang, 'n_note')}</p>
      {mine.length > 0 && (
        <ul className="need-list">
          {mine.map((x) => (
            <li key={x.need_id} className="supply-row">
              <span className="wk">{tr(lang, 'week_of', { date: wk(x.week_start) })}</span>
              <span className="what"><b>{tr(lang, 'qtl_crop', { qtl: x.quantity_qtl, crop: crop(lang, x.crop) })}</b></span>
              <button className="ghost" disabled={busy} onClick={() => close(x.need_id)}>{tr(lang, 'close')}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Terms({ lang, terms }: { lang: RLang; terms: any }) {
  const t = terms
  const parts = [tr(lang, 't_pay')]
  if (t.moisture_base_pct) parts.push(tr(lang, 't_moist', { base: t.moisture_base_pct, cut: Math.round(t.moisture_cut_per_point * 1000) / 10, reject: t.moisture_reject_pct }))
  if (t.moisture_at_listing_pct != null) parts.push(tr(lang, 't_reading', { pct: t.moisture_at_listing_pct }))
  if (t.gate_tolerance) parts.push(tr(lang, 't_gate', { w: t.gate_tolerance.weight_pct, m: t.gate_tolerance.moisture_points }))
  if (t.last_look) parts.push(tr(lang, 't_lastlook', { by: t.last_look.beat_by_per_qtl }))
  if (t.buyer_fee_per_qtl) parts.push(tr(lang, 't_fee', { fee: t.buyer_fee_per_qtl }))
  if (t.no_payin_cooldown_days) parts.push(tr(lang, 't_cool', { days: t.no_payin_cooldown_days }))
  return <>{parts.join(' ')}</>
}

type Form = { mandi: string; price_per_qtl: string; payment_delay_days: string; pickup_by_buyer: boolean | null }
type Bidding = ReturnType<typeof useBidForm>

/** One bid form for every lot on the screen: his delivery mandi, price, pay-in days and truck choice carry over from
 * lot to lot, as they did when every open lot showed its own copy. */
function useBidForm(act: Act, home?: string) {
  const [busy, once] = useOnce()
  // the truck is a choice he makes, not a default: neither option is ticked until he picks one
  const [form, setForm] = useState<Form>({ mandi: '', price_per_qtl: '1590', payment_delay_days: '2', pickup_by_buyer: null })
  const [sent, setSent] = useState<Record<string, boolean>>({})
  const [mandis, setMandis] = useState<string[]>(['Davangere'])
  useEffect(() => { api.meta().then((m) => setMandis(m.mandis ?? ['Davangere'])).catch(() => {}) }, [])
  const mandi = form.mandi || (home && mandis.includes(home) ? home : mandis[0])
  const bid = (lot: any) => once(async () => {
    const r = await act(api.bid(lot.lot_id, { mandi, price_per_qtl: decimal(form.price_per_qtl), payment_delay_days: decimal(form.payment_delay_days), pickup_by_buyer: !!form.pickup_by_buyer, quantity_qtl: lot.quantity_qtl }))
    if (r?.ok) setSent((s) => ({ ...s, [lot.lot_id]: true }))
  })
  return { busy, form, setForm, sent, mandis, mandi, bid }
}

/** The sealed bid on one open lot: close time, the seller's record, the rules, the village load, the form with the
 * two equal truck options, and the button. `head` adds the crop line (the old list); the nearby list has its own. */
function LotBid({ lang, l, b, head, rulesOpen }: { lang: RLang; l: any; b: Bidding; head?: boolean; rulesOpen?: boolean }) {
  const { form, setForm, mandis, mandi } = b
  const truck = (own: boolean, k: RKey, line: RKey) => (
    <label className={'truck-opt' + (form.pickup_by_buyer === own ? ' on' : '')}>
      <input type="radio" name={'truck-' + l.lot_id} checked={form.pickup_by_buyer === own} onChange={() => setForm({ ...form, pickup_by_buyer: own })} />
      <span><b>{tr(lang, k)}</b><span className="muted">{tr(lang, line)}</span></span>
    </label>
  )
  return <>
    {head && <div className="lot-h"><b>{tr(lang, 'qtl_crop', { qtl: l.quantity_qtl, crop: crop(lang, l.crop) })}</b><span className="muted">{area(lang, l.area)}</span></div>}
    <div className="muted">{tr(lang, 'l_close', { time: l.bids_close_at?.slice(11, 16) ?? '' })}{l.grade ? ` · ${tr(lang, 'l_grade', { g: l.grade })}` : ''}</div>
    {l.seller_record?.lots_loaded > 0 && <div className="terms rec">{tr(lang, 'rec', { loaded: count(lang, l.seller_record.lots_loaded, 'one_lot', 'n_lots'), as_said: l.seller_record.weight_as_said, in_spec: l.seller_record.moisture_in_spec })}{l.seller_record.not_loaded ? ' ' + tr(lang, 'rec_not_loaded', { n: l.seller_record.not_loaded }) : ''} {tr(lang, 'rec_note')}</div>}
    {l.terms && <details className="terms" open={rulesOpen}><summary>{tr(lang, 'terms_summary')}</summary><Terms lang={lang} terms={l.terms} /></details>}
    {l.terms?.village_load && <div className="terms load">{tr(lang, 't_load', { lots: l.terms.village_load.lots, qtl: l.terms.village_load.quantity_qtl })}</div>}
    <div className="bid-form">
      <label>{tr(lang, 'f_mandi')}
        <select value={mandi} onChange={(e) => setForm({ ...form, mandi: e.target.value })}>
          {mandis.map((m) => <option key={m} value={m}>{place(lang, m)}</option>)}
        </select>
      </label>
      <label>{tr(lang, 'f_price')}<input inputMode="decimal" value={form.price_per_qtl} onChange={(e) => setForm({ ...form, price_per_qtl: asciiDigits(e.target.value) })} /></label>
      <label>{tr(lang, 'f_days')}<input inputMode="numeric" value={form.payment_delay_days} onChange={(e) => setForm({ ...form, payment_delay_days: asciiDigits(e.target.value) })} /></label>
    </div>
    <fieldset className="truck-choice">
      <legend><Truck size={16} /> {tr(lang, 'truck_q')}</legend>
      {truck(false, 'truck_bele', 'truck_bele_line')}
      {truck(true, 'truck_own', 'truck_own_line')}
    </fieldset>
    {form.pickup_by_buyer === null && <p className="muted">{tr(lang, 'truck_pick')}</p>}
    <button className="btn" disabled={b.busy || form.pickup_by_buyer === null || !(decimal(form.price_per_qtl) > 0) || !validDays(form.payment_delay_days)} onClick={() => b.bid(l)}>{b.sent[l.lot_id] ? tr(lang, 'bid_replace') : tr(lang, 'bid_place')}</button>
  </>
}

/** The open lots as a plain list, every one with its form: what a server without the nearby view shows. */
function Lots({ lang, lots, b }: { lang: RLang; lots: any[]; b: Bidding }) {
  return (
    <div className="role-block">
      <h3>{tr(lang, 'l_head')}</h3>
      {lots.length === 0 && <p className="muted">{tr(lang, 'l_none')}</p>}
      {lots.map((l, i) => <div key={l.lot_id} className="lot"><LotBid lang={lang} l={l} b={b} head rulesOpen={i === 0} /></div>)}
    </div>
  )
}

/** Lots near him, nearest first: the hero of his screen. The nearby view (any crop the farmer agreed to share, open or
 * coming up) is merged with the open-lots list by lot id, so a lot shows once and its bid form keeps the open list's
 * terms. A server without the nearby view gets the plain open-lots list, quietly. */
function Near({ lang, active, act, home, deals }: { lang: RLang; active: boolean; act: Act; home?: string; deals: DealRows | null }) {
  const b = useBidForm(act, home)
  const [lots, setLots] = useState<any[]>([])
  const [near, setNear] = useState<{ of: string; today?: string; snapshot_note: string; lots: NearbyLot[] } | null>(null)
  const [plain, setPlain] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  // finding a lot fast: one crop (or the crops he buys), and the order he wants them in
  const [cropF, setCropF] = useState<string>('all')
  const [sortBy, setSortBy] = useState<'near' | 'ready' | 'big'>('near')
  const f = useCallback(() => {
    api.buyerLots().then(setLots).catch(() => {})
    api.buyerNearby().then((x) => { setNear(x); setPlain(false) }).catch((e) => { if (e?.missing) setPlain(true) })
  }, [])
  usePoll(f, 3000, active)
  if (plain) return <Lots lang={lang} lots={lots} b={b} />

  const byId = new Map(lots.map((l) => [l.lot_id, l]))
  const all = near?.lots ?? []
  const cropsHere = [...new Set(all.map((x) => x.crop))]
  const anyMine = all.some((x) => x.you_buy_this_crop)
  const listed = all.filter((x) => cropF === 'all' || (cropF === 'mine' ? x.you_buy_this_crop : x.crop === cropF))
    .sort((p, q) => sortBy === 'big' ? q.quantity_qtl - p.quantity_qtl
      : sortBy === 'ready' ? (p.harvest_date ?? '9999').localeCompare(q.harvest_date ?? '9999') || p.distance_km - q.distance_km
      : p.distance_km - q.distance_km)
  // an open lot the nearby view did not carry still shows, after the ones with a distance
  const extra = lots.filter((l) => !all.some((x) => x.lot_id === l.lot_id))
  return (
    <div className="role-block near">
      <div className="near-head">
        <h3>{tr(lang, 'nb_head')}</h3>
        {near && <span className="muted">{tr(lang, 'nb_sub', { mandi: near.of })}</span>}
      </div>
      {deals && <p className="note quiet">{tr(lang, 'dl_rule')}</p>}
      {near && (all.length > 3 || cropF !== 'all') && <div className="near-find">
        <div className="chips" role="group" aria-label={tr(lang, 'nb_f_all')}>
          <button type="button" className={'chip' + (cropF === 'all' ? ' on' : '')} aria-pressed={cropF === 'all'} onClick={() => setCropF('all')}>{tr(lang, 'nb_f_all')} · {all.length}</button>
          {anyMine && <button type="button" className={'chip' + (cropF === 'mine' ? ' on' : '')} aria-pressed={cropF === 'mine'} onClick={() => setCropF('mine')}>{tr(lang, 'nb_f_mine')}</button>}
          {cropsHere.map((c) => <button type="button" key={c} className={'chip' + (cropF === c ? ' on' : '')} aria-pressed={cropF === c} onClick={() => setCropF(c)}>{crop(lang, c)} · {all.filter((x) => x.crop === c).length}</button>)}
        </div>
        <div className="seg small near-sort" role="group">
          {(['near', 'ready', 'big'] as const).map((s) => <button type="button" key={s} className={sortBy === s ? 'on' : ''} aria-pressed={sortBy === s} onClick={() => setSortBy(s)}>{tr(lang, ('nb_s_' + s) as RKey)}</button>)}
        </div>
      </div>}
      {!near ? <p className="muted">{tr(lang, 'loading')}</p> : all.length === 0 && extra.length === 0 ? <p className="muted">{tr(lang, 'nb_none')}</p> : null}
      {near && !listed.length && all.length > 0 && <p className="muted">{tr(lang, 'nb_none')}</p>}
      {near && <ol className="near-list">
        {listed.map((x) => {
          const l = byId.get(x.lot_id)
          const isOpen = open === x.lot_id
          const bidding = x.state === 'open_for_bids'
          return (
            <li key={x.lot_id} className={'near-lot' + (isOpen ? ' on' : '') + (bidding ? ' is-open' : '')}>
              <button className="near-main" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : x.lot_id)}>
                <span className="near-km"><b>{n(Math.round(x.distance_km))}</b><small>{tr(lang, 'km_unit')}</small></span>
                <span className="near-what">
                  <span className="near-title"><b>{tr(lang, 'qtl_crop', { qtl: x.quantity_qtl, crop: crop(lang, x.crop) })}</b>{x.acres ? <span className="muted"> · {acresOf(lang, x.acres)}</span> : null}</span>
                  <span className="near-meta">{area(lang, x.area)} · {x.harvest_date ? <>{tr(lang, 'nb_harvest', { date: plainDate(lang, x.harvest_date) })}, <b>{whenHarvest(lang, x.harvest_date, near.today)}</b></> : tr(lang, 'nb_no_date')}</span>
                  <span className="near-meta">{tr(lang, 'nb_freight', { rs: n(Math.round(x.freight_per_qtl_to_you)) })} <span className="est">{tr(lang, 'est')}</span></span>
                  <span className="near-tags">
                    <span className={'tag ' + (bidding ? 's-open' : 's-coming')}>{tr(lang, bidding ? 'tag_open' : 'tag_coming')}</span>
                    {x.your_bid && <span className="tag s-accepted">{tr(lang, 'tag_your_bid')}</span>}
                    {deals && <VisitTag lang={lang} row={deals.byLot[x.lot_id]} />}
                    {!x.you_buy_this_crop && <span className="tag s-other">{tr(lang, 'tag_not_yours')}</span>}
                  </span>
                </span>
                <span className="near-chev" aria-hidden="true" />
              </button>
              {isOpen && (
                <div className="near-body">
                  {deals ? <DealLot lang={lang} lot={x} row={deals.byLot[x.lot_id]} mandis={b.mandis} home={home} reload={deals.reload} />
                    : bidding && l ? <LotBid lang={lang} l={l} b={b} rulesOpen /> : bidding ? <p className="muted">{tr(lang, 'loading')}</p> : <p className="muted">{tr(lang, 'nb_coming_note')}</p>}
                </div>
              )}
            </li>
          )
        })}
      </ol>}
      {near && extra.map((l) => <div key={l.lot_id} className="lot"><LotBid lang={lang} l={l} b={b} head /></div>)}
    </div>
  )
}

const STEPS_BELE = ['awaiting_payin', 'truck_booked', 'truck_accepted', 'picked_up', 'settled'] as const
const STEPS_OWN = ['awaiting_payin', 'picked_up', 'settled'] as const
// how many steps of the line are behind him for each delivery status (the next one is the one being waited on)
const REACHED_BELE: Record<string, number> = { awaiting_payin: 0, truck_booked: 2, truck_accepted: 3, picked_up: 4, settled: 5 }
const REACHED_OWN: Record<string, number> = { awaiting_payin: 0, truck_booked: 1, truck_accepted: 1, picked_up: 2, settled: 3 }
// weigh first: weighed at the weighbridge with the farmer BEFORE he pays; the lorry leaves after his money is in
const STEPS_BELE_WF = ['weighing', ...STEPS_BELE] as const
const STEPS_OWN_WF = ['weighing', ...STEPS_OWN] as const
const REACHED_BELE_WF: Record<string, number> = { weighing: 0, awaiting_payin: 1, truck_booked: 3, truck_accepted: 4, picked_up: 5, settled: 6 }
const REACHED_OWN_WF: Record<string, number> = { weighing: 0, awaiting_payin: 1, truck_booked: 2, truck_accepted: 2, picked_up: 3, settled: 4 }
const STEP_LABEL: Record<string, RKey> = { weighing: 'st_weigh', awaiting_payin: 'st_payin', truck_booked: 'st_booked', truck_accepted: 'st_accepted', picked_up: 'st_picked', settled: 'st_settled' }

function WonLots({ lang, active, act, machines, deal }: { lang: RLang; active: boolean; act: Act; machines: boolean; deal: boolean }) {
  const [won, setWon] = useState<Won[] | null>(null)
  const [missing, setMissing] = useState(false)
  // his held payments (levels/escrow), by lot; a server without them shows the won lots as before
  const [money, setMoney] = useState<Record<string, BuyerMoney>>({})
  const f = useCallback(() => {
    api.buyerWon().then((w) => { setWon(Array.isArray(w) ? w : []); setMissing(false) }).catch((e) => { if (e?.missing) setMissing(true) })
    roles.escrowBuyer().then((x) => setMoney(Object.fromEntries(x.lots.map((r) => [r.lot_id, r])))).catch(() => {})
  }, [])
  usePoll(f, 4000, active)
  return (
    <div className="role-block">
      <h3>{tr(lang, deal ? 'md_track' : 'w_head')}</h3>
      {missing ? <NotHere lang={lang} /> : won === null ? <p className="muted">{tr(lang, 'loading')}</p> : won.length === 0 ? <p className="muted">{tr(lang, 'w_none')}</p> : won.map((w) => {
        const d = w.delivery
        const wf = !!w.weigh
        const steps: readonly string[] = wf ? (w.truck === 'own' ? STEPS_OWN_WF : STEPS_BELE_WF) : (w.truck === 'own' ? STEPS_OWN : STEPS_BELE)
        // a Bele truck is held by the standby until a registered transporter accepts: "truck booked", then "accepted"
        const reached = (wf ? (w.truck === 'own' ? REACHED_OWN_WF : REACHED_BELE_WF) : (w.truck === 'own' ? REACHED_OWN : REACHED_BELE))[d?.status ?? 'awaiting_payin'] ?? 0
        const payin = w.payin
        return (
          <div key={w.lot_id} className="lot won">
            <div className="lot-h"><b>{tr(lang, 'qtl_crop', { qtl: w.quantity_qtl, crop: crop(lang, w.crop) })}</b><span className="muted">{area(lang, w.area)}</span></div>
            {w.village_cluster && <div className="won-village">{tr(lang, 'w_village', { village: w.village_cluster })}</div>}
            <div className="won-nums">
              <span>{tr(lang, 'w_price', { p: n(w.price_per_qtl) })}</span>
              <span><b>{tr(lang, 'w_pay', { amt: rsPaise(w.amount_paise) })}</b></span>
            </div>
            <div className="won-line">
              <span>{payin?.received ? tr(lang, 'w_paid', { date: payin.received_at ? day(lang, payin.received_at) : '' }) : payin?.due_at ? tr(lang, 'w_due', { date: day(lang, payin.due_at) }) : tr(lang, 'w_wait')}</span>
              {payin?.simulated && !deal && <span className="sim-tag">{tr(lang, 'sim')}</span>}
            </div>
            <div className="won-line">
              <Truck size={16} /><span>{w.truck === 'own' ? tr(lang, 'w_truck_own') : tr(lang, 'w_truck_bele')}{d?.transporter === 'registered' ? ` · ${tr(lang, 'w_registered')}` : d?.transporter === 'standby_simulated' ? ` · ${tr(lang, 'w_standby')}` : ''}</span>
              {d?.transporter === 'standby_simulated' && <span className="sim-tag">{tr(lang, 'sim')}</span>}
            </div>
            {d?.pickup_at && d.status !== 'picked_up' && d.status !== 'settled' && <div className="muted">{tr(lang, 'w_loading', { when: `${day(lang, d.pickup_at)} ${d.pickup_at.slice(11, 16)}` })}</div>}
            {d?.weighed_qtl != null && <div className="muted">{tr(lang, 'w_weighed', { qtl: d.weighed_qtl })}{d.moisture_pct != null ? `, ${tr(lang, 'w_moist', { pct: d.moisture_pct })}` : ''}</div>}
            {d?.status === 'cancelled'
              ? <p className="stopped">{tr(lang, 'w_cancelled')}</p>
              : <ol className="mini-track" aria-label={tr(lang, 'w_head')}>
                  {steps.map((s, i) => <li key={s} className={i < reached ? 'done' : i === reached ? 'now' : ''}>{tr(lang, STEP_LABEL[s])}</li>)}
                </ol>}
            {w.weigh && d?.status === 'weighing' && <WonWeighing lang={lang} lot={w.lot_id} wg={w.weigh} act={act} reload={f} />}
            <HeldPayment lang={lang} lot={w.lot_id} m={money[w.lot_id]} act={act} reload={f} deal={deal} />
            {machines && d?.status !== 'cancelled' && d?.status !== 'picked_up' && d?.status !== 'settled' && <WonHarvest lang={lang} w={w} act={act} />}
          </div>
        )
      })}
    </div>
  )
}

/** Weigh first: his harvest day. He (or a man he sends) taps that he is at the field; the farmer cuts only after that;
 * they weigh together and he types the net weight off the slip. When it matches the farmer's, his pay-in is due on
 * that weight (rate x net), and the lorry leaves once it is in. */
function WonWeighing({ lang, lot, wg, act, reload }: { lang: RLang; lot: string; wg: WonWeigh; act: Act; reload: () => void }) {
  const [busy, once] = useOnce()
  const [rep, setRep] = useState('')
  const [phone, setPhone] = useState('')
  const [net, setNet] = useState('')
  const q = Number(asciiDigits(net).replace(',', '.'))
  const both = wg.farmer_here && wg.buyer_here
  const when = `${day(lang, wg.arrive_by)} ${new Date(wg.arrive_by).toLocaleTimeString(RLOCALE[lang], { hour: 'numeric', minute: '2-digit' })}`
  const here = () => once(async () => {
    await act(api.buyerHere(lot, { ...(rep.trim() ? { rep_name: rep.trim() } : {}), ...(/^[6-9]\d{9}$/.test(phone) ? { rep_phone: phone } : {}) }))
    reload()
  })
  const send = () => once(async () => { if (q > 0) { await act(api.buyerWeight(lot, Math.round(q * 100) / 100)); setNet(''); reload() } })
  return (
    <div className="won-weigh">
      <div className="won-line"><Harvester size={16} /><b>{tr(lang, 'bw_title')}</b></div>
      <p className="muted">{tr(lang, 'bw_about', { rate: rsPaise(wg.price_per_qtl * 100), amt: rsPaise(wg.estimated_gross_paise) })}</p>
      {!wg.buyer_here && <>
        <p>{tr(lang, 'bw_be_there', { when })}</p>
        <label>{tr(lang, 'bw_rep_name')}<input value={rep} maxLength={60} onChange={(e) => setRep(e.target.value)} /></label>
        <label>{tr(lang, 'bw_rep_phone')}<input inputMode="numeric" value={phone} onChange={(e) => setPhone(asciiDigits(e.target.value).replace(/\D/g, '').slice(0, 10))} /></label>
        <button className="primary" disabled={busy} onClick={here}>{tr(lang, 'bw_here')}</button>
      </>}
      {wg.buyer_here && !wg.farmer_here && <p className="muted" role="status">{tr(lang, 'bw_wait_farmer')}</p>}
      {both && <p role="status">{tr(lang, 'bw_cut')}</p>}
      {both && wg.mismatches > 0 && wg.your_entry == null && <p className="stopped" role="alert">{tr(lang, 'bw_mismatch')}</p>}
      {both && wg.slip && wg.your_entry == null && (
        <form onSubmit={(e) => { e.preventDefault(); send() }}>
          <label>{tr(lang, 'bw_type')}<input inputMode="decimal" value={net} onChange={(e) => setNet(e.target.value)} /></label>
          <button className="primary" type="submit" disabled={busy || !(q > 0)}>{tr(lang, 'bw_send')}</button>
        </form>
      )}
      {both && wg.your_entry != null && <p className="muted" role="status">{tr(lang, 'bw_sent', { qtl: wg.your_entry })}</p>}
      {both && wg.slip && <p className="muted"><span className="sim-tag">{tr(lang, 'sim')}</span> {tr(lang, 'bw_slip_sim', { qtl: wg.slip.net_qtl })}</p>}
    </div>
  )
}

/** The harvest of a lot the farmer chose him for. The lot's booking is read from the server, whoever made it: when the
 * farmer (or he) already has a machine requested, accepted or done, the status shows instead of the Book action. With
 * none, he may book one (then he pays the owner, outside the slip) while the harvest date is still ahead. It is asked
 * again when the won row's booking changes (that row is polled). A server without machines: nothing. */
function WonHarvest({ lang, w, act }: { lang: RLang; w: Won; act: Act }) {
  const [busy, once] = useOnce()
  const [hm, setHm] = useState<HarvestMachines | null>(null)
  const [opened, setOpened] = useState(false)
  const load = useCallback(() => api.harvestMachines(w.lot_id).then(setHm).catch(() => {}), [w.lot_id])
  useEffect(() => { load() }, [load, w.harvest?.status, w.harvest?.date])
  const when = hm?.harvest_date ?? w.harvest_date ?? null
  const acres = hm?.acres ?? w.acres ?? null
  // the server's booking; before the list has come back, the won row's own line
  const bk = hm?.booking ?? null
  const hv = bk ?? (w.harvest ? { status: w.harvest.status, date: w.harvest.date, booked_by: w.harvest.booked_by } : null)
  if (!hv && (!when || daysTo(when, w.today) < 0)) return null
  const book = (id: string) => once(async () => {
    const r = await act(api.bookHarvest({ lot: w.lot_id, machine_id: id, date: when!, acres: acres ?? 0 }))
    if (r?.booking_id) { setOpened(false); await load() }
  })
  const cancel = () => once(async () => { if (bk) { await act(api.cancelHarvest(bk.booking_id, w.lot_id)); await load() } })
  return (
    <div className="won-harvest">
      {when && <div className="won-line"><Harvester size={16} /><span>{tr(lang, 'w_harvest', { date: plainDate(lang, when) })}, {whenHarvest(lang, when, w.today, hv?.status === 'done')}{acres ? ` · ${acresOf(lang, acres)}` : ''}</span></div>}
      {hv ? <>
        <div className="won-line">
          <span>{bk ? tr(lang, 'w_booked', { name: bk.machine.name, date: plainDate(lang, bk.date) }) : tr(lang, 'w_booked_day', { date: plainDate(lang, hv.date) })}</span>
          <span className={'tag s-' + hv.status}>{tr(lang, ('ms_' + hv.status) as RKey)}</span>
        </div>
        <p className="muted">{hv.booked_by === 'farmer' ? tr(lang, 'w_by_farmer') : <>{tr(lang, 'w_by_you')} {cap(bk?.payment_note) || tr(lang, 'w_book_pay')}</>}</p>
        {bk && hv.booked_by === 'buyer' && hv.status === 'requested' && <button className="link-btn" disabled={busy} onClick={cancel}>{tr(lang, 'w_book_cancel')}</button>}
      </> : !opened ? <button className="ghost" onClick={() => setOpened(true)}>{tr(lang, 'w_book')}</button> : <>
        {(hm?.machines ?? []).length === 0 ? <p className="muted">{tr(lang, 'w_book_none')}</p> : (
          <ul className="machine-list">
            {hm!.machines.map((m) => (
              <li key={m.machine_id}>
                <span className="machine-what"><b>{m.name}</b><span className="muted">{tr(lang, KIND[m.kind] ?? 'mk_combine_harvester')} · {tr(lang, 'w_machine_line', { km: n(Math.round(m.distance_km)), rate: n(m.rate_rupees_per_acre) })}</span>
                  {m.est_hire_rupees != null && acres ? <span className="muted">{tr(lang, 'w_machine_est', { amt: n(m.est_hire_rupees), acres })}</span> : null}</span>
                <button className="btn" disabled={busy || !acres} onClick={() => book(m.machine_id)}>{tr(lang, 'w_book_this')}</button>
              </li>
            ))}
          </ul>
        )}
        <p className="muted">{tr(lang, 'w_book_pay')}</p>
      </>}
    </div>
  )
}

/** "Ask a person to call me": the JanAI Cafe's call list, in the buyer's language. No machine places the call. */
function BuyerCallMe({ lang }: { lang: RLang }) {
  const [state, setState] = useState<'idle' | 'busy' | 'open' | 'err'>('idle')
  if (state === 'open') return <p className="r-ok small">{tr(lang, 'b_call_open')}</p>
  return (
    <div className="r-row">
      <button className="ghost" disabled={state === 'busy'} onClick={async () => {
        setState('busy')
        try { await roles.buyerCallMe('other'); setState('open') } catch { setState('err') }
      }}><Person size={18} />{tr(lang, 'b_call_me')}</button>
      {state === 'err' && <span className="small stopped-soft">{tr(lang, 'b_call_err')}</span>}
    </div>
  )
}

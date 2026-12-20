// The buyer's level screens: his identity on file, his needs by voice or text (read back, his yes), his agent (lots
// that match a need, his private ceiling, the bid code proposes and his one tap), a lot's quality summary, today's
// researched prices near him, and the held payment on a lot he won (confirm delivered, cancel with the charge shown
// first). Every figure is computed by the server's code. The agent never bids on its own.
import { createContext, useContext, useCallback, useEffect, useState } from 'react'
import { asciiDigits } from './i18n/words'
import { CROP_EN } from './api'
import { CodeShownIn } from './Login'
import { cropName, t, type Key } from './i18n'
import { place } from './i18n/places'
import { RLOCALE, tr, type RKey, type RLang } from './i18n/roles'
import { roles, type Account, type Agent, type AgentLot, type AgentNeed, type BuyerMoney, type LotQuality, type NeedDraft, type Prices } from './apiRoles'
import { decimal, acresOf, dmy, errText, Fallback, paise, Refusal, rupees, SpeakOrType, usePoll, word } from './RoleBits'
import { DealLot, type DealRows } from './BuyerDeal'
import { useOnce } from './RoleKit'

type Act = (p: Promise<any>) => Promise<any>
const crop = (lang: RLang, c: string) => (lang === 'en' ? CROP_EN[c] ?? c : cropName(c, lang))
const area = (lang: RLang, a: string) => { const m = /^near (.+)$/.exec(a || ''); return m ? tr(lang, 'near', { mandi: m[1] }) : a }
const shortDate = (lang: RLang, iso: string) => new Date(iso.slice(0, 10) + 'T00:00:00').toLocaleDateString(RLOCALE[lang], { day: 'numeric', month: 'short' })
const n = (x: number) => Number(x).toLocaleString('en-IN')

// ---------------------------------------------------------------- identity on file

const FIELD: Record<string, RKey> = { phone: 'bi_phone', bank_account: 'bi_bank', licence: 'bi_licence' }
export function BuyerIdentity({ lang }: { lang: RLang }) {
  const [acc, setAcc] = useState<Account | null>(null)
  const [missing, setMissing] = useState(false)
  const [f, setF] = useState({ phone: '', code: '', bank_account: '', licence: '' })
  const [sms, setSms] = useState<string | null>(null)
  const [sent, setSent] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [busy, once] = useOnce()
  const load = useCallback(() => roles.account().then((a) => { setAcc(a); setMissing(false) }).catch((e) => { if (e?.missing) setMissing(true) }), [])
  useEffect(() => { load() }, [load])
  if (missing) return null
  const reset = () => { setSent(false); setSms(null); setErr(null); setF({ ...f, code: '' }) }
  const id = acc?.identity
  const linked = !!(id && (id.phone_last4 || id.bank_account_last4 || id.licence_last4))
  const code = () => once(async () => {
    setErr(null)
    try { const r = await roles.identityOtp(f.phone.trim()); setSent(true); setSms(r.simulated_sms ?? null) } catch (e) { setErr(errText(e)) }
  })
  const link = () => once(async () => {
    setErr(null)
    try { setAcc(await roles.linkIdentity({ phone: f.phone.trim(), code: f.code.trim(), bank_account: f.bank_account.trim(), licence: f.licence.trim() })) }
    catch (e: any) { setErr(e?.code === 'BAD_CODE' && ['wrong', 'expired', 'locked'].includes(e.data?.reason)
      ? t(lang, ('otp_' + e.data.reason) as Key) : e?.code === 'DUPLICATE_IDENTITY' && e?.data?.field ? tr(lang, 'bi_dupe', { field: word(lang, FIELD, e.data.field) }) : errText(e)) }
  })
  return (
    <div className="role-block">
      <h3>{tr(lang, 'bi_head')}</h3>
      {acc && <p className="muted">{tr(lang, 'bi_account', { name: acc.name, mandi: acc.mandi })} <span className={'tag s-' + (acc.status === 'active' ? 'open' : acc.status === 'pending' ? 'coming' : 'declined')}>{word(lang, { active: 'bi_active', pending: 'bi_pending', rejected: 'bi_rejected' }, acc.status)}</span></p>}
      {linked ? (
        <ul className="r-facts">
          <li><span>{tr(lang, 'bi_phone')}</span><b>{tr(lang, 'bi_ends', { last4: id!.phone_last4 ?? '?' })}</b></li>
          <li><span>{tr(lang, 'bi_bank')}</span><b>{tr(lang, 'bi_ends', { last4: id!.bank_account_last4 ?? '?' })}</b></li>
          <li><span>{tr(lang, 'bi_licence')}</span><b>{tr(lang, 'bi_ends', { last4: id!.licence_last4 ?? '?' })}</b></li>
        </ul>
      ) : <>
        <p className="muted">{tr(lang, 'bi_why')}</p>
        <div className="bid-form one">
          <label>{tr(lang, 'bi_phone')}<input inputMode="tel" autoComplete="tel" maxLength={10} disabled={sent || busy} value={f.phone} onChange={(e) => setF({ ...f, phone: asciiDigits(e.target.value).replace(/\D/g, '') })} /></label>
        </div>
        {!sent ? <button className="btn r-main" disabled={busy || !/^[6-9]\d{9}$/.test(f.phone)} onClick={code}>{tr(lang, 'bi_send_code')}</button> : <>
          <CodeShownIn sms={sms} tl={(k, vars) => t(lang, k, vars)} dl={lang} />
          <button className="ghost" disabled={busy} onClick={reset}>{t(lang, 'login_change_number')}</button>
          <div className="bid-form one">
            <label>{tr(lang, 'bi_code')}<input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={f.code} onChange={(e) => setF({ ...f, code: asciiDigits(e.target.value).replace(/\D/g, '') })} /></label>
            <label>{tr(lang, 'bi_bank')}<input inputMode="numeric" autoComplete="off" value={f.bank_account} onChange={(e) => setF({ ...f, bank_account: asciiDigits(e.target.value) })} /></label>
            <label>{tr(lang, 'bi_licence')}<input autoComplete="off" autoCapitalize="characters" value={f.licence} onChange={(e) => setF({ ...f, licence: asciiDigits(e.target.value) })} /></label>
          </div>
          <button className="btn r-main" disabled={busy || f.code.length !== 6 || !f.bank_account.trim() || !f.licence.trim()} onClick={link}>{tr(lang, 'bi_link')}</button>
        </>}
      </>}
      <Refusal msg={err} />
    </div>
  )
}

// ---------------------------------------------------------------- needs by voice or text

export function BuyerNeedVoice({ lang, done }: { lang: RLang; done: () => void }) {
  const [busy, once] = useOnce()
  const [d, setD] = useState<NeedDraft | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [posted, setPosted] = useState<string | null>(null)
  const draft = (x: { audio?: Blob; text?: string }) => once(async () => {
    setErr(null); setPosted(null); setD(null)
    try { setD(await roles.needDraft({ ...x, lang })) } catch (e) { setErr(errText(e)) }
  })
  const answer = (yes: boolean) => once(async () => {
    if (!d?.draft_id) return
    try { const r = await roles.needConfirm(d.draft_id, yes); setD(null); if (r.posted) { setPosted(r.message || tr(lang, 'bn_posted')); done() } } catch (e) { setErr(errText(e)) }
  })
  return (
    <div className="r-card">
      <b>{tr(lang, 'bn_head')}</b>
      <SpeakOrType lang={lang} hint={tr(lang, 'bn_hint')} busy={busy} send={draft} />
      <Refusal msg={err} />
      {d && <Fallback x={d} lang={lang} />}
      {d && !d.complete && <p className="note">{d.message} {d.missing.length ? tr(lang, 'bn_missing', { what: d.missing.map((m) => word(lang, { crop: 'f_crop', quantity_qtl: 'f_quintal', week: 'f_week' }, m)).join(', ') }) : ''}</p>}
      {d?.complete && d.draft && (
        <div className="r-readback">
          <span className="muted">{tr(lang, 'bn_readback')}</span>
          <b>{d.read_back}</b>
          {d.heard && <span className="muted">{tr(lang, 'bn_heard', { words: d.heard })}</span>}
          <span className="muted">{d.no_price || tr(lang, 'bn_no_price')}</span>
          <div className="r-row">
            <button className="btn r-main" disabled={busy} onClick={() => answer(true)}>{tr(lang, 'bn_yes')}</button>
            <button className="ghost" disabled={busy} onClick={() => answer(false)}>{tr(lang, 'bn_no')}</button>
          </div>
        </div>
      )}
      {posted && <p className="r-ok">{posted}</p>}
    </div>
  )
}

// ---------------------------------------------------------------- the agent

const NONE: Record<string, RKey> = { no_ceiling_set: 'ba_none_ceiling', round_not_open: 'ba_none_round', no_market_price_at_your_mandi: 'ba_none_price', ceiling_below_the_price_band: 'ba_none_band' }
const AgentDeals = createContext<DealRows | null>(null)
export function BuyerAgentView({ lang, active, act, bump, deals }: { deals: DealRows | null; lang: RLang; active: boolean; act: Act; bump: number }) {
  const [a, setA] = useState<Agent | null>(null)
  const [missing, setMissing] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const f = useCallback(() => { roles.agent(lang).then((x) => { setA(x); setErr(null) }).catch((e) => { if (e?.missing) setMissing(true); else setErr(errText(e)) }) }, [lang])
  usePoll(f, 5000, active)
  useEffect(() => { f() }, [bump, f])
  if (missing) return <p className="muted not-here">{tr(lang, 'not_here')}</p>
  return (
    <div className="role-block">
      <h3>{tr(lang, 'ba_head')}</h3>
      <p className="note quiet">{tr(lang, 'ba_never')}</p>
      <Refusal msg={err} />
      <AgentDeals.Provider value={deals}>
        {!a ? <p className="muted">{tr(lang, 'loading')}</p> : a.needs.length === 0 ? <p className="muted">{tr(lang, 'ba_no_needs')}</p> : a.needs.map((nd) => <AgentNeedCard key={nd.need_id} lang={lang} nd={nd} act={act} reload={f} />)}
      </AgentDeals.Provider>
      {a?.explanation && <div className="r-explain"><span className="muted">{tr(lang, 'ba_says')}</span> {a.explanation.text}<Fallback x={a.explanation} lang={lang} /></div>}
      {a && <details className="terms"><summary>{tr(lang, 'ba_rules')}</summary><p>{lang === 'en' ? a.rank_rule : tr(lang, 'ba_rank_rule')}</p><p>{lang === 'en' ? a.proposal_rule : tr(lang, 'ba_proposal_rule')}</p></details>}
    </div>
  )
}

function AgentNeedCard({ lang, nd, act, reload }: { lang: RLang; nd: AgentNeed; act: Act; reload: () => void }) {
  const [busy, once] = useOnce()
  const [ceil, setCeil] = useState(nd.your_max_landed_price_per_qtl != null ? String(nd.your_max_landed_price_per_qtl) : '')
  useEffect(() => { if (nd.your_max_landed_price_per_qtl != null) setCeil(String(nd.your_max_landed_price_per_qtl)) }, [nd.your_max_landed_price_per_qtl])
  const amount = decimal(ceil, 2)
  const valid = amount > 0 && amount < 100000
  const save = (v: number | null) => once(async () => { await act(roles.ceiling(nd.need_id, v)); if (v === null) setCeil(''); reload() })
  return (
    <div className="lot r-need">
      <div className="lot-h"><b>{tr(lang, 'qtl_crop', { qtl: nd.quantity_qtl, crop: crop(lang, nd.crop) })}</b><span className="muted">{tr(lang, 'week_of', { date: shortDate(lang, nd.week_start) })}</span></div>
      <div className="r-ceiling">
        <label>{tr(lang, 'ba_ceiling')}<input inputMode="decimal" value={ceil} placeholder="₹" onChange={(e) => setCeil(asciiDigits(e.target.value))} /></label>
        <button className="btn" disabled={busy || !valid || amount === nd.your_max_landed_price_per_qtl} onClick={() => save(amount)}>{tr(lang, 'ba_ceiling_save')}</button>
      </div>
      {ceil && !valid && <p className="hint">{tr(lang, 'ba_ceiling')} (₹0.01-₹99,999.99)</p>}
      <p className="r-private">{tr(lang, 'ba_private')}{nd.your_max_landed_price_per_qtl != null && <> <button className="link-btn" disabled={busy} onClick={() => save(null)}>{tr(lang, 'ba_ceiling_clear')}</button></>}</p>
      {nd.lots.length === 0 ? <p className="muted">{tr(lang, 'ba_no_lots')}</p> : (
        <ol className="r-lots">{nd.lots.map((l) => <AgentLotRow key={l.lot_id} lang={lang} l={l} nd={nd} act={act} reload={reload} />)}</ol>
      )}
    </div>
  )
}

function AgentLotRow({ lang, l, nd, act, reload }: { lang: RLang; l: AgentLot; nd: AgentNeed; act: Act; reload: () => void }) {
  const [busy, once] = useOnce()
  const [placed, setPlaced] = useState(false)
  const deals = useContext(AgentDeals)
  const p = l.proposal
  const place = () => once(async () => { const r = await act(roles.place(l.lot_id, nd.need_id)); if (r?.placed) { setPlaced(true); reload() } })
  return (
    <li className="r-lot">
      <div className="r-lot-top">
        <span className="near-km"><b>{n(Math.round(l.distance_km))}</b><small>{tr(lang, 'km_unit')}</small></span>
        <span className="near-what">
          <span className="near-title"><b>{tr(lang, 'qtl_crop', { qtl: l.quantity_qtl, crop: crop(lang, l.crop) })}</b>{l.acres ? <span className="muted"> · {acresOf(lang, l.acres)}</span> : null}</span>
          <span className="near-meta">{area(lang, l.area)} · {l.harvest_date ? tr(lang, 'nb_harvest', { date: shortDate(lang, l.harvest_date) }) : tr(lang, 'nb_no_date')}</span>
          <span className="near-tags">
            <span className={'tag ' + (l.state === 'open_for_bids' ? 's-open' : 's-coming')}>{tr(lang, l.state === 'open_for_bids' ? 'tag_open' : 'tag_coming')}</span>
            {(l.your_bid || placed) && <span className="tag s-accepted">{tr(lang, 'tag_your_bid')}</span>}
            <span className="tag s-other">{tr(lang, 'ba_rank', { n: l.rank })}</span>
          </span>
        </span>
      </div>
      <LotQualityLine lang={lang} lotId={l.lot_id} />
      {p.none ? <p className="muted">{word(lang, NONE, p.none)}</p> : (
        <div className="r-proposal">
          <span className="muted">{tr(lang, 'ba_proposal')}</span>
          <b className="r-big">{tr(lang, 'ba_price', { p: rupees(p.price_per_qtl) })}</b>
          <span>{tr(lang, 'ba_math', { freight: rupees(p.freight_per_qtl), landed: rupees(p.landed_per_qtl), qtl: p.quantity_qtl ?? 0 })} <span className="est">{tr(lang, 'est')}</span></span>
          <span className="muted">{tr(lang, p.capped_by === 'your_ceiling' ? 'ba_capped_you' : 'ba_capped_market')} {tr(lang, 'ba_own_truck')}</span>
          {deals && p.mandi
            ? <DealLot lang={lang} lot={l} proposed={p} row={deals.byLot[l.lot_id]} mandis={[p.mandi]} reload={deals.reload} />
            : <button className="btn r-main" disabled={busy} onClick={place}>{tr(lang, l.your_bid || placed ? 'ba_place_again' : 'ba_place')}</button>}
        </div>
      )}
    </li>
  )
}

// ---------------------------------------------------------------- a lot's quality summary

const SOURCE: Record<string, RKey> = { typed: 'bq_src_typed', ai_read: 'bq_src_ai', typed_cafe_resolved: 'bq_src_cafe', ai_read_cafe_resolved: 'bq_src_cafe' }
/** The lot's quality check, if the farmer made one: moisture, the suggested grade, sealed or not. No photo, no place. */
export function LotQualityLine({ lang, lotId }: { lang: RLang; lotId: string }) {
  const [q, setQ] = useState<LotQuality | null | 'none'>(null)
  useEffect(() => { roles.quality(lotId).then(setQ).catch(() => setQ('none')) }, [lotId])
  if (q === null) return null
  if (q === 'none') return <p className="r-quality none">{tr(lang, 'bq_none')}</p>
  return (
    <div className="r-quality">
      <span className="r-q-h"><b>{tr(lang, 'bq_head')}</b><span className="r-ai-tag">{tr(lang, 'bq_label')}</span></span>
      <span>{q.moisture_pct != null ? tr(lang, 'bq_moist', { pct: q.moisture_pct, how: word(lang, SOURCE, q.moisture_source) }) : tr(lang, 'bq_no_moist')}
        {q.suggested_grade ? ` · ${tr(lang, 'bq_grade', { g: q.suggested_grade.range })}` : ''}</span>
      <span>{q.sealed ? tr(lang, 'bq_sealed', { n: q.sample_no ?? '' }) : tr(lang, 'bq_not_sealed')}{q.in_review ? ` · ${tr(lang, 'bq_review')}` : ''}</span>
      <Fallback x={q.suggested_grade ?? q.moisture_ai} lang={lang} />
    </div>
  )
}

// ---------------------------------------------------------------- today's researched prices near him

export function BuyerPrices({ lang, crops, home }: { lang: RLang; crops: string[]; home?: string }) {
  const list = crops.length ? crops : ['maize']
  const [c, setC] = useState(list.includes('maize') ? 'maize' : list[0])
  const [p, setP] = useState<Prices | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [missing, setMissing] = useState(false)
  useEffect(() => {
    let current = true
    setP(null); setErr(null)
    // near his base mandi; a mandi the research store does not cover gets every market it has
    roles.prices('buyer', c, home, 100).catch((e) => { if (e?.status === 422) return roles.prices('buyer', c); throw e })
      .then((result) => { if (current) setP(result) }).catch((e) => { if (!current) return; if (e?.missing) setMissing(true); else setErr(errText(e)) })
    return () => { current = false }
  }, [c, home])
  if (missing) return null
  return (
    <div className="role-block">
      <h3>{tr(lang, 'bp_head')}</h3>
      {list.length > 1 && <div className="seg small r-crops" role="group" aria-label={tr(lang, 'f_crop')}>
        {list.map((x) => <button key={x} className={c === x ? 'on' : ''} aria-pressed={c === x} onClick={() => setC(x)}>{crop(lang, x)}</button>)}
      </div>}
      <Refusal msg={err} />
      {!p ? !err && <p className="muted">{tr(lang, 'loading')}</p> : <>
        <div className="wts-src"><span className="snap-tag">{tr(lang, 'snapshot')}</span><b>{p.as_of ? tr(lang, 'bp_asof', { date: dmy(lang, p.as_of), age: n(p.age_days ?? 0) }) : tr(lang, 'bp_none_run')}</b></div>
        <ul className="r-prices">
          {p.markets.filter((m) => m.latest).map((m) => (
            <li key={m.market}>
              <span className="r-pm"><b>{place(lang, m.market)}</b><span className="muted">{m.distance_km != null ? tr(lang, 'bp_km', { km: n(Math.round(m.distance_km)) }) : m.district}</span></span>
              <span className="r-pp"><b>{rupees(m.latest!.modal_price_per_qtl)}</b><span className="muted">{tr(lang, 'bp_per_qtl')}</span></span>
              <span className="r-pd">{tr(lang, 'bp_on', { date: dmy(lang, m.latest!.obs_date) })}{m.latest!.estimate ? <> <span className="est">{tr(lang, 'est')}</span></> : <> <span className="tag s-open">{tr(lang, 'bp_reported')}</span></>}</span>
            </li>
          ))}
        </ul>
        {p.markets.every((m) => !m.latest) && <p className="muted">{tr(lang, 'bp_empty')}</p>}
        <p className="muted">{tr(lang, 'bp_note')}</p>
      </>}
    </div>
  )
}

/** The first card on his Lots tab, as on the farmer's home: today's price at his base mandi and the two nearest, from
 * the same researched prices as the Prices tab, so a buyer bids knowing what the yards paid. A tap opens Prices. */
export function BuyerTodayPrices({ lang, crops, home, open }: { lang: RLang; crops: string[]; home?: string; open: () => void }) {
  const c = crops.includes('maize') || crops.length === 0 ? 'maize' : crops[0]
  const [p, setP] = useState<Prices | null>(null)
  useEffect(() => {
    let current = true
    roles.prices('buyer', c, home, 100).catch((e) => { if (e?.status === 422) return roles.prices('buyer', c); throw e })
      .then((r) => { if (current) setP(r) }).catch(() => { /* no card without data; the Prices tab says why */ })
    return () => { current = false }
  }, [c, home])
  const rows = (p?.markets ?? []).filter((m) => m.latest)
  if (rows.length === 0) return null
  const mine = rows.find((m) => m.market === home)
  const near = rows.filter((m) => m !== mine).sort((a, b) => (a.distance_km ?? 1e9) - (b.distance_km ?? 1e9))
  const top = [...(mine ? [mine] : []), ...near].slice(0, 3)
  return (
    <button className="card today-prices" onClick={open}>
      <span className="tp-h">{tr(lang, 'bp_today', { crop: crop(lang, c) })}</span>
      <ul>
        {top.map((m) => (
          <li key={m.market}><span>{place(lang, m.market)}<small>{tr(lang, 'bp_on', { date: dmy(lang, m.latest!.obs_date) })}{m.latest!.estimate ? ' · ' + tr(lang, 'est') : ''}</small></span><b>{rupees(m.latest!.modal_price_per_qtl)}</b></li>
        ))}
      </ul>
      <span className="tp-all">{tr(lang, 'bp_all', { n: n(rows.length) })}</span>
    </button>
  )
}

// ---------------------------------------------------------------- held payment on a won lot

/** His money on one won lot: paid in, any refund, compensation, the drop confirm, and a cancel whose charge is
 * stated before he confirms (the server's own preview, the figure the cancel then applies). */
export function HeldPayment({ lang, lot, m, act, reload, deal }: { lang: RLang; lot: string; m: BuyerMoney | undefined; act: Act; reload: () => void; deal?: boolean }) {
  const [busy, once] = useOnce()
  const [asking, setAsking] = useState(false)
  if (!m) return null
  // with the deal lock his way out is "walk away" on My deals (the cost stated first); no second cancel here
  const pre = deal ? undefined : m.cancel_now
  const confirm = () => once(async () => { await act(roles.delivered(lot)); reload() })
  const cancel = () => once(async () => { const r = await act(roles.cancel(lot)); setAsking(false); if (r?.cancelled) reload() })
  return (
    <div className="r-held">
      <div className="won-line"><span><b>{tr(lang, 'bm_head')}</b></span><span className="sim-tag">{tr(lang, 'sim')}</span></div>
      <ul className="r-facts">
        <li><span>{tr(lang, 'bm_paid')}</span><b>{paise(m.paid_in_paise)}</b></li>
        {m.refunded_paise > 0 && <li><span>{tr(lang, 'bm_refund')}</span><b>{paise(m.refunded_paise)}</b></li>}
        {m.cancel_charge_paise > 0 && <li><span>{tr(lang, 'bm_charge_taken')}</span><b>{paise(m.cancel_charge_paise)}</b></li>}
        {m.compensation_paise > 0 && <li><span>{tr(lang, 'bm_comp')}</span><b>{paise(m.compensation_paise)}</b></li>}
      </ul>
      {m.confirm_drop_needed && <>
        <p className="note">{tr(lang, 'bm_drop_q')}</p>
        <button className="btn r-main" disabled={busy} onClick={confirm}>{tr(lang, 'bm_delivered')}</button>
      </>}
      {pre?.possible && !asking && <button className="ghost danger r-left" onClick={() => setAsking(true)}>{tr(lang, 'bm_cancel')}</button>}
      {pre?.possible && asking && (
        <div className="r-confirm" role="alertdialog" aria-label={tr(lang, 'bm_cancel')}>
          <b>{tr(lang, 'bm_cancel_q')}</b>
          <ul className="r-facts">
            <li><span>{tr(lang, 'bm_charge')}</span><b>{paise(pre.charge_paise)}</b></li>
            <li><span>{tr(lang, 'bm_back')}</span><b>{paise(pre.refund_paise)}</b></li>
          </ul>
          <p className="muted">{pre.registered_transporter ? tr(lang, 'bm_rule_reg', { pct: Math.round(pre.keep_pct * 100) }) : tr(lang, 'bm_rule_standby')} {tr(lang, 'bm_farmer')}</p>
          <div className="r-row">
            <button className="btn danger-btn" disabled={busy} onClick={cancel}>{tr(lang, 'bm_cancel_yes', { amt: paise(pre.charge_paise) })}</button>
            <button className="ghost" disabled={busy} onClick={() => setAsking(false)}>{tr(lang, 'bm_keep')}</button>
          </div>
        </div>
      )}
      {!pre && !deal && <p className="muted">{tr(lang, 'bm_no_preview')}</p>}
    </div>
  )
}

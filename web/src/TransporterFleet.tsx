// The transporter's level screens: his vehicles (form, or a sentence spoken or typed, read back, his confirm), the
// money on a job (secured from the moment the freight is held), proof at pickup and drop (photo, location, time,
// weighbridge slip, sample seal), his ledger (his hire and deposit only), his reliability score and return loads as a
// plain list. He never sees a price, a bid, dues or the buyer's name: the server does not send them.
import { useCallback, useEffect, useState } from 'react'
import { asciiDigits } from './i18n/words'
import { CROP_EN } from './api'
import { cropName } from './i18n'
import { place } from './i18n/places'
import { day, tr, type RKey, type RLang } from './i18n/roles'
import { roles, type JobM, type Ledger, type Money, type ReturnLoads, type Vehicle, type VehicleDraft, type VehicleIn } from './apiRoles'
import { decimal, spanOf, dmy, errText, Fallback, paise, PhotoPick, Refusal, SealInput, SpeakOrType, useLocation, usePoll, word } from './RoleBits'
import { useOnce } from './RoleKit'

const crop = (lang: RLang, c: string) => (lang === 'en' ? CROP_EN[c] ?? c : cropName(c, lang))
const hm = (iso: string) => (iso || '').slice(11, 16)
const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

// ---------------------------------------------------------------- money on a job

/** "Money secured ₹2,450" from the moment the buyer's freight is held; the deposit his accept would hold. */
export function JobMoney({ lang, m, big }: { lang: RLang; m?: Money | null; big?: boolean }) {
  if (!m) return null
  return (
    <div className={'r-money' + (big ? ' big' : '')}>
      {/* after the hire is paid out nothing is held any more: that is not "not secured yet" */}
      {m.money_secured ? <span className="r-secured">{tr(lang, 'tm_secured', { amt: paise(m.secured_paise) })}</span> : (m as any).paid_paise > 0 || m.deposit === 'returned' ? null : <span className="r-unsecured">{tr(lang, 'tm_not_secured')}</span>}
      {big && m.money_secured && <span className="r-secured-line">{tr(lang, 'tp_secured_first')}</span>}
      {m.held_payments && m.deposit && <span className="muted">{tr(lang, 'tm_deposit_' + m.deposit as RKey, { amt: paise(m.deposit_paise) })}</span>}
      {!m.held_payments && m.deposit_paise ? <span className="muted">{tr(lang, 'tm_deposit_would', { amt: paise(m.deposit_paise) })}</span> : null}
      {m.hire_released_paise > 0 && <span className="muted">{tr(lang, 'tm_released', { amt: paise(m.hire_released_paise) })}</span>}
      <span className="sim-tag">{tr(lang, 'sim')}</span>
    </div>
  )
}

// ---------------------------------------------------------------- vehicles

const VKIND: Record<string, RKey> = { LCV: 'vk_lcv', truck: 'vk_truck', 'tractor trolley': 'vk_tractor_trolley', pickup: 'vk_pickup', tempo: 'vk_tempo' }
/** a vehicle type in the screen's language; the value sent to the server stays the English word */
const kindName = (lang: RLang, k: string) => (VKIND[k] ? tr(lang, VKIND[k]) : k)
const FIELD: Record<string, RKey> = { kind: 'tv_kind', capacity_qtl: 'tv_cap', mandi: 'tv_base', rate_per_km_rupees: 'tv_rate', min_fare_rupees: 'tv_fare', free_from: 'tv_from', free_to: 'tv_to' }
const blank = (): Record<keyof VehicleIn, string> => {
  const t = new Date(), l = new Date(); l.setDate(t.getDate() + 30)
  return { kind: 'LCV', capacity_qtl: '', mandi: '', rate_per_km_rupees: '', min_fare_rupees: '', free_from: isoDay(t), free_to: isoDay(l) }
}
// the server's own limits (escrow params): a figure past them is named here before Save, not refused after it
const LIMIT: Partial<Record<keyof VehicleIn, (x: number) => boolean>> = {
  capacity_qtl: (x) => x > 0 && x <= 400, rate_per_km_rupees: (x) => x > 0 && x <= 200, min_fare_rupees: (x) => x >= 0 && x <= 100000,
}
const outOfRange = (f: Record<keyof VehicleIn, string>) =>
  (Object.keys(LIMIT) as (keyof VehicleIn)[]).filter((k) => f[k] !== '' && !LIMIT[k]!(decimal(f[k], k === 'capacity_qtl' ? undefined : 2)))
const toIn = (f: Record<keyof VehicleIn, string>): VehicleIn => ({ kind: f.kind, capacity_qtl: Number(f.capacity_qtl), mandi: f.mandi, rate_per_km_rupees: Number(f.rate_per_km_rupees), min_fare_rupees: Number(f.min_fare_rupees || 0), free_from: f.free_from, free_to: f.free_to })

export function TransporterVehicles({ lang, home, mandis }: { lang: RLang; home: string; mandis: string[] }) {
  const [list, setList] = useState<Vehicle[] | null>(null)
  const [kinds, setKinds] = useState<string[]>(['LCV', 'truck', 'tractor trolley', 'pickup', 'tempo'])
  const [missing, setMissing] = useState(false)
  const [mode, setMode] = useState<'voice' | 'form'>('voice')
  const load = useCallback(() => roles.vehicles().then((x) => { setList(x.vehicles); if (x.kinds?.length) setKinds(x.kinds) }).catch((e) => { if (e?.missing) setMissing(true) }), [])
  useEffect(() => { load() }, [load])
  if (missing) return <p className="muted not-here">{tr(lang, 'not_here')}</p>
  return (
    <div className="role-block">
      <h3>{tr(lang, 'tv_head')}</h3>
      {list === null ? <p className="muted">{tr(lang, 'loading')}</p> : list.length === 0 ? <p className="muted">{tr(lang, 'tv_none')}</p> : (
        <ul className="r-veh">{list.map((v) => (
          <li key={v.vehicle_id}>
            <b>{kindName(lang, v.kind)} · {tr(lang, 'tv_cap_q', { qtl: v.capacity_qtl })}</b>
            <span>{tr(lang, 'tp_base', { mandi: v.mandi })} · {tr(lang, 'tv_rate_line', { rate: paise(v.rate_per_km_paise), fare: paise(v.min_fare_paise) })}</span>
            <span className="muted">{tr(lang, 'tv_free', { from: dmy(lang, v.free_from), to: dmy(lang, v.free_to) })}</span>
          </li>
        ))}</ul>
      )}
      <p className="muted">{tr(lang, 'tv_rate_note')}</p>
      <div className="seg small" role="group" aria-label={tr(lang, 'tv_add')}>
        <button className={mode === 'voice' ? 'on' : ''} aria-pressed={mode === 'voice'} onClick={() => setMode('voice')}>{tr(lang, 'tv_by_voice')}</button>
        <button className={mode === 'form' ? 'on' : ''} aria-pressed={mode === 'form'} onClick={() => setMode('form')}>{tr(lang, 'tv_by_form')}</button>
      </div>
      {mode === 'voice' ? <VehicleVoice lang={lang} kinds={kinds} mandis={mandis} saved={load} /> : <VehicleForm lang={lang} kinds={kinds} mandis={mandis} home={home} saved={load} />}
    </div>
  )
}

function Fields({ lang, f, set, kinds, mandis }: { lang: RLang; f: Record<keyof VehicleIn, string>; set: (f: Record<keyof VehicleIn, string>) => void; kinds: string[]; mandis: string[] }) {
  const num = (k: keyof VehicleIn) => <label key={k}>{tr(lang, FIELD[k])}<input inputMode="decimal" value={f[k]} onChange={(e) => set({ ...f, [k]: asciiDigits(e.target.value) })} /></label>
  return (
    <div className="bid-form">
      <label>{tr(lang, 'tv_kind')}<select value={f.kind} onChange={(e) => set({ ...f, kind: e.target.value })}>{kinds.map((k) => <option key={k} value={k}>{kindName(lang, k)}</option>)}</select></label>
      {num('capacity_qtl')}
      <label>{tr(lang, 'tv_base')}<select value={f.mandi} onChange={(e) => set({ ...f, mandi: e.target.value })}><option value="" disabled>{tr(lang, 'tv_pick')}</option>{mandis.map((m) => <option key={m} value={m}>{place(lang, m)}</option>)}</select></label>
      {num('rate_per_km_rupees')}
      {num('min_fare_rupees')}
      <label>{tr(lang, 'tv_from')}<input type="date" value={f.free_from} onChange={(e) => set({ ...f, free_from: e.target.value })} /></label>
      <label>{tr(lang, 'tv_to')}<input type="date" value={f.free_to} min={f.free_from} onChange={(e) => set({ ...f, free_to: e.target.value })} /></label>
    </div>
  )
}

function VehicleForm({ lang, kinds, mandis, home, saved }: { lang: RLang; kinds: string[]; mandis: string[]; home: string; saved: () => void }) {
  const [busy, once] = useOnce()
  const [f, setF] = useState(() => ({ ...blank(), mandi: home }))
  const [err, setErr] = useState<string | null>(null)
  const [ok, setOk] = useState(false)
  const bad = outOfRange(f)
  const good = !bad.length && !!f.kind && Number(f.capacity_qtl) > 0 && !!f.mandi && Number(f.rate_per_km_rupees) > 0 && !!f.free_from && !!f.free_to && f.free_from <= f.free_to
  const go = () => once(async () => {
    setErr(null); setOk(false)
    try { await roles.addVehicle(toIn(f)); setOk(true); setF({ ...blank(), mandi: home }); saved() } catch (e) { setErr(errText(e)) }
  })
  return <>
    <Fields lang={lang} f={f} set={setF} kinds={kinds} mandis={mandis} />
    {f.free_from > f.free_to && <p className="stopped">{tr(lang, 'tv_from')} ≤ {tr(lang, 'tv_to')}</p>}
    {bad.length > 0 && <p className="stopped" role="alert">{tr(lang, 'tv_range')}</p>}
    <button className="btn r-main" disabled={busy || !good} onClick={go}>{tr(lang, 'tv_save')}</button>
    <Refusal msg={err} />
    {ok && <p className="r-ok">{tr(lang, 'tv_saved')}</p>}
  </>
}

function VehicleVoice({ lang, kinds, mandis, saved }: { lang: RLang; kinds: string[]; mandis: string[]; saved: () => void }) {
  const [busy, once] = useOnce()
  const [d, setD] = useState<VehicleDraft | null>(null)
  const [fill, setFill] = useState(blank())
  const [err, setErr] = useState<string | null>(null)
  const [ok, setOk] = useState<string | null>(null)
  const draft = (x: { audio?: Blob; text?: string }) => once(async () => {
    setErr(null); setOk(null); setD(null)
    try {
      const r = x.audio ? await roles.vehicleDraftAudio(x.audio, lang) : await roles.vehicleDraftText(x.text!, lang)
      setD(r)
      const g = r.draft ?? {}
      setFill({ ...blank(), ...Object.fromEntries(Object.entries(g).filter(([, v]) => v != null).map(([k, v]) => [k, String(v)])) })
    } catch (e) { setErr(errText(e)) }
  })
  const confirm = () => once(async () => {
    if (!d?.draft_id) return
    setErr(null)
    const full = toIn(fill)
    try { const r = await roles.vehicleConfirm(d.draft_id, full); setOk(lang === 'en' ? r.said?.en || tr(lang, 'tv_saved') : r.said?.text || tr(lang, 'tv_saved')); setD(null); saved() } catch (e) { setErr(errText(e)) }
  })
  const left = d?.missing ?? []
  const badFill = outOfRange(fill)
  const filled = !badFill.length && fill.free_from <= fill.free_to && Object.values(fill).every(Boolean)
  return (
    <div className="r-card">
      <SpeakOrType lang={lang} hint={tr(lang, 'tv_hint')} busy={busy} send={draft} />
      <Refusal msg={err} />
      {d && <Fallback x={d} lang={lang} />}
      {d?.hint && !d.draft_id && <p className="note">{tr(lang, 'tv_type_it')}</p>}
      {d?.draft_id && (
        <div className="r-readback">
          <span className="muted">{tr(lang, 'bn_readback')}</span>
          {left.length > 0 && <b>{lang === 'en' ? d.read_back.en : d.read_back.text}</b>}
          {d.not_in_your_words.length > 0 && <span className="muted">{tr(lang, 'tv_dropped', { what: d.not_in_your_words.map((k) => word(lang, FIELD, k)).join(', ') })}</span>}
          {(d.out_of_range ?? []).length > 0 && <span className="stopped">{tr(lang, 'tv_too_big', { what: (d.out_of_range ?? []).map((k) => word(lang, FIELD, k)).join(', ') })}</span>}
          {left.length > 0 && <span>{tr(lang, 'bn_missing', { what: left.map((k) => word(lang, FIELD, k)).join(', ') })}</span>}
          <Fields lang={lang} f={fill} set={setFill} kinds={kinds} mandis={mandis} />
          {fill.free_from > fill.free_to && <span className="stopped">{tr(lang, 'tv_from')} ≤ {tr(lang, 'tv_to')}</span>}
          {badFill.length > 0 && <span className="stopped" role="alert">{tr(lang, 'tv_range')}</span>}
          <div className="r-row">
            <button className="btn r-main" disabled={busy || !filled} onClick={confirm}>{tr(lang, 'tv_confirm')}</button>
            <button className="ghost" disabled={busy} onClick={() => setD(null)}>{tr(lang, 'bn_no')}</button>
          </div>
        </div>
      )}
      {ok && <p className="r-ok">{ok}</p>}
    </div>
  )
}

// ---------------------------------------------------------------- proof at pickup and drop

/** What the job is waiting for from him, and the form for it. Location from the phone; on the stage demo (a laptop
 * far from the lot) it may be typed, and is labelled typed. The server checks the place, the time and the photo. */
export function ProofPanel({ lang, j, stage, done }: { lang: RLang; j: JobM; stage: boolean; done: () => void }) {
  const m = j.money
  const kind: 'pickup' | 'drop' | null = m?.held_payments && m.deposit === 'held' ? (m.waiting_for === 'pickup_proof' ? 'pickup' : m.waiting_for === 'drop_proof' ? 'drop' : null) : null
  const [photo, setPhoto] = useState<Blob | null>(null)
  const [slip, setSlip] = useState('')
  const [seal, setSeal] = useState('')
  const [typed, setTyped] = useState({ lat: '', lon: '' })
  const loc = useLocation()
  const [busy, once] = useOnce()
  const [err, setErr] = useState<string | null>(null)
  const [ok, setOk] = useState<string | null>(null)
  if (!m?.held_payments) return null
  if (m.waiting_for === 'buyer_confirm') return <p className="note quiet" role="status">{tr(lang, 'tp_wait_confirm', { t: spanOf(lang, 10) })}</p>
  if (!kind) return j.status === 'accepted' && m.deposit === 'held' && m.waiting_for === null ? <p className="note quiet" role="status">{tr(lang, 'tpf_proof_in')}</p> : null
  const fix = loc.fix ?? (stage && /^-?\d+(\.\d+)?$/.test(typed.lat) && /^-?\d+(\.\d+)?$/.test(typed.lon) && Math.abs(Number(typed.lat)) <= 90 && Math.abs(Number(typed.lon)) <= 180 ? { lat: Number(typed.lat), lon: Number(typed.lon), accuracy_m: null, at: new Date().toISOString(), typed: true } : null)
  const slipOk = kind === 'drop' || /^[A-Za-z0-9/-]{3,30}$/.test(slip.trim())
  const send = () => once(async () => {
    if (!photo || !fix) return
    setErr(null)
    try {
      const r = await roles.proof(j.job_id, { kind, photo, lat: fix.lat, lon: fix.lon, accuracy_m: fix.accuracy_m, weighbridge_slip: kind === 'pickup' ? slip.trim() : undefined, seal: kind === 'pickup' && seal.trim() ? seal.trim() : undefined })
      setOk(tr(lang, 'tpf_sent', { km: r.km_from_reference, when: `${day(lang, r.at)} ${hm(r.at)}` }) + (r.seal_check ? ' ' + tr(lang, 'tpf_seal', { check: r.seal_check }) : ''))
      setPhoto(null); setSlip(''); setSeal(''); done()
    } catch (e) { setErr(errText(e)) }
  })
  return (
    <div className="r-card">
      {kind === 'drop' && <p className="r-ok confirm-next" role="status"><span>{tr(lang, 'tp_loaded_next')}</span></p>}
      <b>{tr(lang, kind === 'pickup' ? 'tpf_pickup' : 'tpf_drop')}</b>
      <p className="muted">{tr(lang, kind === 'pickup' ? 'tpf_pickup_sub' : 'tpf_drop_sub')}</p>
      <PhotoPick lang={lang} photo={photo} set={setPhoto} label={tr(lang, 'tpf_photo')} />
      <div className="r-where">
        {loc.fix ? <span>{tr(lang, 'tpf_here', { lat: loc.fix.lat.toFixed(4), lon: loc.fix.lon.toFixed(4), acc: loc.fix.accuracy_m != null ? Math.round(loc.fix.accuracy_m) : '?' })}</span>
          : <button className="btn" disabled={loc.busy} onClick={loc.ask}>{tr(lang, loc.busy ? 'tpf_locating' : 'tpf_locate')}</button>}
        {loc.err && <span className="stopped">{tr(lang, loc.err === 'geo_denied' ? 'tpf_geo_denied' : 'tpf_geo_failed')}</span>}
        {/* no location on this phone or computer (refused, switched off, indoors): the proof can still be sent. The
            place is then marked as not measured; outside the prototype the server still checks the distance. */}
        {loc.err && !loc.fix && <button className="btn" onClick={() => loc.setFix({ lat: 14.4646, lon: 75.9218, accuracy_m: null, at: new Date().toISOString(), typed: true })}>{tr(lang, 'tpf_no_loc')}</button>}
      </div>
      {stage && !loc.fix && (
        <div className="r-stage">
          <span className="muted">{tr(lang, 'tpf_stage_loc')}</span>
          <div className="bid-form">
            <label>{tr(lang, 'tpf_lat')}<input inputMode="decimal" value={typed.lat} onChange={(e) => setTyped({ ...typed, lat: asciiDigits(e.target.value) })} /></label>
            <label>{tr(lang, 'tpf_lon')}<input inputMode="decimal" value={typed.lon} onChange={(e) => setTyped({ ...typed, lon: asciiDigits(e.target.value) })} /></label>
          </div>
        </div>
      )}
      {kind === 'pickup' && <>
        <div className="bid-form one"><label>{tr(lang, 'tpf_slip')}<input autoComplete="off" autoCapitalize="characters" maxLength={30} value={slip} onChange={(e) => setSlip(asciiDigits(e.target.value))} /></label></div>
        {slip.trim() !== '' && !slipOk && <span className="stopped" role="alert">{tr(lang, 'tpf_slip_bad')}</span>}
        <span className="muted">{tr(lang, 'tpf_seal_opt')}</span>
        <SealInput lang={lang} value={seal} set={setSeal} />
      </>}
      <button className="btn r-main" disabled={busy || !photo || !fix || !slipOk} onClick={send}>{tr(lang, 'tpf_send')}</button>
      <Refusal msg={err} />
      {ok && <p className="r-ok">{ok}</p>}
    </div>
  )
}

// ---------------------------------------------------------------- his ledger, score and return loads

const LINE: Record<string, RKey> = {
  'hire released to you': 'tl_hire', 'kept from the advance (buyer cancelled)': 'tl_kept', 'deposit held from your wallet': 'tl_dep_held',
  'deposit returned': 'tl_dep_back', 'deposit forfeited to the affected parties': 'tl_dep_lost', 'hire held for your job (money secured)': 'tl_held',
}
export function TransporterMoney({ lang, active }: { lang: RLang; active: boolean }) {
  const [l, setL] = useState<Ledger | null>(null)
  const [rl, setRl] = useState<ReturnLoads | null>(null)
  const [missing, setMissing] = useState(false)
  const f = useCallback(() => {
    roles.ledger().then(setL).catch((e) => { if (e?.missing) setMissing(true) })
    roles.returnLoads().then(setRl).catch(() => {})
  }, [])
  usePoll(f, 5000, active)
  if (missing) return <p className="muted not-here">{tr(lang, 'not_here')}</p>
  if (!l) return <p className="muted">{tr(lang, 'loading')}</p>
  const r = l.reliability
  return <>
    <div className="role-block">
      <h3>{tr(lang, 'tl_score_head')}</h3>
      <div className="r-score"><b>{r.score}</b><span className="muted">{tr(lang, 'tl_of', { of: r.of })}</span></div>
      <p className="muted">{tr(lang, 'tl_counts', { done: r.counts.delivered ?? 0, no: (r.counts.no_show ?? 0) + (r.counts.late_cancel ?? 0), early: r.counts.early_cancel ?? 0 })}</p>
      <p className="muted">{tr(lang, 'tl_rule', { min: r.min_to_accept })}</p>
    </div>
    <div className="role-block">
      <h3>{tr(lang, 'tl_head')}</h3>
      <p className="muted">{tr(lang, 'tl_sub')}</p>
      {l.rows.length === 0 ? <p className="muted">{tr(lang, 'tl_none')}</p> : (
        <ul className="r-led">{l.rows.slice().reverse().map((x, i) => (
          <li key={i}>
            <span>{word(lang, LINE, x.what)}</span>
            <span className={'amt ' + x.direction}>{x.direction === 'out' ? '-' : x.direction === 'in' ? '+' : ''}{paise(x.amount_paise)}</span>
            <span className="muted">{tr(lang, 'tl_job', { job: x.job_id, when: `${day(lang, x.at)} ${hm(x.at)}` })}</span>
          </li>
        ))}</ul>
      )}
      <ul className="r-facts">
        <li><span>{tr(lang, 'tl_dep_now')}</span><b>{paise(l.deposits_held_paise)}</b></li>
      </ul>
    </div>
    <div className="role-block">
      <h3>{tr(lang, 'tr_head')}</h3>
      {!rl ? <p className="muted">{tr(lang, 'loading')}</p> : !rl.after_drop ? <p className="muted">{tr(lang, 'tr_after')}</p> : <>
        <p className="muted">{tr(lang, 'tr_sub', { mandi: rl.after_drop.mandi, km: rl.within_km ?? 60 })}</p>
        {rl.jobs.length === 0 ? <p className="muted">{tr(lang, 'tr_none')}</p> : (
          <ul className="r-led">{rl.jobs.map((j) => (
            <li key={j.job_id}>
              <span><b>{tr(lang, 'qtl_crop', { qtl: j.load_qtl, crop: crop(lang, j.crop) })}</b> · {tr(lang, 'tp_from', { village: j.pickup.village_cluster, near: j.pickup.near })}</span>
              <span className="amt">{paise(j.hire_paise)}</span>
              <span className="muted">{tr(lang, 'tp_to', { mandi: j.destination, km: j.distance_km })} · {day(lang, j.pickup_at)} {hm(j.pickup_at)}</span>
            </li>
          ))}</ul>
        )}
        <p className="muted">{tr(lang, 'tr_note')}</p>
      </>}
    </div>
  </>
}


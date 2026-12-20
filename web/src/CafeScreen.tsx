// The JanAI Cafe operator's screen (English, as the Cafe desk was): the lots in his village, the loan he witnesses
// after the farmer's own yes, re-listing from storage, and signing up a transporter or a harvest machine owner. His view of a lot has no debts,
// no bids and no farmer id, and he cannot say yes for a farmer.
import { useCallback, useEffect, useState } from 'react'
import { asciiDigits } from './i18n/words'
import { api, keys, type Case, type MachineKind } from './api'
import { cropName } from './i18n'
import { KeyGate, NotHere, RoleHead, useOnce } from './RoleKit'
import { Bolt, Clock, Leaf, Shield, Users } from './icons'
import { RoleTabs, useTab } from './RoleBits'
import { tr } from './i18n/roles'
import { CafeAccounts, CafeQuality, CafeRings, CafeSystem, StageNoShow } from './CafeDesk'
import { CafeCalls, CafeFlows, RecoveryButton } from './CafeFlows'

type Act = (p: Promise<any>) => Promise<any>
type Props = { stage: boolean; active: boolean; c: Case | null; act: Act; select: (id: string | null) => void }

// what the Cafe operator reads for each lot, in plain words
const STATE: Record<string, string> = {
  draft: 'being listed', ask_trader: 'lender question', dues_dispute: 'dues disputed', bidding: 'buyers are bidding', match_window: "lender's last look",
  awaiting_farmer: 'waiting on the farmer', weighing: 'harvest day: both at the field, weighbridge', awaiting_funds: "waiting for the buyer's money", sell_arranging: 'truck on the way', store_arranging: 'going to the warehouse',
  settling: 'settling', awaiting_payout_ok: 'waiting on the farmer', awaiting_loan_payout_ok: 'waiting on the farmer',
}

export default function CafeScreen({ stage, active, c, act, select }: Props) {
  const [, bump] = useState(0)
  const has = keys.has('operator')
  return (
    <section className={'role-screen' + (has ? ' r-tabbed' : '')} lang="en" aria-label="JanAI Cafe">
      <RoleHead role="operator" title="JanAI Cafe" who="Operator's desk" toggle={false} />
      {!has ? (stage ? <NotHere lang="en" /> : <KeyGate role="operator" lang="en" english done={() => bump((x) => x + 1)} />)
        : <CafeTabs stage={stage} active={active} c={c} act={act} select={select} />}
    </section>
  )
}

const CTABS = ['lots', 'agents', 'people', 'review', 'system'] as const
/** The desk in four parts, one on show at a time, picked from the bar at the bottom edge. */
function CafeTabs({ stage, active, c, act, select }: Props) {
  const [tab, setTab] = useTab('operator', CTABS, 'lots')
  const [waiting, setWaiting] = useState(0)
  const [reviews, setReviews] = useState(0)
  const onWaiting = useCallback((n: number) => setWaiting(n), [])
  const onReviews = useCallback((n: number) => setReviews(n), [])
  const [calls, setCalls] = useState(0)
  const onCalls = useCallback((n: number) => setCalls(n), [])
  // harvest machines are switched off unless the server says otherwise (features.harvest_machines)
  const [machines, setMachines] = useState(false)
  useEffect(() => { api.meta().then((m) => setMachines(!!m?.features?.harvest_machines)).catch(() => {}) }, [])
  return <>
    <div className="r-pane" hidden={tab !== 'lots'}>
      <p className="muted">The village JanAI Cafe operator helps when Bele stops, witnesses a loan after the farmer's own yes, and onboards buyers and transporters. His view of a lot has no debts, no bids and no farmer id, and he cannot say yes for a farmer.</p>
      <Desk c={c} act={act} select={select} active={active && tab === 'lots'} />
    </div>
    <div className="r-pane" hidden={tab !== 'agents'}>
      <CafeFlows select={select} active={active && tab === 'agents'} />
      <CafeCalls active={active} select={select} onCount={onCalls} />
    </div>
    <div className="r-pane" hidden={tab !== 'people'}>
      <CafeAccounts active={active} onCount={onWaiting} />
      <div className="onboard-pair">
        <Onboard />
        {machines && <OnboardMachine />}
      </div>
    </div>
    <div className="r-pane" hidden={tab !== 'review'}>
      <CafeRings active={active && tab === 'review'} />
      <CafeQuality active={active} onCount={onReviews} />
    </div>
    <div className="r-pane" hidden={tab !== 'system'}>
      {stage && tab === 'system' && <StageNoShow active={active} />}
      {tab === 'system' && <CafeSystem active={active} />}
    </div>
    <RoleTabs label="JanAI Cafe" tab={tab} set={setTab} tabs={[
      { id: 'lots', label: tr('en', 'ct_lots'), icon: Leaf },
      { id: 'agents', label: tr('en', 'ct_agents'), icon: Bolt, badge: calls },
      { id: 'people', label: tr('en', 'ct_people'), icon: Users, badge: waiting },
      { id: 'review', label: tr('en', 'ct_review'), icon: Shield, badge: reviews },
      { id: 'system', label: tr('en', 'ct_system'), icon: Clock },
    ]} />
  </>
}

function Desk({ c, act, select, active }: { c: Case | null; act: Act; select: Props['select']; active: boolean }) {
  const [busy, once] = useOnce()
  const [cases, setCases] = useState<any[]>([])
  const [refused, setRefused] = useState<string | null>(null)
  useEffect(() => {
    if (!active) return
    const f = () => api.cases().then((x) => { setCases(x); setRefused(null) }).catch((e) => { if (e?.status === 401 || e?.status === 403) setRefused(e.message) })
    f(); const t = setInterval(f, 3000); return () => clearInterval(t)
  }, [active])
  // the farmer's full view (stage) carries the loan in `pending`; the Cafe's own view of the lot carries it as `store`
  const p = c?.pending
  const loan = (c as any)?.store ?? (p?.kind === 'confirm' && p.action === 'store' ? p.store : p?.kind === 'choose' ? p.store : null)
  const needsCosign = !!loan && !loan.operator_signed
  const farmerSaidStore = !!loan?.farmer_said_yes
  if (refused) return <>
    <p className="stopped" role="alert">{refused}</p>
    <button className="btn" onClick={() => { keys.set('operator', ''); location.reload() }}>Use another key</button>
  </>
  return <>
    {c && needsCosign && (
      <div className={'cosign' + (farmerSaidStore ? ' urgent' : '')}>
        <b>{farmerSaidStore ? 'The farmer said yes to the loan. Your signature as witness is needed.' : `Storage is on offer for the lot you have open${c.lot ? ` (${cropName(c.lot.crop, 'en')}, ${c.lot.quantity_qtl} quintal)` : ''}.`}</b>
        <p className="muted">Loan of ₹{((loan!.amount_paise) / 100).toLocaleString('en-IN')} against a warehouse receipt. You sign as a witness that the terms were read to him in his language and he agreed. You do not guarantee the loan, and you can sign only after his yes.</p>
        <button className="btn" disabled={!farmerSaidStore || busy} onClick={() => once(() => act(api.cosign(c.case_id)))}>{farmerSaidStore ? 'Sign as witness' : 'Waiting for the farmer\'s yes'}</button>
      </div>
    )}
    {c?.state === 'stored' && (
      <div className="cosign">
        <b>Crop is stored.</b>
        <p className="muted">When prices rise, put it back in front of buyers. Bele settles the loan first, then the farmer.</p>
        <button className="btn" disabled={busy} onClick={() => once(() => act(api.relist(c.case_id)))}>Re-list from storage</button>
      </div>
    )}
    {c && c.state !== 'paid' && <div className="cosign quiet-card"><b>Lot open: {c.lot ? `${cropName(c.lot.crop, 'en')}, ${c.lot.quantity_qtl} quintal` : c.case_id}</b><RecoveryButton key={c.case_id} cid={c.case_id} /></div>}
    <div className="role-block">
      <h3>Lots at this Cafe</h3>
      <ul className="cases">
        {cases.slice().reverse().map((x) => (
          <li key={x.case_id}>
            <button className={c?.case_id === x.case_id ? 'on' : ''} onClick={() => select(x.case_id)}>
              <span>{cropName(x.crop, 'en')} {x.quantity_qtl} quintal{x.assisted ? ' · listed at the Cafe' : ''}</span>
              <span className={'state s-' + x.state}>{x.needs_cafe ? 'needs you: ' + x.needs_cafe : x.waiting_on && x.waiting_on !== 'waiting' ? 'waiting on the farmer' : STATE[x.state] ?? x.state.replace(/_/g, ' ')}</span>
            </button>
          </li>
        ))}
        {cases.length === 0 && <li className="muted">No cases yet.</li>}
      </ul>
    </div>
  </>
}

/** Sign up a transporter: name, base mandi, vehicle. The key comes back once; he pastes it on his own screen. */
function Onboard() {
  const [busy, once] = useOnce()
  const [mandis, setMandis] = useState<string[]>(['Davangere'])
  const [form, setForm] = useState({ name: '', mandi: 'Davangere', vehicle: '7 t LCV' })
  const [made, setMade] = useState<{ name: string; transporter_key: string } | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [missing, setMissing] = useState(false)
  useEffect(() => { api.meta().then((m) => setMandis(m.mandis ?? ['Davangere'])).catch(() => {}) }, [])
  const go = () => once(async () => {
    setErr(null); setMade(null)
    try { setMade(await api.onboardTransporter({ name: form.name.trim(), mandi: form.mandi, vehicle: form.vehicle.trim() || undefined })); setForm((f) => ({ ...f, name: '' })) }
    catch (e: any) { if (e?.missing) setMissing(true); else setErr(String(e?.message || e)) }
  })
  return (
    <div className="supply">
      <div className="supply-h"><b>Onboard a transporter</b><span className="muted">a truck owner near this Cafe: name, base mandi, vehicle</span></div>
      {missing ? <NotHere lang="en" /> : <>
        <div className="bid-form">
          <label className="wide">Name<input value={form.name} autoComplete="off" onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          <label>Base mandi
            <select value={form.mandi} onChange={(e) => setForm({ ...form, mandi: e.target.value })}>
              {mandis.map((m) => <option key={m}>{m}</option>)}
            </select>
          </label>
          <label>Vehicle<input value={form.vehicle} onChange={(e) => setForm({ ...form, vehicle: e.target.value })} /></label>
        </div>
        <button className="btn" disabled={busy || form.name.trim().length < 2} onClick={go}>Sign him up</button>
        {err && <p className="stopped" role="alert">{err}</p>}
        {made && (
          <div className="key-once">
            <b>Key for {made.name}. It is shown once.</b>
            <code>{made.transporter_key}</code>
            <span className="muted">He pastes it on the Transporter screen of his own phone. Do not keep a copy.</span>
          </div>
        )}
      </>}
    </div>
  )
}

const KINDS: { k: MachineKind; label: string }[] = [{ k: 'combine_harvester', label: 'Combine harvester' }, { k: 'thresher', label: 'Thresher' }, { k: 'maize_sheller', label: 'Maize sheller' }]
const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

/** Sign up a harvest machine owner: name, machine, base mandi, village (optional), rate per acre, the dates the
 * machine is free. The key comes back once; he pastes it on the Harvest machine owner screen of his own phone. */
function OnboardMachine() {
  const [busy, once] = useOnce()
  const [mandis, setMandis] = useState<string[]>(['Davangere'])
  const today = new Date(), later = new Date(); later.setDate(today.getDate() + 30)
  const [form, setForm] = useState({ name: '', kind: 'combine_harvester' as MachineKind, mandi: 'Davangere', village: '', rate: '2200', from: isoDay(today), to: isoDay(later) })
  const [made, setMade] = useState<{ name: string; machine_key: string } | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [missing, setMissing] = useState(false)
  useEffect(() => { api.meta().then((m) => setMandis(m.mandis ?? ['Davangere'])).catch(() => {}) }, [])
  const ok = form.name.trim().length >= 2 && Number(form.rate) > 0 && !!form.from && !!form.to && form.from <= form.to
  const go = () => once(async () => {
    setErr(null); setMade(null)
    try {
      setMade(await api.onboardMachine({ name: form.name.trim(), kind: form.kind, mandi: form.mandi, village: form.village.trim() || undefined, rate_rupees_per_acre: Number(form.rate), free_from: form.from, free_to: form.to }))
      setForm((f) => ({ ...f, name: '', village: '' }))
    } catch (e: any) { if (e?.missing) setMissing(true); else setErr(String(e?.message || e)) }
  })
  return (
    <div className="supply">
      <div className="supply-h"><b>Onboard a harvest machine</b><span className="muted">a machine owner near this Cafe: machine, base, rate per acre, free dates</span></div>
      {missing ? <NotHere lang="en" /> : <>
        <div className="bid-form">
          <label className="wide">Owner's name<input value={form.name} autoComplete="off" onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          <label className="wide">Machine
            <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as MachineKind })}>
              {KINDS.map((x) => <option key={x.k} value={x.k}>{x.label}</option>)}
            </select>
          </label>
          <label>Base mandi
            <select value={form.mandi} onChange={(e) => setForm({ ...form, mandi: e.target.value })}>
              {mandis.map((m) => <option key={m}>{m}</option>)}
            </select>
          </label>
          <label>Village (optional)<input value={form.village} autoComplete="off" onChange={(e) => setForm({ ...form, village: e.target.value })} /></label>
          <label>₹ per acre<input inputMode="numeric" value={form.rate} onChange={(e) => setForm({ ...form, rate: asciiDigits(e.target.value).replace(/[^0-9.]/g, '') })} /></label>
          <label>Free from<input type="date" value={form.from} onChange={(e) => setForm({ ...form, from: e.target.value })} /></label>
          <label>Free to<input type="date" value={form.to} min={form.from} onChange={(e) => setForm({ ...form, to: e.target.value })} /></label>
        </div>
        <button className="btn" disabled={busy || !ok} onClick={go}>Sign him up</button>
        {err && <p className="stopped" role="alert">{err}</p>}
        {made && (
          <div className="key-once">
            <b>Key for {made.name}. It is shown once.</b>
            <code>{made.machine_key}</code>
            <span className="muted">He pastes it on the Harvest machine owner screen of his own phone. Do not keep a copy.</span>
          </div>
        )}
      </>}
    </div>
  )
}

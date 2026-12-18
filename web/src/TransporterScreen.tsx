// The transporter's screen: the truck our sale already books, now with its own screen. Who he is and his base, the
// paid lots near him that need a truck (accept or decline), and his schedule (cancel before pickup, the weighed
// quintal at pickup, his hire). The server never sends him the farmer's name, his price, the bids or any dues.
// English or Kannada (his choice, kept in this browser).
import { useCallback, useEffect, useState } from 'react'
import { api, CROP_EN, keys, type Job, type TransporterMe } from './api'
import { cropName } from './i18n'
import { day, tr, useRoleLang, type RKey, type RLang } from './i18n/roles'
import { NotHere, RoleHead, useOnce } from './RoleKit'
import { RoleSignIn } from './Login'
import { Clock, Rupee, Store, Truck } from './icons'
import { paise as rsPaise, RoleTabs, Steps, usePoll, useTab } from './RoleBits'
import { JobMoney, ProofPanel, TransporterMoney, TransporterVehicles } from './TransporterFleet'
import { roles, type JobM } from './apiRoles'

type Act = (p: Promise<any>) => Promise<any>
type Props = { stage: boolean; active: boolean; act: Act }

const crop = (lang: RLang, c: string) => (lang === 'en' ? CROP_EN[c] ?? c : cropName(c, lang))
const hm = (iso: string) => (iso || '').slice(11, 16)
const slot = (lang: RLang, j: Job) => tr(lang, 'tp_slot', { day: day(lang, j.pickup_at), from: hm(j.pickup_at), to: hm(j.ends_at) })
const when = (lang: RLang, iso: string) => `${day(lang, iso)} ${hm(iso)}`
const STATUS: Record<string, RKey> = { accepted: 's_accepted', picked_up: 's_picked_up', paid: 's_paid', cancelled: 's_cancelled' }

export default function TransporterScreen({ stage, active, act }: Props) {
  const lang = useRoleLang()
  const [, bump] = useState(0)
  const has = keys.has('transporter')
  const [me, setMe] = useState<TransporterMe | null>(null)
  // 'missing': this server has no transporter routes yet; a refusal is shown as the server said it
  const [problem, setProblem] = useState<{ missing?: boolean; message?: string } | null>(null)
  useEffect(() => {
    if (!has) return
    api.transporterMe().then((m) => { setMe(m); setProblem(null) })
      .catch((e) => { if (e?.status === 401 && !stage) { keys.set('transporter', ''); bump((x) => x + 1) } else setProblem(e?.missing ? { missing: true } : e?.status === 401 || e?.status === 403 ? { message: e.message } : null) })
  }, [has, stage])
  const forget = () => { keys.set('transporter', ''); setMe(null); setProblem(null); bump((x) => x + 1) }

  const head = <RoleHead role="transporter" title={tr(lang, 'role_transporter')} who={me ? <>{me.name} · {tr(lang, 'tp_base', { mandi: me.mandi })} · {tr(lang, 'tp_vehicle', { vehicle: me.vehicle, qtl: me.capacity_qtl })}</> : keys.transporterName() || undefined} />
  if (!has) return (
    <section className="role-screen" lang={lang} aria-label="Transporter">
      {head}
      {/* the stage is handed a demo transporter only by a server of the four-roles phase */}
      {stage ? <NotHere lang={lang} /> : <RoleSignIn role="transporter" lang={lang} done={() => bump((x) => x + 1)} />}
    </section>
  )
  return (
    <section className="role-screen r-tabbed" lang={lang} aria-label="Transporter">
      {head}
      {problem?.missing ? <NotHere lang={lang} />
        : problem?.message ? <>
          <p className="stopped" role="alert">{problem.message}</p>
          {!stage && <button className="btn" onClick={forget}>{tr(lang, 'key_forget')}</button>}
        </>
        : !me ? <p className="muted">{tr(lang, 'loading')}</p>
        : <Board lang={lang} active={active} act={act} stage={stage} me={me} />}
    </section>
  )
}

const TTABS = ['jobs', 'sched', 'fleet', 'money'] as const
function Board({ lang, active, act, stage, me }: { lang: RLang; active: boolean; act: Act; stage: boolean; me: TransporterMe }) {
  const [busy, once] = useOnce()
  const [tab, setTab] = useTab('transporter', TTABS, 'jobs')
  const [fleet, setFleet] = useState<{ empty?: boolean; error?: string }>({})
  useEffect(() => {
    if (!active || tab !== 'jobs') return
    let live = true
    roles.vehicles().then(({ vehicles }) => { if (live) setFleet({ empty: !vehicles.length }) })
      .catch((e) => { if (live) setFleet({ error: e.message }) })
    return () => { live = false }
  }, [active, tab])
  const [mandis, setMandis] = useState<string[]>([me.mandi])
  useEffect(() => { api.meta().then((m) => setMandis(m.mandis ?? [me.mandi])).catch(() => {}) }, [me.mandi])
  const [jobs, setJobs] = useState<{ within_km: number; of: string; block_hours: number; jobs: JobM[] } | null>(null)
  const [sched, setSched] = useState<{ block_hours: number; jobs: JobM[] } | null>(null)
  const [missing, setMissing] = useState(false)
  // a refusal the server gave for one job: OVERLAP names the job he holds, TAKEN says someone else has it
  const [refusal, setRefusal] = useState<Record<string, { code?: string; clashes_with?: string; message?: string }>>({})
  const load = useCallback(() => {
    api.transporterJobs().then(setJobs).catch((e) => { if (e?.missing) setMissing(true) })
    api.transporterSchedule().then(setSched).catch((e) => { if (e?.missing) setMissing(true) })
  }, [])
  usePoll(load, 3000, active && (tab === 'jobs' || tab === 'sched'))
  if (missing) return <NotHere lang={lang} />
  const waiting = (sched?.jobs ?? []).filter((x) => x.money?.waiting_for === 'pickup_proof' || x.money?.waiting_for === 'drop_proof').length

  const held = sched?.jobs ?? []
  const named = (id?: string | null) => {
    const h = held.find((x) => x.job_id === id)
    return h ? `${tr(lang, 'qtl_crop', { qtl: h.load_qtl, crop: crop(lang, h.crop) })}, ${slot(lang, h)}` : tr(lang, 'tp_overlap_other')
  }
  const accept = (j: Job) => once(async () => {
    try {
      await api.acceptJob(j.job_id)
      setJustTook(true)
      setRefusal((r) => { const { [j.job_id]: _, ...rest } = r; return rest })
    } catch (e: any) {
      if (e?.status === 409 && ['OVERLAP', 'TAKEN', 'LOW_SCORE', 'NO_VEHICLE'].includes(e.code)) setRefusal((r) => ({ ...r, [j.job_id]: { code: e.code, clashes_with: e.data?.clashes_with, message: e.message } }))
      else await act(Promise.reject(e))
    }
    load()
  })
  const [justTook, setJustTook] = useState(false)
  const decline = (j: Job) => once(async () => { await act(api.declineJob(j.job_id)); load() })
  const cancel = (j: Job) => once(async () => { await act(api.cancelJob(j.job_id)); load() })
  // the schedule reads in time order: the block that starts first is on top
  const ordered = [...held].sort((a, b) => Date.parse(a.pickup_at) - Date.parse(b.pickup_at))

  return <>
    <div className="r-pane" hidden={tab !== 'jobs'}>
    {fleet.error && <p className="stopped" role="alert">{fleet.error}</p>}
    {/* done, next, where: what Accept did and where the job went */}
    {justTook && <p className="r-ok confirm-next" role="status"><span>{tr(lang, 'tp_accepted_next')}</span><button className="btn" onClick={() => { setJustTook(false); setTab('sched') }}>{tr(lang, 'tp_open_loads')}</button></p>}
    {fleet.empty && <button className="btn" onClick={() => setTab('fleet')}>{tr(lang, 'tp_list_first')}</button>}
    <p className="note quiet">{tr(lang, 'tp_never')}</p>
    <div className="role-block">
      <h3>{tr(lang, 'tp_jobs')}</h3>
      {jobs && <p className="muted">{tr(lang, 'tp_jobs_sub', { km: jobs.within_km, of: jobs.of })}</p>}
      {!jobs ? <p className="muted">{tr(lang, 'loading')}</p> : jobs.jobs.length === 0 ? <p className="muted">{tr(lang, 'tp_jobs_none')}</p> : jobs.jobs.map((j) => {
        const no = refusal[j.job_id]
        const clash = j.clashes_with || (no?.code === 'OVERLAP' ? no.clashes_with ?? '' : null)
        return (
          <div key={j.job_id} className="lot job">
            <JobMoney lang={lang} m={j.money} big />
            <JobFacts lang={lang} j={j} />
            {j.held_by === 'standby_simulated' && <div className="won-line"><span className="muted">{tr(lang, 'tp_standby')}</span><span className="sim-tag">{tr(lang, 'sim')}</span></div>}
            {clash !== null && clash !== undefined && <p className="stopped" role="alert">{tr(lang, 'tp_overlap', { what: named(clash) })}</p>}
            {no?.code === 'TAKEN' && <p className="stopped" role="alert">{tr(lang, 'tp_taken')}</p>}
            {no?.code === 'LOW_SCORE' && <p className="stopped" role="alert">{tr(lang, 'tp_low_score')}</p>}
            {no?.code === 'NO_VEHICLE' && <p className="stopped" role="alert">{tr(lang, 'tp_no_fit')}</p>}
            <div className="job-actions">
              <button className="btn" disabled={busy || fleet.empty !== false || clash !== null && clash !== undefined || no?.code === 'TAKEN'} onClick={() => accept(j)}>{tr(lang, 'tp_accept')}</button>
              <button className="ghost" disabled={busy} onClick={() => decline(j)}>{tr(lang, 'tp_decline')}</button>
            </div>
          </div>
        )
      })}
    </div>
    </div>
    <div className="r-pane" hidden={tab !== 'sched'}>
    <div className="role-block">
      <h3>{tr(lang, 'tp_sched')}</h3>
      {sched && <p className="muted">{tr(lang, 'tp_sched_sub', { h: sched.block_hours })}</p>}
      {!sched ? <p className="muted">{tr(lang, 'loading')}</p> : ordered.length === 0 ? <p className="muted">{tr(lang, 'tp_sched_none')}</p> : (
        <ol className="schedule">
          {ordered.map((j) => (
            <li key={j.job_id} className={'block-row s-' + j.status}>
              <div className="block-time"><b>{hm(j.pickup_at)}</b><span>{hm(j.ends_at)}</span><span className="muted">{day(lang, j.pickup_at)}</span></div>
              <div className="block-body">
                <div className="lot-h"><b>{tr(lang, 'qtl_crop', { qtl: j.load_qtl, crop: crop(lang, j.crop) })}</b>{(j as any).sample_parties && <span className="snap-tag sample-tag">{tr(lang, 'sample_parties')}</span>}<span className={'tag s-' + j.status}>{tr(lang, STATUS[j.status] ?? 's_accepted')}</span></div>
                <div className="muted">{tr(lang, 'tp_from', { village: j.pickup.village_cluster, near: j.pickup.near })}</div>
                <div className="muted">{tr(lang, 'tp_to', { mandi: j.destination, km: j.distance_km })}</div>
                {j.money?.held_payments && j.status !== 'cancelled' && <Steps label={tr(lang, 'jt_label')} now={jobStep(j)} names={(['jt_accepted', 'jt_pickup', 'jt_drop', 'jt_confirm', 'jt_paid'] as RKey[]).map((k) => tr(lang, k))} />}
                <JobMoney lang={lang} m={j.money} big />
                {(j.status === 'accepted' || j.status === 'picked_up') && <ProofPanel key={j.status} lang={lang} j={j} stage={stage} done={load} />}
                {j.pickup_confirmed && <div>{tr(lang, 'tp_picked', { qtl: j.pickup_confirmed.weighed_qtl, when: when(lang, j.pickup_confirmed.at) })}</div>}
                {j.payout && <div className="won-line"><span>{tr(lang, 'tp_payout', { exp: rsPaise(j.payout.expected_paise), paid: rsPaise(j.payout.paid_paise) })}</span><span className="sim-tag">{tr(lang, 'tp_settle_sim')}</span></div>}
                {j.cancelled && <p className="stopped">{tr(lang, j.cancelled.by === 'you' ? 'tp_cancelled_you' : 'tp_cancelled_sim', { when: when(lang, j.cancelled.at) })}</p>}
                {j.status === 'accepted' && !j.pickup_confirmed && <>
                  <p className="muted">{tr(lang, 'tp_cancel_note')}</p>
                  <button className="ghost danger" disabled={busy} onClick={() => cancel(j)}>{tr(lang, 'tp_cancel')}</button>
                </>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
    </div>
    <div className="r-pane" hidden={tab !== 'fleet'}>{tab === 'fleet' && <TransporterVehicles lang={lang} home={me.mandi} mandis={mandis} />}</div>
    <div className="r-pane" hidden={tab !== 'money'}>{tab === 'money' && <TransporterMoney lang={lang} active={active} />}</div>
    <RoleTabs label={tr(lang, 'role_transporter')} tab={tab} set={setTab} tabs={[
      { id: 'jobs', label: tr(lang, 'tt_jobs'), icon: Truck, badge: jobs?.jobs.length || 0 },
      { id: 'sched', label: tr(lang, 'tt_sched'), icon: Clock, badge: waiting },
      { id: 'fleet', label: tr(lang, 'tt_fleet'), icon: Store },
      { id: 'money', label: tr(lang, 'tt_money'), icon: Rupee },
    ]} />
  </>
}

/** the step a held-payments job is on: accepted, pickup proof, drop proof, the buyer's confirm, paid (5 = all done) */
const jobStep = (j: any) => (j.status === 'paid' ? 5 : j.money?.waiting_for === 'pickup_proof' ? 1 : j.money?.waiting_for === 'drop_proof' ? 2 : j.money?.waiting_for === 'buyer_confirm' ? 3 : j.status === 'picked_up' ? 2 : 1)

/** Where, what and when for one truck, and his hire. Nothing about who sold it or for how much. */
function JobFacts({ lang, j }: { lang: RLang; j: Job }) {
  return <>
    <div className="lot-h">
      <b>{tr(lang, 'qtl_crop', { qtl: j.load_qtl, crop: crop(lang, j.crop) })}{(j as any).sample_parties && <span className="snap-tag sample-tag">{tr(lang, 'sample_parties')}</span>}</b>
      <span className="hire"><span className="muted">{tr(lang, 'tp_hire')}</span><b>{rsPaise(j.hire_paise)}</b></span>
    </div>
    <div>{tr(lang, 'tp_from', { village: j.pickup.village_cluster, near: j.pickup.near })}</div>
    <div>{tr(lang, 'tp_to', { mandi: j.destination, km: j.distance_km })}</div>
    <div className="muted">{slot(lang, j)}</div>
    {j.shared && <div className="terms load">
      <span className="tag-load">{tr(lang, 'tp_village_load')}</span> {tr(lang, 'tp_lots', { n: j.lots })}
      <ul className="legs">{j.legs.map((l, i) => <li key={i}>{tr(lang, 'tp_leg', { village: l.village_cluster, qtl: l.quantity_qtl })}</li>)}</ul>
    </div>}
  </>
}

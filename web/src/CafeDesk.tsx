// The JanAI Cafe's level screens (English, as the Cafe desk is): accounts waiting for approval, ring-pattern flags
// for a person to look at, the quality human-review queue, the held-payments summary, AI status and usage, the
// research store and today's run, and on the stage demo the truck no-show control. Need to know: no debt, no bid,
// no slip figure on any of these (the server does not send them).
import { useCallback, useState } from 'react'
import { tr, type RKey } from './i18n/roles'
import { roles, type AiStatus, type AiUsage, type EscrowSummary, type JobM, type PendingAccount, type QualityReview, type ResearchStatus, type RingFlag } from './apiRoles'
import { dmy, errText, paise, Refusal, usePoll, word } from './RoleBits'
import { useOnce } from './RoleKit'
import { RingNote } from './CafeFlows'

const L = (k: RKey, v?: Record<string, string | number>) => tr('en', k, v)
const when = (iso?: string | null) => (iso ? `${iso.slice(0, 10)} ${iso.slice(11, 16)}` : '')

// ---------------------------------------------------------------- accounts waiting

export function CafeAccounts({ active, onCount }: { active: boolean; onCount?: (n: number) => void }) {
  const [rows, setRows] = useState<PendingAccount[] | null>(null)
  const [missing, setMissing] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [busy, once] = useOnce()
  const f = useCallback(() => roles.accounts('pending').then((x) => { setRows(x); onCount?.(x.length) }).catch((e) => { if (e?.missing) setMissing(true) }), [onCount])
  usePoll(f, 5000, active)
  if (missing) return null
  const decide = (id: string, yes: boolean) => once(async () => {
    setErr(null)
    try { await (yes ? roles.approve(id) : roles.reject(id)); await f() } catch (e) { setErr(errText(e)) }
  })
  return (
    <div className="role-block">
      <h3>{L('ca_head')}</h3>
      <p className="muted">{L('ca_sub')}</p>
      <Refusal msg={err} />
      {!rows ? <p className="muted">{L('loading')}</p> : rows.length === 0 ? <p className="muted">{L('ca_none')}</p> : rows.map((a) => (
        <div key={a.account_id} className="r-card r-acc">
          <div className="lot-h"><b>{a.name}</b><span className="tag s-coming">{a.role === 'buyer' ? L('role_buyer') : L('role_transporter')}</span></div>
          <span className="muted">{a.mandi}{a.kind ? ` · ${a.kind}` : ''}{a.vehicle ? ` · ${a.vehicle}` : ''}{a.capacity_qtl ? ` · ${L('tv_cap_q', { qtl: a.capacity_qtl })}` : ''}</span>
          <span className="muted">{L('ca_ids', { phone: a.phone_last4, bank: a.identity?.bank_account_last4 ?? '-', licence: a.identity?.licence_last4 ?? '-' })}</span>
          <span className="muted">{L('ca_since', { when: when(a.created_at) })}</span>
          <div className="r-row">
            <button className="btn r-main" disabled={busy} onClick={() => decide(a.account_id, true)}>{L('ca_approve')}</button>
            <button className="ghost danger" disabled={busy} onClick={() => decide(a.account_id, false)}>{L('ca_reject')}</button>
          </div>
        </div>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- ring flags

const PATTERN: Record<string, RKey> = { tight_band_under_research: 'cr_p_band', fixed_step_winner: 'cr_p_step', shared_identity: 'cr_p_ident' }
const OUTCOME: Record<string, RKey> = { no_ring: 'cr_o_none', watch: 'cr_o_watch', referred: 'cr_o_ref' }
const names = (b: RingFlag['buyers']) => (b as any[]).map((x) => (typeof x === 'string' ? x : x.name || x.buyer_id || x.id)).join(', ')
const evidence = (e: any) => (e && typeof e === 'object' ? Object.entries(e).filter(([, v]) => typeof v !== 'object' || v === null).map(([k, v]) => `${k.replace(/_/g, ' ')}: ${v}`).join(' · ') : '')

export function CafeRings({ active }: { active: boolean }) {
  const [d, setD] = useState<{ flags: RingFlag[]; note: string } | null>(null)
  const [missing, setMissing] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [scan, setScan] = useState<string | null>(null)
  const [busy, once] = useOnce()
  const f = useCallback(() => roles.ringFlags().then(setD).catch((e) => { if (e?.missing) setMissing(true) }), [])
  usePoll(f, 8000, active)
  if (missing) return null
  const run = () => once(async () => {
    setErr(null)
    try { const r = await roles.ringScan(); setScan(L('cr_scanned', { found: r.found, raised: r.raised, open: r.open })); await f() } catch (e) { setErr(errText(e)) }
  })
  const review = (id: number, o: 'no_ring' | 'watch' | 'referred') => once(async () => {
    setErr(null)
    try { await roles.ringReview(id, o); await f() } catch (e) { setErr(errText(e)) }
  })
  const open = (d?.flags ?? []).filter((x) => x.status === 'open')
  const done = (d?.flags ?? []).filter((x) => x.status !== 'open')
  return (
    <div className="role-block">
      <h3>{L('cr_head')}</h3>
      <p className="note quiet">{L('cr_never')}</p>
      <button className="btn r-main" disabled={busy} onClick={run}>{L('cr_scan')}</button>
      {scan && <p className="r-ok">{scan}</p>}
      <Refusal msg={err} />
      {!d ? <p className="muted">{L('loading')}</p> : open.length === 0 ? <p className="muted">{L('cr_none')}</p> : open.map((x) => (
        <div key={x.id} className="r-card">
          <div className="lot-h"><b>{word('en', PATTERN, x.pattern)}</b><span className="tag s-coming">{L('cr_open')}</span></div>
          <span>{L('cr_buyers', { names: names(x.buyers) })}</span>
          {x.lots?.length ? <span className="muted">{L('cr_lots', { lots: x.lots.join(', ') })}</span> : null}
          {evidence(x.evidence) && <span className="muted">{evidence(x.evidence)}</span>}
          {x.rule && <span className="muted">{x.rule}</span>}
          <RingNote id={x.id} onSaved={f} />
          <div className="r-row">
            <button className="btn" disabled={busy} onClick={() => review(x.id, 'no_ring')}>{L('cr_o_none')}</button>
            <button className="btn" disabled={busy} onClick={() => review(x.id, 'watch')}>{L('cr_o_watch')}</button>
            <button className="ghost" disabled={busy} onClick={() => review(x.id, 'referred')}>{L('cr_o_ref')}</button>
          </div>
        </div>
      ))}
      {done.length > 0 && <details className="terms"><summary>{L('cr_done', { n: done.length })}</summary>
        <ul className="r-facts">{done.map((x) => <li key={x.id}><span>{word('en', PATTERN, x.pattern)} · {names(x.buyers)}</span><b>{word('en', OUTCOME, x.outcome)}</b></li>)}</ul>
      </details>}
    </div>
  )
}

// ---------------------------------------------------------------- quality human review

const KIND: Record<string, RKey> = { meter_disagreement: 'cq_k_meter', photo_far: 'cq_k_far', seal_invalid: 'cq_k_seal', rescan_edge: 'cq_k_edge', lab_sample: 'cq_k_lab' }
const DEC: Record<string, RKey> = { use_typed: 'cq_d_typed', use_ai: 'cq_d_ai', retake: 'cq_d_retake', accept: 'cq_d_accept', noted: 'cq_d_noted', lab_sample: 'cq_d_lab' }
const READ: Record<string, RKey> = { typed_pct: 'cq_r_typed', ai_pct: 'cq_r_ai', sealed_pct: 'cq_r_sealed', rescan_pct: 'cq_r_rescan' }

export function CafeQuality({ active, onCount }: { active: boolean; onCount?: (n: number) => void }) {
  const [d, setD] = useState<{ rows: QualityReview[]; label: string } | null>(null)
  const [missing, setMissing] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [busy, once] = useOnce()
  const f = useCallback(() => roles.qualityReviews().then((x) => { setD(x); onCount?.(x.rows.filter((r) => r.status === 'open').length) }).catch((e) => { if (e?.missing) setMissing(true) }), [onCount])
  usePoll(f, 6000, active)
  if (missing) return null
  const resolve = (id: number, dec: string) => once(async () => {
    setErr(null)
    try { await roles.qualityResolve(id, dec); await f() } catch (e) { setErr(errText(e)) }
  })
  const open = (d?.rows ?? []).filter((r) => r.status === 'open')
  return (
    <div className="role-block">
      <h3>{L('cq_head')}</h3>
      <p className="muted">{L('cq_sub')} <span className="r-ai-tag">{L('bq_label')}</span></p>
      <Refusal msg={err} />
      {!d ? <p className="muted">{L('loading')}</p> : open.length === 0 ? <p className="muted">{L('cq_none')}</p> : open.map((r) => (
        <div key={r.review_id} className="r-card">
          <div className="lot-h"><b>{word('en', KIND, r.kind)}</b><span className="muted">{when(r.opened_at)}</span></div>
          <span>{r.reason}</span>
          <span className="muted">{Object.entries(r.readings ?? {}).filter(([, v]) => v != null).map(([k, v]) => `${word('en', READ, k)} ${v}%`).join(' · ')}</span>
          <div className="r-row">{r.decisions.map((x, i) => <button key={x} className={i === 0 ? 'btn' : 'ghost'} disabled={busy} onClick={() => resolve(r.review_id, x)}>{word('en', DEC, x)}</button>)}</div>
        </div>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- held payments, AI, research

export function CafeSystem({ active }: { active: boolean }) {
  const [esc, setEsc] = useState<EscrowSummary | null>(null)
  const [ai, setAi] = useState<AiStatus | null>(null)
  const [use, setUse] = useState<AiUsage | null>(null)
  const [rs, setRs] = useState<ResearchStatus | null>(null)
  const [ran, setRan] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, once] = useOnce()
  const f = useCallback(() => {
    roles.escrowSummary().then(setEsc).catch(() => {})
    roles.aiStatus().then(setAi).catch(() => {})
    roles.aiUsage().then(setUse).catch(() => {})
    roles.researchStatus().then(setRs).catch(() => {})
  }, [])
  usePoll(f, 8000, active)
  const run = () => once(async () => {
    setErr(null)
    try { const r = await roles.researchRun(); setRan(r.runs.map((x) => L('cs_ran', { crop: x.crop, day: x.day ?? '-', n: x.days_run })).join(' ')); f() } catch (e) { setErr(errText(e)) }
  })
  return <>
    {esc && <div className="role-block">
      <h3>{L('ce_head')}</h3>
      <p className={esc.ledger_ok ? 'r-ok' : 'stopped'}>{esc.ledger_ok ? L('ce_ok', { n: esc.entries }) : L('ce_bad', { n: esc.problems.length })}</p>
      <div className="r-count">
        <div><b>{esc.freight_holds_open}</b><span>{L('ce_holds')}</span></div>
        <div><b>{esc.deposit_jobs}</b><span>{L('ce_dep_jobs')}</span></div>
        <div><b>{paise(esc.deposits_held_paise)}</b><span>{L('ce_dep_held')}</span></div>
        <div><b>{esc.forfeits}</b><span>{L('ce_forfeits')}</span></div>
        <div><b>{esc.waiting_for_buyer_confirm}</b><span>{L('ce_wait')}</span></div>
        <div><b>{esc.release_conflicts}</b><span>{L('ce_conflicts')}</span></div>
      </div>
    </div>}
    <div className="role-block">
      <h3>{L('cai_head')}</h3>
      {ai && ai.mode === 'live' && <p className="r-ok">{L('cai_live', { p: ai.provider ?? '' })}</p>}
      {use && <>
        <div className="r-count">
          <div><b>{use.calls}</b><span>{L('cai_calls')}</span></div>
          <div><b>{use.fallback_calls}</b><span>{L('cai_fallback')}</span></div>
          <div><b>{(use.tokens_in + use.tokens_out).toLocaleString('en-IN')}</b><span>{L('cai_tokens')}</span></div>
          <div><b>{use.audio_seconds}</b><span>{L('cai_audio')}</span></div>
        </div>
        {use.by.length > 0 && <table className="r-table"><thead><tr><th>{L('cai_part')}</th><th>{L('cai_mode')}</th><th className="num">{L('cai_calls')}</th></tr></thead>
          <tbody>{use.by.map((x, i) => <tr key={i}><td>{x.level} · {x.purpose.replace(/_/g, ' ')}</td><td>{x.mode}</td><td className="num">{x.calls}</td></tr>)}</tbody></table>}
      </>}
    </div>
    <div className="role-block">
      <h3>{L('cs_head')}</h3>
      {rs && <>
        <p><span className="snap-tag">{L('snapshot')}</span> {rs.as_of ? L('bp_asof', { date: dmy('en', rs.as_of), age: (rs.age_days ?? 0).toLocaleString('en-IN') }) : L('bp_none_run')}</p>
        <ul className="r-facts">{rs.sources.map((s) => <li key={s.name}><span>{s.name}{s.real ? '' : ` (${L('cs_not_real')})`}</span><b>{typeof s.status === 'string' ? s.status : s.status?.state ?? s.status?.status ?? '-'}</b></li>)}</ul>
        <p className="muted">{L('cs_model')}</p>
      </>}
      <button className="btn r-main" disabled={busy} onClick={run}>{L('cs_run')}</button>
      {ran && <p className="r-ok">{ran}</p>}
      <Refusal msg={err} />
    </div>
  </>
}

// ---------------------------------------------------------------- stage control: a truck no-show

/** Stage demo only (the demo key): the registered transporter holding a job does not come. The server runs the same
 * path as a missed slot: deposit forfeited by the stated rule, his score down, the lot rebooked to the standby truck. */
export function StageNoShow({ active }: { active: boolean }) {
  const [jobs, setJobs] = useState<JobM[] | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, once] = useOnce()
  const f = useCallback(() => roles.stageJobs().then((x) => setJobs(x.jobs.filter((j) => j.money?.held_payments && j.money.waiting_for === 'pickup_proof'))).catch(() => setJobs([])), [])
  usePoll(f, 5000, active)
  const go = (id: string) => once(async () => {
    setErr(null)
    try { const r = await roles.noShow(id); setMsg(L('cn_done', { job: r.job_id, n: r.lots })); f() } catch (e) { setErr(errText(e)) }
  })
  return (
    <div className="r-stage">
      <b>{L('cn_head')}</b>
      <span className="muted">{L('cn_sub')}</span>
      {jobs && jobs.length === 0 && <span className="muted">{L('cn_none')}</span>}
      {(jobs ?? []).map((j) => <button key={j.job_id} className="btn danger-btn r-main" disabled={busy} onClick={() => go(j.job_id)}>{L('cn_go', { job: j.job_id, slot: when(j.pickup_at) })}</button>)}
      {msg && <p className="r-ok">{msg}</p>}
      <Refusal msg={err} />
    </div>
  )
}

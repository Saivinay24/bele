// Test controls, reachable from every role screen in prototype mode when the server runs with BELE_DEMO=1. They stand
// in for time passing and for outside parties; they are not part of the product. English only, like the label says.
//   * the server clock (GET /api/health) and moving it on: +1 h, +4 h, +1 day (POST /api/demo/advance, demo key)
//   * a truck no-show on a job a registered transporter accepted (POST /api/demo/escrow/no-show {job_id}); the jobs
//     are read with this phone's transporter key, so it is offered where a transporter is signed in
import { useCallback, useEffect, useState } from 'react'
import { api, keys } from './api'
import { errText, Refusal } from './RoleBits'
import { roles, type JobM } from './apiRoles'
import type { Role } from './RoleKit'
import { Clock } from './icons'

const STEPS = [{ label: '+1 hour', min: 60 }, { label: '+4 hours', min: 240 }, { label: '+1 day', min: 1440 }]
const clock = (iso: string) => new Date(iso).toLocaleString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

export default function TestControls({ role }: { role: Role }) {
  const [open, setOpen] = useState(false)
  const [now, setNow] = useState<{ now: string; offset: number } | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [jobs, setJobs] = useState<JobM[] | null>(null)
  const readClock = useCallback(() => api.health().then((h) => setNow({ now: h.now, offset: h.demo_offset_min ?? 0 })).catch((e) => setErr(errText(e))), [])
  const readJobs = useCallback(() => {
    if (!keys.has('transporter')) return setJobs(null)
    roles.stageJobs().then((x) => setJobs(x.jobs.filter((j) => j.money?.held_payments && j.money.waiting_for === 'pickup_proof'))).catch((e) => { setJobs([]); setErr(errText(e)) })
  }, [])
  useEffect(() => { if (open) { readClock(); readJobs() } }, [open, readClock, readJobs])
  const advance = async (min: number, label: string) => {
    setBusy(true); setErr(null); setMsg(null)
    try { const r = await roles.advance(min); setNow({ now: r.now, offset: r.demo_offset_min }); setMsg(`Clock moved ${label}. Every open sale was run on the new time.`); readJobs() }
    catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }
  const noShow = async (id: string) => {
    setBusy(true); setErr(null); setMsg(null)
    try { const r = await roles.noShow(id); setMsg(`No-show run on job ${r.job_id}: ${r.lots} lot(s) put back for a new truck.`); readJobs() }
    catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }
  return <>
    <button className="test-fab" lang="en" onClick={() => setOpen(true)} aria-haspopup="dialog"><Clock size={16} />Stage clock</button>
    {open && (
      <div className="sheet-back" onClick={() => setOpen(false)}>
        <section className="sheet" role="dialog" aria-modal="true" aria-label="Stage clock" lang="en" onClick={(e) => e.stopPropagation()}>
          <div className="sheet-h"><b>Stage clock</b><button className="ghost" onClick={() => setOpen(false)}>Close</button></div>
          <div className="test-clock"><span className="muted">Server clock</span><b>{now ? clock(now.now) : '...'}</b>{now && now.offset > 0 && <small className="muted">moved on by {Math.round(now.offset / 60 * 10) / 10} h for testing</small>}</div>
          <div className="test-row">
            {STEPS.map((s) => <button key={s.min} className="btn" disabled={busy} onClick={() => advance(s.min, s.label)}>{s.label}</button>)}
          </div>
          <div className="test-block">
            <b>Truck no-show</b>
            <span className="muted">The registered transporter holding a job does not come: his deposit is forfeited by the stated rule and the lot is rebooked.</span>
            {jobs === null ? <span className="muted">{role === 'transporter' ? 'Loading jobs.' : 'Run it from a phone where a transporter is signed in: it lists his accepted jobs.'}</span>
              : jobs.length === 0 ? <span className="muted">No accepted job is waiting for its pickup.</span>
              : jobs.map((j) => <button key={j.job_id} className="btn danger-btn" disabled={busy} onClick={() => noShow(j.job_id)}>No-show on job {j.job_id}</button>)}
          </div>
          {busy && <p className="muted" role="status"><span className="dots" aria-hidden="true"><i /><i /><i /></span> Working: the server is running every open sale on the new time. This can take a few seconds.</p>}
          {msg && <p className="r-ok" role="status">{msg}</p>}
          <Refusal msg={err} />
        </section>
      </div>
    )}
  </>
}

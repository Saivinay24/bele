// The JanAI Cafe's agent flows (levels/flows): a chain of agents, each step a Lyzr agent (or Gemini), each answer
// checked by Bele's code, a code rule behind every step. A flow only proposes: every button here goes to an endpoint
// that existed before (a cosign still needs the farmer's yes, a re-list still needs his yes to sell). English, as the
// Cafe desk is. The call list is people who asked a person at the Cafe to call them back.
import { useCallback, useState } from 'react'
import { api } from './api'
import { roles, type CallRow, type FlowRun, type FlowStep } from './apiRoles'
import { errText, Refusal, usePoll } from './RoleBits'
import { useOnce } from './RoleKit'

const ACT: Record<string, string> = {
  cosign: 'Sign as witness', relist: 'Re-list for buyers', call_farmer: 'Add to call list',
  run_recovery: 'Why is it stuck?', open_case: 'Open the lot',
}
const LANG: Record<string, string> = { kn: 'Kannada', te: 'Telugu', hi: 'Hindi', en: 'English' }
const who = (by: string) => (by === 'rule' ? 'Bele rule' : by.startsWith('lyzr:') ? 'Lyzr agent · ' + by.slice(5) : by)

/** How the run was made: one chip per step, with the model, the seconds and any answer the checks refused. */
export function Trace({ steps }: { steps: FlowStep[] }) {
  return (
    <details className="terms flow-trace">
      <summary>How this was made: {steps.filter((s) => s.by !== 'rule').length} of {steps.length} steps by an agent, every answer checked by Bele</summary>
      <ol className="flow-steps">
        {steps.map((s, i) => (
          <li key={i} className={s.by === 'rule' ? 'by-rule' : s.by.startsWith('lyzr:') ? 'by-lyzr' : 'by-model'}>
            <b>{s.step}</b>
            <span className="muted small"> {s.agent} · {who(s.by)} · {s.seconds}s</span>
            {s.refused && <span className="small stopped-soft">Refused by the checks: {s.refused.join('; ')}. The Bele rule answered.</span>}
            {s.fell_back && <span className="small muted">No model answered ({s.fell_back}). The Bele rule answered.</span>}
          </li>
        ))}
      </ol>
    </details>
  )
}

export function CafeFlows({ select, active }: { select: (id: string) => void; active: boolean }) {
  const [run, setRun] = useState<FlowRun | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [done, setDone] = useState<Record<string, string>>({})
  const [rec, setRec] = useState<FlowRun | null>(null)
  const [busy, once] = useOnce()
  const go = (f: () => Promise<FlowRun>) => once(async () => {
    setErr(null); setDone({}); setRec(null)
    try { setRun(await f()) } catch (e) { setErr(errText(e)) }
  })
  const act = (p: any, a: string) => once(async () => {
    setErr(null)
    try {
      if (a === 'cosign') await api.cosign(p.case_id)
      else if (a === 'relist') await api.relist(p.case_id)
      else if (a === 'call_farmer') await roles.callFarmer(p.case_id, p.rule_says ? 'storage' : 'sale')
      else if (a === 'run_recovery') { setRec(await roles.flowRecovery(p.case_id)); return }
      else if (a === 'open_case') { select(p.case_id); return }
      setDone((d) => ({ ...d, [p.case_id + a]: 'Done' }))
    } catch (e) { setErr(errText(e)) }
  })
  const card = (p: any) => (
          <div key={p.case_id} className={'r-card' + (p.priority === 1 ? ' urgent' : '')}>
            <div className="lot-h"><b>{p.crop} {p.quantity_qtl} quintal</b>{p.priority && <span className={'tag p-' + p.priority}>{['', 'First', 'Today', 'Can wait'][p.priority]}</span>}{p.rule_says && <span className="tag">{p.rule_says.replace('_', ' ')}</span>}</div>
            <span>{p.text ?? p.note}</span>
            {p.talk && <ul className="small">{p.talk.map((t: string, i: number) => <li key={i}>{t}</li>)}</ul>}
            <div className="r-row">
              {(p.action ? [p.action] : p.actions ?? []).filter((a: string) => a !== 'none').map((a: string) => (
                done[p.case_id + a] ? <span key={a} className="r-ok">{done[p.case_id + a]}</span>
                  : <button key={a} className="btn" disabled={busy} onClick={() => act(p, a)}>{ACT[a] ?? a}</button>
              ))}
              <button className="ghost" onClick={() => select(p.case_id)}>Open</button>
            </div>
          </div>
  )
  if (!active && !run) return null
  const hold = run?.flow === 'sell_or_hold'
  return (
    <div className="role-block flows">
      <h3>Agent flows</h3>
      <p className="note quiet">A team of agents reads every lot and today's prices and proposes what to do. Each step is checked by Bele's code before the next one sees it. Nothing happens until you tap, and a tap only does what the Cafe could already do.</p>
      <div className="r-row">
        <button className="btn r-main" disabled={busy} onClick={() => go(roles.flowMorning)}>Plan my day</button>
        <button className="btn" disabled={busy} onClick={() => go(roles.flowHold)}>Check stored crop</button>
      </div>
      {busy && !run && <div className="working"><span className="dots"><i /><i /><i /></span></div>}
      <Refusal msg={err} />
      {run && <div className="flow-run">
        {run.headline && <h4>{run.headline}</h4>}
        {run.price_notes && run.price_notes.length > 0 && <>
          <ul className="flow-prices">{run.price_notes.slice(0, 3).map((n, i) => <li key={i}><span className={'trend t-' + n.trend} />{n.line}</li>)}</ul>
          {run.price_notes.length > 3 && <details className="terms"><summary>{run.price_notes.length - 3} more prices</summary>
            <ul className="flow-prices">{run.price_notes.slice(3).map((n, i) => <li key={i}><span className={'trend t-' + n.trend} />{n.line}</li>)}</ul></details>}
        </>}
        {run.proposals.length === 0 && <p className="muted">{hold ? 'No crop is in storage at this Cafe.' : 'Nothing needs the Cafe today.'}</p>}
        {run.proposals.filter((p) => p.priority !== 3).map((p) => card(p))}
        {run.proposals.some((p) => p.priority === 3) && <details className="terms"><summary>{run.proposals.filter((p) => p.priority === 3).length} can wait</summary>
          {run.proposals.filter((p) => p.priority === 3).map((p) => card(p))}</details>}
        <Trace steps={run.steps} />
      </div>}
      {rec && <Recovery run={rec} />}
    </div>
  )
}

/** One stuck sale: the cause, the evidence, the step and what to say to the farmer. */
export function Recovery({ run }: { run: FlowRun }) {
  const p = run.proposals[0]
  return (
    <div className="r-card flow-recovery">
      <b>Why it is stuck: {p.cause.replace(/_/g, ' ')}</b>
      <ul className="small">{p.evidence.map((e: string, i: number) => <li key={i}>{e}</li>)}</ul>
      <span><b>Next:</b> {p.step_means}. {p.why}</span>
      <span className="muted">When you call him: {p.say_to_farmer}</span>
      <Trace steps={run.steps} />
    </div>
  )
}

export function RecoveryButton({ cid }: { cid: string }) {
  const [run, setRun] = useState<FlowRun | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, once] = useOnce()
  return <>
    <button className="ghost" disabled={busy} onClick={() => once(async () => { setErr(null); try { setRun(await roles.flowRecovery(cid)) } catch (e) { setErr(errText(e)) } })}>{busy ? 'Reading the timeline…' : 'Why is this lot stuck?'}</button>
    <Refusal msg={err} />
    {run && <Recovery run={run} />}
  </>
}

/** A draft review note for one ring flag. The person reviewing decides; the note is saved only with their outcome. */
export function RingNote({ id, onSaved }: { id: number; onSaved: () => void }) {
  const [run, setRun] = useState<FlowRun | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, once] = useOnce()
  const p = run?.proposals[0]
  const save = (o: 'no_ring' | 'watch' | 'referred') => once(async () => {
    setErr(null)
    try { await roles.ringReview(id, o, p.note); onSaved() } catch (e) { setErr(errText(e)) }
  })
  if (!run) return <>
    <button className="ghost" disabled={busy} onClick={() => once(async () => { setErr(null); try { setRun(await roles.flowRing(id)) } catch (e) { setErr(errText(e)) } })}>{busy ? 'Drafting…' : 'Draft a review note'}</button>
    <Refusal msg={err} />
  </>
  return (
    <div className="flow-ring">
      <span>{p.plain}</span>
      <ul className="small">{p.evidence.map((e: string, i: number) => <li key={i}>{e}</li>)}</ul>
      <span className="small"><b>Ask first:</b> {p.questions.join(' ')}</span>
      <span className="small muted">Agent's suggestion: {p.suggest.replace(/_/g, ' ')}. You decide.</span>
      <blockquote className="small">{p.note}</blockquote>
      <div className="r-row">
        <button className="btn" disabled={busy} onClick={() => save('watch')}>Save note: watch</button>
        <button className="btn" disabled={busy} onClick={() => save('no_ring')}>Save note: no ring</button>
        <button className="ghost" disabled={busy} onClick={() => save('referred')}>Save note: referred</button>
      </div>
      <Refusal msg={err} />
      <Trace steps={run.steps} />
    </div>
  )
}

export function CafeCalls({ active, select, onCount }: { active: boolean; select: (id: string) => void; onCount?: (n: number) => void }) {
  const [rows, setRows] = useState<CallRow[] | null>(null)
  const [missing, setMissing] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [busy, once] = useOnce()
  const f = useCallback(() => roles.calls().then((x) => { setRows(x.calls); onCount?.(x.calls.length) }).catch((e) => { if (e?.missing) setMissing(true) }), [onCount])
  usePoll(f, 5000, active)
  if (missing) return null
  return (
    <div className="role-block">
      <h3>Call list</h3>
      <p className="note quiet">Farmers and buyers who asked a person to call them back, in their own language. No machine places these calls.</p>
      <Refusal msg={err} />
      {!rows ? <p className="muted">Loading…</p> : rows.length === 0 ? <p className="muted">No one is waiting for a call.</p> : rows.map((c) => (
        <div key={c.id} className="r-card">
          <div className="lot-h"><b>{c.name || (c.role === 'buyer' ? 'A buyer' : 'A farmer')}{c.phone_last4 ? ` · number ending ${c.phone_last4}` : ''}</b><span className="tag">{LANG[c.lang ?? ''] ?? c.lang}</span></div>
          <span className="muted small">{c.role === 'buyer' ? 'Buyer' : 'Farmer'} · about {c.reason} · {c.asked_by === 'operator' ? 'added by the Cafe' : 'asked for a call'} · {c.at.slice(0, 16).replace('T', ' ')}</span>
          <div className="r-row">
            <button className="btn" disabled={busy} onClick={() => once(async () => { setErr(null); try { await roles.callDone(c.id); await f() } catch (e) { setErr(errText(e)) } })}>Called</button>
            {c.case_id && <button className="ghost" onClick={() => select(c.case_id!)}>Open the lot</button>}
          </div>
        </div>
      ))}
    </div>
  )
}

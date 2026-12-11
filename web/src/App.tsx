import { useCallback, useEffect, useRef, useState } from 'react'
import { api, offline, OFFLINE_MSG, type Case } from './api'
import Phone from './Phone'
import CaseFile from './CaseFile'
import Side from './Side'

export default function App() {
  const [caseId, setCaseId] = useState<string | null>(() => { try { return localStorage.getItem('bele.case') } catch { return null } })
  const [c, setC] = useState<Case | null>(null)
  const [health, setHealth] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)

  const [down, setDown] = useState(false)
  // The lot is re-read every 2 seconds. A read that left before he answered, or before he opened another lot, can
  // come back after it; shown as it is, it would put the old question and its buttons back on screen. `turn` moves
  // on with every answer and every change of lot, and a read from an earlier turn is dropped. A read of the same
  // lot that is older than what is on screen (fewer events) is dropped too.
  const turn = useRef(0)
  const shown = useRef(caseId)
  const last = (x: Case) => (x.events?.length ? x.events[x.events.length - 1].seq : -1)
  const show = useCallback((x: Case) => setC((old) => (old && old.case_id === x.case_id && last(x) < last(old) ? old : x)), [])
  // an error stays until he has had time to read it (it used to be wiped by the next 2 second read)
  const errTimer = useRef<number | undefined>(undefined)
  const say = useCallback((m: string | null) => {
    window.clearTimeout(errTimer.current)
    setErr(m)
    if (m) errTimer.current = window.setTimeout(() => setErr(null), 9000)
  }, [])

  const select = useCallback((id: string | null) => {
    turn.current++; shown.current = id
    setCaseId(id); setC(null)
    try { id ? localStorage.setItem('bele.case', id) : localStorage.removeItem('bele.case') } catch { /* private window */ }
  }, [])

  const misses = useRef(0)
  const refresh = useCallback(async () => {
    if (!caseId) return
    const t = turn.current
    try {
      const x = await api.get(caseId)
      misses.current = 0; setDown(false)
      if (t === turn.current && shown.current === caseId) show(x)
    } catch (e: any) {
      if (t !== turn.current || shown.current !== caseId) return
      // the lot is gone (the demo data was replaced) or this phone's key no longer opens it: back to the start
      if (e?.status === 404 || e?.status === 401 || e?.status === 403) return select(null)
      if (++misses.current >= 2) setDown(true)
    }
  }, [caseId, select, show])

  const [stage, setStage] = useState(false)
  useEffect(() => {
    api.health().then(async (h) => {
      setHealth(h)
      if (h.demo_controls) { try { await api.session(); setStage(true) } catch { /* not in demo mode */ } }
    }).catch(() => say('The Bele server is not reachable.'))
  }, [])
  useEffect(() => { refresh(); const t = setInterval(refresh, 2000); return () => clearInterval(t) }, [refresh])

  const act = async (p: Promise<any>) => {
    turn.current++
    try {
      const r = await p
      const x: Case | null = r && r.case_id ? r : r && r.case ? r.case : null
      // the answer belongs to the lot it was given for; if he has moved to another lot meanwhile it is not shown
      if (x && shown.current === x.case_id) show(x)
      say(null); return r
    } catch (e: any) { say(offline(e) ? OFFLINE_MSG : e.message); return null }
    finally { turn.current++ }
  }

  const pills = health && <>
    <span className={'pill ' + (health.forecast ? 'ok' : 'off')}>Forecast {health.forecast ? 'Chronos-2, calibrated' : 'off'}</span>
    <span className={'pill ' + (health.voice ? 'ok' : 'off')}>Voice {health.voice ? 'on' : 'off'}</span>
    <span className="pill sim" title={health.price_reference}>Buyers, lender, trucks, bank, SMS: simulated</span>
  </>

  return (
    <div className="shell">
      <header className="top">
        <div className="brand">
          <img src="/bele.svg" alt="" width={34} height={34} />
          <div>
            <div className="brand-name">Bele <span lang="kn">ಬೆಲೆ</span></div>
            <div className="brand-sub" lang="en">A selling agent that works for the farmer, in Kannada</div>
          </div>
        </div>
        <div className="status" lang="en">{pills}</div>
      </header>
      {(err || down) && <div className="toast" role="alert" onClick={() => { say(null); setDown(false) }}>{err || OFFLINE_MSG}</div>}
      <main className="grid">
        <Phone c={c} voice={!!health?.voice} stage={stage} act={act} onCreated={(x) => { select(x.case_id); setC(x) }} refresh={refresh} onNew={() => select(null)} />
        <CaseFile c={c} />
        <Side key={stage ? 'stage' : 'plain'} c={c} act={act} select={select} refresh={refresh} />
      </main>
      {/* on a phone-width screen the farmer's conversation comes first; what is simulated is still said, below it */}
      <div className="status foot" lang="en">{pills}</div>
    </div>
  )
}

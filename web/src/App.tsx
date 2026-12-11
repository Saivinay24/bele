import { useCallback, useEffect, useState } from 'react'
import { api, type Case } from './api'
import Phone from './Phone'
import CaseFile from './CaseFile'
import Side from './Side'

export default function App() {
  const [caseId, setCaseId] = useState<string | null>(() => { try { return localStorage.getItem('bele.case') } catch { return null } })
  const [c, setC] = useState<Case | null>(null)
  const [health, setHealth] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)

  const select = useCallback((id: string | null) => {
    setCaseId(id); setC(null)
    try { id ? localStorage.setItem('bele.case', id) : localStorage.removeItem('bele.case') } catch { /* private window */ }
  }, [])

  const refresh = useCallback(async () => {
    if (!caseId) return
    try { setC(await api.get(caseId)); setErr(null) } catch (e: any) { setErr(e.message); if (/not found|404/i.test(e.message)) select(null) }
  }, [caseId, select])

  const [stage, setStage] = useState(false)
  useEffect(() => {
    api.health().then(async (h) => {
      setHealth(h)
      if (h.demo_controls) { try { await api.session(); setStage(true) } catch { /* not in demo mode */ } }
    }).catch(() => setErr('The Bele server is not reachable.'))
  }, [])
  useEffect(() => { refresh(); const t = setInterval(refresh, 2000); return () => clearInterval(t) }, [refresh])

  const act = async (p: Promise<any>) => {
    try { const r = await p; if (r && r.case_id) setC(r); else if (r && r.case) setC(r.case); setErr(null); return r }
    catch (e: any) { setErr(e.message); return null }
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
            <div className="brand-sub">A selling agent that works for the farmer, in Kannada</div>
          </div>
        </div>
        <div className="status">{pills}</div>
      </header>
      {err && <div className="toast" role="alert" onClick={() => setErr(null)}>{err}</div>}
      <main className="grid">
        <Phone c={c} voice={!!health?.voice} stage={stage} act={act} onCreated={(x) => { select(x.case_id); setC(x) }} onNew={() => select(null)} />
        <CaseFile c={c} />
        <Side key={stage ? 'stage' : 'plain'} c={c} act={act} select={select} refresh={refresh} />
      </main>
      {/* on a phone-width screen the farmer's conversation comes first; what is simulated is still said, below it */}
      <div className="status foot">{pills}</div>
    </div>
  )
}

import { useCallback, useEffect, useRef, useState } from 'react'
import { api, keys, offline, STAGE, STAGE_CLOCK, type Case } from './api'
import { canSwitch, chosenLang, lotLang, metaFailed, setMeta, t, TABLES, useI18n } from './i18n'
import { Lang as LangIcon } from './icons'
import { useRoleLang } from './i18n/roles'
import Phone, { setVoiceAudible, stopVoice } from './Phone'
import Call from './Call'
import CaseFile from './CaseFile'
import Side from './Side'
import { RoleSwitch } from './RolePicker'
import Login from './Login'
import BuyerScreen from './BuyerScreen'
import TransporterScreen from './TransporterScreen'
import MachineScreen from './MachineScreen'
import CafeScreen from './CafeScreen'
import SaleStrip from './SaleStrip'
import { keepRole, storedRole, type Role } from './RoleKit'
import TestControls from './TestControls'

export default function App() {
  const [caseId, setCaseId] = useState<string | null>(() => { try { return localStorage.getItem('bele.case') } catch { return null } })
  const [c, setC] = useState<Case | null>(null)
  const [health, setHealth] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)

  const [down, setDown] = useState(false)
  // the languages the server offers (none on a server without the language layer: Kannada only)
  // harvest machines are shown only when the server switches them on (features.harvest_machines)
  const [machines, setMachines] = useState(false)
  useEffect(() => { api.meta().then((m) => { setMeta(m); setMachines(!!m?.features?.harvest_machines) }).catch(metaFailed) }, [])
  const i18n = useI18n()
  // "no network" in the language of what is on the phone
  const OFFLINE_MSG = t(c ? lotLang(c) : chosenLang(i18n), 'offline')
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
  const [testing, setTesting] = useState(false) // the server's test controls (BELE_DEMO=1), prototype mode
  const [calling, setCalling] = useState(false) // Call Bele: the simulated handset in the phone's place
  useEffect(() => {
    api.health().then(async (h) => {
      setHealth(h)
      // the stage demo only with ?stage=1; otherwise the prototype keeps just the test-controls key and the Cafe's
      if (h.demo_controls) {
        if (STAGE) { try { await api.session(); setStage(true) } catch { /* not in demo mode */ } }
        else { try { await api.testSession(); setTesting(true) } catch { /* not in demo mode */ } }
      }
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
    } catch (e: any) {
      // a refused input (400, 422) is said in his language; the server's own line is English and names its fields
      const refused = e?.status === 400 || e?.status === 422
      // a wrong, expired or locked one-time code is said in his language too (the server names which in `reason`)
      const otp = e?.code === 'BAD_CODE' && ['wrong', 'expired', 'locked'].includes(e?.data?.reason) ? ('otp_' + e.data.reason) as 'otp_wrong' : null
      say(offline(e) ? OFFLINE_MSG : otp ? t(chosenLang(), otp) : refused && chosenLang() !== 'en' ? t(chosenLang(), 'err_check_input') : refused ? `${t('en', 'err_check_input')} (${e.message})` : e.message)
      return null
    }
    finally { turn.current++ }
  }

  // Who is using this screen. One app over the same lots and sale: the farmer, a buyer, a transporter, a harvest
  // machine owner, the Cafe. The pick is kept in this browser. On the stage demo the five screens stay mounted once opened, so a switch keeps
  // the farmer's open lot and a half-typed bid; only the one on show is visible (and polls).
  const [role, setRoleNow] = useState<Role | null>(storedRole)
  const shownRole: Role | null = role === 'machine' && !machines ? null : role
  const [seen, setSeen] = useState<Role[]>(() => (role ? [role] : []))
  const [picking, setPicking] = useState(false)
  // the header speaks the language of the screen under it: the farmer's own, the role screens' (English, Kannada, Telugu or Hindi),
  // English on the Cafe desk
  const rl = useRoleLang()
  const hl = role === 'operator' ? 'en' : role && role !== 'farmer' ? rl : chosenLang(i18n)
  const setRole = (r: Role) => {
    keepRole(r); setRoleNow(r); setPicking(false)
    setSeen((s) => (s.includes(r) ? s : [...s, r]))
    // off the stage, the farmer's phone opens only a lot this browser listed (the Cafe may have opened another)
    if (!stage && r === 'farmer' && caseId && !keys.isFarmer(caseId)) select(null)
  }
  const slot = (r: Role, el: React.ReactNode) => (seen.includes(r) ? <div key={r} className="role-slot" hidden={role !== r}>{el}</div> : null)

  /** Sign out on this phone: every key it holds is forgotten (the test-controls key stays), back to the first screen. */
  // one voice, and only for the screen in front: leaving the farmer's screen (another role, the role picker, the call
  // handset) stops it and keeps it quiet until he is back
  useEffect(() => { setVoiceAudible(role === 'farmer' && !picking && !calling) }, [role, picking, calling])
  const signOutAll = () => { stopVoice(); keys.signOut(); select(null); keepRole(null); setRoleNow(null); setSeen([]); setPicking(false) }

  return (
    <div className="shell">
      <header className="top">
        <div className="brand">
          <img src="/bele.svg" alt="" width={34} height={34} />
          <div>
            <div className="brand-name">Bele <span lang="kn">ಬೆಲೆ</span></div>
          </div>
        </div>
        {stage && role === 'farmer' && <div className="status" lang="en"><button className={'pill call-tab' + (calling ? ' on' : '')} onClick={() => setCalling(!calling)}>{calling ? 'Back to the app' : 'Call Bele'}</button></div>}
        {stage ? <RoleSwitch role={shownRole} set={setRole} machines={machines} />
          : shownRole && !picking && <div className="top-acts">
            <button className="pill change-role" onClick={() => setPicking(true)}><span lang={hl}>{t(hl, 'hdr_change_role')}</span></button>
            {/* the farmer signs out from Me (his profile); in its place his language, one tap from any screen */}
            {shownRole === 'farmer'
              ? canSwitch(i18n) && keys.person() && <button className="pill change-role lang-pill" onClick={() => window.dispatchEvent(new Event('bele:pick-lang'))} aria-label={t(hl, 'change_language')}><LangIcon size={16} /><span lang={hl}>{TABLES[hl].self_name}</span></button>
              : <button className="pill change-role" onClick={signOutAll}><span lang={hl}>{t(hl, 'hdr_sign_out')}</span></button>}
          </div>}
      </header>
      {(err || down) && <div className="toast" role="alert" onClick={() => { say(null); setDown(false) }}>{err || OFFLINE_MSG}</div>}
      {!shownRole || (picking && !stage) ? <Login current={shownRole} machines={machines} stage={stage} done={setRole} /> : (
      <main className={stage ? 'grid role-' + role : 'solo solo-' + shownRole}>
        {slot('farmer', calling ? <Call stage={stage} voice={!!health?.voice} /> : <Phone c={c} voice={!!health?.voice} stage={stage} act={act} onCreated={(x) => { select(x.case_id); setC(x) }} refresh={refresh} onNew={() => select(null)} machines={machines} signOut={() => { select(null); if (!stage) { keepRole(null); setRoleNow(null) } }} />)}
        {slot('buyer', <BuyerScreen stage={stage} active={role === 'buyer'} act={act} />)}
        {slot('transporter', <TransporterScreen stage={stage} active={role === 'transporter'} act={act} />)}
        {slot('machine', <MachineScreen stage={stage} active={role === 'machine'} act={act} />)}
        {slot('operator', <CafeScreen stage={stage} active={role === 'operator'} c={c} act={act} select={select} />)}
        {/* the farmer's file and the passbook: his own screen, and the stage. A buyer, a transporter or a machine owner never gets them */}
        {stage ? (
          <div className="cf-col">
            <SaleStrip c={c} go={setRole} />
            {role !== 'farmer' && c && <p className="stage-label" lang="en">Stage view of the lot. This is the farmer's own file: in the product a buyer, a transporter, a machine owner or the Cafe never sees it.</p>}
            <CaseFile c={c} />
          </div>
        ) : null}
        {stage && <Side key="stage" c={c} act={act} refresh={refresh} />}
      </main>
      )}
      {testing && STAGE_CLOCK && shownRole && !picking && <TestControls role={shownRole} />}
    </div>
  )
}

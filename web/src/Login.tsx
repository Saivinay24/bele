// The first screen: who you are here (farmer, buyer, transporter, JanAI Cafe; the harvest machine owner only when
// the server has machines switched on) and your language. Then:
//   * a farmer signs in on his own phone screen (LoginFarmer.tsx), in the language picked here; English takes him
//     straight in, in English, when the server offers English as a farmer language (BELE_LANGS names "en"); a server
//     that does not still asks him to pick Kannada, Telugu or Hindi;
//   * a buyer or a transporter signs in here with his phone number and a one-time code (POST /api/accounts/otp and
//     /verify, docs/levels/BUYERS.md), giving his details the first time; in this prototype the code is shown;
//   * the Cafe signs in with the demo session's operator key in demo mode, or pastes its key on its own screen.
import { useState } from 'react'
import { asciiDigits } from './i18n/words'
import { api, keys, offline, type AccountOut } from './api'
import en from './i18n/en'
import { chosenLang, choose, offeredList, t, TABLES, useI18n, type Key, type Lang, type Vars } from './i18n'
import { setRoleLang, type RLang } from './i18n/roles'
import { place } from './i18n/places'
import { ROLE_ICON, type Role } from './RoleKit'
import { Check } from './icons'

type DL = Lang
const fill = (s: string, v?: Vars) => (v ? s.replace(/\{(\w+)\}/g, (m, k: string) => (k in v ? String(v[k]) : m)) : s)
const MANDIS = ['Davangere', 'Harihara', 'Honnali', 'Shimoga', 'Shikaripura', 'H.B. Halli', 'Harappana Halli']
const KINDS = ['trader', 'fpo', 'processor', 'bulk', 'retailer'] as const
const NAME: Record<Role, Key> = { farmer: 'login_role_farmer', buyer: 'login_role_buyer', transporter: 'login_role_transporter', operator: 'login_role_cafe', machine: 'login_role_machine' }
const LINE: Record<Role, Key> = { farmer: 'login_role_farmer_line', buyer: 'login_role_buyer_line', transporter: 'login_role_transporter_line', operator: 'login_role_cafe_line', machine: 'login_role_machine_line' }
const DL_AT = 'bele.loginLang'
const BUY_CROPS = ['maize', 'onion', 'ragi', 'tomato', 'potato', 'tur']

export default function Login({ current, machines, stage, done }: { current: Role | null; machines: boolean; stage: boolean; done: (r: Role) => void }) {
  const i18n = useI18n()
  const farmerLangs = offeredList(i18n).map((o) => o.code)
  const [dl, setDl] = useState<DL>(() => { try { const x = localStorage.getItem(DL_AT); if (x === 'en' || x === 'kn' || x === 'te' || x === 'hi') return x } catch { /* private window */ } return chosenLang() })
  const [role, setRole] = useState<Role | null>(null)
  const tl = (k: Key, v?: Vars) => (dl === 'en' ? fill(en[k], v) : t(dl, k, v))
  const Tl = ({ k, v }: { k: Key; v?: Vars }) => <span lang={dl}>{tl(k, v)}</span>
  // a language the farmer's phone can run in: one the server offers (Kannada only on a server without languages)
  const farmerCan = (l: DL) => (farmerLangs.length === 0 ? l === 'kn' : farmerLangs.includes(l))
  const setLang = (l: DL) => { setDl(l); try { localStorage.setItem(DL_AT, l) } catch { /* private window */ } if (farmerCan(l)) choose(l) }
  const langs: DL[] = ['en', 'kn', ...(farmerLangs.length ? farmerLangs.filter((l) => l !== 'kn' && l !== 'en') : [])]
  // the Cafe is optional (only where a Cafe or FPO office exists) and comes last; no flow depends on it
  const roles: Role[] = ['farmer', 'buyer', 'transporter', ...(machines ? ['machine' as Role] : []), 'operator']

  const pickRole = (r: Role) => {
    if (r === 'farmer') {
      // his phone runs in the language picked here when the server offers it (English included, where it is);
      // otherwise he picks one the server does offer
      if (farmerCan(dl)) { choose(dl); return done('farmer') }
      return setRole('farmer')
    }
    if (r === 'buyer' || r === 'transporter' || r === 'machine') setRoleLang(dl)
    // a key this phone already holds (signed in before, or the stage demo's) opens the screen at once
    if (r === 'machine' || ((stage || r !== 'operator') && keys.has(r as 'buyer' | 'transporter' | 'operator'))) return done(r)
    setRole(r)
  }

  return (
    <section className="login" aria-label={tl('login_title')}>
      <div className="login-langs seg" role="group" aria-label={tl('login_lang')}>
        {langs.map((l) => <button key={l} lang={l} aria-pressed={dl === l} className={dl === l ? 'on' : ''} onClick={() => setLang(l)}>{l === 'en' ? 'English' : TABLES[l].self_name}</button>)}
      </div>
      {!role ? <>
        <div className="login-head">
          <img src="/bele.svg" alt="" width={48} height={48} />
          <h1><Tl k="login_title" /></h1>
          <p className="muted"><Tl k="login_sub" /></p>
        </div>
        <div className="role-cards">
          {roles.map((r) => {
            const Icon = ROLE_ICON[r]
            return (
              <button key={r} className={'role-card r-' + r + (current === r ? ' on' : '')} onClick={() => pickRole(r)}>
                <span className="role-icon" aria-hidden="true"><Icon size={26} /></span>
                <span className="role-card-names"><b lang={dl}>{tl(NAME[r])}</b></span>
                <span className="role-card-line" lang={dl}>{tl(LINE[r])}</span>
              </button>
            )
          })}
        </div>
        <p className="proto-line muted small" lang={dl}>{tl('proto_line')}</p>
      </> : role === 'farmer' ? (
        <div className="login-step">
          <h2><Tl k="login_lang" /></h2>
          <div className="lang-pick">
            {(farmerLangs.length ? farmerLangs : ['kn' as Lang]).map((l) => (
              <button key={l} className="big lang-btn" onClick={() => { choose(l); done('farmer') }}><span lang={l}>{TABLES[l].self_name}</span></button>
            ))}
          </div>
          <button className="ghost" onClick={() => setRole(null)}><Tl k="login_back" /></button>
        </div>
      ) : role === 'operator' ? (
        <div className="login-step">
          <h2><Tl k="login_role_cafe" /></h2>
          <p className="muted"><Tl k="login_cafe_english" /></p>
          <p className="muted" lang={dl}>{tl('login_cafe_note')}</p>
          {keys.has('operator')
            ? <button className="big yes" onClick={() => done('operator')}><Tl k="login_cafe_demo" /></button>
            : <><button className="big yes" onClick={() => done('operator')}><Tl k="login_go" /></button></>}
          <button className="ghost" onClick={() => setRole(null)}><Tl k="login_back" /></button>
        </div>
      ) : (
        <AccountSignIn role={role as 'buyer' | 'transporter'} tl={tl} dl={dl} back={() => setRole(null)} done={() => done(role)} />
      )}
    </section>
  )
}

/** The same phone-and-code sign-in, on the buyer's or the transporter's own screen: shown when this phone holds no
 * key for the role, or held one the server no longer knows (the database was replaced). It used to ask him to paste
 * a key there, which nobody outside a Cafe has, so sign-in looked dead. */
export function RoleSignIn({ role, lang, done }: { role: 'buyer' | 'transporter'; lang: RLang; done: () => void }) {
  const tl = (k: Key, v?: Vars) => (lang === 'en' ? fill(en[k], v) : t(lang, k, v))
  return <AccountSignIn role={role} tl={tl} dl={lang} done={done} />
}

function AccountSignIn({ role, tl, dl, back, done }: { role: 'buyer' | 'transporter'; tl: (k: Key, v?: Vars) => string; dl: DL; back?: () => void; done: () => void }) {
  const Tl = ({ k, v }: { k: Key; v?: Vars }) => <span lang={dl}>{tl(k, v)}</span>
  const [phone, setPhone] = useState(''), [code, setCode] = useState('')
  const [sent, setSent] = useState<any>(null)
  const [f, setF] = useState({ name: '', mandi: 'Davangere', kind: 'trader', crops: ['maize'] as string[], vehicle: '7 t LCV', capacity_qtl: '70' })
  const [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null)
  const [out, setOut] = useState<AccountOut | null>(null)
  const digits = (v: string, n: number) => asciiDigits(v).replace(/\D/g, '').slice(0, n)
  const known = !!sent?.registered
  const phoneOk = /^[6-9]\d{9}$/.test(phone), codeOk = /^\d{6}$/.test(code)
  const available = f.kind === 'retailer' ? ['tomato', 'onion', 'potato'] : BUY_CROPS
  const crops = f.crops.filter((c) => available.includes(c))
  const newOk = known || (f.name.trim().length >= 2 && (role === 'transporter' || crops.length > 0))
  // a refused input (400, 422) is said in the screen's language; the server's own line is English and names its fields
  const fail = (e: any) => setErr(offline(e) ? tl('offline') : e?.missing ? tl('not_here') : e?.code === 'DUPLICATE_NAME' ? tl('login_taken') : e?.code === 'BAD_CODE' && ['wrong', 'expired', 'locked'].includes(e?.data?.reason) ? tl(('otp_' + e.data.reason) as Key) : (e?.status === 400 || e?.status === 422) && dl !== 'en' ? tl('err_check_input') : String(e?.message || e))
  const send = async () => {
    setBusy(true); setErr(null)
    try { setSent(await api.accountOtp(role, phone)) } catch (e) { fail(e) } finally { setBusy(false) }
  }
  const verify = async () => {
    const cap = /^\d+$/.test(f.capacity_qtl) ? Number(f.capacity_qtl) : NaN
    if (role === 'transporter' && !known && !(cap >= 1 && cap <= 400)) { setErr(tl('login_capacity_range')); return }
    setBusy(true); setErr(null)
    try {
      const body = known ? { role, phone, code } : role === 'buyer'
        ? { role, phone, code, name: f.name.trim(), mandi: f.mandi, kind: f.kind, crops }
        : { role, phone, code, name: f.name.trim(), mandi: f.mandi, vehicle: f.vehicle.trim() || undefined, capacity_qtl: cap }
      const r = await api.accountVerify(body)
      setRoleLang(dl)
      setOut(r)
      if (r.status === 'active' && r.key) done()
    } catch (e) { fail(e) } finally { setBusy(false) }
  }
  return (
    <div className="login-step">
      <h2><Tl k={role === 'buyer' ? 'login_role_buyer' : 'login_role_transporter'} /></h2>
      <div className="draft">
        <label className="field"><Tl k="login_phone" /><input type="tel" inputMode="numeric" autoComplete="tel-national" maxLength={10} value={phone} disabled={!!sent} onChange={(e) => setPhone(digits(e.target.value, 10))} /></label>
        {sent && <CodeShownIn sms={sent.simulated_sms} tl={tl} dl={dl} />}
        {sent && <label className="field"><Tl k="login_code" /><input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(digits(e.target.value, 6))} /></label>}
        {sent && !known && <>
          <div className="draft-title"><Tl k="login_new_account" /></div>
          <label className="field"><Tl k={role === 'buyer' ? 'login_business_name' : 'login_name'} /><input maxLength={80} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="field"><Tl k="login_mandi" /><select value={f.mandi} onChange={(e) => setF({ ...f, mandi: e.target.value })}>{MANDIS.map((m) => <option key={m} value={m}>{place(dl, m)}</option>)}</select></label>
          {role === 'buyer' ? <>
            <label className="field"><Tl k="login_kind" /><select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>{KINDS.map((k) => <option key={k} value={k} lang={dl}>{tl(('kind_' + k) as Key)}</option>)}</select></label>
            <div className="field"><Tl k="login_buys" />
              <div className="chips" role="group">
                {available.map((c) => { const on = f.crops.includes(c); return <button type="button" key={c} lang={dl} aria-pressed={on} className={'chip' + (on ? ' on' : '')} onClick={() => setF({ ...f, crops: on ? f.crops.filter((x) => x !== c) : [...f.crops, c] })}>{tl(('crop_' + c) as Key)}</button> })}
              </div>
            </div>
          </> : <>
            <label className="field"><Tl k="login_vehicle" /><input maxLength={40} value={f.vehicle} onChange={(e) => setF({ ...f, vehicle: e.target.value })} /></label>
            <label className="field"><Tl k="login_capacity" /><input inputMode="numeric" value={f.capacity_qtl} onChange={(e) => setF({ ...f, capacity_qtl: asciiDigits(e.target.value) })} /></label>
          </>}
        </>}
      </div>
      {out && out.status !== 'active' && <p className="note"><Tl k="login_pending" /></p>}
      {err && <p className="stopped" role="alert">{err}</p>}
      {!sent
        ? <button className="big yes" disabled={busy || !phoneOk} onClick={send}><Tl k="login_send" /></button>
        : <button className="big yes" disabled={busy || !codeOk || !newOk} onClick={verify}><Check /><Tl k="login_verify" /></button>}
      {sent && codeOk && !newOk && <p className="hint" lang={dl}>{tl(role === 'buyer' ? 'login_fill_hint_crop' : 'login_fill_hint')}</p>}
      {sent && <button className="ghost" disabled={busy} onClick={() => { setSent(null); setCode(''); setOut(null); setErr(null) }}><Tl k="login_change_number" /></button>}
      {back && <button className="ghost" onClick={back}><Tl k="login_back" /></button>}
    </div>
  )
}

/** the same labelled code box as the farmer's, in the login screen's own language */
export function CodeShownIn({ sms, tl, dl }: { sms: unknown; tl: (k: Key, v?: Vars) => string; dl: DL }) {
  const code = String(sms ?? '').match(/\b(\d{6})\b/)?.[1]
  return code
    ? <div className="otp-shown" role="status"><b lang={dl}>{tl('login_code_is', { code })}</b><small className="muted small" style={{ display: 'block', marginTop: 4 }} lang={dl}>{tl('login_code_shown')}</small></div>
    : <p className="muted small" lang={dl}>{tl('login_code_sent')}</p>
}

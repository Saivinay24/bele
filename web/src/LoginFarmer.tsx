// The farmer signs in on his own phone: his mobile number, then the one-time code (POST /api/farmers/otp and
// /verify). In this prototype the code is shown on screen, clearly labelled; on a real phone it arrives by SMS. The
// first time, he also gives his name (as on his bank account), his base mandi and his village cluster.
import { useState } from 'react'
import { asciiDigits } from './i18n/words'
import { api, keys, profile } from './api'
import { Check } from './icons'
import { wire } from './i18n'
import { place } from './i18n/places'
import { L, useFT } from './FarmerKit'

const MANDIS = ['Davangere', 'Harihara', 'Honnali', 'Shimoga', 'Shikaripura', 'H.B. Halli', 'Harappana Halli']
/** the code out of the simulated SMS the server hands back on the demo ("Bele: your code is 123456. ...") */
export const codeIn = (sms: unknown) => String(sms ?? '').match(/\b(\d{6})\b/)?.[1] ?? null

export function CodeShown({ sms }: { sms: unknown }) {
  const code = codeIn(sms)
  return code
    ? <div className="otp-shown" role="status"><b><L k="login_code_is" v={{ code }} /></b><small className="muted small" style={{ display: 'block', marginTop: 4 }}><L k="login_code_shown" /></small></div>
    : <p className="muted small"><L k="login_code_sent" /></p>
}

export function FarmerSignIn({ act, done, sample }: { act: (p: Promise<any>) => Promise<any>; done: () => void; sample?: () => void }) {
  const { lang, tr } = useFT()
  const [phone, setPhone] = useState(''), [code, setCode] = useState(''), [name, setName] = useState('')
  const [mandi, setMandi] = useState('Davangere'), [village, setVillage] = useState('')
  const [sent, setSent] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const digits = (v: string, n: number) => asciiDigits(v).replace(/\D/g, '').slice(0, n)
  const known = !!sent?.registered
  const phoneOk = /^[6-9]\d{9}$/.test(phone), codeOk = /^\d{6}$/.test(code)
  const newOk = known || (name.trim().length >= 2 && village.trim().length >= 1)
  const send = async () => { setBusy(true); const r = await act(api.otp(phone)); setBusy(false); if (r) setSent(r) }
  const verify = async () => {
    setBusy(true)
    const r = await act(api.verify(phone, code, known ? undefined : name.trim(), wire(lang)))
    setBusy(false)
    if (!r) return
    if (!known) profile.set({ mandi, village: village.trim() })
    done()
  }
  return (
    <div className="screen">
      <div className="thread">
        <div className="bubble agent">
          <p lang={lang}>{tr('reg_hello')}</p>
        </div>
        <div className="draft">
          <label className="field"><L k="login_phone" /><input type="tel" inputMode="numeric" autoComplete="tel-national" maxLength={10} value={phone} disabled={!!sent} onChange={(e) => setPhone(digits(e.target.value, 10))} /></label>
          {sent && <CodeShown sms={sent.simulated_sms} />}
          {sent && <label className="field"><L k="login_code" /><input type="text" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(digits(e.target.value, 6))} /></label>}
          {sent && !known && <>
            <div className="draft-title"><L k="login_new_account" /></div>
            <label className="field"><L k="bank_name" /><input autoComplete="name" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} /></label>
            <label className="field"><L k="login_mandi" /><select value={mandi} onChange={(e) => setMandi(e.target.value)}>{MANDIS.map((m) => <option key={m} value={m}>{place(lang, m)}</option>)}</select></label>
            <label className="field"><L k="login_village" /><input maxLength={40} value={village} onChange={(e) => setVillage(e.target.value)} /></label>
          </>}
        </div>
      </div>
      <div className="actions">
        {!sent
          ? <>
            <button className="big yes" disabled={busy || !phoneOk} onClick={send}><L k="login_send" /></button>
            {sample && keys.hasStage() && <button className="ghost" lang="en" disabled={busy} onClick={sample}>Use the sample farmer</button>}
          </>
          : <>
            <button className="big yes" disabled={busy || !codeOk || !newOk} onClick={verify}><Check /><L k="login_verify" /></button>
            {/* a grey Sign in says why: the code is in but a first-time box (name, village) is still empty */}
            {codeOk && !newOk && <p className="hint" role="status" lang={lang}>{tr('login_fill_hint')}</p>}
            <button className="ghost" disabled={busy} onClick={() => { setSent(null); setCode('') }}><L k="login_change_number" /></button>
          </>}
      </div>
    </div>
  )
}

/** A farmer who signed in before on another phone (or before this screen existed): his mandi and village once. */
export function OnboardFarmer({ done }: { done: () => void }) {
  const { lang } = useFT()
  const [mandi, setMandi] = useState('Davangere'), [village, setVillage] = useState('')
  return (
    <div className="screen pane-screen">
      <div className="pane">
        <h2><L k="onboard_title" /></h2>
        <p className="pane-sub"><L k="onboard_sub" /></p>
        <div className="card">
          <label className="field"><L k="login_mandi" /><select value={mandi} onChange={(e) => setMandi(e.target.value)}>{MANDIS.map((m) => <option key={m} value={m}>{place(lang, m)}</option>)}</select></label>
          <label className="field"><L k="login_village" /><input lang={lang} maxLength={40} value={village} onChange={(e) => setVillage(e.target.value)} /></label>
        </div>
      </div>
      <div className="actions">
        <button className="big yes" disabled={!village.trim()} onClick={() => { profile.set({ mandi, village: village.trim() }); done() }}><L k="onboard_save" /></button>
      </div>
    </div>
  )
}

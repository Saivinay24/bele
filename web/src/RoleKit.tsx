// What the buyer, transporter, harvest machine and Cafe screens share: the role names, the key gate (outside the stage demo each of
// them pastes the key the JanAI Cafe issued), the language toggle (English, Kannada, Telugu, Hindi), and the quiet "not on this server" line.
import { useState } from 'react'
import { api, keys, type RoleKey } from './api'
import { RLANGS, RNAME, tr, setRoleLang, useRoleLang, type RLang } from './i18n/roles'
import { Desk, Harvester, Key, Person, Scale, Truck } from './icons'
import './roleLang.css'

export type Role = 'farmer' | 'buyer' | 'transporter' | 'machine' | 'operator'
export const ROLES: Role[] = ['farmer', 'buyer', 'transporter', 'machine', 'operator']
export const ROLE_ICON: Record<Role, (p: { size?: number }) => React.ReactElement> = { farmer: Person, buyer: Scale, transporter: Truck, machine: Harvester, operator: Desk }
/** the short English label of the stage switcher */
export const ROLE_SHORT: Record<Role, string> = { farmer: 'Farmer', buyer: 'Buyer', transporter: 'Transporter', machine: 'Machine', operator: 'Cafe' }
/** the role as the sale strip names it while a step waits on it */
export const ROLE_WAITING: Record<Role, string> = { farmer: 'farmer', buyer: 'buyer', transporter: 'transporter', machine: 'harvest machine owner', operator: 'Cafe' }

const AT = 'bele.role'
export const storedRole = (): Role | null => { try { const r = localStorage.getItem(AT); return ROLES.includes(r as Role) ? (r as Role) : null } catch { return null } }
export const keepRole = (r: Role | null) => { try { r ? localStorage.setItem(AT, r) : localStorage.removeItem(AT) } catch { /* private window */ } }

/** One tap, one request: the button is off until the answer is back. */
export function useOnce(): [boolean, (f: () => Promise<any>) => Promise<void>] {
  const [busy, setBusy] = useState(false)
  return [busy, async (f) => { if (busy) return; setBusy(true); try { await f() } catch { /* shown by the caller */ } finally { setBusy(false) } }]
}

export function LangToggle() {
  const lang = useRoleLang()
  return (
    <div className="seg small lang-toggle" role="group" aria-label={tr(lang, 'language')}>
      {RLANGS.map((l) => <button key={l} lang={l} aria-pressed={lang === l} className={lang === l ? 'on' : ''} onClick={() => setRoleLang(l)}>{RNAME[l]}</button>)}
    </div>
  )
}

/** The head of a role screen: icon, role name, who he is, and the language toggle (not on the Cafe screen). */
export function RoleHead({ role, title, who, toggle = true }: { role: Role; title: string; who?: React.ReactNode; toggle?: boolean }) {
  const Icon = ROLE_ICON[role]
  return (
    <div className="role-head">
      <span className="role-icon" aria-hidden="true"><Icon size={22} /></span>
      <div className="role-title"><h2>{title}</h2>{who && <div className="muted">{who}</div>}</div>
      {toggle && <LangToggle />}
    </div>
  )
}

export const NotHere = ({ lang }: { lang: RLang }) => <p className="muted not-here">{tr(lang, 'not_here')}</p>

/** Outside the stage demo: paste the key the Cafe issued. It is checked against the server before it is kept, and a
 * refusal is shown as the server said it. `english` is the Cafe's own screen (English only). */
export function KeyGate({ role, lang, english, done }: { role: RoleKey; lang: RLang; english?: boolean; done: () => void }) {
  const [key, setKey] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [busy, once] = useOnce()
  const L = (k: Parameters<typeof tr>[1]) => tr(english ? 'en' : lang, k)
  const go = () => once(async () => {
    setErr(null)
    try {
      const me = await api.checkKey(role, key)
      keys.set(role, key, me?.name ?? '')
      done()
    } catch (e: any) { setErr(e?.missing ? L('not_here') : String(e?.message || e)) }
  })
  return (
    <div className="key-gate">
      <span className="role-icon" aria-hidden="true"><Key size={22} /></span>
      <b>{english ? 'Paste the key from your JanAI Cafe' : L('key_title')}</b>
      <p className="muted">{english ? 'The Cafe key was issued when this Cafe was set up. It stays in this browser.' : L('key_hint')}</p>
      <div className="bid-form one">
        <label>{L('key_label')}<input value={key} autoComplete="off" spellCheck={false} onChange={(e) => setKey(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && key.trim()) go() }} /></label>
      </div>
      {err && <p className="stopped" role="alert">{err}</p>}
      <button className="btn" disabled={busy || !key.trim()} onClick={go}>{L('key_use')}</button>
    </div>
  )
}

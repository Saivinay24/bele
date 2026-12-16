// The first screen: who are you here. Five roles over the same lots and the same sale; each sees only what is his.
// English and Kannada side by side (the Kannada is machine drafted: native check pending).
import { tr, type RKey } from './i18n/roles'
import { ROLE_ICON, ROLES, ROLE_SHORT, type Role } from './RoleKit'

const NAME: Record<Role, RKey> = { farmer: 'role_farmer', buyer: 'role_buyer', transporter: 'role_transporter', machine: 'role_machine', operator: 'role_operator' }
const LINE: Record<Role, RKey> = { farmer: 'role_farmer_line', buyer: 'role_buyer_line', transporter: 'role_transporter_line', machine: 'role_machine_line', operator: 'role_operator_line' }

export default function RolePicker({ pick, current }: { pick: (r: Role) => void; current: Role | null }) {
  return (
    <section className="role-pick" aria-label="Who are you here?">
      <div className="role-pick-head">
        <h1 lang="en">{tr('en', 'picker_title')}</h1>
        <h1 lang="kn">{tr('kn', 'picker_title')}</h1>
        <p className="muted" lang="en">{tr('en', 'picker_sub')}</p>
        <p className="muted" lang="kn">{tr('kn', 'picker_sub')}</p>
      </div>
      <div className="role-cards">
        {ROLES.map((r) => {
          const Icon = ROLE_ICON[r]
          return (
            <button key={r} className={'role-card r-' + r + (current === r ? ' on' : '')} onClick={() => pick(r)}>
              <span className="role-icon" aria-hidden="true"><Icon size={26} /></span>
              <span className="role-card-names"><b lang="en">{tr('en', NAME[r])}</b><b lang="kn">{tr('kn', NAME[r])}</b></span>
              <span className="role-card-line" lang="en">{tr('en', LINE[r])}</span>
              <span className="role-card-line" lang="kn">{tr('kn', LINE[r])}</span>
            </button>
          )
        })}
      </div>
      <p className="lang-tag" lang="en">Kannada on this screen: native check pending</p>
    </section>
  )
}

/** Stage demo: jump between the five role screens in one click; each keeps its state. */
export function RoleSwitch({ role, set, machines = false }: { role: Role | null; set: (r: Role) => void; machines?: boolean }) {
  // the harvest machine owner only when the server switches machines on
  return (
    <div className="seg role-switch" role="group" aria-label="Role on screen" lang="en">
      {ROLES.filter((r) => r !== 'machine' || machines).map((r) => {
        const Icon = ROLE_ICON[r]
        return <button key={r} aria-pressed={role === r} className={role === r ? 'on' : ''} onClick={() => set(r)}><Icon size={16} />{ROLE_SHORT[r]}</button>
      })}
    </div>
  )
}

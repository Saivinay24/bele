// His profile: who he is (name, the last four digits of his number), his language, his base mandi and village
// cluster (kept on this phone), install on the home screen, and sign out.
import { useState, useSyncExternalStore } from 'react'
import { api, keys, profile } from './api'
import { Check } from './icons'
import { canSwitch, choose, offeredList, TABLES, useI18n, wire, type Lang } from './i18n'
import { place } from './i18n/places'
import { canInstall, install, onInstallChange } from './PwaRegister'
import { L, Pane, useFT } from './FarmerKit'

const MANDIS = ['Davangere', 'Harihara', 'Honnali', 'Shimoga', 'Shikaripura', 'H.B. Halli', 'Harappana Halli']

export default function FarmerProfile({ back, signOut, act, setPin }: { back: () => void; signOut: () => void; act: (p: Promise<any>) => Promise<any>; setPin?: () => void }) {
  const { lang, tr } = useFT()
  const i18n = useI18n()
  const me = keys.person()
  const [p, setP] = useState(() => profile.get() ?? { mandi: 'Davangere', village: '' })
  const [saved, setSaved] = useState(false)
  const installable = useSyncExternalStore(onInstallChange, canInstall)
  const setLang = (l: Lang) => { choose(l); if (keys.person() && wire(l)) act(api.setLang(l)) }
  const save = () => { profile.set({ mandi: p.mandi, village: p.village.trim() }); setSaved(true); window.setTimeout(() => setSaved(false), 2000) }
  return (
    <Pane title="home_profile" back={back}>
      <section className="card prof">
        <div className="prof-row"><span className="muted"><L k="login_name" /></span><b>{me?.name ?? ''}</b></div>
        <div className="prof-row"><span className="muted"><L k="pr_phone" /></span><b>•••••• {me?.last4 ?? ''}</b></div>
      </section>
      {canSwitch(i18n) && (
        <section className="card">
          <h3><L k="pr_lang" /></h3>
          <div className="seg lang-seg" role="group" aria-label={tr('pr_lang')}>
            {offeredList(i18n).map((o) => <button key={o.code} lang={o.code} aria-pressed={lang === o.code} className={lang === o.code ? 'on' : ''} onClick={() => setLang(o.code)}>{TABLES[o.code].self_name}</button>)}
          </div>
        </section>
      )}
      <section className="card">
        <label className="field"><L k="login_mandi" /><select value={p.mandi} onChange={(e) => setP({ ...p, mandi: e.target.value })}>{MANDIS.map((m) => <option key={m} value={m}>{place(lang, m)}</option>)}</select></label>
        <label className="field"><L k="login_village" /><input value={p.village} maxLength={40} onChange={(e) => setP({ ...p, village: e.target.value })} /></label>
        <button className="btn" onClick={save}>{saved && <Check size={16} />}<span lang={lang}>{tr('ag_save')}</span></button>
      </section>
      {/* the call PIN: set once, for calling Bele from any phone without the app (typed on the keypad, never said) */}
      {setPin && <section className="card">
        <h3><L k="call_pin_chip" /></h3>
        <p className="muted small" lang={lang}><L k="pr_pin_note" /></p>
        <button className="btn" onClick={setPin}><span lang={lang}>{tr('pr_pin_set')}</span></button>
      </section>}
      {installable && <button className="big even" onClick={() => install()}><L k="pr_install" /></button>}
      <button className="big no signout" onClick={signOut}><L k="pr_signout" /></button>
      <p className="muted small center"><L k="pr_signout_note" /></p>
    </Pane>
  )
}

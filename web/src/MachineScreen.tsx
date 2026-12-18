// The harvest machine owner's screen: the same sale, one step earlier. Who he is, his machine (base, rate per acre,
// free dates he can change), and the requests and bookings for it as day blocks in time order (accept or decline a
// request, mark an accepted one done). The hire is agreed here and paid straight to him, outside Bele's settlement
// slip. The server never sends him the farmer's name, phone, price or dues. English or Kannada (kept in this browser).
import { useCallback, useEffect, useState } from 'react'
import { asciiDigits } from './i18n/words'
import { api, CROP_EN, keys, rs, type Booking, type Machine } from './api'
import { cropName } from './i18n'
import { RLOCALE, tr, useRoleLang, type RKey, type RLang } from './i18n/roles'
import { KeyGate, NotHere, RoleHead, useOnce } from './RoleKit'

type Act = (p: Promise<any>) => Promise<any>
type Props = { stage: boolean; active: boolean; act: Act }

const crop = (lang: RLang, c: string) => (lang === 'en' ? CROP_EN[c] ?? c : cropName(c, lang))
const hm = (iso: string) => (iso || '').slice(11, 16)
/** a plain date (no time) read in the screen's language */
const date = (lang: RLang, iso: string) => new Date((iso || '').slice(0, 10) + 'T00:00:00').toLocaleDateString(RLOCALE[lang], { day: 'numeric', month: 'short' })
const weekday = (lang: RLang, iso: string) => new Date((iso || '').slice(0, 10) + 'T00:00:00').toLocaleDateString(RLOCALE[lang], { weekday: 'short' })
export const KIND: Record<string, RKey> = { combine_harvester: 'mk_combine_harvester', thresher: 'mk_thresher', maize_sheller: 'mk_maize_sheller' }
const STATUS: Record<string, RKey> = { requested: 'ms_requested', accepted: 'ms_accepted', declined: 'ms_declined', done: 'ms_done', cancelled: 'ms_cancelled' }

export default function MachineScreen({ stage, active, act }: Props) {
  const lang = useRoleLang()
  const [, bump] = useState(0)
  const has = keys.has('machine')
  const [me, setMe] = useState<Machine | null>(null)
  // 'missing': this server has no harvest machine routes yet; a refusal is shown as the server said it
  const [problem, setProblem] = useState<{ missing?: boolean; message?: string } | null>(null)
  const load = useCallback(() => {
    api.machineMe().then((m) => { setMe(m); setProblem(null) })
      .catch((e) => setProblem(e?.missing ? { missing: true } : e?.status === 401 || e?.status === 403 ? { message: e.message } : null))
  }, [])
  useEffect(() => { if (has) load() }, [has, stage, load])
  const forget = () => { keys.set('machine', ''); setMe(null); setProblem(null); bump((x) => x + 1) }

  const head = <RoleHead role="machine" title={tr(lang, 'role_machine')} who={me ? <>{me.name} · {tr(lang, KIND[me.kind] ?? 'mk_combine_harvester')} · {tr(lang, 'tp_base', { mandi: me.village ? `${me.village}, ${me.mandi}` : me.mandi })}</> : keys.machineName() || undefined} />
  if (!has) return (
    <section className="role-screen" lang={lang} aria-label="Harvest machine owner">
      {head}
      {/* the stage is handed a demo machine owner only by a server with harvest machines */}
      {stage ? <NotHere lang={lang} /> : <KeyGate role="machine" lang={lang} done={() => bump((x) => x + 1)} />}
    </section>
  )
  return (
    <section className="role-screen" lang={lang} aria-label="Harvest machine owner">
      {head}
      {problem?.missing ? <NotHere lang={lang} />
        : problem?.message ? <>
          <p className="stopped" role="alert">{problem.message}</p>
          {!stage && <button className="btn" onClick={forget}>{tr(lang, 'key_forget')}</button>}
        </>
        : !me ? <p className="muted">{tr(lang, 'loading')}</p>
        : <>
          <p className="note quiet">{tr(lang, 'm_never')}</p>
          <MyMachine lang={lang} me={me} saved={setMe} act={act} />
          <Bookings lang={lang} active={active} act={act} />
        </>}
    </section>
  )
}

/** His rate and free dates. What he types is what is sent; the server's answer is what is shown after. */
function MyMachine({ lang, me, saved, act }: { lang: RLang; me: Machine; saved: (m: Machine) => void; act: Act }) {
  const [busy, once] = useOnce()
  const [form, setForm] = useState({ rate: String(me.rate_rupees_per_acre), from: me.free_from, to: me.free_to })
  const [ok, setOk] = useState(false)
  useEffect(() => { setForm({ rate: String(me.rate_rupees_per_acre), from: me.free_from, to: me.free_to }) }, [me.machine_id]) // eslint-disable-line react-hooks/exhaustive-deps
  const changed = form.rate !== String(me.rate_rupees_per_acre) || form.from !== me.free_from || form.to !== me.free_to
  const valid = Number(form.rate) > 0 && !!form.from && !!form.to && form.from <= form.to
  const save = () => once(async () => {
    setOk(false)
    const m = await act(api.updateMachine({ free_from: form.from, free_to: form.to, rate_rupees_per_acre: Number(form.rate) }))
    if (m?.machine_id) { saved(m); setOk(true) }
  })
  return (
    <div className="supply machine-me">
      <div className="supply-h"><b>{tr(lang, 'm_mine')}</b><span className="muted">{tr(lang, 'm_line', { rate: Number(me.rate_rupees_per_acre).toLocaleString('en-IN'), from: date(lang, me.free_from), to: date(lang, me.free_to) })}</span></div>
      <div className="bid-form three">
        <label>{tr(lang, 'm_rate')}<input inputMode="numeric" value={form.rate} onChange={(e) => { setOk(false); setForm({ ...form, rate: asciiDigits(e.target.value).replace(/[^0-9.]/g, '') }) }} /></label>
        <label>{tr(lang, 'm_from')}<input type="date" value={form.from} onChange={(e) => { setOk(false); setForm({ ...form, from: e.target.value }) }} /></label>
        <label>{tr(lang, 'm_to')}<input type="date" value={form.to} min={form.from} onChange={(e) => { setOk(false); setForm({ ...form, to: e.target.value }) }} /></label>
      </div>
      <div className="job-actions">
        <button className="btn" disabled={busy || !changed || !valid} onClick={save}>{tr(lang, 'm_save')}</button>
        {ok && !changed && <span className="muted" role="status">{tr(lang, 'm_saved')}</span>}
      </div>
    </div>
  )
}

function Bookings({ lang, active, act }: { lang: RLang; active: boolean; act: Act }) {
  const [busy, once] = useOnce()
  const [data, setData] = useState<{ block_hours: number; bookings: Booking[] } | null>(null)
  const [missing, setMissing] = useState(false)
  // a refusal the server gave for one booking: OVERLAP names the booking he already holds that day
  const [refusal, setRefusal] = useState<Record<string, { code?: string; clashes_with?: string; message?: string }>>({})
  const load = useCallback(() => { api.machineBookings().then((d) => { setData(d); setMissing(false) }).catch((e) => { if (e?.missing) setMissing(true) }) }, [])
  useEffect(() => { if (!active) return; load(); const t = setInterval(load, 3000); return () => clearInterval(t) }, [load, active])
  if (missing) return <NotHere lang={lang} />

  const all = data?.bookings ?? []
  const what = (b?: Booking) => b ? `${tr(lang, 'acres', { n: b.acres })} ${crop(lang, b.crop)}, ${b.pickup.village_cluster}, ${date(lang, b.date)}` : tr(lang, 'm_overlap_other')
  const doIt = (b: Booking, w: 'accept' | 'decline' | 'done') => once(async () => {
    try {
      await api.bookingAct(b.booking_id, w)
      setRefusal((r) => { const { [b.booking_id]: _, ...rest } = r; return rest })
    } catch (e: any) {
      if (e?.status === 409) setRefusal((r) => ({ ...r, [b.booking_id]: { code: e.code, clashes_with: e.data?.clashes_with, message: e.message } }))
      else await act(Promise.reject(e))
    }
    load()
  })
  // what is still ahead comes first, the day that comes first on top (a request and a booking on the same day sit
  // together); finished, declined and cancelled ones follow, the latest first
  const ahead = (b: Booking) => b.status === 'requested' || b.status === 'accepted'
  const at = (b: Booking) => b.starts_at || b.date
  const ordered = [...all.filter(ahead).sort((a, b) => at(a).localeCompare(at(b))), ...all.filter((b) => !ahead(b)).sort((a, b) => at(b).localeCompare(at(a)))]
  const note = all.find((b) => b.payment_note)?.payment_note

  return (
    <div className="role-block">
      <h3>{tr(lang, 'm_book_head')}</h3>
      {data && <p className="muted">{tr(lang, 'm_book_sub', { h: data.block_hours })}</p>}
      {note && <p className="terms pay-note">{note[0].toUpperCase() + note.slice(1)}</p>}
      {!data ? <p className="muted">{tr(lang, 'loading')}</p> : ordered.length === 0 ? <p className="muted">{tr(lang, 'm_book_none')}</p> : (
        <ol className="schedule">
          {ordered.map((b) => {
            const no = refusal[b.booking_id]
            const clash = no?.code === 'OVERLAP' ? all.find((x) => x.booking_id === no.clashes_with) : undefined
            return (
              <li key={b.booking_id} className={'block-row s-' + b.status}>
                <div className="block-time"><b>{date(lang, b.date)}</b><span className="muted">{weekday(lang, b.date)}</span>{b.starts_at && <span>{hm(b.starts_at)}</span>}{b.ends_at && <span>{hm(b.ends_at)}</span>}</div>
                <div className="block-body">
                  <div className="lot-h">
                    <b>{tr(lang, 'acres', { n: b.acres })} {crop(lang, b.crop)}</b>
                    <span className={'tag s-' + b.status}>{tr(lang, STATUS[b.status] ?? 'ms_requested')}</span>
                  </div>
                  <div>{tr(lang, 'm_at', { village: b.pickup.village_cluster, near: b.pickup.near, km: b.distance_km })}</div>
                  <div className="won-line">
                    <span className="muted">{tr(lang, 'm_hire')}</span><b>{rs(b.est_hire_rupees)}</b>
                  </div>
                  <div className="muted">{tr(lang, b.booked_by === 'buyer' ? 'm_by_buyer' : 'm_by_farmer')}</div>
                  {no?.code === 'OVERLAP' && <p className="stopped" role="alert">{tr(lang, 'm_overlap', { what: what(clash) })}</p>}
                  {no && no.code !== 'OVERLAP' && <p className="stopped" role="alert">{no.message}</p>}
                  {b.status === 'requested' && (
                    <div className="job-actions">
                      <button className="btn" disabled={busy || no?.code === 'OVERLAP'} onClick={() => doIt(b, 'accept')}>{tr(lang, 'tp_accept')}</button>
                      <button className="ghost" disabled={busy} onClick={() => doIt(b, 'decline')}>{tr(lang, 'tp_decline')}</button>
                    </div>
                  )}
                  {b.status === 'accepted' && <div className="job-actions"><button className="ghost" disabled={busy} onClick={() => doIt(b, 'done')}>{tr(lang, 'm_done')}</button></div>}
                </div>
              </li>
            )
          })}
        </ol>
      )}
    </div>
  )
}

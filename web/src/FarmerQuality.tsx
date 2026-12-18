// The quality check (docs/levels/QUALITY.md), maize first. The server picks the bags; each photo is taken in the app
// with its place and time; the meter is read by the model when live and typed in fallback; the grade is a
// suggestion ("AI suggested, not yet validated"); the seal is drawn on screen as a QR code. Nothing here changes the
// money: the slip still pays on the farm-gate meter and weighbridge.
import { useRef, useState } from 'react'
import { asciiDigits } from './i18n/words'
import { api, keys, offline, type Case } from './api'
import { Check } from './icons'
import type { Key } from './i18n'
import QrCode from './QrCode'
import { CameraIcon, ErrLine, FallbackTag, L, Loading, Pane, useAiMode, useFT, useLoad } from './FarmerKit'

// the stage demo only, when the browser gives no location: the lot's home mandi as the server knows it (bele/geo.py)
const DEMO_SPOT = { lat: 14.464, lon: 75.922, accuracy: 50 }

/** a phone photo made smaller before it leaves the phone (the server keeps 1024 px anyway) */
async function shrink(f: File): Promise<Blob> {
  try {
    const bmp = await createImageBitmap(f)
    const k = Math.min(1, 1600 / Math.max(bmp.width, bmp.height))
    const cv = document.createElement('canvas')
    cv.width = Math.round(bmp.width * k); cv.height = Math.round(bmp.height * k)
    cv.getContext('2d')!.drawImage(bmp, 0, 0, cv.width, cv.height)
    const b = await new Promise<Blob | null>((ok) => cv.toBlob(ok, 'image/jpeg', 0.85))
    return b ?? f
  } catch { return f }
}
const where = () => new Promise<{ lat: number; lon: number; accuracy: number }>((ok, no) => {
  if (!navigator.geolocation) return no(new Error('no location'))
  navigator.geolocation.getCurrentPosition((p) => ok({ lat: p.coords.latitude, lon: p.coords.longitude, accuracy: Math.max(1, p.coords.accuracy) }), no, { enableHighAccuracy: true, timeout: 15000, maximumAge: 30000 })
})

const kindKey = (k: string): { key: Key; n?: string } => (k.startsWith('bag_') ? { key: 'q_photo_bag', n: k.slice(4) } : k === 'meter' ? { key: 'q_photo_meter' } : { key: 'q_photo_seal' })

export default function FarmerQuality({ c, back }: { c: Case; back: () => void }) {
  const { lang, tr } = useFT()
  const aiMode = useAiMode()
  // { s: null }: no check started yet on this lot
  const { data: box, err: qErr, reload } = useLoad(() => api.qualityGet(c.case_id).then((s) => ({ s })).catch((e) => { if (e?.status === 404 && e?.code === 'NOT_STARTED') return { s: null }; throw e }), [c.case_id])
  const q: any = box?.s ?? null
  const [nonce, setNonce] = useState<string | null>(null)
  const [bags, setBags] = useState('')
  const [meter, setMeter] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState<any>(null)
  const [noLoc, setNoLoc] = useState(false)
  const [res, setRes] = useState<any>(null) // the last assess answer
  const [said, setSaid] = useState<{ say: string; say_en: string } | null>(null)
  const file = useRef<HTMLInputElement>(null)
  const want = useRef<string>('')
  const notMaize = c.lot?.crop !== 'maize'

  const run = async (tag: string, f: () => Promise<any>) => {
    setBusy(tag); setErr(null)
    try { return await f() } catch (e: any) { setErr(offline(e) ? new Error(tr('offline')) : e); return null } finally { setBusy(null) }
  }
  const start = (n: number) => run('start', async () => {
    const r = await api.qualityStart(c.case_id, n)
    setNonce(r.nonce); setSaid({ say: r.say, say_en: r.say_en }); reload()
  })
  const pick = (kind: string) => { want.current = kind; file.current?.click() }
  const upload = async (f: File, spot?: typeof DEMO_SPOT) => run('photo', async () => {
    let loc = spot
    if (!loc) {
      try { loc = await where() } catch { setNoLoc(true); throw new Error(tr('q_no_location')) }
    }
    setNoLoc(false)
    let live = nonce
    if (!live) { const r = await api.qualityStart(c.case_id, q.bags_total); live = r.nonce; setNonce(live) }
    const img = await shrink(f)
    try {
      await api.qualityPhoto(c.case_id, { kind: want.current, nonce: live!, ...loc, image: img })
    } catch (e: any) {
      if (e?.code !== 'NONCE_EXPIRED' && e?.code !== 'NONCE') throw e
      const r = await api.qualityStart(c.case_id, q.bags_total); setNonce(r.nonce)
      await api.qualityPhoto(c.case_id, { kind: want.current, nonce: r.nonce, ...loc, image: img })
    }
    reload()
  })
  const lastFile = useRef<File | null>(null)
  const onFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    lastFile.current = f
    upload(f)
  }
  const assess = () => run('assess', async () => {
    const n = meter.trim() ? Number(meter.replace(',', '.')) : null
    const r = await api.qualityAssess(c.case_id, n != null && Number.isFinite(n) ? n : null)
    setRes(r); setSaid({ say: r.say, say_en: r.say_en }); reload()
  })
  const seal = () => run('seal', async () => { const r = await api.qualitySeal(c.case_id); setSaid({ say: r.say, say_en: r.say_en }); reload() })

  const have = new Set<string>((q?.photos ?? []).map((p: any) => p.kind))
  const kinds: string[] = q?.kinds_needed ?? []
  const preSeal = kinds.filter((k) => k !== 'sealed_sample')
  const readyToAssess = q && preSeal.every((k) => have.has(k))
  const review = q?.meter?.status === 'human_review' || res?.status === 'human_review'
  const grade = q?.grade ?? res?.grade
  return (
    <Pane title="home_quality" back={back}>
      <p className="pane-sub"><L k="q_sub" /></p>
      <input ref={file} type="file" accept="image/*" capture="environment" hidden onChange={onFile} />
      {notMaize && <p className="note"><L k="q_maize_only" /></p>}
      <ErrLine e={qErr} />
      {box && !box.s && !notMaize && (c.terminal ? <p className="note"><L k="q_closed" /></p> : (
        <div className="card">
          <label className="field"><L k="q_bags_total" /><input inputMode="numeric" value={bags} onChange={(e) => setBags(asciiDigits(e.target.value).replace(/\D/g, '').slice(0, 4))} /></label>
          <button className="big yes" disabled={!!busy || !(Number(bags) > 0)} onClick={() => start(Number(bags))}><L k="q_start" /></button>
        </div>
      ))}
      {!box && !qErr && <Loading />}
      {said && <div className="bubble agent"><p lang={lang}>{said.say}</p>{keys.hasStage() && <p className="en" lang="en">{said.say_en}</p>}</div>}
      {q && <>
        <p className="q-bags"><L k="q_bags_picked" v={{ bags: (q.bags ?? []).join(', ') }} /></p>
        <p className="muted small"><L k="q_location" /></p>
        <ul className="q-kinds">
          {kinds.map((k) => {
            const { key, n } = kindKey(k)
            const done = have.has(k)
            const locked = q.sealed || (k === 'sealed_sample' && !q.moisture_pct)
            return (
              <li key={k} className={done ? 'done' : ''}>
                <span className="q-kind">{done ? <Check size={18} /> : <CameraIcon size={18} />}<L k={key} v={n ? { n } : undefined} /></span>
                {!q.sealed && <button className="btn" disabled={!!busy || locked} onClick={() => pick(k)}><span lang={lang}>{tr(done ? 'q_retake' : 'q_take')}</span></button>}
              </li>
            )
          })}
        </ul>
        {busy === 'photo' && <Loading />}
        {noLoc && <p className="hint"><L k="q_no_location" /></p>}
        {noLoc && keys.hasStage() && lastFile.current && <button className="demo-skip" lang="en" disabled={!!busy} onClick={() => upload(lastFile.current!, DEMO_SPOT)}>Demo only: this browser gave no location, use the lot's home mandi position</button>}

        {readyToAssess && !q.sealed && (
          <div className="card">
            <label className="field"><L k="q_meter" /><input inputMode="decimal" value={meter} onChange={(e) => setMeter(e.target.value.replace(/[^0-9.,]/g, '').slice(0, 5))} /></label>
            <p className="muted small"><L k={aiMode === 'live' ? 'q_meter_model' : 'q_meter_typed'} /></p>
            <button className="big yes" disabled={!!busy || (aiMode !== 'live' && !meter.trim())} onClick={assess}><L k="q_assess" /></button>
          </div>
        )}
        {review && <p className="note"><L k="q_review" /></p>}
        {q.moisture_pct != null && (
          <div className="card q-result">
            <b><L k="q_moisture" v={{ pct: q.moisture_pct }} /></b>
            {q.moisture_source === 'typed' && <small className="muted"><L k="q_meter_typed" /></small>}
            {grade ? <><b><L k="q_grade" v={{ grade: grade.range }} /></b><span className="ai-label"><L k="q_ai_label" /></span><FallbackTag mode={grade.mode} /></>
              : <p className="muted"><L k="q_no_grade" /></p>}
            <FallbackTag mode={q.meter?.ai_mode} />
            <small className="muted"><L k="q_slip" /></small>
          </div>
        )}
        {q.moisture_pct != null && !q.sealed && have.has('sealed_sample') && !review && <button className="big yes" disabled={!!busy} onClick={seal}><L k="q_seal" /></button>}
        {q.sealed && q.payload && (
          <div className="card q-seal print-area">
            <b><L k="q_sealed" v={{ sample: q.sample_no }} /></b>
            <QrCode text={q.payload} label={tr('q_sealed', { sample: q.sample_no })} />
            <p className="muted small"><L k="q_qr_note" /></p>
          </div>
        )}
      </>}
      <ErrLine e={err} />
    </Pane>
  )
}

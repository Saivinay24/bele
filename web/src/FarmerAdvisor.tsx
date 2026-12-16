// The crop advisor (POST /api/advisor/ask): a question by text, voice or photo. Answered only from stored official
// passages with their source and date, a confidence, and the Kisan Call Centre when Bele is not sure. Never a
// diagnosis. Only for farmers who sell on Bele (the server says so with ADVISOR_FOR_SELLERS).
import { useRef, useState } from 'react'
import { api, keys, offline } from './api'
import { useRecorder } from './recorder'
import { Mic, Stop } from './icons'
import { wire, type Key } from './i18n'
import { CameraIcon, ErrLine, FallbackTag, L, Pane, useFT } from './FarmerKit'

const CONF: Record<string, Key> = { high: 'conf_high', medium: 'conf_medium', low: 'conf_low' }

export default function FarmerAdvisor({ back }: { back: () => void }) {
  const { lang, tr } = useFT()
  const [text, setText] = useState('')
  const [photo, setPhoto] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [r, setR] = useState<any>(null)
  const [err, setErr] = useState<any>(null)
  const rec = useRecorder()
  const pic = useRef<HTMLInputElement>(null)
  const ask = async (audio?: Blob) => {
    setBusy(true); setErr(null); setR(null)
    try { setR(await api.advisor({ text: text.trim() || undefined, lang: wire(lang), photo: photo ?? undefined, audio })) }
    catch (e: any) { setErr(offline(e) ? new Error(tr('offline')) : e) } finally { setBusy(false) }
  }
  const spoken = async () => { const b = await rec.stop(); if (b) ask(b) }
  const sellers = err?.code === 'ADVISOR_FOR_SELLERS'
  return (
    <Pane title="home_advisor" back={back} foot={<>
      <textarea className="ask-box" rows={2} lang={lang} value={text} placeholder={tr('ad_placeholder')} aria-label={tr('ad_placeholder')} maxLength={500} onChange={(e) => setText(e.target.value)} />
      <div className="row even3">
        <button className="btn ghosty" onClick={() => pic.current?.click()} disabled={busy}><CameraIcon size={18} /><span lang={lang}>{tr(photo ? 'ad_photo_added' : 'ad_photo')}</span></button>
        <button className={'btn ghosty' + (rec.on ? ' live' : '')} disabled={busy} onClick={rec.on ? spoken : rec.start}>{rec.on ? <Stop size={18} /> : <Mic size={18} />}<span lang={lang}>{tr(rec.on ? 'ask_stop' : 'ask_speak')}</span></button>
        <button className="btn" disabled={busy || (!text.trim() && !photo)} onClick={() => ask()}><span lang={lang}>{tr('ask_send')}</span></button>
      </div>
      <input ref={pic} type="file" accept="image/*" capture="environment" hidden onChange={(e) => { setPhoto(e.target.files?.[0] ?? null); e.target.value = '' }} />
    </>}>
      <p className="pane-sub"><L k="ad_sub" /></p>
      <FallbackTag />
      {busy && <div className="working"><span className="dots"><i /><i /><i /></span></div>}
      {sellers ? <p className="note"><L k="ad_sellers" /></p> : <ErrLine e={err} />}
      {r && (
        <div className="card adv">
          {r.said && <p lang={lang}>{r.said}</p>}
          {r.confidence && <p><b><L k="ad_conf" v={{ c: tr(CONF[r.confidence] ?? 'conf_low') }} /></b></p>}
          <FallbackTag mode={r.answer?.mode ?? r.mode} />
          {r.answer?.kind === 'worded_from_passages' && <p lang={lang}>{r.answer.text}</p>}
          {(r.passages ?? []).length > 0 && <>
            <p className="muted small"><L k="english_source" /></p>
            {r.passages.map((p: any) => (
              <blockquote key={p.id} className="passage" lang="en">
                <p>{p.text}</p>
                <small><L k="source_is" v={{ src: `${p.source?.publisher ?? ''}, ${p.source?.name ?? ''} (${p.source?.fetched ?? ''})` }} /></small>
                {p.source?.url && <small className="src-url">{p.source.url}</small>}
              </blockquote>
            ))}
          </>}
          {r.outcome !== 'answered' && r.helpline && <p className="note"><L k="ad_escalate" v={{ number: r.helpline.number, hours: r.helpline.hours ?? '' }} /></p>}
          <p className="muted small"><L k="ad_not_diag" /></p>
          {keys.hasStage() && r.why && <small className="gloss" lang="en">{r.why}</small>}
        </div>
      )}
      <p className="kcc"><L k="ad_kcc" v={{ number: r?.helpline?.number ?? '1800-180-1551' }} /></p>
    </Pane>
  )
}

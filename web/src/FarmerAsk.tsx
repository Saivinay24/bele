// Ask Bele (POST /api/farmer/ask): a typed or spoken question about his own sale. The model (when live) only picks
// which of a fixed list of questions it is; the answer and every figure in it are built by code from his records.
import { useState } from 'react'
import { api, keys, offline } from './api'
import { useRecorder } from './recorder'
import { Mic, Stop } from './icons'
import { wire } from './i18n'
import { errText, FallbackTag, L, Pane, useFT } from './FarmerKit'

type QA = { q: string; a?: string; en?: string; mode?: string; err?: string }

const b64 = (b: Blob) => new Promise<string>((ok, no) => {
  const r = new FileReader()
  r.onload = () => ok(String(r.result).split(',')[1] ?? '')
  r.onerror = () => no(r.error)
  r.readAsDataURL(b)
})

export default function FarmerAsk({ back }: { back: () => void }) {
  const { lang, tr } = useFT()
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [log, setLog] = useState<QA[]>([])
  const rec = useRecorder()
  const send = async (body: Parameters<typeof api.ask>[0], shown: string) => {
    setBusy(true)
    const i = log.length
    setLog((l) => [...l, { q: shown }])
    try {
      const r = await api.ask({ ...body, ...(wire(lang) ? { lang } : {}) })
      setLog((l) => l.map((x, j) => (j === i ? { ...x, a: r.answer, en: r.answer_en, mode: r.understood_by?.mode } : x)))
    } catch (e: any) {
      setLog((l) => l.map((x, j) => (j === i ? { ...x, err: offline(e) ? tr('offline') : e?.missing ? tr('not_here') : errText(e, lang, tr) } : x)))
    } finally { setBusy(false) }
  }
  const typed = () => { const q = text.trim(); if (!q) return; setText(''); send({ text: q }, q) }
  const spoken = async () => {
    const blob = await rec.stop()
    if (!blob) return
    send({ audio_b64: await b64(blob), mime: (blob.type || 'audio/webm').slice(0, 40) }, tr('voice_reply_sending'))
  }
  return (
    <Pane title="home_ask" back={back} foot={<>
      <div className="ask-row">
        <input value={text} lang={lang} placeholder={tr('ask_placeholder')} aria-label={tr('ask_placeholder')} maxLength={500} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') typed() }} />
        <button className="btn" disabled={busy || !text.trim()} onClick={typed}><span lang={lang}>{tr('ask_send')}</span></button>
      </div>
      <button className={'mic-wide' + (rec.on ? ' live' : '')} disabled={busy} onClick={rec.on ? spoken : rec.start}>
        {rec.on ? <Stop size={22} /> : <Mic size={22} />}<L k={rec.on ? 'ask_stop' : 'ask_speak'} />
      </button>
      {rec.error && <p className="hint"><L k="no_mic" /></p>}
    </>}>
      <p className="pane-sub"><L k="ask_sub" /></p>
      <FallbackTag />
      <div className="thread inline">
        {log.map((x, i) => (
          <div key={i} className="qa">
            <div className="bubble farmer"><p lang={lang}>{x.q}</p></div>
            {x.a && <div className="bubble agent"><p lang={lang}>{x.a}</p>{keys.hasStage() && x.en && <p className="en" lang="en">{x.en}</p>}<FallbackTag mode={x.mode} /></div>}
            {x.err && <p className="stopped" role="alert">{x.err}</p>}
            {!x.a && !x.err && <div className="working"><span className="dots"><i /><i /><i /></span></div>}
          </div>
        ))}
      </div>
      <p className="muted small"><L k="ask_from_code" /></p>
    </Pane>
  )
}

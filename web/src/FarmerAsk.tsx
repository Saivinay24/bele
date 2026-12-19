// Ask Bele (POST /api/farmer/ask): a typed or spoken question about his own sale. The model (when live) only picks
// which of a fixed list of questions it is; the answer and every figure in it are built by code from his records.
import { useEffect, useRef, useState } from 'react'
import { api, keys, offline } from './api'
import { useRecorder } from './recorder'
import { Check, Mic, Person, Stop } from './icons'

const Send = ({ size = 20 }: { size?: number }) => <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12h13M13 6l6 6-6 6" /></svg>
const Speaker = ({ size = 16 }: { size?: number }) => <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 9v6h4l5 4V5L8 9H4z" /><path d="M16.5 8.5a5 5 0 0 1 0 7" /></svg>
import { wire } from './i18n'
import { errText, FallbackTag, L, Pane, useFT } from './FarmerKit'

type QA = { q: string; a?: string; en?: string; mode?: string; model?: string; err?: string }

// his questions and Bele's answers stay on this phone (per signed-in farmer), so he can read an earlier answer again.
// Only answered ones are kept; the answers are built from his records, so nothing here is new to this phone.
const ASK_KEEP = 30
const askKey = () => { const me = keys.person(); return me ? `bele.ask.${me.last4}.${me.name}` : null }
const loadAsk = (): QA[] => { try { const k = askKey(); return k ? JSON.parse(localStorage.getItem(k) || '[]') : [] } catch { return [] } }
const saveAsk = (log: QA[]) => { try { const k = askKey(); if (k) localStorage.setItem(k, JSON.stringify(log.filter((x) => x.a).slice(-ASK_KEEP))) } catch { /* storage off: this visit only */ } }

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
  const [log, setLog] = useState<QA[]>(loadAsk)
  useEffect(() => { saveAsk(log) }, [log])
  const rec = useRecorder()
  // talk mode: every answer is spoken in his language, then the mic opens again for the next question
  const [talk, setTalk] = useState(false)
  const talkRef = useRef(false)
  talkRef.current = talk
  const audio = useRef<HTMLAudioElement | null>(null)
  const [call, setCall] = useState<{ status: string } | null>(null)
  const [calling, setCalling] = useState(false)
  useEffect(() => { api.myCall().then((r) => setCall(r.call)).catch(() => {}) }, [])
  useEffect(() => () => { audio.current?.pause() }, [])
  const say = async (answer: string) => {
    if (!talkRef.current) return
    try {
      const url = await api.tts(answer, undefined, wire(lang) ? lang : undefined)
      audio.current?.pause()
      const a = new Audio(url)
      audio.current = a
      a.onended = () => { if (talkRef.current && !rec.on) rec.start() }
      await a.play()
    } catch { /* voice off on this server: the answer is on screen */ }
  }
  const callMe = async () => {
    setCalling(true)
    try { setCall(await api.callMe('other', wire(lang) ? lang : undefined)) } catch { /* shown by the button staying */ } finally { setCalling(false) }
  }
  const send = async (body: Parameters<typeof api.ask>[0], shown: string) => {
    setBusy(true)
    const i = log.length
    setLog((l) => [...l, { q: shown }])
    try {
      const r = await api.ask({ ...body, ...(wire(lang) ? { lang } : {}) })
      setLog((l) => l.map((x, j) => (j === i ? { ...x, a: r.answer, en: r.answer_en, mode: r.understood_by?.mode, model: r.understood_by?.model } : x)))
      say(r.answer)
    } catch (e: any) {
      setLog((l) => l.map((x, j) => (j === i ? { ...x, err: offline(e) ? tr('offline') : e?.missing ? tr('not_here') : errText(e, lang, tr) } : x)))
    } finally { setBusy(false) }
  }
  const typed = () => { const q = text.trim(); if (!q || busy) return; setText(''); send({ text: q }, q) }
  const spoken = async () => {
    const blob = await rec.stop()
    if (!blob) return
    send({ audio_b64: await b64(blob), mime: (blob.type || 'audio/webm').slice(0, 40) }, tr('voice_reply_sending'))
  }
  return (
    // one field like Home's: the mic sits inside it and becomes a send arrow once he types; under it two small chips
    // (answers read aloud, a person at the Cafe to call him). A call already asked for is one quiet line instead.
    <Pane title="home_ask" back={back} className="ask-pane" foot={<div className="ask-foot">
      <form className="type-row" onSubmit={(e) => { e.preventDefault(); typed() }}>
        {rec.on
          ? <span className="type-live" role="status" lang={lang}><span className="vcall-dot" aria-hidden="true" />{tr('ask_stop')}</span>
          : <input value={text} lang={lang} placeholder={tr('ask_placeholder')} aria-label={tr('ask_placeholder')} maxLength={500} enterKeyHint="send" onChange={(e) => setText(e.target.value)} />}
        {text.trim() && !rec.on
          ? <button className="type-send" disabled={busy} aria-label={tr('ask_send')}><Send size={20} /></button>
          : <button type="button" className={'type-mic' + (rec.on ? ' live' : '')} disabled={busy} onClick={rec.on ? spoken : rec.start} aria-label={tr(rec.on ? 'ask_stop' : 'ask_speak')}>{rec.on ? <Stop size={20} /> : <Mic size={20} />}</button>}
      </form>
      {rec.error && <p className="hint"><L k="no_mic" /></p>}
      <div className="chips">
        <button className={'chip' + (talk ? ' on' : '')} aria-pressed={talk} onClick={() => { setTalk(!talk); if (talk) audio.current?.pause() }}><Speaker size={16} /><L k={talk ? 'ask_talk_off' : 'ask_talk_on'} /></button>
        {call?.status !== 'open' && <button className="chip" disabled={calling} onClick={callMe}><Person size={16} /><L k="ask_call_me" /></button>}
      </div>
      {call?.status === 'open' && <p className="ask-called small" lang={lang}><Check size={14} /><L k="ask_call_open" /></p>}
    </div>}>
      <p className="pane-sub"><L k="ask_sub" /></p>
      <FallbackTag />
      {log.length === 0 && <div className="ask-try">
        <span className="muted small"><L k="ask_try" /></span>
        {(['ask_ex1', 'ask_ex2', 'ask_ex3'] as const).map((k) => <button key={k} className="chip" disabled={busy} onClick={() => send({ text: tr(k) }, tr(k))}><span lang={lang}>{tr(k)}</span></button>)}
      </div>}
      <div className="thread inline">
        {log.map((x, i) => (
          <div key={i} className="qa">
            <div className="bubble farmer"><p lang={lang}>{x.q}</p></div>
            {x.a && <div className="bubble agent"><p lang={lang}>{x.a}</p>{keys.hasStage() && x.en && <p className="en" lang="en">{x.en}</p>}<FallbackTag mode={x.mode} />{x.model?.startsWith('lyzr:') && <p className="muted small lyzr-tag"><L k="ask_by_lyzr" /></p>}</div>}
            {x.err && <p className="stopped" role="alert">{x.err}</p>}
            {!x.a && !x.err && <div className="working"><span className="dots"><i /><i /><i /></span></div>}
          </div>
        ))}
      </div>
      <p className="muted small"><L k="ask_from_code" /></p>
    </Pane>
  )
}

// Call Bele from the app: a live voice call with the Bele voice agent (Lyzr Voice over LiveKit), in his language.
// The server starts the call for him (he is signed in, so Bele knows who is talking; the voice service gets only an
// opaque id). The call explains Bele and hears what he wants to sell. It sells nothing: "Fill my sale from this call"
// sends HIS lines to the server, which checks every field against them, and the draft goes to the same read-back and
// his own Yes as typing or a voice note.
import { useEffect, useRef, useState } from 'react'
import { Room, RoomEvent, Track, type Participant, type RemoteTrack, type TranscriptionSegment } from 'livekit-client'
import { api, profile } from './api'
import { wire } from './i18n'
import { L, useFT } from './FarmerKit'
import { PhoneIcon } from './Call'
import { Mic } from './icons'

type Line = { id: string; who: 'bele' | 'you'; text: string; final: boolean }
type Phase = 'idle' | 'connecting' | 'live' | 'ended'

export function CallBele({ onDraft }: { onDraft: (r: any) => void }) {
  const { lang, tr } = useFT()
  const [phase, setPhase] = useState<Phase>('idle')
  const [lines, setLines] = useState<Line[]>([])
  const [err, setErr] = useState<string | null>(null)
  const [muted, setMuted] = useState(false)
  const [busy, setBusy] = useState(false)
  const room = useRef<Room | null>(null)
  const roomName = useRef<string | null>(null)
  const sink = useRef<HTMLDivElement>(null)
  const timer = useRef<number | null>(null)
  const streams = useRef(false) // once the agent sends text streams, the older transcription event is ignored
  const log = useRef<HTMLDivElement>(null)

  const upsert = (id: string, who: Line['who'], text: string, final: boolean, append = false) =>
    setLines((ls) => {
      const i = ls.findIndex((l) => l.id === id)
      if (i < 0) return text.trim() ? [...ls, { id, who, text, final }] : ls
      const next = ls.slice()
      next[i] = { ...next[i], text: append ? next[i].text + text : text, final: final || next[i].final }
      return next
    })

  const close = async () => {
    if (timer.current) { window.clearTimeout(timer.current); timer.current = null }
    const r = room.current, name = roomName.current
    room.current = null; roomName.current = null
    if (r) await r.disconnect().catch(() => {})
    if (sink.current) sink.current.innerHTML = ''
    if (name) api.voiceCallEnd(name).catch(() => {})
    setPhase((p) => (p === 'idle' ? p : 'ended'))
  }
  useEffect(() => () => { void close() }, [])
  useEffect(() => { log.current?.scrollTo({ top: log.current.scrollHeight }) }, [lines])

  const start = async () => {
    setErr(null); setLines([]); setMuted(false); streams.current = false
    setPhase('connecting')
    try {
      const s = await api.voiceCallStart(wire(lang))
      const r = new Room({ adaptiveStream: true, dynacast: true })
      room.current = r; roomName.current = s.room
      const mine = () => new Set([...r.localParticipant.trackPublications.values()].map((p) => p.trackSid))
      r.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
        if (track.kind !== Track.Kind.Audio) return
        const el = track.attach(); el.autoplay = true
        sink.current?.appendChild(el)
      })
      r.on(RoomEvent.TranscriptionReceived, (segs: TranscriptionSegment[], who?: Participant) => {
        if (streams.current) return
        const you = who?.identity === r.localParticipant.identity
        for (const g of segs) upsert(g.id, you ? 'you' : 'bele', g.text, g.final)
      })
      r.registerTextStreamHandler?.('lk.transcription', async (reader, info) => {
        streams.current = true
        const a = reader.info.attributes ?? {}
        const tid = a['lk.transcribed_track_id']
        const you = info.identity === r.localParticipant.identity || (!!tid && mine().has(tid))
        const id = a['lk.segment_id'] || reader.info.id
        // Each stream carries the whole line so far: his interim lines come as a new stream per update with the same
        // segment id, Bele's reply as one stream of pieces. So the text is built up within this stream and replaces
        // the line, never appended to an earlier stream's text (that appending was the repeated text on the phone).
        let acc = ''
        for await (const chunk of reader) { acc += chunk; upsert(id, you ? 'you' : 'bele', acc, false) }
        if (a['lk.transcription_final'] !== 'false') upsert(id, you ? 'you' : 'bele', acc, true)
      })
      r.on(RoomEvent.Disconnected, () => { void close() })
      await r.connect(s.url, s.token)
      try { await r.localParticipant.setMicrophoneEnabled(true) } catch { setErr(tr('vc_no_mic')) }
      timer.current = window.setTimeout(() => { void close() }, s.minutes * 60_000)
      setPhase('live')
    } catch {
      await close()
      setPhase('idle'); setErr(tr('vc_err'))
    }
  }

  const mute = async () => {
    const r = room.current
    if (!r) return
    await r.localParticipant.setMicrophoneEnabled(muted).catch(() => {})
    setMuted(!muted)
  }

  const said = lines.filter((l) => l.who === 'you').map((l) => l.text.trim()).filter(Boolean).join('\n')
  const fill = async () => {
    if (!said) { setErr(tr('vc_nothing')); return }
    setBusy(true); setErr(null)
    try {
      const r = await api.voiceCallListing(said.slice(0, 4000), profile.get()?.mandi || 'Davangere', wire(lang))
      onDraft(r)
    } catch { setErr(tr('vc_err')) } finally { setBusy(false) }
  }

  return (
    <div className={'vcall ' + phase}>
      <div ref={sink} hidden />
      {phase === 'idle' && <>
        <button className="big even vcall-go" onClick={start}><PhoneIcon /><L k="vc_call" /></button>
        <span className="muted small" lang={lang}><L k="vc_hint" /></span>
      </>}
      {phase === 'connecting' && <p className="muted" role="status"><L k="vc_connecting" /></p>}
      {(phase === 'live' || phase === 'ended') && lines.length > 0 && (
        <div className="vcall-log" ref={log} aria-live="polite">
          {lines.map((l) => <p key={l.id} className={'vline ' + l.who} lang={lang}><b>{l.who === 'you' ? tr('vc_you') : tr('vc_bele')}</b> {l.text}</p>)}
        </div>
      )}
      {phase === 'live' && <div className="start-row">
        <span className="vcall-dot" aria-hidden="true" /><b className="vcall-state"><L k="vc_live" /></b>
        <button className={'ghost' + (muted ? ' on' : '')} onClick={mute} aria-pressed={muted}><Mic size={18} />{muted ? tr('vc_unmute') : tr('vc_mute')}</button>
        <button className="big no vcall-end" onClick={() => { void close() }}><PhoneIcon down /><L k="vc_hangup" /></button>
      </div>}
      {phase === 'ended' && <>
        {said && <button className="big yes" disabled={busy} onClick={fill}><L k="vc_fill" /></button>}
        {said && <span className="muted small" lang={lang}><L k="vc_fill_hint" /></span>}
        <button className="ghost" disabled={busy} onClick={start}><PhoneIcon size={18} /><L k="vc_again" /></button>
      </>}
      {err && <p className="hint" role="alert" lang={lang}>{err}</p>}
    </div>
  )
}

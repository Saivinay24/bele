import { useEffect, useRef, useState } from 'react'

/** Tap-to-talk recorder. `stop` gives the recording (audio/webm on Android and desktop, audio/mp4 on an iPhone),
 *  or null when nothing was recorded. */
export function useRecorder() {
  const rec = useRef<MediaRecorder | null>(null)
  const chunks = useRef<Blob[]>([])
  const starting = useRef(false)
  const gone = useRef(false)
  const [on, setOn] = useState(false)
  const [error, setError] = useState(false)

  const start = async () => {
    // a second tap while the permission question is still open must not open a second microphone
    if (starting.current || rec.current) return
    starting.current = true
    setError(false)
    try {
      // in-app browsers (and any page not on https) have no microphone at all
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder !== 'function') throw new Error('no recorder')
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      if (gone.current) { stream.getTracks().forEach((t) => t.stop()); return }
      const r = new MediaRecorder(stream)
      chunks.current = []
      r.ondataavailable = (e) => { if (e.data.size) chunks.current.push(e.data) }
      r.start()
      rec.current = r
      setOn(true)
    } catch {
      setError(true)
    } finally {
      starting.current = false
    }
  }

  const stop = () => new Promise<Blob | null>((resolve) => {
    const r = rec.current
    if (!r) return resolve(null)
    rec.current = null
    const done = () => {
      r.stream.getTracks().forEach((t) => t.stop())
      if (!gone.current) setOn(false)
      const blob = new Blob(chunks.current, { type: r.mimeType || chunks.current[0]?.type || 'audio/webm' })
      resolve(blob.size > 0 ? blob : null)
    }
    if (r.state === 'inactive') return done()
    r.onstop = done
    try { r.stop() } catch { done() }
  })

  // leaving the screen mid-recording must switch the microphone off
  useEffect(() => { gone.current = false; return () => { gone.current = true; const r = rec.current; rec.current = null; if (r) { try { if (r.state !== 'inactive') r.stop() } catch { /* already stopped */ } r.stream.getTracks().forEach((t) => t.stop()) } } }, [])

  return { on, start, stop, error }
}

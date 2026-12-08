import { useRef, useState } from 'react'

/** Hold-to-talk recorder. Returns a webm/ogg blob on stop. */
export function useRecorder() {
  const rec = useRef<MediaRecorder | null>(null)
  const chunks = useRef<Blob[]>([])
  const [on, setOn] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const start = async () => {
    setError(null)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const r = new MediaRecorder(stream)
      chunks.current = []
      r.ondataavailable = (e) => e.data.size && chunks.current.push(e.data)
      r.start()
      rec.current = r
      setOn(true)
    } catch {
      setError('Microphone permission is needed to speak. You can type instead.')
    }
  }

  const stop = () => new Promise<Blob | null>((resolve) => {
    const r = rec.current
    if (!r) return resolve(null)
    r.onstop = () => {
      r.stream.getTracks().forEach((t) => t.stop())
      setOn(false)
      resolve(new Blob(chunks.current, { type: r.mimeType || 'audio/webm' }))
    }
    r.stop()
    rec.current = null
  })

  return { on, start, stop, error }
}

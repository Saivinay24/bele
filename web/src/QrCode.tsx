import { useMemo } from 'react'
import { qrModules } from './QrEncode'

/** The sealed sample's QR code, drawn on the phone from the seal payload (no network, no library). */
export default function QrCode({ text, size = 232, label }: { text: string; size?: number; label: string }) {
  const m = useMemo(() => qrModules(text), [text])
  if (!m) return <p className="muted">QR: payload too long ({text.length} characters)</p>
  const n = m.length, quiet = 4, all = n + quiet * 2
  let d = ''
  m.forEach((row, y) => row.forEach((dark, x) => { if (dark) d += `M${x + quiet} ${y + quiet}h1v1h-1z` }))
  return (
    <svg className="qr" role="img" aria-label={label} width={size} height={size} viewBox={`0 0 ${all} ${all}`} shapeRendering="crispEdges">
      <rect width={all} height={all} fill="#fff" />
      <path d={d} fill="#000" />
    </svg>
  )
}

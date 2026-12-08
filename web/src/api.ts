export type Event = { seq: number; type: string; at: string; actor: string; data: any; simulated: boolean }

export type Ranked = {
  bid_id: string; buyer_id: string; buyer_name: string; buyer_kind: string; mandi: string
  price_per_qtl: number; quantity_qtl: number; net_per_qtl: number; payment_delay_days: number
  pickup_by_buyer: boolean; distance_km: number; is_match?: boolean
  deductions: Record<string, number>
}

export type Pending =
  | { kind: 'consent' | 'payout' | 'loan_payout'; gates: string[]; amount_paise: number | null; to_farmer_paise?: number; to_trader_paise?: number }
  | { kind: 'choose'; options: { n: number; bid_id: string; buyer_name: string; net_per_qtl: number; price_per_qtl: number; amount_paise: number }[]; store: { amount_paise: number; needs_operator_cosign: boolean; operator_signed: boolean } | null; recommended?: string }

export type Case = {
  case_id: string; farmer_id: string; state: string; terminal: boolean
  lot: { crop: string; quantity_qtl: number; home_mandi: string; village_cluster: string; ready_date?: string | null; reserve_price_per_qtl?: number | null } | null
  dues: { trader_name: string; principal_rupees: number; rate_pa: number | null; days_outstanding: number } | null
  ranking: Ranked[]; recommendation: any; settlement: any; loan: any; warehouse: any; truck: any
  match: any; plan: string[]; last_message_kn: string | null; last_message_en: string | null
  stop_reason: string | null; events: Event[]; pending: Pending | null; approvals: any[]
}

async function j<T>(r: Response): Promise<T> {
  const body = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(body?.error?.message || body?.detail?.message || `request failed (${r.status})`)
  return body as T
}

export const api = {
  health: () => fetch('/api/health').then(j<any>),
  meta: () => fetch('/api/meta').then(j<any>),
  cases: () => fetch('/api/cases').then(j<any[]>),
  get: (id: string) => fetch(`/api/cases/${id}`).then(j<Case>),
  create: (body: any) => fetch('/api/cases', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }).then(j<Case>),
  reply: (id: string, body: any) => fetch(`/api/cases/${id}/reply`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }).then(j<Case>),
  replyVoice: (id: string, blob: Blob) => { const f = new FormData(); f.append('audio', blob, 'reply.webm'); return fetch(`/api/cases/${id}/reply/voice`, { method: 'POST', body: f }).then(j<any>) },
  listingVoice: (blob: Blob, home_mandi: string) => { const f = new FormData(); f.append('audio', blob, 'note.webm'); f.append('home_mandi', home_mandi); return fetch('/api/voice/listing', { method: 'POST', body: f }).then(j<any>) },
  cosign: (id: string) => fetch(`/api/cases/${id}/operator/cosign`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' }).then(j<Case>),
  relist: (id: string) => fetch(`/api/cases/${id}/relist`, { method: 'POST' }).then(j<Case>),
  buyerLots: () => fetch('/api/buyer/lots').then(j<any[]>),
  bid: (id: string, body: any) => fetch(`/api/buyer/lots/${id}/bids`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }).then(j<any>),
  advance: (minutes: number) => fetch('/api/demo/advance', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ minutes }) }).then(j<any>),
  failNext: (kind: string) => fetch('/api/demo/fail-next', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ kind }) }).then(j<any>),
  evidence: () => fetch('/api/evidence').then(j<any>),
  tts: async (text: string) => {
    const r = await fetch('/api/tts', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ text }) })
    if (!r.ok) throw new Error('voice is off')
    return URL.createObjectURL(await r.blob())
  },
}

export const rs = (x: number) => '₹' + Math.round(x).toLocaleString('en-IN')
export const rsPaise = (p: number) => rs(p / 100)

export const CROP_KN: Record<string, string> = { maize: 'ಮೆಕ್ಕೆಜೋಳ', onion: 'ಈರುಳ್ಳಿ', tomato: 'ಟೊಮೆಟೊ', potato: 'ಆಲೂಗಡ್ಡೆ', ragi: 'ರಾಗಿ', tur: 'ತೊಗರಿ' }
export const CROP_EN: Record<string, string> = { maize: 'Maize', onion: 'Onion', tomato: 'Tomato', potato: 'Potato', ragi: 'Ragi', tur: 'Tur dal' }

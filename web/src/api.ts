export type Event = { seq: number; type: string; at: string; actor: string; data: any; simulated: boolean }

export type Ranked = {
  bid_id: string; buyer_id: string; buyer_name: string; buyer_kind: string; mandi: string
  price_per_qtl: number; quantity_qtl: number; net_per_qtl: number; payment_delay_days: number
  pickup_by_buyer: boolean; distance_km: number; is_match?: boolean
  cash_paise: number; cash_per_qtl: number; below_reserve: boolean
  deductions: Record<string, number>
}

export type Pending =
  | { kind: 'consent' | 'payout' | 'loan_payout'; gates: string[]; amount_paise: number | null; to_farmer_paise?: number; to_trader_paise?: number; still_owed_paise?: number }
  | { kind: 'choose'; options: { n: number; bid_id: string; buyer_name: string; net_per_qtl: number; price_per_qtl: number; cash_paise: number; payment_delay_days: number; below_reserve: boolean; amount_paise: number }[]; store: { amount_paise: number; needs_operator_cosign: boolean; operator_signed: boolean } | null; recommended?: string; reserve_price_per_qtl?: number | null }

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
  if (!r.ok) throw new Error(body?.error?.message || `request failed (${r.status})`)
  return body as T
}

// Keys the server signed for this browser. A farmer key exists only on the phone that listed the lot; the
// stage demo is also handed the JanAI Cafe's and one buyer's keys (BELE_DEMO=1 only).
type Keys = { farmer: Record<string, string>; operator: string; demo: string; buyer: string; buyerName: string }
const KEYS_AT = 'bele.keys'
const K: Keys = (() => {
  try { return { farmer: {}, operator: '', demo: '', buyer: '', buyerName: '', ...JSON.parse(localStorage.getItem(KEYS_AT) || '{}') } }
  catch { return { farmer: {}, operator: '', demo: '', buyer: '', buyerName: '' } }
})()
const save = () => { try { localStorage.setItem(KEYS_AT, JSON.stringify(K)) } catch { /* private window: keys live for this tab */ } }
const auth = (key?: string, json = false): HeadersInit => ({
  ...(key ? { authorization: `Bearer ${key}` } : {}), ...(json ? { 'content-type': 'application/json' } : {}),
})
const post = (url: string, key: string | undefined, body?: any) =>
  fetch(url, { method: 'POST', headers: auth(key, body !== undefined), body: body !== undefined ? JSON.stringify(body) : undefined })

export const keys = {
  isFarmer: (id: string) => !!K.farmer[id],
  hasStage: () => !!K.operator,
  buyerName: () => K.buyerName,
}

export const api = {
  health: () => fetch('/api/health').then(j<any>),
  meta: () => fetch('/api/meta').then(j<any>),
  session: async () => {
    const s = await post('/api/demo/session', undefined).then(j<any>)
    Object.assign(K, { operator: s.operator_key, demo: s.demo_key, buyer: s.buyer_key, buyerName: s.buyer.name }); save()
    return s
  },
  cases: () => fetch('/api/cases', { headers: auth(K.operator) }).then(j<any[]>),
  get: (id: string) => fetch(`/api/cases/${id}`, { headers: auth(K.farmer[id] || K.operator) }).then(j<Case>),
  create: async (body: any) => {
    const r = await post('/api/cases', undefined, body).then(j<Case & { farmer_key: string }>)
    K.farmer[r.case_id] = r.farmer_key; save()
    return r
  },
  reply: (id: string, body: any) => post(`/api/cases/${id}/reply`, K.farmer[id], body).then(j<Case>),
  replyVoice: (id: string, blob: Blob) => { const f = new FormData(); f.append('audio', blob, 'reply.webm'); return fetch(`/api/cases/${id}/reply/voice`, { method: 'POST', headers: auth(K.farmer[id]), body: f }).then(j<any>) },
  listingVoice: (blob: Blob, home_mandi: string) => { const f = new FormData(); f.append('audio', blob, 'note.webm'); f.append('home_mandi', home_mandi); return fetch('/api/voice/listing', { method: 'POST', body: f }).then(j<any>) },
  cosign: (id: string) => post(`/api/cases/${id}/operator/cosign`, K.operator).then(j<Case>),
  relist: (id: string) => post(`/api/cases/${id}/relist`, K.farmer[id] || K.operator).then(j<Case>),
  buyerLots: () => fetch('/api/buyer/lots', { headers: auth(K.buyer) }).then(j<any[]>),
  bid: (id: string, body: any) => post(`/api/buyer/lots/${id}/bids`, K.buyer, body).then(j<any>),
  advance: (minutes: number) => post('/api/demo/advance', K.demo, { minutes }).then(j<any>),
  failNext: (kind: string, case_id?: string) => post('/api/demo/fail-next', K.demo, { kind, case_id }).then(j<any>),
  evidence: () => fetch('/api/evidence').then(j<any>),
  tts: async (text: string, id?: string) => {
    const r = await post('/api/tts', (id && K.farmer[id]) || K.operator || K.demo, { text })
    if (!r.ok) throw new Error('voice is off')
    return URL.createObjectURL(await r.blob())
  },
}

export const rs = (x: number) => '₹' + Math.round(x).toLocaleString('en-IN')
export const rsPaise = (p: number) => rs(p / 100)

export const CROP_KN: Record<string, string> = { maize: 'ಮೆಕ್ಕೆಜೋಳ', onion: 'ಈರುಳ್ಳಿ', tomato: 'ಟೊಮೆಟೊ', potato: 'ಆಲೂಗಡ್ಡೆ', ragi: 'ರಾಗಿ', tur: 'ತೊಗರಿ' }
export const CROP_EN: Record<string, string> = { maize: 'Maize', onion: 'Onion', tomato: 'Tomato', potato: 'Potato', ragi: 'Ragi', tur: 'Tur dal' }

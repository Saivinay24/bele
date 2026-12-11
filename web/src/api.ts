export type Event = { seq: number; type: string; at: string; actor: string; data: any; simulated: boolean }

export type Ranked = {
  bid_id: string; buyer_id: string; buyer_name: string; buyer_kind: string; mandi: string
  price_per_qtl: number; quantity_qtl: number; net_per_qtl: number; payment_delay_days: number
  pickup_by_buyer: boolean; distance_km: number; is_match?: boolean
  cash_paise: number; cash_per_qtl: number; below_reserve: boolean
  in_hand_paise?: number; to_trader_paise?: number; to_bank_paise?: number; truck_paise?: number
  deductions: Record<string, number>
}

export type Option = { n: number; bid_id: string; buyer_name: string; net_per_qtl: number; price_per_qtl: number; cash_paise: number; in_hand_paise: number; to_trader_paise: number; to_bank_paise: number; truck_paise: number; payment_delay_days: number; below_reserve: boolean; amount_paise: number }
export type StoreOffer = { amount_paise: number; to_trader_paise: number; to_farmer_paise: number; farmer_said_yes: boolean; operator_signed: boolean }

// What Bele is waiting on from the farmer. One question per turn; every money figure is the one that reaches him.
export type Pending =
  | { kind: 'consent' | 'payout' | 'loan_payout'; gates: string[]; amount_paise: number | null; to_farmer_paise?: number; to_trader_paise?: number; still_owed_paise?: number; held?: boolean }
  | { kind: 'tell_trader'; trader_name: string }
  | { kind: 'dues_dispute'; trader_name: string; mine_paise: number; his_paise: number }
  | { kind: 'choose'; options: Option[]; store: StoreOffer | null; recommended?: string; reserve_price_per_qtl?: number | null }
  | { kind: 'confirm'; action: 'sell'; option: Option; amount_paise: number }
  | { kind: 'confirm'; action: 'store'; store: StoreOffer; amount_paise: number }
  | { kind: 'waiting'; for: 'buyer_money' | 'truck'; due_at: string | null; pickup_at: string | null; can_cancel: boolean }

export type Case = {
  case_id: string; farmer_id: string; state: string; terminal: boolean
  lot: { crop: string; quantity_qtl: number; home_mandi: string; village_cluster: string; ready_date?: string | null; reserve_price_per_qtl?: number | null } | null
  dues: { trader_name: string; principal_rupees: number; rate_pa: number | null; days_outstanding: number; agreed_total_rupees?: number | null; disputed_rupees?: number; source?: string } | null
  last_look?: string | null; trader_dues?: any; funds?: any; pickup?: any; payout_held?: boolean; trader_receipt?: any
  assisted_by?: string | null; payee_name?: string | null; picked?: any
  ranking: Ranked[]; recommendation: any; settlement: any; loan: any; warehouse: any; truck: any
  match: any; plan: string[]; last_message_kn: string | null; last_message_en: string | null
  stop_reason: string | null; events: Event[]; pending: Pending | null; approvals: any[]
}

// An error he can read. `status` lets the caller tell "this lot is not yours any more" from "try again".
export class ApiError extends Error { status: number; constructor(message: string, status: number) { super(message); this.status = status } }
async function j<T>(r: Response): Promise<T> {
  const body = await r.json().catch(() => ({}))
  if (!r.ok) throw new ApiError(body?.error?.message || (r.status >= 500 ? 'Bele could not do that just now. Please try again.' : `request failed (${r.status})`), r.status)
  return body as T
}
/** The phone has no connection (fetch itself failed: "Failed to fetch" in Chrome, "Load failed" in Safari). */
export const offline = (e: any) => e instanceof TypeError || /failed to fetch|load failed|networkerror/i.test(String(e?.message || e))
export const OFFLINE_MSG = 'ನೆಟ್‌ವರ್ಕ್ ಸಿಗುತ್ತಿಲ್ಲ. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ. (No network. Try again.)'
// MediaRecorder gives audio/webm on Android and desktop Chrome, audio/mp4 on an iPhone: the file is named for what it is
const noteName = (b: Blob) => 'note.' + (/mp4|m4a|aac/.test(b.type) ? 'm4a' : /ogg/.test(b.type) ? 'ogg' : /wav/.test(b.type) ? 'wav' : 'webm')

// Keys the server signed for this browser. A farmer key exists only on the phone that listed the lot; the
// stage demo is also handed the JanAI Cafe's and one buyer's keys (BELE_DEMO=1 only).
type Me = { key: string; name: string; last4: string }
type Keys = { farmer: Record<string, string>; operator: string; demo: string; buyer: string; buyerName: string; person: Me | null; sample: { phone: string; name: string } | null }
const KEYS_AT = 'bele.keys'
const K: Keys = (() => {
  try { return { farmer: {}, operator: '', demo: '', buyer: '', buyerName: '', person: null, sample: null, ...JSON.parse(localStorage.getItem(KEYS_AT) || '{}') } }
  catch { return { farmer: {}, operator: '', demo: '', buyer: '', buyerName: '', person: null, sample: null } }
})()
const save = () => { try { localStorage.setItem(KEYS_AT, JSON.stringify(K)) } catch { /* private window: keys live for this tab */ } }
const auth = (key?: string, json = false, person = false): HeadersInit => ({
  ...(key ? { authorization: `Bearer ${key}` } : {}), ...(json ? { 'content-type': 'application/json' } : {}),
  ...(person && K.person ? { 'x-bele-person': K.person.key } : {}),
})
const post = (url: string, key: string | undefined, body?: any, person = false) =>
  fetch(url, { method: 'POST', headers: auth(key, body !== undefined, person), body: body !== undefined ? JSON.stringify(body) : undefined })

// A voice note is understood by an outside speech service. If no answer comes in 50 seconds the wait ends with a
// plain message, so the screen never sits on "listening" for good.
const heard = <T,>(url: string, init: RequestInit): Promise<T> => {
  const stop = new AbortController()
  const t = window.setTimeout(() => stop.abort(), 50_000)
  return fetch(url, { ...init, signal: stop.signal }).then(j<T>)
    .catch((e) => { throw e?.name === 'AbortError' ? new Error('The speech service is slow right now. Try again, or use the buttons.') : e })
    .finally(() => window.clearTimeout(t))
}

// The person key in this browser can outlive the farmer's record on the server (a demo database is reset, a phone
// comes back days later). The key still verifies, but the number is no longer registered. Drop it; on the stage demo
// register the sample farmer again through the one-time-code route and repeat the call once.
const stalePerson = (e: any) => /not registered|verified by a one-time code/i.test(String(e?.message || e))
const asPerson = async <T,>(call: () => Promise<T>): Promise<T> => {
  try { return await call() } catch (e) {
    if (!stalePerson(e)) throw e
    K.person = null; save()
    if (!K.sample || !(await api.registerSample().catch(() => null))) { window.dispatchEvent(new Event('bele:signed-out')); throw e }
    return call()
  }
}

export const keys = {
  isFarmer: (id: string) => !!K.farmer[id],
  hasStage: () => !!K.operator,
  buyerName: () => K.buyerName,
  farmerKey: (id: string) => K.farmer[id],
  person: () => K.person,
}

export const api = {
  health: () => fetch('/api/health').then(j<any>),
  meta: () => fetch('/api/meta').then(j<any>),
  session: async () => {
    const s = await post('/api/demo/session', undefined).then(j<any>)
    Object.assign(K, { operator: s.operator_key, demo: s.demo_key, buyer: s.buyer_key, buyerName: s.buyer.name, sample: s.sample_farmer }); save()
    return s
  },
  // a farmer's key is bound to his mobile number by a one-time code. The SMS gateway is simulated: on the stage demo
  // the server hands back the SMS it would have sent, and the sample farmer is registered through that same route.
  otp: (phone: string) => post('/api/farmers/otp', undefined, { phone }).then(j<any>),
  verify: async (phone: string, code: string, name?: string) => {
    const r = await post('/api/farmers/verify', undefined, { phone, code, name: name || undefined }).then(j<any>)
    K.person = { key: r.person_key, name: r.name, last4: r.phone_last4 }; save()
    return r
  },
  registerSample: async () => {
    if (!K.sample) return null
    const o = await api.otp(K.sample.phone)
    const code = String(o.simulated_sms || '').split('code is ')[1]?.slice(0, 6)
    return code ? api.verify(K.sample.phone, code, K.sample.name) : null
  },
  cases: () => fetch('/api/cases', { headers: auth(K.operator) }).then(j<any[]>),
  get: (id: string) => fetch(`/api/cases/${id}`, { headers: auth(K.farmer[id] || K.operator) }).then(j<Case>),
  create: async (body: any) => {
    const r = await asPerson(() => post('/api/cases', undefined, body, true).then(j<Case & { farmer_key: string }>))
    K.farmer[r.case_id] = r.farmer_key; save()
    return r
  },
  reply: (id: string, body: any) => post(`/api/cases/${id}/reply`, K.farmer[id], body).then(j<Case>),
  replyVoice: (id: string, blob: Blob) => { const f = new FormData(); f.append('audio', blob, noteName(blob)); return heard<any>(`/api/cases/${id}/reply/voice`, { method: 'POST', headers: auth(K.farmer[id]), body: f }) },
  listingVoice: (blob: Blob, home_mandi: string) => asPerson(() => { const f = new FormData(); f.append('audio', blob, noteName(blob)); f.append('home_mandi', home_mandi); return heard<any>('/api/voice/listing', { method: 'POST', headers: auth(undefined, false, true), body: f }) }),
  // the Cafe gets its own need-to-know view back; the stage screen then re-reads the lot with the farmer's key
  cosign: async (id: string) => { await post(`/api/cases/${id}/operator/cosign`, K.operator).then(j<any>); return api.get(id) },
  relist: async (id: string) => { await post(`/api/cases/${id}/relist`, K.farmer[id] || K.operator).then(j<any>); return api.get(id) },
  buyerLots: () => fetch('/api/buyer/lots', { headers: auth(K.buyer) }).then(j<any[]>),
  bid: (id: string, body: any) => post(`/api/buyer/lots/${id}/bids`, K.buyer, body).then(j<any>),
  advance: (minutes: number) => post('/api/demo/advance', K.demo, { minutes }).then(j<any>),
  passbook: (id: string) => fetch(`/api/passbook?case_id=${id}`, { headers: auth(K.farmer[id] || K.demo) }).then(j<any>),
  sharePassbook: (id: string) => post('/api/passbook/share', K.farmer[id], {}).then(j<any>),
  sharedPassbook: (key: string) => fetch('/api/passbook/shared', { headers: auth(key) }).then(j<any>),
  buyerSupply: () => fetch('/api/buyer/supply', { headers: auth(K.buyer) }).then(j<any>),
  neighbours: () => post('/api/demo/neighbours', K.demo, {}).then(j<any>),
  failNext: (kind: string, case_id?: string) => post('/api/demo/fail-next', K.demo, { kind, case_id }).then(j<any>),
  evidence: () => fetch('/api/evidence').then(j<any>),
  tts: async (text: string, id?: string) => {
    const r = await post('/api/tts', (id && K.farmer[id]) || K.person?.key || K.operator || K.demo, { text })
    if (!r.ok) throw new Error('voice is off')
    return URL.createObjectURL(await r.blob())
  },
}

export const rs = (x: number) => '₹' + Math.round(x).toLocaleString('en-IN')
export const rsPaise = (p: number) => rs(p / 100)

export const CROP_KN: Record<string, string> = { maize: 'ಮೆಕ್ಕೆಜೋಳ', onion: 'ಈರುಳ್ಳಿ', tomato: 'ಟೊಮೆಟೊ', potato: 'ಆಲೂಗಡ್ಡೆ', ragi: 'ರಾಗಿ', tur: 'ತೊಗರಿ' }
export const CROP_EN: Record<string, string> = { maize: 'Maize', onion: 'Onion', tomato: 'Tomato', potato: 'Potato', ragi: 'Ragi', tur: 'Tur dal' }

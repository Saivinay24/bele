import { chosenLang, wire, type Lang } from './i18n'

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
  // weigh first: harvest day. Both at the field, the weighbridge slip (simulated), each side's net weight
  | { kind: 'weigh'; buyer_name: string; price_per_qtl: number; estimated_qtl: number; estimated_gross_paise: number
      arrive_by: string; farmer_here: boolean; buyer_here: boolean; buyer_rep: string | null
      slip: { slip_no: string; net_qtl: number; gross_qtl: number; tare_qtl: number; simulated: boolean } | null
      farmer_entered: number | null; buyer_entered: boolean; mismatches: number; can_cancel: boolean }

export type Case = {
  case_id: string; farmer_id: string; state: string; terminal: boolean
  lot: { crop: string; quantity_qtl: number; home_mandi: string; village_cluster: string; ready_date?: string | null; reserve_price_per_qtl?: number | null; acres?: number | null } | null
  dues: { trader_name: string; principal_rupees: number; rate_pa: number | null; days_outstanding: number; agreed_total_rupees?: number | null; disputed_rupees?: number; source?: string } | null
  last_look?: string | null; trader_dues?: any; funds?: any; pickup?: any; payout_held?: boolean; trader_receipt?: any
  weighing?: any  // weigh first: who is at the field, the weighbridge slip, both entries, the agreed weight
  assisted_by?: string | null; payee_name?: string | null; picked?: any
  ranking: Ranked[]; recommendation: any; settlement: any; loan: any; warehouse: any; truck: any
  match: any; plan: string[]; last_message_kn: string | null; last_message_en: string | null
  /** the language the lot was listed in, and Bele's last line in it (servers with the language layer) */
  lang?: string | null; last_message?: string | null
  stop_reason: string | null; events: Event[]; pending: Pending | null; approvals: any[]
  /** the latest harvest machine booking on this lot (servers with harvest machines; absent when none was made) */
  harvest?: Partial<Booking> & { status: BookingStatus } | null
}

// An error he can read. `status` lets the caller tell "this lot is not yours any more" from "try again".
export class ApiError extends Error {
  status: number; code?: string; data?: any
  /** the server has no such route (it is older than this screen): show a quiet line, never a spinner */
  missing: boolean
  constructor(message: string, status: number, missing = false, err?: { code?: string; [k: string]: any }) { super(message); this.status = status; this.missing = missing; this.code = err?.code; this.data = err }
}
async function j<T>(r: Response): Promise<T> {
  const body = await r.json().catch(() => ({}))
  if (!r.ok) throw new ApiError(body?.error?.message || (r.status >= 500 ? 'Bele could not do that just now. Please try again.' : `request failed (${r.status})`), r.status, false, body?.error)
  return body as T
}
// The routes of the four-roles phase (transporter, a buyer's won lots, onboarding a transporter) may not exist on the
// server this screen talks to. There, a GET falls through to the page itself (HTML, status 200) and a POST is refused
// as 405. Both read as "not available on this server", never as an empty answer. A plain-text 5xx is a server fault
// on a route that exists: it reads as "try again", never as "not on this server".
export const NOT_HERE = 'not available on this server'
// A server that serves the built page answers an unknown /api path with a JSON 404 "no such endpoint" (and FastAPI's
// own 404 is "Not Found"): both mean the route is not on this server, unlike a 404 about a lot or a booking.
const noRoute = (e: { code?: string; message?: string }) => e?.message === 'no such endpoint' || (e?.code === 'HTTP_ERROR' && e?.message === 'Not Found')
async function jn<T>(r: Response): Promise<T> {
  const json = (r.headers.get('content-type') || '').includes('json')
  const body = json ? await r.json().catch(() => null) : null
  if ((!json && r.status < 500) || r.status === 405 || (r.status === 404 && (!body?.error || noRoute(body.error)))) throw new ApiError(NOT_HERE, r.status, true)
  if (!r.ok) throw new ApiError(body?.error?.message || (r.status >= 500 ? 'Bele could not do that just now. Please try again.' : `request failed (${r.status})`), r.status, false, body?.error)
  return body as T
}
/** The phone has no connection (fetch itself failed: "Failed to fetch" in Chrome, "Load failed" in Safari). */
export const offline = (e: any) => e instanceof TypeError || /failed to fetch|load failed|networkerror/i.test(String(e?.message || e))
// MediaRecorder gives audio/webm on Android and desktop Chrome, audio/mp4 on an iPhone: the file is named for what it is
const noteName = (b: Blob) => 'note.' + (/mp4|m4a|aac/.test(b.type) ? 'm4a' : /ogg/.test(b.type) ? 'ogg' : /wav/.test(b.type) ? 'wav' : 'webm')

// Keys the server signed for this browser. A farmer key exists only on the phone that listed the lot; the
// stage demo is also handed the JanAI Cafe's and one buyer's keys (BELE_DEMO=1 only).
type Me = { key: string; name: string; last4: string }
// Outside the stage demo the buyer, the transporter and the Cafe each paste the key the Cafe issued them.
type Keys = { farmer: Record<string, string>; operator: string; demo: string; buyer: string; buyerName: string; transporter: string; transporterName: string; machine: string; machineName: string; person: Me | null; sample: { phone: string; name: string } | null }
const KEYS_AT = 'bele.keys'
/** The single-screen stage demo (role switcher, sample farmer, demo buyer and transporter keys, case file and side
 * columns) runs only with ?stage=1 in the address. Without it this is the prototype: every person signs up on his own
 * phone with his number and a one-time code, and sees one role screen. */
// ?stage=1 shows the stage clock (time controls) over the normal app; ?stage=grid is the old five-roles-on-one-screen
// stage view. Neither is ever on by default. The flag is kept for the tab so a reload or sign-out does not lose it.
const stageFlag = (() => { try { const q = new URLSearchParams(window.location.search).get('stage'); if (q) sessionStorage.setItem('bele.stage', q); return q || sessionStorage.getItem('bele.stage') || '' } catch { return '' } })()
export const STAGE = stageFlag === 'grid'
export const STAGE_CLOCK = stageFlag === '1'
const K: Keys = (() => {
  const none: Keys = { farmer: {}, operator: '', demo: '', buyer: '', buyerName: '', transporter: '', transporterName: '', machine: '', machineName: '', person: null, sample: null }
  try { return { ...none, ...JSON.parse(localStorage.getItem(KEYS_AT) || '{}') } }
  catch { return none }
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

export type RoleKey = 'buyer' | 'transporter' | 'machine' | 'operator'
export const keys = {
  isFarmer: (id: string) => !!K.farmer[id],
  /** the stage demo (?stage=1): English glosses under the farmer's labels, sample shortcuts */
  hasStage: () => STAGE,
  /** the server's test controls key (BELE_DEMO=1 only): moves the test clock, stands in for outside parties */
  hasDemo: () => !!K.demo,
  has: (r: RoleKey) => !!K[r],
  /** a key pasted on the buyer, transporter or Cafe screen; '' forgets it */
  set: (r: RoleKey, key: string, name = '') => {
    K[r] = key.trim()
    if (r === 'buyer') K.buyerName = name
    if (r === 'transporter') K.transporterName = name
    if (r === 'machine') K.machineName = name
    save()
  },
  transporterName: () => K.transporterName,
  machineName: () => K.machineName,
  buyerName: () => K.buyerName,
  farmerKey: (id: string) => K.farmer[id],
  person: () => K.person,
  /** Sign out on this phone: the person key, the keys of his lots and any role key are forgotten. The server keeps
   * his record; signing in again with a fresh code brings his lots back on a new key only for new lots. */
  signOut: () => {
    Object.assign(K, { farmer: {}, person: null, buyer: '', buyerName: '', transporter: '', transporterName: '', machine: '', machineName: '' })
    if (!K.demo) K.operator = ''
    save()
    try { localStorage.removeItem('bele.case'); localStorage.removeItem(PROFILE_AT) } catch { /* private window */ }
  },
}

// What a farmer said at onboarding that the server does not keep (his base mandi and village cluster). Kept on this
// phone only, and used to fill his listing.
export type Profile = { mandi: string; village: string }
const PROFILE_AT = 'bele.profile'
export const profile = {
  get: (): Profile | null => { try { const p = JSON.parse(localStorage.getItem(PROFILE_AT) || 'null'); return p && typeof p.mandi === 'string' ? p : null } catch { return null } },
  set: (p: Profile) => { try { localStorage.setItem(PROFILE_AT, JSON.stringify(p)) } catch { /* private window */ } },
}

export type AccountVerify = { role: 'buyer' | 'transporter'; phone: string; code: string; name?: string; mandi?: string; kind?: string; crops?: string[]; vehicle?: string; capacity_qtl?: number; bank_account?: string; licence?: string }
export type AccountOut = { role: string; account_id: string; status: 'active' | 'pending' | 'rejected'; name: string; mandi: string; message: string; message_en: string; key: string | null; kyc?: string }

export const api = {
  health: () => fetch('/api/health').then(j<any>),
  meta: () => fetch('/api/meta').then(j<any>),
  session: async () => {
    const s = await post('/api/demo/session', undefined).then(j<any>)
    Object.assign(K, { operator: s.operator_key, demo: s.demo_key, buyer: s.buyer_key, buyerName: s.buyer.name, sample: s.sample_farmer })
    // a server of the four-roles phase also hands the stage its demo transporter (older servers do not)
    if (s.transporter_key) Object.assign(K, { transporter: s.transporter_key, transporterName: s.transporter?.name ?? '' })
    // and a server with harvest machines its demo machine owner (a combine harvester at Davangere)
    if (s.machine_key) Object.assign(K, { machine: s.machine_key, machineName: s.machine?.name ?? '' })
    save()
    return s
  },
  /** Prototype mode: from the demo session keep only the test-controls key and the optional Cafe's key. The demo
   * buyer and transporter keys are not kept: every buyer and transporter signs up himself. */
  testSession: async () => {
    const s = await post('/api/demo/session', undefined).then(j<any>)
    Object.assign(K, { operator: s.operator_key, demo: s.demo_key, sample: null })
    save()
    return s
  },
  // a farmer's key is bound to his mobile number by a one-time code. The SMS gateway is simulated: on the stage demo
  // the server hands back the SMS it would have sent, and the sample farmer is registered through that same route.
  otp: (phone: string) => post('/api/farmers/otp', undefined, { phone }).then(j<any>),
  // `lang` is the language he picked on the first screen; a server without languages is not sent one
  verify: async (phone: string, code: string, name?: string, lang: Lang | undefined = wire(chosenLang())) => {
    const r = await post('/api/farmers/verify', undefined, { phone, code, name: name || undefined, ...(lang ? { lang } : {}) }).then(j<any>)
    K.person = { key: r.person_key, name: r.name, last4: r.phone_last4 }; save()
    return r
  },
  registerSample: async () => {
    if (!K.sample) return null
    const o = await api.otp(K.sample.phone)
    const code = String(o.simulated_sms || '').split('code is ')[1]?.slice(0, 6)
    return code ? api.verify(K.sample.phone, code, K.sample.name) : null
  },
  /** A returning farmer changes his language from the start screen. */
  setLang: (lang: Lang) => asPerson(() => post('/api/farmers/lang', undefined, { lang }, true).then(j<{ lang?: string }>)),
  cases: () => fetch('/api/cases', { headers: auth(K.operator) }).then(j<any[]>),
  get: (id: string) => fetch(`/api/cases/${id}`, { headers: auth(K.farmer[id] || K.operator) }).then(j<Case>),
  create: async (body: any) => {
    const r = await asPerson(() => post('/api/cases', undefined, body, true).then(j<Case & { farmer_key: string }>))
    K.farmer[r.case_id] = r.farmer_key; save()
    return r
  },
  /** list what the chosen buyer did not take as its own lot; the new lot's key is kept like any lot he lists */
  rest: async (id: string) => {
    const r = await post(`/api/cases/${id}/rest`, K.farmer[id]).then(j<Case & { farmer_key: string }>)
    K.farmer[r.case_id] = r.farmer_key; save()
    return r
  },
  reply: (id: string, body: any) => post(`/api/cases/${id}/reply`, K.farmer[id], body).then(j<Case>),
  /** after his no at the read-back: the lot put right, read back again for a fresh yes (only before buyers see it) */
  correct: (id: string, body: any) => post(`/api/cases/${id}/lot`, K.farmer[id], body).then(j<Case>),
  replyVoice: (id: string, blob: Blob) => { const f = new FormData(); f.append('audio', blob, noteName(blob)); return heard<any>(`/api/cases/${id}/reply/voice`, { method: 'POST', headers: auth(K.farmer[id]), body: f }) },
  listingVoice: (blob: Blob, home_mandi: string, lang?: Lang) => asPerson(() => { const f = new FormData(); f.append('audio', blob, noteName(blob)); f.append('home_mandi', home_mandi); if (lang) f.append('lang', lang); return heard<any>('/api/voice/listing', { method: 'POST', headers: auth(undefined, false, true), body: f }) }),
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
  // what a buyer needs this week: crop, quintals, week. There is no price field: the server refuses one
  buyerMe: () => fetch('/api/buyer/me', { headers: auth(K.buyer) }).then(j<any>),
  needs: () => fetch('/api/buyer/needs', { headers: auth(K.buyer) }).then(j<any[]>),
  postNeed: (body: { crop: string; quantity_qtl: number; week: string }) => post('/api/buyer/needs', K.buyer, body).then(j<any>),
  closeNeed: (id: number) => fetch(`/api/buyer/needs/${id}`, { method: 'DELETE', headers: auth(K.buyer) }).then(j<any>),
  neighbours: () => post('/api/demo/neighbours', K.demo, {}).then(j<any>),
  /** stage: three ordinary lots at other villages (onion near Harihara, maize near Honnali, tomato near Davangere) */
  nearbyLots: () => post('/api/demo/nearby-lots', K.demo, {}).then(j<any>),
  failNext: (kind: string, case_id?: string) => post('/api/demo/fail-next', K.demo, { kind, case_id }).then(j<any>),
  evidence: () => fetch('/api/evidence').then(j<any>),
  // ---- four roles over the same sale (routes that may be missing on an older server: see jn)
  /** check a pasted key against the server before keeping it: the server's refusal is shown as it is */
  checkKey: (r: RoleKey, key: string) => fetch(r === 'buyer' ? '/api/buyer/me' : r === 'transporter' ? '/api/transporter/me' : r === 'machine' ? '/api/machine/me' : '/api/cases', { headers: auth(key.trim()) })
    .then(r === 'operator' ? j<any> : jn<any>),
  buyerWon: () => fetch('/api/buyer/won', { headers: auth(K.buyer) }).then(jn<Won[]>),
  // weigh first: he (or his man) is at the field; the net weight he reads on the weighbridge slip
  buyerHere: (lot: string, rep?: { rep_name?: string; rep_phone?: string }) => post(`/api/buyer/lots/${lot}/weigh/here`, K.buyer, rep ?? {}).then(jn<any>),
  buyerWeight: (lot: string, net_qtl: number) => post(`/api/buyer/lots/${lot}/weigh/weight`, K.buyer, { net_qtl }).then(jn<any>),
  transporterMe: () => fetch('/api/transporter/me', { headers: auth(K.transporter) }).then(jn<TransporterMe>),
  transporterJobs: () => fetch('/api/transporter/jobs', { headers: auth(K.transporter) }).then(jn<{ within_km: number; of: string; block_hours: number; simulated_note?: string; jobs: Job[] }>),
  transporterSchedule: () => fetch('/api/transporter/schedule', { headers: auth(K.transporter) }).then(jn<{ block_hours: number; jobs: Job[] }>),
  acceptJob: (id: string) => post(`/api/transporter/jobs/${encodeURIComponent(id)}/accept`, K.transporter).then(jn<Job>),
  declineJob: (id: string) => post(`/api/transporter/jobs/${encodeURIComponent(id)}/decline`, K.transporter).then(jn<{ declined: string }>),
  cancelJob: (id: string) => post(`/api/transporter/jobs/${encodeURIComponent(id)}/cancel`, K.transporter).then(jn<{ cancelled: string }>),
  onboardTransporter: (body: { name: string; mandi: string; vehicle?: string }) => post('/api/operator/transporters', K.operator, body).then(jn<TransporterMe & { transporter_key: string }>),
  // ---- the market view of a buyer (lots near him, where he could sell) and harvest machines (PLAN_FINAL_BUILD s.4)
  buyerNearby: () => fetch('/api/buyer/nearby', { headers: auth(K.buyer) }).then(jn<Nearby>),
  /** `own`: true = his own vehicle (farm-gate basis), false = Bele arranges the truck (delivered at `mandi`), null = not chosen yet */
  whereToSell: (lotId: string, price?: number | null, own?: boolean | null, mandi?: string | null) => fetch(`/api/buyer/where-to-sell?lot_id=${encodeURIComponent(lotId)}${price && price > 0 ? `&price_per_qtl=${encodeURIComponent(price)}` : ''}${own == null ? '' : `&pickup_by_buyer=${own}`}${own === false && mandi ? `&delivery_mandi=${encodeURIComponent(mandi)}` : ''}`, { headers: auth(K.buyer) }).then(jn<WhereToSell>),
  onboardMachine: (body: { name: string; kind: MachineKind; mandi: string; village?: string; rate_rupees_per_acre: number; free_from: string; free_to: string }) => post('/api/operator/machines', K.operator, body).then(jn<Machine & { machine_key: string }>),
  machineMe: () => fetch('/api/machine/me', { headers: auth(K.machine) }).then(jn<Machine>),
  updateMachine: (body: { free_from: string; free_to: string; rate_rupees_per_acre: number }) => post('/api/machine/me', K.machine, body).then(jn<Machine>),
  machineBookings: () => fetch('/api/machine/bookings', { headers: auth(K.machine) }).then(jn<{ block_hours: number; bookings: Booking[] }>),
  bookingAct: (id: string, what: 'accept' | 'decline' | 'done') => post(`/api/machine/bookings/${encodeURIComponent(id)}/${what}`, K.machine).then(jn<Booking>),
  /** `lot` is the farmer's case id (his own key) or, for a buyer the farmer chose, the public lot id (the buyer's key) */
  harvestMachines: (lot: string, date?: string, acres?: number | null) => fetch(`/api/harvest/machines?lot=${encodeURIComponent(lot)}${date ? `&date=${encodeURIComponent(date)}` : ''}${acres && acres > 0 ? `&acres=${encodeURIComponent(acres)}` : ''}`, { headers: auth(K.farmer[lot] || K.buyer) }).then(jn<HarvestMachines>),
  bookHarvest: (body: { lot: string; machine_id: string; date: string; acres: number }) => post('/api/harvest/bookings', K.farmer[body.lot] || K.buyer, body).then(jn<Booking>),
  cancelHarvest: (id: string, lot: string) => post(`/api/harvest/bookings/${encodeURIComponent(id)}/cancel`, K.farmer[lot] || K.buyer).then(jn<{ cancelled: string }>),
  // ---- sign-in, profile and the farmer's own screens (L7)
  /** buyers and transporters register themselves by phone and a one-time code (docs/levels/BUYERS.md). In demo mode
   * the server hands back the SMS it would have sent, so the screen can show the code */
  accountOtp: (role: 'buyer' | 'transporter', phone: string) => post('/api/accounts/otp', undefined, { role, phone }).then(jn<any>),
  accountVerify: async (body: AccountVerify) => {
    const r = await post('/api/accounts/verify', undefined, body).then(jn<AccountOut>)
    if (r.key) keys.set(body.role, r.key, r.name ?? '')
    return r
  },
  aiStatus: () => fetch('/api/ai/status').then(jn<{ mode: 'live' | 'fallback'; provider: string | null; note?: string }>),
  /** his own lots, newest first; the lot keys are kept so a phone he signs in on again opens his sales */
  myCases: async () => {
    const r = await asPerson(() => fetch('/api/farmer/cases', { headers: auth(undefined, false, true) }).then(jn<{ case_id: string; state: string; terminal: boolean; farmer_key: string }[]>))
    for (const x of r) K.farmer[x.case_id] = x.farmer_key
    save()
    return r
  },
  steps: (id: string) => fetch(`/api/cases/${id}/steps`, { headers: auth(K.farmer[id]) }).then(jn<any>),
  bids: (id: string) => fetch(`/api/cases/${id}/bids`, { headers: auth(K.farmer[id]) }).then(jn<any>),
  receipt: (id: string) => fetch(`/api/cases/${id}/receipt`, { headers: auth(K.farmer[id]) }).then(jn<any>),
  honesty: () => fetch('/api/honesty').then(jn<any>),
  // his home mandi rides along: today's price and the range ahead are answered for it even before he lists a lot
  ask: (body: { text?: string; audio_b64?: string; mime?: string; lang?: Lang }) => asPerson(() => post('/api/farmer/ask', undefined, { ...body, ...(profile.get()?.mandi ? { mandi: profile.get()!.mandi } : {}) }, true).then(jn<any>)),
  // "ask a person to call me": the JanAI Cafe's call list (levels/flows), in his language
  callMe: (reason: string, lang?: Lang) => asPerson(() => post('/api/flows/calls', undefined, { reason, ...(lang ? { lang } : {}) }, true).then(jn<{ call_id: number; status: string; lang: string }>)),
  // Call Bele from the app (levels/voicecall): the server starts the voice agent call for him; the key stays there
  voiceCallStart: (lang?: Lang) => asPerson(() => post('/api/voicecall/session', undefined, lang ? { lang } : {}, true).then(jn<{ room: string; url: string; token: string; lang: string; minutes: number }>)),
  voiceCallEnd: (room: string) => asPerson(() => post('/api/voicecall/end', undefined, { room }, true).then(jn<{ ended: boolean }>)),
  voiceCallListing: (said: string, home_mandi: string, lang?: Lang) => asPerson(() => post('/api/voicecall/listing', undefined, { said, home_mandi, ...(lang ? { lang } : {}) }, true).then(jn<any>)),
  myCall: () => asPerson(() => fetch('/api/flows/calls/mine', { headers: auth(undefined, false, true) }).then(jn<{ call: { id: number; status: string; at: string } | null }>)),
  qualityGet: (id: string) => fetch(`/api/quality/${id}`, { headers: auth(K.farmer[id]) }).then(jn<any>),
  qualityStart: (id: string, bags_total: number) => post(`/api/quality/${id}/start`, K.farmer[id], { bags_total }).then(jn<any>),
  qualityPhoto: (id: string, f: { kind: string; nonce: string; lat: number; lon: number; accuracy: number; image: Blob }) => {
    const d = new FormData()
    d.append('kind', f.kind); d.append('nonce', f.nonce); d.append('lat', String(f.lat)); d.append('lon', String(f.lon)); d.append('accuracy', String(f.accuracy))
    d.append('image', f.image, f.kind + '.jpg')
    return fetch(`/api/quality/${id}/photo`, { method: 'POST', headers: auth(K.farmer[id]), body: d }).then(jn<any>)
  },
  qualityAssess: (id: string, meter_reading_pct: number | null) => post(`/api/quality/${id}/assess`, K.farmer[id], { meter_reading_pct }).then(jn<any>),
  qualitySeal: (id: string) => post(`/api/quality/${id}/seal`, K.farmer[id]).then(jn<any>),
  agenda: () => asPerson(() => fetch('/api/farmer/agenda', { headers: auth(undefined, false, true) }).then(jn<any>)),
  addCrop: (body: { crop: string; acres: number; harvest_date: string; home_mandi: string; village_cluster?: string }) => asPerson(() => post('/api/farmer/crops', undefined, body, true).then(jn<any>)),
  split: (crop: string, qty: number, mandi: string) => asPerson(() => fetch(`/api/farmer/split?crop=${encodeURIComponent(crop)}&quantity_qtl=${encodeURIComponent(qty)}&mandi=${encodeURIComponent(mandi)}`, { headers: auth(undefined, false, true) }).then(jn<any>)),
  guarantee: (crop: string, qty: number) => asPerson(() => fetch(`/api/guarantee/quote?crop=${encodeURIComponent(crop)}&quantity_qtl=${encodeURIComponent(qty)}`, { headers: auth(undefined, false, true) }).then(jn<any>)),
  advisor: (f: { text?: string; lang?: Lang; photo?: Blob; audio?: Blob }) => asPerson(() => {
    const d = new FormData()
    if (f.text) d.append('text', f.text)
    if (f.lang) d.append('lang', f.lang)
    if (f.photo) d.append('photo', f.photo, 'photo.jpg')
    if (f.audio) d.append('audio', f.audio, noteName(f.audio))
    return fetch('/api/advisor/ask', { method: 'POST', headers: auth(undefined, false, true), body: d }).then(jn<any>)
  }),
  gains: () => fetch('/api/gains').then(jn<any>),
  statement: () => asPerson(() => fetch('/api/passbook/statement', { headers: auth(undefined, false, true) }).then(jn<any>)),
  // ---- deal lock (docs/levels/DEAL_CONTRACT.md) and the farmer's planning screens, with his own keys
  dealCase: (id: string) => fetch(`/api/deal/case/${encodeURIComponent(id)}`, { headers: auth(K.farmer[id]) }).then(jn<DealCase>),
  releasePart: (id: string, amount_paise: number) => post(`/api/deal/cases/${encodeURIComponent(id)}/part/yes`, K.farmer[id], { amount_paise }).then(jn<{ paid: boolean }>),
  answerVisit: (id: string, visit: string, allow: boolean) => post(`/api/deal/cases/${encodeURIComponent(id)}/visits/${encodeURIComponent(visit)}/answer`, K.farmer[id], { allow }).then(jn<{ status: string }>),
  farmerPrices: (crop: string, qty: number, mandi: string) => asPerson(() => fetch(`/api/farmer/prices?crop=${encodeURIComponent(crop)}&quantity_qtl=${encodeURIComponent(qty)}&mandi=${encodeURIComponent(mandi)}`, { headers: auth(undefined, false, true) }).then(jn<FarmerPrices>)),
  farmerOutlook: (crop: string, mandi: string) => asPerson(() => fetch(`/api/farmer/outlook?crop=${encodeURIComponent(crop)}&mandi=${encodeURIComponent(mandi)}`, { headers: auth(undefined, false, true) }).then(jn<Outlook>)),
  tts: async (text: string, id?: string, lang?: Lang) => {
    const r = await post('/api/tts', (id && K.farmer[id]) || K.person?.key || K.operator || K.demo, lang ? { text, lang } : { text })
    if (!r.ok) throw new Error('voice is off')
    return URL.createObjectURL(await r.blob())
  },
}

// ---- the shapes of the four-roles routes (ROLES_CONTRACT.md). A transporter never gets a case id, a name, a price,
// a bid or dues; a buyer's won lot carries his own bid and its status only.
export type TransporterMe = { transporter_id: string; name: string; mandi: string; vehicle: string; capacity_qtl: number }
export type JobStatus = 'open' | 'accepted' | 'picked_up' | 'paid' | 'cancelled'
export type Job = {
  job_id: string; status: JobStatus; crop: string
  pickup: { village_cluster: string; near: string }; destination: string; distance_km: number
  load_qtl: number; lots: number; legs: { village_cluster: string; quantity_qtl: number }[]; shared: boolean
  pickup_at: string; ends_at: string; hire_paise: number; clashes_with: string | null
  held_by: 'standby_simulated' | 'you'
  pickup_confirmed: { weighed_qtl: number; at: string } | null
  payout: { expected_paise: number; paid_paise: number; paid: boolean; simulated: true } | null
  cancelled: { by: 'you' | 'simulated_failure'; at: string } | null
}
export type Won = {
  /** the pickup village: sent only here, because the farmer chose him (servers of the market phase) */
  village_cluster?: string | null
  /** the expected harvest date, when the server sends it */
  harvest_date?: string | null; acres?: number | null
  /** the lot's harvest machine booking, whoever made it (null: none, or cancelled or declined) */
  harvest?: { status: 'requested' | 'accepted' | 'done'; date: string; booked_by: 'farmer' | 'buyer' } | null
  /** the server's date, for "in N days" (its clock is the one the stage demo advances) */
  today?: string
  lot_id: string; crop: string; quantity_qtl: number; area: string; price_per_qtl: number; amount_paise: number
  truck: 'own' | 'bele'
  /** his own bid's delivery mandi (servers that send it) */
  delivery_mandi?: string | null
  payin: { due_at: string | null; received: boolean; received_at: string | null; simulated: true } | null
  delivery: { status: 'weighing' | 'awaiting_payin' | 'truck_booked' | 'truck_accepted' | 'picked_up' | 'settled' | 'cancelled'; pickup_at: string | null; weighed_qtl: number | null; moisture_pct: number | null; transporter: 'standby_simulated' | 'registered' | null } | null
  state: string
  /** weigh first (servers with BELE_WEIGH_FIRST=1): his harvest day on this lot, null otherwise */
  weigh?: WonWeigh | null
}
export type WonWeigh = {
  arrive_by: string; price_per_qtl: number; estimated_qtl: number; estimated_gross_paise: number
  farmer_here: boolean; buyer_here: boolean; slip: { slip_no: string; net_qtl: number; simulated: boolean } | null
  your_entry: number | null; farmer_entered: boolean; mismatches: number; agreed_qtl: number | null
}

// ---- the market view (s.4.1). Distances in km, money in rupees here (the names say so); every figure an estimate.
export type NearbyLot = {
  lot_id: string; crop: string; quantity_qtl: number; acres: number | null; harvest_date: string | null; area: string
  distance_km: number; state: 'open_for_bids' | 'coming_up'; bids_close_at: string | null
  you_buy_this_crop: boolean; your_bid: boolean; freight_per_qtl_to_you: number
}
/** `today`: the server's date (its clock is the one the stage demo advances); relative days are counted from it */
export type Nearby = { of: string; today?: string; snapshot_note: string; lots: NearbyLot[] }
export type Market = {
  market: string; big: boolean; distance_km: number; modal_price_per_qtl: number; price_week_of: string; freight_per_qtl: number
  net_at_market_per_qtl: number; est_margin_per_qtl: number | null; est_margin_lot: number | null; estimate: true
}
export type WhereToSell = {
  lot: { crop: string; quantity_qtl: number; area: string }; your_price_per_qtl: number | null
  snapshot: { week_of: string; source: string; real: boolean; note: string }
  freight_note: string; markets: Market[]; note?: string
  /** which truck leg is his: "farm_gate_own_vehicle" or "delivered_at_<mandi>", said in plain words in basis_note */
  basis?: string; basis_note?: string; delivery_mandi?: string | null
}
// ---- harvest machines (s.4.2). Hire is agreed on Bele and paid straight to the owner, outside the settlement slip.
export type MachineKind = 'combine_harvester' | 'thresher' | 'maize_sheller'
export type Machine = { machine_id: string; name: string; kind: MachineKind; mandi: string; village?: string | null; rate_rupees_per_acre: number; free_from: string; free_to: string }
export type BookingStatus = 'requested' | 'accepted' | 'declined' | 'done' | 'cancelled'
export type Booking = {
  booking_id: string; machine: { name: string; kind: MachineKind; near: string }; status: BookingStatus
  date: string; starts_at: string; ends_at: string; acres: number; crop: string; pickup: { village_cluster: string; near: string }
  distance_km: number; rate_rupees_per_acre: number; est_hire_rupees: number; booked_by: 'farmer' | 'buyer'; paid_by: 'farmer' | 'buyer'
  payment_note: string
}
export type HarvestMachine = { machine_id: string; name: string; kind: MachineKind; near: string; distance_km: number; rate_rupees_per_acre: number; est_hire_rupees: number | null; free_on_date: boolean }
/** `booking`: the lot's current (requested, accepted or done) booking whoever made it, when the server sends it */
export type HarvestMachines = { harvest_date: string | null; acres: number | null; machines: HarvestMachine[]; booking?: Booking | null; today?: string }

// ---- deal lock shapes (DEAL_CONTRACT.md). Money in paise unless the name says rupees.
export type VirtualAccount = { account_no: string; ifsc: string; beneficiary: string; bank: string; simulated: boolean }
export type DealLine = { at: string; what: string; amount_paise: number; from: string; to: string; note?: string; simulated?: boolean; text?: string; en?: string }
export type DealCase = {
  deal_lock: boolean; public_lot_id?: string; virtual_account?: VirtualAccount
  visits?: { visit_id: string | null; buyer_name: string; buyer_kind: string; status: 'requested' | 'allowed' | 'refused' | 'done'; simulated?: boolean }[]
  deposits_held?: number; buyer?: { name: string; deposit_paise: number; deposit_state: string } | null
  standby?: { name: string; held: boolean } | null
  loads?: { n: number; of: number; quantity_qtl: number; amount_paise: number; state: string; paid_at: string | null }[]
  parts?: { buyer_name: string; loads: number[]; of: number; weighed_qtl: number; gross_paise: number; farmer_paise: number; dues_carried_forward_paise: number; payouts: { to: string; paise: number }[]; state: 'awaiting_yes' | 'paid' }[]
  multi_load?: any; forfeits_to_you_paise?: number; ledger?: DealLine[]; simulated_note?: string
}
export type FarmerPrices = { crop: string; mandi: string; quantity_qtl: number; as_of: string | null; age_days: number | null; rows: { market: string; distance_km: number; price_per_qtl: number; price_as_of?: string; freight_per_qtl: number; net_per_qtl: number; net_to_hand_rupees: number; estimate: boolean; price_estimated?: boolean }[]; source?: any; note?: string }
export type Outlook = { crop: string; mandi: string; as_of: string | null; today?: number | null; forecast: { weeks: number; low: number; mid: number; high: number; held_out_coverage: number; n: number }[]; seasonal: { month: number; low: number; median: number; high: number; years: number }[]; labels: { forecast: string; seasonal: string }; source?: any; note?: string }

export const rs = (x: number) => '₹' + Math.round(x).toLocaleString('en-IN')
export const rsPaise = (p: number) => rs(p / 100)

export const CROP_EN: Record<string, string> = { maize: 'Maize', onion: 'Onion', tomato: 'Tomato', potato: 'Potato', ragi: 'Ragi', tur: 'Tur dal' }

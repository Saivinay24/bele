// The buyer's, the transporter's and the JanAI Cafe's calls to the level routes (buyers, escrow, quality, research,
// AI usage). The core calls stay in api.ts; this file only adds. Errors come back as api.ts's ApiError, with
// `missing` true when the route is not on this server (an older server): the screens then show a quiet line.
import { ApiError, NOT_HERE, type DealLine, type Job, type VirtualAccount } from './api'

// ---- keys. api.ts keeps the signed role keys in this browser under "bele.keys" (it writes them on every change).
// This file reads them from there and never writes them, so one place still owns sign-in. If that storage ever
// moves, `roleKey` is the one line to change.
type Who = 'buyer' | 'transporter' | 'operator' | 'demo'
export const roleKey = (r: Who): string => {
  try { return String(JSON.parse(localStorage.getItem('bele.keys') || '{}')[r] || '') } catch { return '' }
}
const H = (r: Who | null, json = false): HeadersInit => {
  const k = r ? roleKey(r) : ''
  return { ...(k ? { authorization: `Bearer ${k}` } : {}), ...(json ? { 'content-type': 'application/json' } : {}) }
}

const noRoute = (e: any) => e?.message === 'no such endpoint' || (e?.code === 'HTTP_ERROR' && e?.message === 'Not Found')
async function read<T>(r: Response): Promise<T> {
  const json = (r.headers.get('content-type') || '').includes('json')
  const body = json ? await r.json().catch(() => null) : null
  if ((!json && r.status < 500) || r.status === 405 || (r.status === 404 && (!body?.error || noRoute(body.error)))) throw new ApiError(NOT_HERE, r.status, true)
  if (!r.ok) {
    const e = body?.error ?? (body?.detail && typeof body.detail === 'object' ? body.detail : null)
    const msg = e?.message || (Array.isArray(body?.detail) ? body.detail.map((d: any) => d.msg).join('; ') : '') ||
      (r.status >= 500 ? 'Bele could not do that just now. Please try again.' : `request failed (${r.status})`)
    throw new ApiError(String(msg), r.status, false, e ?? undefined)
  }
  return body as T
}
const get = <T,>(url: string, who: Who) => fetch(url, { headers: H(who) }).then(read<T>)
const send = <T,>(url: string, who: Who | null, body?: unknown) =>
  fetch(url, { method: 'POST', headers: H(who, body !== undefined), body: body !== undefined ? JSON.stringify(body) : undefined }).then(read<T>)
const form = <T,>(url: string, who: Who, f: FormData) => fetch(url, { method: 'POST', headers: H(who), body: f }).then(read<T>)
const q = (o: Record<string, string | number | null | undefined>) => {
  const s = Object.entries(o).filter(([, v]) => v !== null && v !== undefined && v !== '').map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join('&')
  return s ? '?' + s : ''
}
const fileName = (b: Blob, stem: string) => stem + '.' + (/png/.test(b.type) ? 'png' : /webp/.test(b.type) ? 'webp' : /mp4|m4a|aac/.test(b.type) ? 'm4a' : /ogg/.test(b.type) ? 'ogg' : /wav/.test(b.type) ? 'wav' : /webm/.test(b.type) ? 'webm' : 'jpg')

/** Every model-made part carries this; "fallback" means no AI key on this server. */
export type AiLabel = { ai?: boolean; mode?: 'live' | 'fallback' | 'rule'; note?: string | null }

// ---- buyer: identity
export type Account = {
  role: string; account_id: string; status: 'active' | 'pending' | 'rejected'; self_registered: boolean; name: string; mandi: string
  message: string; message_en: string; identity?: { phone_last4: string | null; bank_account_last4: string | null; licence_last4: string | null }; kyc: string
}
// ---- buyer: needs by voice or text
export type NeedDraft = AiLabel & {
  draft_id: number | null; complete: boolean; missing: string[]; heard?: string | null; message?: string; hint?: string
  draft?: { crop: string; quantity_qtl: number; week_start: string; iso_week: string }
  read_back?: string; read_back_en?: string; no_price?: string; price_taken: false
}
// ---- buyer: the agent
export type Proposal = {
  none?: string; price_per_qtl?: number; quantity_qtl?: number; mandi?: string; pickup_by_buyer?: boolean; payment_delay_days?: number
  distance_km?: number; freight_per_qtl?: number; landed_per_qtl?: number; capped_by?: 'your_ceiling' | 'market'; computed_by?: string; rule?: string
}
export type AgentLot = {
  lot_id: string; crop: string; quantity_qtl: number; acres: number | null; harvest_date: string | null; area: string; distance_km: number
  state: 'open_for_bids' | 'coming_up'; bids_close_at: string | null; your_bid: boolean; proposal: Proposal; rank: number
}
export type AgentNeed = { need_id: number; crop: string; quantity_qtl: number; week_start: string; iso_week: string; your_max_landed_price_per_qtl: number | null; lots: AgentLot[] }
export type Agent = {
  of: string; today: string; never_bids_on_its_own: boolean; rank_rule: string; proposal_rule: string; private_note: string
  needs: AgentNeed[]; explanation: (AiLabel & { text: string; text_en: string; model_text_rejected?: string }) | null
  your_standing: { won: number; paid_on_time: number; paid_late: number; never_paid: number }
}
// ---- quality summary of a lot (L3)
export type LotQuality = {
  lot_id: string; crop: string | null; moisture_pct: number | null; moisture_source: string | null
  moisture_ai: (AiLabel & { label: string }) | null; suggested_grade: (AiLabel & { range: string; label: string }) | null
  sealed: boolean; sample_no: number | string | null; label: string; in_review: boolean; standard: { name: string; url: string; checked_on: string }; note: string
}
export type Rescan = {
  result: 'match' | 'within_band' | 'dispute' | 'human_review'; difference_points: number | null; tolerance_points: number; decision: string
  seal_verified: boolean; lot_id: string; sample_no: number | string | null; sealed_moisture_pct: number | null; rescan_moisture_pct: number
  slip_changed: false; note: string
}
// ---- research prices (L1)
export type PriceObs = { obs_date: string; modal_price_per_qtl: number; min_price_per_qtl: number | null; max_price_per_qtl: number | null; arrivals_t: number | null; source: string; source_url: string | null; estimate: boolean; method: string }
export type Prices = {
  crop: string; as_of: string | null; today: string; age_days: number | null; label: string; mandi: string | null; radius_km: number | null
  distance_note: string | null; estimate_note: string; markets: { market: string; district: string; distance_km: number | null; latest: PriceObs | null }[]
}
export type ResearchStatus = {
  as_of: string | null; today: string; age_days: number | null; label: string; sources: { name: string; real: boolean; url: string; status: any }[]
  markets: string[]; last_run: any; model_used: boolean; rows?: number; estimates?: number; [k: string]: any
}
// ---- held payments (L4b)
export type BuyerMoney = {
  lot_id: string; paid_in_paise: number; refunded_paise: number; compensation_paise: number; cancel_charge_paise: number; confirm_drop_needed: boolean
  /** what a cancel would cost now (servers with the cancel preview; absent on older ones) */
  cancel_now?: { possible: boolean; charge_paise: number | null; refund_paise: number | null; registered_transporter: boolean | null; keep_pct: number }
}
export type Money = {
  money_secured: boolean; secured_paise: number; held_payments: boolean; deposit_paise: number | null; deposit: 'held' | 'returned' | 'forfeited' | null
  hire_released_paise: number; waiting_for: 'pickup_proof' | 'drop_proof' | 'buyer_confirm' | null; simulated: true
}
export type JobM = Job & { money?: Money | null }
export type Vehicle = { vehicle_id: string; kind: string; capacity_qtl: number; mandi: string; rate_per_km_paise: number; min_fare_paise: number; free_from: string; free_to: string; source: string; note: string }
export type VehicleIn = { kind: string; capacity_qtl: number; mandi: string; rate_per_km_rupees: number; min_fare_rupees: number; free_from: string; free_to: string }
export type VehicleDraft = AiLabel & {
  draft_id: string | null; draft: Partial<VehicleIn> | null; missing: string[]; not_in_your_words: string[]; out_of_range?: string[]
  read_back: { text: string; en: string; lang: string }; hint?: string
}
export type Ledger = {
  rows: { job_id: string; what: string; amount_paise: number; at: string; direction: 'in' | 'out' | 'held' }[]
  deposits_held_paise: number; wallet: { simulated: true; balance_paise: number; note: string }
  reliability: { score: number; of: number; min_to_accept: number; counts: Record<string, number>; rule: string }; simulated_note: string
}
export type ReturnLoads = { after_drop: { job_id: string; mandi: string; at: string } | null; within_km?: number; jobs: JobM[]; note?: string }
export type ProofOut = { job_id: string; kind: string; at: string; km_from_reference: number; photo_sha256: string; weighbridge_slip: string | null; seal: string | null; seal_check: string | null }
// ---- the Cafe
export type PendingAccount = {
  account_id: string; role: 'buyer' | 'transporter'; status: string; name: string; mandi: string; kind: string | null; crops: string[] | null; vehicle: string | null
  capacity_qtl: number | null; phone_last4: string; identity: Record<string, string | null>; created_at: string; decided_by: string | null; decided_at: string | null; kyc: string
}
export type RingFlag = {
  id: number; pattern: string; buyers: { id?: string; buyer_id?: string; name?: string }[] | string[]; lots: string[]; evidence: any; rule?: string
  status: 'open' | 'reviewed'; outcome: string | null; note: string | null; raised_at?: string; reviewed_at?: string | null; [k: string]: any
}
export type QualityReview = { review_id: number; case_id: string; kind: string; reason: string; readings: Record<string, number | null>; status: 'open' | 'resolved'; opened_at: string; decision: string | null; note: string | null; resolved_at: string | null; decisions: string[] }
export type EscrowSummary = {
  entries: number; ledger_ok: boolean; problems: string[]; release_conflicts: number; freight_holds_open: number; deposit_jobs: number
  deposits_held_paise: number; forfeits: number; waiting_for_buyer_confirm: number; simulated_note: string
}
export type AiUsage = { calls: number; live_calls: number; fallback_calls: number; tokens_in: number; tokens_out: number; characters: number; audio_seconds: number; by: { level: string; purpose: string; provider: string; model: string | null; mode: string; calls: number; tokens_in: number; tokens_out: number; audio_seconds: number }[] }
export type AiStatus = { mode: 'live' | 'fallback'; provider: string | null; note: string | null }

// ---- deal lock (DEAL_CONTRACT.md): field visit, binding bid with an earnest deposit, full payment per load
export type DealMethod = { method: string; label: string; available: boolean; reason?: string; limit_note: string; limit_code?: string; limit_paise?: number[]; reason_code?: string; reason_paise?: number }
export type DealLoad = { n: number; of: number; quantity_qtl: number; amount_paise: number; reference: string; state: 'not_due' | 'due' | 'paid' | 'truck_booked' | 'picked_up' | 'delivered'; due_at: string | null; utr: string | null }
export type DealRow = {
  lot_id: string; crop: string; quantity_qtl: number; area: string
  visit: { visit_id: string; status: 'requested' | 'allowed' | 'refused' | 'done'; village_cluster: string | null } | null
  bid: null | { price_per_qtl: number; quantity_qtl: number; binding: true; status: 'deposit_due' | 'in_round' | 'won' | 'standby' | 'released' | 'forfeited' }
  deposit: null | { reference: string; amount_paise: number; state: 'due' | 'held' | 'released' | 'forfeited' | 'to_farmer' }
  loads: DealLoad[]
  next: null | { what: 'pay_deposit' | 'pay_load' | 'wait'; reference: string | null; amount_paise: number | null; due_at: string | null }
  virtual_account: VirtualAccount; can_walk: boolean; walk_costs_paise: number; multi_load?: any; ledger: DealLine[]
  /** when the sealed round his bid is in closes (only while it is open) */
  round_closes_at?: string | null
}
export type DealBid = { ok: boolean; binding?: boolean; in_round?: boolean; deposit?: { reference: string; amount_paise: number; due: boolean; virtual_account: VirtualAccount; already_held_paise?: number; released_paise?: number; due_by?: string } }
export type DealQuote = { lot_id: string; price_per_qtl: number; quantity_qtl: number; deposit_paise: number; rule: string; loads: { n: number; of: number; quantity_qtl: number; amount_paise: number }[]; note: string }
export type DealPaid = { paid: true; utr: string; reference: string; what: 'deposit' | 'load'; n?: number; of?: number; bid_in_round?: boolean; lot_moving?: boolean; bank: { simulated: boolean; partner: string } }

export const roles = {
  // ---- buyer: the deal lock
  dealRows: () => get<DealRow[]>('/api/deal/buyer', 'buyer'),
  askVisit: (lot: string) => send<{ visit_id: string; status: string }>(`/api/deal/lots/${encodeURIComponent(lot)}/visit`, 'buyer', {}),
  visitDone: (lot: string) => send<{ status: string }>(`/api/deal/lots/${encodeURIComponent(lot)}/visit/done`, 'buyer', {}),
  dealBid: (lot: string, body: { mandi: string; price_per_qtl: number; quantity_qtl: number; payment_delay_days: number; pickup_by_buyer: boolean }) => send<DealBid>(`/api/buyer/lots/${encodeURIComponent(lot)}/bids`, 'buyer', body),
  // with the deposit or load reference, so the list is exactly what /api/deal/pay accepts (cash by the sale total)
  methods: (reference: string) => get<{ amount_paise: number; sale_total_paise?: number; methods: DealMethod[]; bank: { simulated: boolean; partner: string } }>('/api/deal/methods' + q({ reference }), 'buyer'),
  // with the delivery mandi the server runs the bid's own checks first, so a bid it would refuse is never quoted
  quote: (lot_id: string, price_per_qtl: number, quantity_qtl: number, mandi?: string) => get<DealQuote>('/api/deal/quote' + q({ lot_id, price_per_qtl, quantity_qtl, mandi }), 'buyer'),
  pay: (body: { reference: string; method: string; amount_paise: number }) => send<DealPaid>('/api/deal/pay', 'buyer', body),
  walk: (lot: string) => send<{ forfeited_paise: number; to: string; refunded_paise?: number }>(`/api/deal/lots/${encodeURIComponent(lot)}/walk`, 'buyer', {}),
  // ---- test controls (the demo key, BELE_DEMO=1 only): the clock and outside parties
  advance: (minutes: number) => send<{ now: string; demo_offset_min: number }>('/api/demo/advance', 'demo', { minutes }),
  // ---- buyer
  account: () => get<Account>('/api/accounts/me', 'buyer'),
  /** the one-time code for linking his phone; on the stage demo the server hands back the SMS it would have sent */
  identityOtp: (phone: string) => send<{ sent: boolean; sms_gateway: string; simulated_sms?: string }>('/api/accounts/otp', null, { role: 'buyer', phone }),
  linkIdentity: (body: { phone: string; code: string; bank_account: string; licence: string }) => send<Account>('/api/buyer/identity', 'buyer', body),
  needDraft: (input: { text?: string; audio?: Blob; lang: string }) => {
    const f = new FormData()
    if (input.audio) f.append('audio', input.audio, fileName(input.audio, 'need'))
    if (input.text) f.append('text', input.text)
    f.append('lang', input.lang)
    return form<NeedDraft>('/api/buyer/needs/voice', 'buyer', f)
  },
  needConfirm: (draftId: number, yes: boolean) => send<{ posted: boolean; need?: any; message?: string }>(`/api/buyer/needs/voice/${draftId}/confirm`, 'buyer', { yes }),
  agent: (lang: string) => get<Agent>('/api/buyer/agent' + q({ lang }), 'buyer'),
  ceiling: (need_id: number, max: number | null) => send<{ need_id: number; max_landed_price_per_qtl: number | null; private: true }>('/api/buyer/agent/ceiling', 'buyer', { need_id, max_landed_price_per_qtl: max }),
  place: (lot_id: string, need_id: number) => send<{ ok?: boolean; placed: any; placed_by: string }>('/api/buyer/agent/place', 'buyer', { lot_id, need_id }),
  quality: (lotId: string) => get<LotQuality>(`/api/quality/lot/${encodeURIComponent(lotId)}`, 'buyer'),
  prices: (who: Who, crop: string, mandi?: string | null, radius_km?: number | null) => get<Prices>('/api/research/prices' + q({ crop, mandi, radius_km: mandi ? radius_km : null }), who),
  escrowBuyer: () => get<{ lots: BuyerMoney[]; simulated_note: string }>('/api/escrow/buyer', 'buyer'),
  delivered: (lot: string) => send<{ confirmed: boolean; at: string }>(`/api/escrow/buyer/${encodeURIComponent(lot)}/delivered`, 'buyer'),
  cancel: (lot: string) => send<{ cancelled: boolean; paid_in_paise: number; charge_paise: number; refund_paise: number; rule: string }>(`/api/escrow/buyer/${encodeURIComponent(lot)}/cancel`, 'buyer'),
  rescan: (who: 'buyer' | 'transporter', payload: string, moisture_pct: number) => send<Rescan>('/api/quality/rescan', who, { payload, moisture_pct }),
  // ---- transporter
  vehicles: () => get<{ vehicles: Vehicle[]; kinds: string[] }>('/api/transporter/vehicles', 'transporter'),
  addVehicle: (v: VehicleIn) => send<Vehicle>('/api/transporter/vehicles', 'transporter', v),
  vehicleDraftText: (text: string, lang: string) => send<VehicleDraft>('/api/transporter/vehicles/draft', 'transporter', { text, lang }),
  vehicleDraftAudio: (audio: Blob, lang: string) => { const f = new FormData(); f.append('audio', audio, fileName(audio, 'vehicle')); f.append('lang', lang); return form<VehicleDraft>('/api/transporter/vehicles/draft/audio', 'transporter', f) },
  vehicleConfirm: (id: string, fill: Partial<VehicleIn>) => send<Vehicle & { said?: { text: string; en: string } }>(`/api/transporter/vehicles/draft/${encodeURIComponent(id)}/confirm`, 'transporter', fill),
  proof: (jobId: string, p: { kind: 'pickup' | 'drop'; photo: Blob; lat: number; lon: number; accuracy_m?: number | null; weighbridge_slip?: string; seal?: string }) => {
    const f = new FormData()
    f.append('kind', p.kind); f.append('lat', String(p.lat)); f.append('lon', String(p.lon))
    if (p.accuracy_m != null) f.append('accuracy_m', String(Math.round(p.accuracy_m)))
    if (p.weighbridge_slip) f.append('weighbridge_slip', p.weighbridge_slip)
    if (p.seal) f.append('seal', p.seal)
    f.append('photo', p.photo, fileName(p.photo, p.kind))
    return form<ProofOut>(`/api/transporter/jobs/${encodeURIComponent(jobId)}/proof`, 'transporter', f)
  },
  ledger: () => get<Ledger>('/api/transporter/ledger', 'transporter'),
  returnLoads: () => get<ReturnLoads>('/api/transporter/return-loads', 'transporter'),
  // ---- the Cafe
  accounts: (status?: string) => get<PendingAccount[]>('/api/operator/accounts' + q({ status }), 'operator'),
  approve: (id: string) => send<Account>(`/api/operator/accounts/${encodeURIComponent(id)}/approve`, 'operator'),
  reject: (id: string) => send<{ status: string }>(`/api/operator/accounts/${encodeURIComponent(id)}/reject`, 'operator'),
  ringScan: () => send<{ raised: number; found: number; open: number; research_source: string; never_blocks: true }>('/api/operator/ring-flags/scan', 'operator'),
  ringFlags: () => get<{ flags: RingFlag[]; rules: any; never_blocks: true; note: string }>('/api/operator/ring-flags', 'operator'),
  ringReview: (id: number, outcome: 'no_ring' | 'watch' | 'referred', note?: string) => send<RingFlag>(`/api/operator/ring-flags/${id}/review`, 'operator', { outcome, note: note || undefined }),
  qualityReviews: () => get<{ rows: QualityReview[]; label: string; note: string }>('/api/quality/review', 'operator'),
  qualityResolve: (id: number, decision: string, note?: string) => send<{ status: string }>(`/api/quality/review/${id}/resolve`, 'operator', { decision, note: note || undefined }),
  escrowSummary: () => get<EscrowSummary>('/api/escrow/summary', 'operator'),
  aiUsage: () => get<AiUsage>('/api/ai/usage', 'operator'),
  // the Cafe's agent flows (levels/flows): each step a Lyzr agent (or Gemini), checked by code, a code rule behind it
  flowMorning: () => send<FlowRun>('/api/flows/morning-run', 'operator'),
  flowHold: () => send<FlowRun>('/api/flows/sell-or-hold', 'operator'),
  flowRecovery: (cid: string) => send<FlowRun>(`/api/flows/recovery/${cid}`, 'operator'),
  flowRing: (id: number) => send<FlowRun>(`/api/flows/ring-note/${id}`, 'operator'),
  calls: () => get<{ calls: CallRow[] }>('/api/flows/calls', 'operator'),
  callFarmer: (case_id: string, reason = 'sale') => send<{ call_id: number }>('/api/flows/calls', 'operator', { case_id, reason }),
  callDone: (id: number) => send<{ status: string }>(`/api/flows/calls/${id}/done`, 'operator'),
  buyerCallMe: (reason = 'other') => send<{ call_id: number; lang: string }>('/api/flows/calls', 'buyer', { reason }),
  aiStatus: () => fetch('/api/ai/status').then(read<AiStatus>),
  researchStatus: () => fetch('/api/research/status').then(read<ResearchStatus>),
  researchRun: () => send<{ runs: { crop: string; day: string | null; days_run: number; already_run: boolean | null }[] }>('/api/research/run', 'operator', {}),
  // ---- stage demo (the demo key, BELE_DEMO=1 only)
  stageJobs: () => get<{ block_hours: number; jobs: JobM[] }>('/api/transporter/schedule', 'transporter'),
  noShow: (job_id: string) => send<{ job_id: string; no_show: true; lots: number }>('/api/demo/escrow/no-show', 'demo', { job_id }),
}

export type FlowStep = { step: string; agent: string; by: string; model_tried: string | null; seconds: number; refused: string[] | null; fell_back: string | null }
export type FlowRun = { flow: string; run_id: number; at: string; steps: FlowStep[]; by_model: number; by_rule: number; proposals: any[]; headline?: string; price_notes?: { crop: string; mandi: string; trend: string; line: string }[] }
export type CallRow = { id: number; role: 'farmer' | 'buyer'; name: string | null; phone_last4: string | null; lang: string | null; reason: string; case_id: string | null; asked_by: string; at: string; status: string }

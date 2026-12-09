import { useEffect, useRef, useState } from 'react'
import { api, CROP_EN, CROP_KN, keys, rsPaise, type Case } from './api'
import { useRecorder } from './recorder'
import { Check, Mic, Play, Stop, Store } from './icons'

type Props = { c: Case | null; act: (p: Promise<any>) => Promise<any>; onCreated: (c: Case) => void; onNew: () => void }

const SAMPLE = {
  transcript: 'ನನ್ನ ಹತ್ತಿರ ಇಪ್ಪತ್ತು ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ ಇದೆ, ಮುಂದಿನ ವಾರ ಸಿದ್ಧ. ಮಂಜುನಾಥ ಅವರಿಗೆ ಹದಿನೈದು ಸಾವಿರ ಬಾಕಿ ಇದೆ, ನಾಲ್ಕು ತಿಂಗಳಿಂದ.',
  english: 'I have twenty quintals of maize, ready next week. I owe Manjunath fifteen thousand, for four months.',
  draft_lot: { crop: 'maize', quantity_qtl: 20, home_mandi: 'Davangere', village_cluster: 'Mayakonda', ready_date: null, reserve_price_per_qtl: null },
  draft_dues: { trader_id: 'T01', trader_name: 'Manjunath', principal_rupees: 15000, rate_pa: 0.24, days_outstanding: 120 },
  unconfirmed: [] as string[],
  typed: true,
}

const audioCache = new Map<string, string>()

function Speak({ text, id }: { text: string; id: string }) {
  const [busy, setBusy] = useState(false)
  const play = async () => {
    setBusy(true)
    try {
      let url = audioCache.get(text)
      if (!url) { url = await api.tts(text, id); audioCache.set(text, url) }
      await new Audio(url).play()
    } catch { /* voice off: the text is on screen */ } finally { setBusy(false) }
  }
  return <button className={'speak' + (busy ? ' busy' : '')} onClick={play} aria-label="Play this message aloud"><Play size={14} /></button>
}

export default function Phone({ c, act, onCreated, onNew }: Props) {
  return (
    <section className="phone" aria-label="Farmer's phone">
      <div className="phone-bar"><span>Basavaraj, Mayakonda</span><span className="phone-net">4G</span></div>
      {c ? <Chat c={c} act={act} onNew={onNew} /> : <Listing act={act} onCreated={onCreated} />}
    </section>
  )
}

function Listing({ act, onCreated }: { act: Props['act']; onCreated: Props['onCreated'] }) {
  const rec = useRecorder()
  const [heard, setHeard] = useState<any>(null)
  const [busy, setBusy] = useState(false)

  const stopAndSend = async () => {
    const blob = await rec.stop()
    if (!blob) return
    setBusy(true)
    const r = await act(api.listingVoice(blob, 'Davangere'))
    setBusy(false)
    if (r) setHeard(r)
  }

  const start = async () => {
    if (!heard) return
    setBusy(true)
    const lot = { ...heard.draft_lot, crop: heard.draft_lot.crop || 'maize', quantity_qtl: Number(heard.draft_lot.quantity_qtl) || 0 }
    const r = await act(api.create({ farmer_id: 'F-basavaraj', lot, dues: heard.draft_dues, utterance: heard.transcript }))
    setBusy(false)
    if (r?.case_id) onCreated(r)
  }

  const set = (k: string, v: any) => setHeard({ ...heard, draft_lot: { ...heard.draft_lot, [k]: v }, unconfirmed: heard.unconfirmed.filter((x: string) => x !== k) })
  const flag = (k: string) => heard?.unconfirmed?.includes(k) ? ' unsure' : ''

  return (
    <div className="screen">
      <div className="bubble agent">
        <p lang="kn">ನಮಸ್ಕಾರ. ಯಾವ ಬೆಳೆ, ಎಷ್ಟು, ಯಾವಾಗ ಸಿದ್ಧ, ಯಾರಿಗಾದರೂ ಬಾಕಿ ಇದೆಯೇ ಎಂದು ಹೇಳಿ.</p>
        <p className="en">Hello. Tell me the crop, how much, when it is ready, and whether you owe a trader.</p>
      </div>
      {heard && (
        <>
          <div className="bubble farmer">
            <p lang="kn">{heard.transcript}</p>
            {heard.english && <p className="en">{heard.english}</p>}
          </div>
          <div className="draft">
            <div className="draft-title">Bele heard this. Fix anything wrong.</div>
            <label className={'field' + flag('crop')}>Crop
              <select value={heard.draft_lot.crop || ''} onChange={(e) => set('crop', e.target.value)}>
                {Object.keys(CROP_EN).map((k) => <option key={k} value={k}>{CROP_KN[k]} · {CROP_EN[k]}</option>)}
              </select>
            </label>
            <label className={'field' + flag('quantity_qtl')}>Quintals
              <input inputMode="decimal" value={heard.draft_lot.quantity_qtl ?? ''} onChange={(e) => set('quantity_qtl', e.target.value)} />
            </label>
            {heard.draft_dues && (
              <div className="field dues">Owes {heard.draft_dues.trader_name} <b>₹{Number(heard.draft_dues.principal_rupees).toLocaleString('en-IN')}</b>
                <button className="link" onClick={() => setHeard({ ...heard, draft_dues: null })}>No dues</button>
              </div>
            )}
            {heard.unconfirmed?.length > 0 && <p className="hint">Highlighted fields were not clearly in the voice note. Please check them.</p>}
          </div>
        </>
      )}
      <div className="actions">
        {heard ? (
          <>
            <button className="big yes" disabled={busy || !heard.draft_lot.quantity_qtl} onClick={start}><Check /> <span lang="kn">ಸರಿ, ಮುಂದುವರಿಸಿ</span><small>Correct, go ahead</small></button>
            <button className="ghost" onClick={() => setHeard(null)}>Start over</button>
          </>
        ) : (
          <>
            <button className={'mic' + (rec.on ? ' live' : '')} disabled={busy}
              onClick={rec.on ? stopAndSend : rec.start} aria-label={rec.on ? 'Stop and send voice note' : 'Record a voice note'}>
              {rec.on ? <Stop size={30} /> : <Mic size={30} />}
            </button>
            <div className="mic-label">{busy ? 'Listening to your note…' : rec.on ? 'Tap to send' : 'Tap and speak in Kannada'}</div>
            {rec.error && <p className="hint">{rec.error}</p>}
            <button className="ghost" onClick={() => setHeard(SAMPLE)}>Use the sample farmer instead</button>
          </>
        )}
      </div>
    </div>
  )
}

function Chat({ c, act, onNew }: { c: Case; act: Props['act']; onNew: () => void }) {
  const rec = useRecorder()
  const [heardNote, setHeardNote] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const end = useRef<HTMLDivElement>(null)

  const seen = new Set<string>()
  const lines = c.events.flatMap((e) => {
    if (e.type === 'said') return [{ who: e.actor === 'agent' ? 'agent' : 'farmer', kn: e.data.kn, en: e.data.en, seq: e.seq }]
    if (e.type === 'lot_drafted' && e.data.utterance) return [{ who: 'farmer', kn: e.data.utterance, en: '', seq: e.seq }]
    if (e.type === 'approval' && e.actor === 'farmer' && e.data.utterance) {
      const k = e.data.at + e.data.utterance // one spoken yes can grant two gates; show it once
      if (seen.has(k)) return []
      seen.add(k)
      return [{ who: 'farmer', kn: e.data.utterance, en: '', seq: e.seq }]
    }
    return []
  })

  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [lines.length])

  const reply = async (body: any) => { setBusy(true); await act(api.reply(c.case_id, body)); setBusy(false) }
  const voiceReply = async () => {
    const blob = await rec.stop()
    if (!blob) return
    setBusy(true)
    const r = await act(api.replyVoice(c.case_id, blob))
    setBusy(false)
    if (r?.heard) setHeardNote(r.heard.intent === 'unclear' || r.heard.intent === 'question'
      ? `Heard "${r.heard.transcript}". Not sure what you meant, so nothing was done.`
      : r.note ? `Heard "${r.heard.transcript}". ${r.note[0].toUpperCase() + r.note.slice(1)}.` : null)
  }

  const p = keys.isFarmer(c.case_id) ? c.pending : null
  const mine = keys.isFarmer(c.case_id)
  return (
    <div className="screen">
      <div className="thread">
        {lines.map((l) => (
          <div key={l.seq} className={'bubble ' + l.who}>
            <p lang="kn">{l.kn}</p>
            {l.en && <p className="en">{l.en}</p>}
            {l.who === 'agent' && <Speak text={l.kn} id={c.case_id} />}
          </div>
        ))}
        {!mine && <p className="hint">This lot was listed from another phone. Only that farmer's phone can answer for it; the Cafe sees it read-only.</p>}
        {mine && !p && !c.terminal && c.state !== 'stored' && <div className="working"><span className="dots"><i /><i /><i /></span>Bele is working on it</div>}
        <div ref={end} />
      </div>
      {heardNote && <p className="hint">{heardNote}</p>}
      <div className="actions">
        {p?.kind === 'consent' && (
          <div className="row">
            <button className="big yes" disabled={busy} onClick={() => reply({ intent: 'yes' })}><Check /><span lang="kn">ಹೌದು</span><small>Yes, share it</small></button>
            <button className="big no" disabled={busy} onClick={() => reply({ intent: 'no' })}><span lang="kn">ಬೇಡ</span><small>No</small></button>
          </div>
        )}
        {p?.kind === 'choose' && (
          <div className="choices">
            {p.options.map((o) => (
              <button key={o.n} className={'choice' + (p.recommended === 'sell_now' && o.n === 1 ? ' rec' : '')} disabled={busy}
                onClick={() => reply({ intent: 'choose_option', option: o.n })}>
                <span className="n">{o.n}</span>
                <span className="who">{o.buyer_name}<small>{o.payment_delay_days ? `pays in ${o.payment_delay_days} day${o.payment_delay_days === 1 ? '' : 's'}` : 'pays same day'}{o.below_reserve ? ' · below your minimum' : ''}</small></span>
                <span className="amt">{rsPaise(o.cash_paise)}<small>to you after truck</small></span>
              </button>
            ))}
            {p.store && !p.store.operator_signed && c.approvals.some((a) => a.by === 'farmer' && a.gate === 'store_and_pledge') && (
              <p className="wait-note" lang="kn">ನೀವು ಗೋದಾಮು ಆರಿಸಿದ್ದೀರಿ. ಜನAI ಕೇಂದ್ರದವರು ಸಹಿ ಮಾಡಿದ ತಕ್ಷಣ ಸಾಲ ಬರುತ್ತದೆ.<small>You chose storage. The loan starts as soon as the JanAI Cafe operator co-signs.</small></p>
            )}
            {p.store && (
              <button className="choice store" disabled={busy || c.approvals.some((a) => a.by === 'farmer' && a.gate === 'store_and_pledge')}
                onClick={() => reply({ intent: 'store' })}>
                <span className="n"><Store size={16} /></span>
                <span className="who">Store and take a loan<small>Cafe operator must co-sign</small></span>
                <span className="amt">{rsPaise(p.store.amount_paise)}<small>loan now</small></span>
              </button>
            )}
          </div>
        )}
        {(p?.kind === 'payout' || p?.kind === 'loan_payout') && (
          <button className="big yes" disabled={busy} onClick={() => reply({ intent: 'yes' })}>
            <Check /><span lang="kn">ಹೌದು, ಕಳಿಸಿ</span>
            <small>Yes, send {rsPaise(p.to_farmer_paise ?? p.amount_paise ?? 0)} to my account{p.to_trader_paise ? ` and ${rsPaise(p.to_trader_paise)} to ${c.dues?.trader_name ?? 'the trader'}` : ''}{p.still_owed_paise ? `. ${rsPaise(p.still_owed_paise)} stays owed` : ''}</small>
          </button>
        )}
        {p && (
          <div className="voice-row">
            <button className={'mic small' + (rec.on ? ' live' : '')} disabled={busy} onClick={rec.on ? voiceReply : rec.start} aria-label="Answer by voice">
              {rec.on ? <Stop size={20} /> : <Mic size={20} />}
            </button>
            <span>{rec.on ? 'Tap to send' : 'Or answer by voice'}</span>
          </div>
        )}
        {c.terminal && <button className="ghost" onClick={onNew}>Sell another lot</button>}
      </div>
    </div>
  )
}

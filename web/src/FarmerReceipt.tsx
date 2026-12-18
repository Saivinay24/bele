// The Fair Price Receipt (GET /api/cases/{cid}/receipt): one page he can print. Mandis checked and when, freight,
// the forecast range, quotes collected, why this buyer, the receipt id. While the sealed round is open the server
// sends no price at all, and this page shows none.
import { api, keys, rs, type Case } from './api'
import { cropName } from './i18n'
import { place } from './i18n/places'
import { dayOf, ErrLine, FallbackTag, L, Loading, Pane, PrintIcon, useFT, useLoad } from './FarmerKit'

export default function FarmerReceipt({ c, back }: { c: Case; back: () => void }) {
  const { lang, tr } = useFT()
  const seq = c.events.length ? c.events[c.events.length - 1].seq : -1
  const { data: r, err } = useLoad(() => api.receipt(c.case_id), [c.case_id, seq])
  const notYet = err?.code === 'NOT_YET' || err?.status === 409
  const m = r?.mandis_checked
  const q = r?.quotes_collected
  const open = !!r?.round?.open
  return (
    <Pane title="home_receipt" back={back} foot={r && <button className="big yes print-btn" onClick={() => window.print()}><PrintIcon size={20} /><L k="rc_print" /></button>}>
      {notYet ? <p className="note"><L k="rc_not_yet" /></p> : <ErrLine e={err} />}
      {!r && !err && <Loading />}
      {r && (
        <article className="receipt print-area">
          <header className="rc-head">
            <img src="/bele.svg" alt="" width={28} height={28} />
            <div>
              <b><L k="home_receipt" /></b>
              <div className="muted"><L k="rc_id" v={{ id: r.receipt_id }} /></div>
            </div>
          </header>
          {r.lot && <p className="rc-lot" lang={lang}>{cropName(r.lot.crop, lang)} · {tr('q_short', { n: r.lot.quantity_qtl })} · {place(lang, r.lot.home_mandi)}</p>}
          {open && <p className="note"><L k="rc_open" /></p>}

          {m && (
            <section>
              <h3><L k="rc_mandis" /></h3>
              <p className="muted">{m.age_days === 0 ? <L k="rc_mandis_latest" v={{ date: dayOf(m.week_of, lang) }} /> : <L k="rc_mandis_when" v={{ date: dayOf(m.week_of, lang), days: m.age_days ?? '' }} />}</p>
              <table className="rc-table">
                <thead><tr><th lang={lang}>{tr('rc_col_mandi')}</th><th lang={lang}>{tr('rc_col_price')}</th><th lang={lang}>{tr('rc_col_freight')}</th><th lang={lang}>{tr('rc_col_net')}</th></tr></thead>
                <tbody>
                  {(m.markets ?? []).map((x: any) => (
                    <tr key={x.market}><td>{place(lang, x.market)}<small lang={lang}>{tr('km_short', { km: Math.round(x.distance_km) })}</small></td><td>{rs(x.modal_price_per_qtl)}</td><td>{rs(x.freight_per_qtl)}</td><td>{rs(x.net_at_market_per_qtl)}</td></tr>
                  ))}
                </tbody>
              </table>
              <p className="muted small"><L k="rc_per_qtl" /> <L k="rc_freight_note" /></p>
              {keys.hasStage() && m.source && <p className="muted small" lang="en">{m.source}{m.real ? ' (real data)' : ''}</p>}
            </section>
          )}

          {r.forecast?.ranges?.length > 0 && (
            <section>
              <h3><L k="rc_forecast" /> <span className="tag t-ai">{tr('tag_ai')}</span></h3>
              {r.forecast.ranges.map((f: any) => (
                <div key={f.horizon_days} className="rc-line">
                  <L k="rc_forecast_row" v={{ weeks: f.weeks ?? Math.round(f.horizon_days / 7), low: rs(f.low), high: rs(f.high) }} />
                  {f.held_out_coverage != null && <small className="muted"><L k="rc_forecast_held" v={{ pct: Math.round(f.held_out_coverage * 1000) / 10, n: f.held_out_n ?? 0 }} /></small>}
                </div>
              ))}
            </section>
          )}

          {q && (
            <section>
              <h3><L k="rc_quotes" /></h3>
              <p><L k="rc_quotes_line" v={{ invited: q.invited, bids: q.bids, km: Math.round(q.radius_km) }} /></p>
              {q.messages != null && q.needed_a_call != null && (
                <p className="muted"><L k="rc_quotes_msgs" v={{ messages: q.messages, calls: q.needed_a_call }} /></p>
              )}
              <FallbackTag mode={q.message_mode} />
            </section>
          )}

          {!open && r.ranking?.rows?.length > 0 && (
            <section>
              <h3><L k="rc_ranking" /></h3>
              <ol className="rc-rank">
                {r.ranking.rows.map((x: any) => (
                  <li key={x.rank} className={x.rank === 1 ? 'top' : ''}>
                    <span className="n">{x.rank}</span>
                    <span className="who" lang={lang}>{x.buyer_local ?? x.buyer}<small lang={lang}>{tr('rc_price_q', { p: rs(x.price_per_qtl) })}</small></span>
                    <span className="amt">{rs(x.in_hand_rupees)}<small lang={lang}>{tr('rc_in_hand')}</small></span>
                  </li>
                ))}
              </ol>
            </section>
          )}

          {!open && r.why_this_buyer && (
            <section>
              <h3><L k="rc_why" /></h3>
              <p lang={lang}>{r.why_this_buyer.sentence}</p>
              {keys.hasStage() && <small className="gloss" lang="en">{r.why_this_buyer.sentence_en}</small>}
            </section>
          )}

          {!open && r.own_trader_quote && (
            <section><p><L k="rc_own_quote" v={{ quote: rs(r.own_trader_quote.trader_quote_per_qtl), best: rs(r.own_trader_quote.best_offer_per_qtl), gap: rs(r.own_trader_quote.gap_take_home_per_qtl) }} /></p></section>
          )}

          {!open && r.ranking && !r.ranking.sealed && (
            <section>
              <h3><L k="rc_bargain" /></h3>
              {r.bargaining ? (r.bargaining.asks ?? []).map((a: any) => (
                <p key={a.buyer}><L k="rc_bargain_ask" v={{ buyer: a.buyer_local ?? a.buyer, ask: rs(a.asked_per_qtl), from: rs(a.from_per_qtl) }} /></p>
              )) : <p className="muted"><L k="rc_bargain_none" /></p>}
            </section>
          )}

          {!open && r.standby && (
            <section>
              <h3><L k="rc_standby" /></h3>
              <p><L k="rc_standby_line" v={{ buyer: r.standby.buyer_local ?? r.standby.buyer, price: rs(r.standby.price_per_qtl), until: dayOf(r.standby.valid_until, lang) }} /></p>
            </section>
          )}
        </article>
      )}
    </Pane>
  )
}

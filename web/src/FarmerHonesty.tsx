// The agent's honesty score (GET /api/honesty): how often the forecast range held and how often the recommendation
// was beaten. Every figure with its n and its source file; n = 0 is shown as n = 0, never hidden or blended.
import { api, rs } from './api'
import { ErrLine, L, Loading, Pane, useLoad } from './FarmerKit'

const Src = ({ f }: { f?: string | string[] | null }) => (f ? <small className="src"><L k="source_is" v={{ src: Array.isArray(f) ? f.join(', ') : f }} /></small> : null)
const N = ({ n }: { n: number | null | undefined }) => <span className="n-badge"><L k="n_is" v={{ n: n ?? 0 }} /></span>

export default function FarmerHonesty({ back }: { back: () => void }) {
  const { data: h, err } = useLoad(() => api.honesty())
  const ev = h?.forecast_range_held?.evidence_of_record
  const db = h?.forecast_range_held?.this_database
  const rb = h?.recommendation_beaten
  return (
    <Pane title="home_honesty" back={back}>
      <p className="pane-sub"><L k="hn_sub" /></p>
      <ErrLine e={err} />
      {!h && !err && <Loading />}
      {h && <>
        <section className="card">
          <h3><L k="hn_range" /></h3>
          {ev?.found !== false && (ev?.by_horizon ?? []).map((r: any) => (
            <div key={r.horizon_weeks} className="hn-row">
              <L k="hn_range_row" v={{ weeks: r.horizon_weeks, pct: Math.round(r.held * 1000) / 10, target: Math.round((ev.target ?? 0.8) * 100) }} />
              <N n={r.n} />
            </div>
          ))}
          <Src f={ev?.file} />
          <div className="hn-row sub">
            <b><L k="hn_db" /></b>
            {db?.n ? <span>{Math.round((db.held ?? 0) * 1000) / 10}%</span> : <span className="muted"><L k="hn_none_yet" /></span>}
            <N n={db?.n} />
          </div>
          <Src f={db?.source} />
        </section>
        <section className="card">
          <h3><L k="hn_beaten" /></h3>
          <div className="hn-row sub">
            <b><L k="hn_db" /></b>
            {rb?.this_database?.n ? <L k="hn_db_beaten" v={{ k: rb.this_database.beaten_by_own_trader_quote ?? 0, n: rb.this_database.n }} /> : <span className="muted"><L k="hn_none_yet" /></span>}
            <N n={rb?.this_database?.n} />
          </div>
          <Src f={rb?.this_database?.source} />
          {rb?.replay_of_record && <>
            <div className="hn-row sub"><b><L k="hn_replay" /></b></div>
            {rb.replay_of_record.where && <div className="hn-row"><L k="hn_replay_where" v={{ pct: Math.round((rb.replay_of_record.where.share_weeks_home_beat_the_recommended_market ?? 0) * 1000) / 10 }} /><N n={rb.replay_of_record.where.n} /></div>}
            {rb.replay_of_record.when && rb.replay_of_record.when.storing_8_weeks_vs_sell_now_per_qtl != null && <div className="hn-row"><L k="hn_replay_when" v={{ amt: (rb.replay_of_record.when.storing_8_weeks_vs_sell_now_per_qtl < 0 ? '-' : '') + rs(Math.abs(rb.replay_of_record.when.storing_8_weeks_vs_sell_now_per_qtl)) }} /><N n={rb.replay_of_record.when.n} /></div>}
            <Src f={rb.replay_of_record.file} />
          </>}
          {rb?.harness_of_record && <>
            <div className="hn-row sub">
              <b><L k="hn_harness" /></b>
              {rb.harness_of_record.n ? <span>{rb.harness_of_record.beaten}</span> : <span className="muted"><L k="hn_none_yet" /></span>}
              <N n={rb.harness_of_record.n} />
            </div>
            <Src f={rb.harness_of_record.files} />
          </>}
        </section>
      </>}
    </Pane>
  )
}

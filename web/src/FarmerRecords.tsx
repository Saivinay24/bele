// What each party gains from a sale on Bele (GET /api/gains, public, every figure with its basis and source), and
// his sales statement for a bank (GET /api/passbook/statement: finished sales by season, from his passbook).
import { api, rsPaise } from './api'
import { cropName, type Key } from './i18n'
import { dayOf, ErrLine, L, Loading, Pane, useFT, useLoad } from './FarmerKit'

const PARTY: Record<string, Key> = { farmer: 'party_farmer', trader_or_buyer: 'party_trader_or_buyer', transporter: 'party_transporter', warehouse: 'party_warehouse', bank: 'party_bank', cafe: 'party_cafe', bele: 'party_bele' }
const BASIS: Record<string, Key> = { measured: 'basis_measured', rule: 'basis_rule', assumed: 'basis_assumed', estimate: 'basis_estimate' }

function figure(f: any, unit: string | null): string {
  if (f == null) return '-'
  if (typeof f === 'number') {
    if (unit && /share/.test(unit)) return `${Math.round(f * 1000) / 10}%`
    return `${f.toLocaleString('en-IN')}${unit ? ' ' + unit : ''}`
  }
  if (Array.isArray(f)) return f.join(', ') + (unit ? ' ' + unit : '')
  if (typeof f === 'object') return Object.entries(f).map(([k, v]) => `${k.replace(/_/g, ' ')} ${v}`).join(', ')
  return String(f)
}

export function FarmerGains({ back }: { back: () => void }) {
  const { lang, tr } = useFT()
  const { data: g, err } = useLoad(() => api.gains())
  return (
    <Pane title="home_gains" back={back}>
      <p className="pane-sub"><L k="gn_sub" /></p>
      <ErrLine e={err} />
      {!g && !err && <Loading />}
      {g && Object.entries(g.parties ?? {}).map(([party, rows]) => (
        <section key={party} className="card">
          <h3><L k={PARTY[party] ?? 'party_bele'} /></h3>
          <ul className="gains">
            {(rows as any[]).map((r, i) => (
              <li key={i}>
                <span className="g-fig">{figure(r.figure, r.unit)}</span>
                <span className="g-what" lang="en">{r.what}</span>
                <small className="g-src">{BASIS[r.basis] ? <span className={'tag t-' + r.basis} lang={lang}>{tr(BASIS[r.basis])}</span> : null} {r.source}</small>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </Pane>
  )
}

export function FarmerStatement({ back }: { back: () => void }) {
  const { lang, tr } = useFT()
  const { data: s, err } = useLoad(() => api.statement())
  const seasons: any[] = s?.seasons ?? []
  // the server names a season "2026-27 kharif half"; in his language the two words are from the table
  const seasonName = (x: string) => { const m = /^(\S+) (kharif|rabi) half$/.exec(x || ''); return m ? tr(m[2] === 'kharif' ? 'st_kharif' : 'st_rabi', { y: m[1] }) : x }
  return (
    <Pane title="home_statement" back={back}>
      <p className="pane-sub"><L k="st_sub" /></p>
      <ErrLine e={err} />
      {!s && !err && <Loading />}
      {s && seasons.length === 0 && <p className="muted"><L k="st_none" /></p>}
      {seasons.map((x) => (
        <section key={x.season} className="card st">
          <h3 lang={lang}>{seasonName(x.season)}</h3>
          <p className="muted"><L k="st_sales" v={{ n: x.sales, qty: x.quantity_qtl }} /> · <span lang={lang}>{(x.crops ?? []).map((c: string) => cropName(c, lang)).join(', ')}</span></p>
          <dl className="st-grid">
            <dt><L k="st_sold" /></dt><dd>{rsPaise(x.sold_paise)}</dd>
            <dt><L k="st_in_hand" /></dt><dd>{rsPaise(x.in_hand_paise)}</dd>
            <dt><L k="st_repaid" /></dt><dd>{rsPaise(x.repaid_to_lenders_paise)}</dd>
          </dl>
          <small className="muted">{x.first === x.last ? dayOf(x.first, lang) : `${dayOf(x.first, lang)} · ${dayOf(x.last, lang)}`}</small>
        </section>
      ))}
    </Pane>
  )
}

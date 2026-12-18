// "What Bele did": every step on his lot, in his language, each tagged AI, rule, you or another party
// (GET /api/cases/{cid}/steps). Re-read whenever the lot moves on.
import { api, keys, type Case } from './api'
import type { Key } from './i18n'
import { dayOf, ErrLine, FallbackTag, L, Loading, Pane, useFT, useLoad } from './FarmerKit'

const TAG: Record<string, Key> = { ai: 'tag_ai', rule: 'tag_rule', farmer: 'tag_farmer', party: 'tag_party' }

export default function FarmerSteps({ c, back }: { c: Case; back: () => void }) {
  const { lang, tr } = useFT()
  const seq = c.events.length ? c.events[c.events.length - 1].seq : -1
  const { data, err } = useLoad(() => api.steps(c.case_id), [c.case_id, seq])
  const steps: any[] = data?.steps ?? []
  return (
    <Pane title="home_steps" back={back}>
      <p className="pane-sub"><L k="steps_sub" /></p>
      <p className="tag-key"><span className="tag t-ai">{tr('tag_ai')}</span><L k="tag_ai_note" /></p>
      <FallbackTag />
      <ErrLine e={err} />
      {!data && !err && <Loading />}
      {data && steps.length === 0 && <p className="muted"><L k="steps_none" /></p>}
      <ol className="steps">
        {steps.map((s) => (
          <li key={s.seq} className={'step s-' + s.tag}>
            <span className={'tag t-' + s.tag} lang={lang}>{tr(TAG[s.tag] ?? 'tag_rule')}</span>
            <span className="step-text">
              {/* a lot listed in another language, read on an English screen: the server sends each line's English too */}
              <span lang={lang === 'en' && s.en ? 'en' : (s.lang ?? lang)}>{lang === 'en' && s.en ? s.en : s.text}</span>
              {keys.hasStage() && lang !== 'en' && s.en && <small className="gloss" lang="en">{s.en}</small>}
              <small className="step-at">{dayOf(s.at, lang)} {new Date(s.at).toLocaleTimeString(lang + '-IN', { hour: '2-digit', minute: '2-digit' })}</small>
            </span>
          </li>
        ))}
      </ol>
    </Pane>
  )
}

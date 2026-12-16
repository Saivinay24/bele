import { Component, type ReactNode } from 'react'
import { chosenLang, gloss, t } from './i18n'

/** If a screen fails to draw, the page says so and offers a reload. Without this the whole page goes blank. */
export default class Boundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  componentDidCatch(e: unknown) { console.error('Bele screen failed to draw', e) }
  render() {
    if (!this.state.failed) return this.props.children
    const lang = chosenLang()
    return (
      <div className="crash" role="alert">
        <p lang={lang}>{t(lang, 'crash')}</p>
        <p lang="en">{gloss(lang, 'crash')}</p>
        <button className="big yes" onClick={() => window.location.reload()}><span lang={lang}>{t(lang, 'reload')}</span><small lang="en">{gloss(lang, 'reload')}</small></button>
      </div>
    )
  }
}

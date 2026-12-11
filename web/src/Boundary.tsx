import { Component, type ReactNode } from 'react'

/** If a screen fails to draw, the page says so and offers a reload. Without this the whole page goes blank. */
export default class Boundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  componentDidCatch(e: unknown) { console.error('Bele screen failed to draw', e) }
  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div className="crash" role="alert">
        <p lang="kn">ಏನೋ ತಪ್ಪಾಗಿದೆ. ಮತ್ತೆ ತೆರೆಯಿರಿ. ನಿಮ್ಮ ಮಾರಾಟ ಹಾಗೆಯೇ ಇದೆ.</p>
        <p lang="en">Something went wrong on this screen. Open it again: your sale is saved and resumes where it was.</p>
        <button className="big yes" onClick={() => window.location.reload()}><span lang="kn">ಮತ್ತೆ ತೆರೆಯಿರಿ</span><small lang="en">Reload</small></button>
      </div>
    )
  }
}

import { Component, type ReactNode } from 'react'
import { ErrorState } from './states'

/** What is shown when a page breaks, instead of an empty screen.
 *
 * `resetKey` is the address: going to another page tries again. */
export class ErrorBoundary extends Component<
  { resetKey: string; children: ReactNode },
  { failedAt: string | null }
> {
  state = { failedAt: null as string | null }

  static getDerivedStateFromError() {
    return { failedAt: '' }
  }

  componentDidCatch() {
    this.setState({ failedAt: this.props.resetKey })
  }

  componentDidUpdate() {
    const { failedAt } = this.state
    if (failedAt && failedAt !== this.props.resetKey) {
      this.setState({ failedAt: null })
    }
  }

  render() {
    if (this.state.failedAt === null) return this.props.children
    return (
      <main className="qp-page">
        <div className="qp-inner">
          <ErrorState
            wholePage
            title="This page didn't load"
            description="Something on it is broken. Your saved quests and journal are safe."
            retryLabel="Go to the home page"
            // A full load, so that nothing broken is carried along.
            onRetry={() => window.location.assign('/')}
          />
        </div>
      </main>
    )
  }
}

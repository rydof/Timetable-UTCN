import React from 'react'

// Keeps a crashing plugin from blanking the whole application.
export default class PluginBoundary extends React.Component {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error, info) {
    console.error('Plugin error:', error, info)
  }

  render() {
    if (this.state.failed)
      return (
        <div className="ep-card" role="alert">
          <p>This section could not be displayed.</p>
          <button type="button" className="btn" onClick={() => this.setState({ failed: false })}>
            Try again
          </button>
        </div>
      )
    return this.props.children
  }
}

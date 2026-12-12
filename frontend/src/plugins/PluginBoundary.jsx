import React from 'react'

// Keeps a crashing plugin from blanking the whole application.
export default class PluginBoundary extends React.Component {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (this.state.failed)
      return <p role="alert">This section could not be displayed.</p>
    return this.props.children
  }
}

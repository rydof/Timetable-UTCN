import React, { useCallback, useEffect, useState } from 'react'
import './plugins.css'

export default function PluginManagerPanel() {
  const [plugins, setPlugins] = useState([])
  const [loading, setLoading] = useState(true)
  const [togglingId, setTogglingId] = useState(null)
  const [error, setError] = useState(null)

  const loadPlugins = useCallback(async () => {
    if (typeof fetch !== 'function') {
      setLoading(false)
      return
    }
    try {
      const res = await fetch('/admin/api/plugins')
      if (!res || !res.ok) {
        setError('Unable to load plugins.')
        return
      }
      const data = await res.json()
      if (data && Array.isArray(data.plugins)) {
        setPlugins(data.plugins)
        setError(null)
      }
    } catch {
      setError('Unable to load plugins.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadPlugins()
  }, [loadPlugins])

  const handleToggle = async (plugin) => {
    if (togglingId) return
    setTogglingId(plugin.id)
    setError(null)
    try {
      const res = await fetch(`/admin/api/plugins/${plugin.id}/toggle`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: !plugin.enabled })
      })
      if (!res || !res.ok) {
        setError(`Failed to update ${plugin.name}.`)
        return
      }
      const data = await res.json()
      if (data && data.plugin) {
        setPlugins((prev) =>
          prev.map((p) => (p.id === data.plugin.id ? data.plugin : p))
        )
      }
    } catch {
      setError(`Failed to update ${plugin.name}.`)
    } finally {
      setTogglingId(null)
    }
  }

  return (
    <section className="plugins-section" aria-labelledby="plugins-heading">
      <div className="plugins-section-header">
        <div>
          <h2 id="plugins-heading">Plugins</h2>
          <p>Enable or disable optional features at runtime.</p>
        </div>
      </div>
      {error && (
        <div className="admin-message error" role="alert">
          {error}
        </div>
      )}
      {loading ? (
        <p>Loading plugins…</p>
      ) : plugins.length === 0 ? (
        <p>No plugins installed.</p>
      ) : (
        <div className="plugin-list">
          {plugins.map((plugin) => (
            <article key={plugin.id} className="plugin-card">
              <div className="plugin-card-info">
                <h3>
                  <span>{plugin.name}</span>
                  <span className="plugin-badges">
                    <span className="plugin-badge">v{plugin.version}</span>
                    {plugin.has_backend && (
                      <span className="plugin-badge">Backend</span>
                    )}
                    {plugin.has_frontend && (
                      <span className="plugin-badge">Frontend</span>
                    )}
                  </span>
                </h3>
                {plugin.description && <p>{plugin.description}</p>}
              </div>
              <button
                type="button"
                role="switch"
                className="plugin-switch"
                aria-checked={Boolean(plugin.enabled)}
                aria-label={`Toggle ${plugin.name}`}
                disabled={togglingId === plugin.id}
                onClick={() => handleToggle(plugin)}
              />
            </article>
          ))}
        </div>
      )}
    </section>
  )
}

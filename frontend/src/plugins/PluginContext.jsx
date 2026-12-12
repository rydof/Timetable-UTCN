import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState
} from 'react'
import Icon from '../Icon'
import { getPlugin, getRegisteredPlugins } from './registry'
import './plugins.css'

const PluginContext = createContext({
  plugins: [],
  loaded: false,
  enabledIds: new Set(),
  isEnabled: () => false,
  enabledTabs: [],
  getSlotComponents: () => [],
  refresh: () => {}
})

export class PluginErrorBoundary extends React.Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false }
  }

  static getDerivedStateFromError() {
    return { hasError: true }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="plugin-error-fallback" role="alert">
          Plugin &ldquo;{this.props.pluginId || 'unknown'}&rdquo; failed to render.
        </div>
      )
    }
    return this.props.children
  }
}

export function PluginProvider({ children, initialPlugins }) {
  const hasInitial = Array.isArray(initialPlugins)
  const [plugins, setPlugins] = useState(hasInitial ? initialPlugins : [])
  const [loaded, setLoaded] = useState(hasInitial)

  const refresh = useCallback(async () => {
    if (typeof fetch !== 'function') {
      setLoaded(true)
      return
    }
    try {
      const res = await fetch('/api/plugins')
      if (res && res.ok) {
        const data = await res.json()
        if (data && Array.isArray(data.plugins)) {
          setPlugins(data.plugins)
        }
      }
    } catch {
      // Keep plugins empty on network/mock errors
    } finally {
      setLoaded(true)
    }
  }, [])

  useEffect(() => {
    if (!hasInitial) {
      refresh()
    }
  }, [hasInitial, refresh])

  const value = useMemo(() => {
    const enabledIds = new Set(
      plugins.filter((p) => p && p.enabled).map((p) => p.id)
    )
    const isEnabled = (id) => enabledIds.has(id)

    const registered = getRegisteredPlugins()
    const enabledTabs = []
    for (const def of registered) {
      if (enabledIds.has(def.id) && def.navTab && def.TabComponent) {
        const meta = plugins.find((p) => p.id === def.id)
        enabledTabs.push({ def, meta })
      }
    }

    const getSlotComponents = (slotName) => {
      const items = []
      for (const def of registered) {
        if (enabledIds.has(def.id) && def.slots && def.slots[slotName]) {
          const meta = plugins.find((p) => p.id === def.id)
          items.push({ id: def.id, Component: def.slots[slotName], meta })
        }
      }
      return items
    }

    return {
      plugins,
      loaded,
      enabledIds,
      isEnabled,
      enabledTabs,
      getSlotComponents,
      refresh
    }
  }, [plugins, loaded, refresh])

  return (
    <PluginContext.Provider value={value}>{children}</PluginContext.Provider>
  )
}

export function usePlugins() {
  return useContext(PluginContext)
}

export function PluginNavTabs({ activeTab, onSelectTab }) {
  const { enabledTabs } = usePlugins()
  if (!enabledTabs.length) return null

  return enabledTabs.map(({ def }) => {
    const tabId = def.navTab.id || def.id
    const isActive = activeTab === tabId
    return (
      <button
        key={tabId}
        onClick={() => onSelectTab(tabId)}
        className={'nav-btn ' + (isActive ? 'active' : '')}
        aria-pressed={isActive}
      >
        {def.navTab.icon && <Icon name={def.navTab.icon} size={16} />}{' '}
        {def.navTab.label}
      </button>
    )
  })
}

export function PluginActiveTab({ activeTab, onFallback }) {
  const { loaded, enabledTabs } = usePlugins()
  const isCoreTab = activeTab === 'schedule' || activeTab === 'departures'

  useEffect(() => {
    if (isCoreTab || !loaded) return
    const match = enabledTabs.find(
      ({ def }) => (def.navTab.id || def.id) === activeTab
    )
    if (!match && typeof onFallback === 'function') {
      onFallback('schedule')
    }
  }, [isCoreTab, loaded, enabledTabs, activeTab, onFallback])

  if (isCoreTab) return null

  const match = enabledTabs.find(
    ({ def }) => (def.navTab.id || def.id) === activeTab
  )
  if (!match) return null

  const { def, meta } = match
  const TabComponent = def.TabComponent
  return (
    <PluginErrorBoundary pluginId={def.id}>
      <TabComponent plugin={meta} />
    </PluginErrorBoundary>
  )
}

export function PluginSlot({ name, ...slotProps }) {
  const { getSlotComponents } = usePlugins()
  const items = getSlotComponents(name)
  if (!items.length) return null

  return items.map(({ id, Component, meta }) => (
    <PluginErrorBoundary key={`${name}:${id}`} pluginId={id}>
      <Component plugin={meta} {...slotProps} />
    </PluginErrorBoundary>
  ))
}

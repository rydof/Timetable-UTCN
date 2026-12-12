const registry = new Map()

export function registerPlugin(def) {
  if (!def || typeof def.id !== 'string' || !def.id.trim()) return
  registry.set(def.id, def)
}

export function unregisterPlugin(id) {
  registry.delete(id)
}

export function getRegisteredPlugins() {
  return Array.from(registry.values())
}

export function getPlugin(id) {
  return registry.get(id)
}

const modules = import.meta.glob('./installed/*/index.{js,jsx}', { eager: true })
for (const mod of Object.values(modules)) {
  if (mod && mod.default) {
    registerPlugin(mod.default)
  }
}

// Every ./<name>/plugin.jsx is picked up at build time and becomes a tab.
// Its default export is { id, label, icon, order, Component }.
const modules = import.meta.glob('./*/plugin.jsx', { eager: true })

export const plugins = Object.values(modules)
  .map((module) => module.default)
  .sort((a, b) => (a.order ?? 100) - (b.order ?? 100))

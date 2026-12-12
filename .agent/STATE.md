BASELINE: cad5d20
Branch: feat/plugins (created from main; main untouched at cad5d20)
Commands: run=.venv/bin/python app.py | test=.venv/bin/pytest -q && cd frontend && npm test -- --run | build=cd frontend && npm run build
Map:
- plugins/: Backend plugin manager, API (/api/plugins, /admin/api/plugins/*), installed/example_announcements
- frontend/src/plugins/: Frontend registry, PluginContext, PluginManagerPanel, installed/example_announcements
- tests/test_plugins.py: Backend plugin tests (5 tests)
- frontend/src/__tests__/plugins.test.jsx: Frontend plugin tests (4 tests)
Done: All 6 steps complete. pytest 172 passed; vitest plugins+admin-workspace 8 passed (16 pre-existing Node v26 localStorage failures in redesign/release-regressions); vite build succeeded.
In progress: None
Todo: None
Blocked / questions: None
Decisions: None
Hooks in protected files:
- app.py: added `from plugins import init_plugins; init_plugins(app, get_db_connection, require_admin)` before `__main__`
- Dockerfile: added `COPY plugins/ plugins/`
- frontend/src/App.jsx: wrapped with PluginProvider; added PluginNavTabs, PluginActiveTab, and PluginSlot hooks
- frontend/src/AdminWorkspace.jsx: rendered `<PluginManagerPanel />`
- frontend/vite.config.js: added `/api/plugins` and `/admin/api/plugins` proxy entries

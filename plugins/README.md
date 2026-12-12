# Timetable-UTCN Plugin System

Plugins let you add optional backend endpoints and frontend UI features that can be toggled on or off at runtime from `/admin` without modifying core application code.

## Creating a Plugin

1. **Backend descriptor** (`plugins/installed/<plugin_id>/plugin.py`):
   - Define a `PLUGIN` dict with `id` (lowercase slug), `name`, `description`, `version`, `default_enabled` (`False` by default), and `has_frontend`.
   - Optionally attach a Flask `Blueprint` as `'blueprint'`. Its routes are mounted at `/api/plugins/<plugin_id>/...` and automatically return `404` when the plugin is disabled.

2. **Frontend module** (`frontend/src/plugins/installed/<plugin_id>/index.jsx`):
   - Export a default object with `id` matching the backend `id`.
   - Optionally provide `navTab: { id, label, icon }` + `TabComponent` to add a top-level navigation tab.
   - Optionally provide `slots` (`main-top`, `main-bottom`, `header-actions`, `footer`) to inject components into existing layout slots.

3. **Toggle on/off**:
   - Open `/admin` and use the **Plugins** panel to enable or disable any discovered plugin. State is persisted in SQLite (`plugin_states`).

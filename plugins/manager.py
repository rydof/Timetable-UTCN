import importlib
import importlib.util
import json
import re
import time
from pathlib import Path

from flask import Blueprint, jsonify, request

_PLUGIN_ID_RE = re.compile(r'^[a-z0-9][a-z0-9_-]*$')


class PluginManager:
    """Discovers, persists, and gates backend/frontend plugins."""

    def __init__(self, get_db_connection, plugins_dir=None):
        self._get_db_connection = get_db_connection
        self.plugins_dir = (
            Path(plugins_dir)
            if plugins_dir is not None
            else Path(__file__).parent / 'installed'
        )
        self._plugins = {}
        self._registered_apps = set()

    def _ensure_table(self, conn):
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS plugin_states (
                id TEXT PRIMARY KEY,
                enabled INTEGER NOT NULL,
                settings TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL
            )
            """
        )

    def _load_module(self, name, path):
        spec = importlib.util.spec_from_file_location(name, str(path))
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def discover(self):
        """Scan plugins_dir for valid PLUGIN descriptors."""
        self._plugins = {}
        if not self.plugins_dir.exists():
            return self._plugins

        for entry in sorted(self.plugins_dir.iterdir(), key=lambda p: p.name):
            if entry.name.startswith('_'):
                continue
            plugin_file = None
            mod_name = None
            if entry.is_dir():
                candidate = entry / 'plugin.py'
                if candidate.is_file():
                    plugin_file = candidate
                    mod_name = f'plugins.installed.{entry.name}.plugin'
            elif entry.is_file() and entry.suffix == '.py':
                plugin_file = entry
                mod_name = f'plugins.installed.{entry.stem}'

            if plugin_file is None:
                continue

            module = self._load_module(mod_name, plugin_file)
            if module is None:
                continue
            raw = getattr(module, 'PLUGIN', None)
            if not isinstance(raw, dict):
                continue

            plugin_id = raw.get('id')
            name = raw.get('name')
            if (
                not isinstance(plugin_id, str)
                or not _PLUGIN_ID_RE.match(plugin_id)
                or not isinstance(name, str)
                or not name.strip()
            ):
                continue

            default_settings = raw.get('default_settings')
            if not isinstance(default_settings, dict):
                default_settings = {}

            blueprint = raw.get('blueprint')
            self._plugins[plugin_id] = {
                'id': plugin_id,
                'name': name.strip(),
                'description': str(raw.get('description') or ''),
                'version': str(raw.get('version') or '1.0.0'),
                'default_enabled': bool(raw.get('default_enabled', False)),
                'has_frontend': bool(raw.get('has_frontend', False)),
                'has_backend': blueprint is not None,
                'blueprint': blueprint,
                'default_settings': dict(default_settings),
            }
        return self._plugins

    def _read_row(self, conn, plugin_id):
        self._ensure_table(conn)
        return conn.execute(
            'SELECT id, enabled, settings, updated_at FROM plugin_states WHERE id = ?',
            (plugin_id,),
        ).fetchone()

    def is_enabled(self, plugin_id):
        """Return whether plugin_id is currently enabled."""
        spec = self._plugins.get(plugin_id)
        if spec is None:
            return False
        with self._get_db_connection() as conn:
            row = self._read_row(conn, plugin_id)
        if row is None:
            return spec['default_enabled']
        return bool(row['enabled'])

    def _merge_plugin(self, spec, row):
        settings = dict(spec['default_settings'])
        updated_at = None
        enabled = spec['default_enabled']
        if row is not None:
            enabled = bool(row['enabled'])
            updated_at = row['updated_at']
            try:
                stored = json.loads(row['settings'] or '{}')
                if isinstance(stored, dict):
                    settings.update(stored)
            except (ValueError, TypeError):
                pass
        return {
            'id': spec['id'],
            'name': spec['name'],
            'description': spec['description'],
            'version': spec['version'],
            'enabled': enabled,
            'has_frontend': spec['has_frontend'],
            'has_backend': spec['has_backend'],
            'settings': settings,
            'updated_at': updated_at,
        }

    def get_plugin(self, plugin_id):
        """Return merged metadata and state for a single plugin, or None."""
        spec = self._plugins.get(plugin_id)
        if spec is None:
            return None
        with self._get_db_connection() as conn:
            row = self._read_row(conn, plugin_id)
        return self._merge_plugin(spec, row)

    def list_plugins(self, public=False):
        """Return sorted list of all discovered plugins."""
        with self._get_db_connection() as conn:
            self._ensure_table(conn)
            rows = {
                r['id']: r
                for r in conn.execute(
                    'SELECT id, enabled, settings, updated_at FROM plugin_states'
                ).fetchall()
            }

        result = []
        for plugin_id in sorted(self._plugins):
            merged = self._merge_plugin(self._plugins[plugin_id], rows.get(plugin_id))
            if public:
                result.append(
                    {
                        'id': merged['id'],
                        'name': merged['name'],
                        'description': merged['description'],
                        'version': merged['version'],
                        'enabled': merged['enabled'],
                        'settings': merged['settings'],
                    }
                )
            else:
                result.append(merged)
        return result

    def set_enabled(self, plugin_id, enabled):
        """Persist enabled state for plugin_id and return updated plugin dict."""
        spec = self._plugins.get(plugin_id)
        if spec is None:
            return None
        now = time.time()
        with self._get_db_connection() as conn:
            row = self._read_row(conn, plugin_id)
            settings_json = row['settings'] if row is not None else json.dumps(spec['default_settings'])
            conn.execute(
                """
                INSERT INTO plugin_states (id, enabled, settings, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    enabled = excluded.enabled,
                    updated_at = excluded.updated_at
                """,
                (plugin_id, 1 if enabled else 0, settings_json, now),
            )
            conn.commit()
            updated_row = self._read_row(conn, plugin_id)
        return self._merge_plugin(spec, updated_row)

    def toggle(self, plugin_id, enabled=None):
        """Set enabled to bool if given, otherwise flip the current state."""
        if plugin_id not in self._plugins:
            return None
        target = bool(enabled) if isinstance(enabled, bool) else (not self.is_enabled(plugin_id))
        return self.set_enabled(plugin_id, target)

    def update_settings(self, plugin_id, settings):
        """Persist settings dict for plugin_id and return updated plugin dict."""
        spec = self._plugins.get(plugin_id)
        if spec is None:
            return None
        if not isinstance(settings, dict):
            raise ValueError('settings must be a JSON object')
        now = time.time()
        settings_json = json.dumps(settings)
        with self._get_db_connection() as conn:
            row = self._read_row(conn, plugin_id)
            current_enabled = int(bool(row['enabled'])) if row is not None else int(spec['default_enabled'])
            conn.execute(
                """
                INSERT INTO plugin_states (id, enabled, settings, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    settings = excluded.settings,
                    updated_at = excluded.updated_at
                """,
                (plugin_id, current_enabled, settings_json, now),
            )
            conn.commit()
            updated_row = self._read_row(conn, plugin_id)
        return self._merge_plugin(spec, updated_row)

    def register_app(self, app, require_admin):
        """Register core plugin API routes and gated plugin blueprints on app."""
        app_key = id(app)
        if app_key in self._registered_apps:
            return
        self._registered_apps.add(app_key)

        plugins_bp = Blueprint('plugins_core', __name__)
        manager = self

        @plugins_bp.route('/api/plugins', methods=['GET'])
        def api_list_plugins():
            return jsonify({'plugins': manager.list_plugins(public=True)})

        @plugins_bp.route('/admin/api/plugins', methods=['GET'])
        @require_admin
        def admin_list_plugins():
            return jsonify({'plugins': manager.list_plugins(public=False)})

        @plugins_bp.route('/admin/api/plugins/<plugin_id>/toggle', methods=['POST'])
        @require_admin
        def admin_toggle_plugin(plugin_id):
            body = request.get_json(silent=True)
            enabled = None
            if isinstance(body, dict) and 'enabled' in body:
                if not isinstance(body['enabled'], bool):
                    return jsonify({'error': '"enabled" must be a boolean.'}), 400
                enabled = body['enabled']
            updated = manager.toggle(plugin_id, enabled=enabled)
            if updated is None:
                return jsonify({'error': 'Plugin not found.'}), 404
            return jsonify({'plugin': updated})

        @plugins_bp.route('/admin/api/plugins/<plugin_id>/settings', methods=['PUT'])
        @require_admin
        def admin_update_plugin_settings(plugin_id):
            body = request.get_json(silent=True)
            if not isinstance(body, dict):
                return jsonify({'error': 'Request body must be a JSON object.'}), 400
            try:
                updated = manager.update_settings(plugin_id, body)
            except ValueError as exc:
                return jsonify({'error': str(exc)}), 400
            if updated is None:
                return jsonify({'error': 'Plugin not found.'}), 404
            return jsonify({'plugin': updated})

        app.register_blueprint(plugins_bp)

        for plugin_id, spec in self._plugins.items():
            bp = spec.get('blueprint')
            if bp is None:
                continue

            def _make_guard(pid):
                def _guard():
                    if not manager.is_enabled(pid):
                        return jsonify({'error': 'Plugin is disabled', 'plugin_id': pid}), 404
                    return None
                return _guard

            bp.before_request(_make_guard(plugin_id))
            if bp.url_prefix:
                app.register_blueprint(bp)
            else:
                app.register_blueprint(bp, url_prefix=f'/api/plugins/{plugin_id}')

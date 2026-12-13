"""Backend plugin loader.

Every subpackage of ``plugins`` that defines a Flask ``blueprint`` is mounted
under ``/api/plugins/<package name>``. Plugins never import ``app.py``: the
host passes what they may use as ``services``, available to them as
``current_app.extensions['timetable_services']``. A broken plugin is logged
and skipped so it cannot stop the timetable from starting.

Access is enforced here, not left to each plugin: every plugin route needs
``services['is_admin']()``, and every request that changes data (anything but
GET, HEAD and OPTIONS) also needs ``services['csrf_valid']()`` and must not
come from another site. Without those services nothing is allowed. A plugin
whose routes are meant to be public says so with ``PUBLIC = True`` in its
package. Plugins run inside the application and share its database, so only
install plugins you trust as much as the application itself.
"""
import importlib
import pkgutil

from flask import jsonify, request

SAFE_METHODS = frozenset({'GET', 'HEAD', 'OPTIONS'})


def _guard(app, protected):
    """One check in front of every protected plugin, before the plugin's own."""
    @app.before_request
    def require_admin_for_plugins():
        if not protected.intersection(request.blueprints):
            return None
        services = app.extensions.get('timetable_services', {})
        is_admin = services.get('is_admin')
        if not is_admin or not is_admin():
            return jsonify(error='Sign in as an administrator.', login='/admin'), 401
        if request.method not in SAFE_METHODS:
            csrf_valid = services.get('csrf_valid')
            if request.headers.get('Sec-Fetch-Site') == 'cross-site' or not csrf_valid or not csrf_valid():
                return jsonify(error='Invalid CSRF token. Reload the page.'), 400
        return None


def register_plugins(app, services=None):
    app.extensions['timetable_services'] = dict(services or {})
    loaded, protected = [], set()
    for module in pkgutil.iter_modules(__path__):
        if not module.ispkg:
            continue
        try:
            plugin = importlib.import_module(f'{__name__}.{module.name}')
            app.register_blueprint(plugin.blueprint, url_prefix=f'/api/plugins/{module.name}')
            if not getattr(plugin, 'PUBLIC', False):
                protected.add(plugin.blueprint.name)
            loaded.append(module.name)
        except Exception:
            app.logger.exception('Could not load plugin %s', module.name)
    _guard(app, protected)
    return loaded

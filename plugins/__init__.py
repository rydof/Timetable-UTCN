"""Backend plugin loader.

Every subpackage of ``plugins`` that defines a Flask ``blueprint`` is mounted
under ``/api/plugins/<package name>``. Plugins never import ``app.py``: the
host passes what they may use as ``services``, available to them as
``current_app.extensions['timetable_services']``. A broken plugin is logged
and skipped so it cannot stop the timetable from starting.
"""
import importlib
import pkgutil


def register_plugins(app, services=None):
    app.extensions['timetable_services'] = dict(services or {})
    loaded = []
    for module in pkgutil.iter_modules(__path__):
        if not module.ispkg:
            continue
        try:
            plugin = importlib.import_module(f'{__name__}.{module.name}')
            app.register_blueprint(plugin.blueprint, url_prefix=f'/api/plugins/{module.name}')
            loaded.append(module.name)
        except Exception:
            app.logger.exception('Could not load plugin %s', module.name)
    return loaded

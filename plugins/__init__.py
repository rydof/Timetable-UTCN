from .manager import PluginManager

_manager = None


def init_plugins(app, get_db_connection, require_admin):
    """Initialize and register the global PluginManager on the Flask app."""
    global _manager
    _manager = PluginManager(get_db_connection)
    _manager.discover()
    _manager.register_app(app, require_admin)
    return _manager


def get_plugin_manager():
    """Return the active PluginManager instance, or None if not initialized."""
    return _manager


__all__ = ['PluginManager', 'init_plugins', 'get_plugin_manager']

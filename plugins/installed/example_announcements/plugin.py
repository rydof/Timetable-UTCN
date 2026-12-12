from flask import Blueprint, jsonify

bp = Blueprint('plugin_example_announcements', __name__)


@bp.route('/ping', methods=['GET'])
def ping():
    return jsonify({
        'ok': True,
        'plugin': 'example_announcements',
        'message': 'Announcements plugin is active',
    })


PLUGIN = {
    'id': 'example_announcements',
    'name': 'Campus Announcements',
    'description': 'Example plugin showing a banner slot, navigation tab, and gated API endpoint.',
    'version': '1.0.0',
    'default_enabled': False,
    'has_frontend': True,
    'blueprint': bp,
}

import base64
import pytest
import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return app.app.test_client()


@pytest.fixture
def auth():
    value = base64.b64encode(
        f'{app.ADMIN_USERNAME}:{app.ADMIN_PASSWORD}'.encode()
    ).decode()
    return {'Authorization': f'Basic {value}'}


def test_public_plugins_lists_example_disabled_by_default(client):
    res = client.get('/api/plugins')
    assert res.status_code == 200
    plugins = res.get_json()['plugins']
    example = next((p for p in plugins if p['id'] == 'example_announcements'), None)
    assert example is not None
    assert example['enabled'] is False
    assert example['name'] == 'Campus Announcements'
    assert 'has_backend' not in example


def test_admin_plugin_endpoints_require_auth(client):
    assert client.get('/admin/api/plugins').status_code == 401
    assert client.post('/admin/api/plugins/example_announcements/toggle').status_code == 401
    assert client.put('/admin/api/plugins/example_announcements/settings', json={}).status_code == 401


def test_admin_toggle_requires_csrf_in_browser_session(client):
    client.get('/admin/login')
    with client.session_transaction() as session:
        login_token = session['_admin_csrf']
    res = client.post(
        '/admin/login',
        data={
            'username': app.ADMIN_USERNAME,
            'password': app.ADMIN_PASSWORD,
            'csrf_token': login_token,
        },
    )
    assert res.status_code == 302
    with client.session_transaction() as session:
        token = session['_admin_csrf']

    assert (
        client.post(
            '/admin/api/plugins/example_announcements/toggle',
            json={'enabled': True},
        ).status_code
        == 400
    )
    ok = client.post(
        '/admin/api/plugins/example_announcements/toggle',
        json={'enabled': True},
        headers={'X-CSRF-Token': token},
    )
    assert ok.status_code == 200
    assert ok.get_json()['plugin']['enabled'] is True


def test_plugin_route_gating_and_persistence(client, auth):
    # Disabled by default -> 404
    assert client.get('/api/plugins/example_announcements/ping').status_code == 404

    # Toggle ON
    on_res = client.post(
        '/admin/api/plugins/example_announcements/toggle',
        json={'enabled': True},
        headers=auth,
    )
    assert on_res.status_code == 200
    assert on_res.get_json()['plugin']['enabled'] is True

    # Now accessible
    ping_res = client.get('/api/plugins/example_announcements/ping')
    assert ping_res.status_code == 200
    assert ping_res.get_json()['ok'] is True

    # Persisted in /api/plugins
    pub_res = client.get('/api/plugins')
    example = next(
        p for p in pub_res.get_json()['plugins'] if p['id'] == 'example_announcements'
    )
    assert example['enabled'] is True

    # Toggle OFF
    off_res = client.post(
        '/admin/api/plugins/example_announcements/toggle',
        json={'enabled': False},
        headers=auth,
    )
    assert off_res.status_code == 200
    assert off_res.get_json()['plugin']['enabled'] is False
    assert client.get('/api/plugins/example_announcements/ping').status_code == 404


def test_plugin_settings_and_error_cases(client, auth):
    assert (
        client.post('/admin/api/plugins/does_not_exist/toggle', headers=auth).status_code
        == 404
    )
    assert (
        client.post(
            '/admin/api/plugins/example_announcements/toggle',
            json={'enabled': 'yes'},
            headers=auth,
        ).status_code
        == 400
    )
    assert (
        client.put(
            '/admin/api/plugins/example_announcements/settings',
            json=['not', 'a', 'dict'],
            headers=auth,
        ).status_code
        == 400
    )
    res = client.put(
        '/admin/api/plugins/example_announcements/settings',
        json={'banner_text': 'Welcome'},
        headers=auth,
    )
    assert res.status_code == 200
    assert res.get_json()['plugin']['settings'] == {'banner_text': 'Welcome'}

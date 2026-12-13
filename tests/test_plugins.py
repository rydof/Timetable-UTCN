"""The plugin loader and how app.py exposes its services to plugins."""
import base64
from datetime import date

import pytest
from flask import Flask

import app
from plugins import register_plugins
from tests.exam_fixtures import FIXTURE

AUTH = {'Authorization': 'Basic ' + base64.b64encode(b'test-admin:test-password-only-92!').decode()}
B = '/api/plugins/exam_scheduler'


def test_broken_plugin_is_skipped(monkeypatch):
    import importlib
    real_import = importlib.import_module

    def failing(name, *args):
        if name == 'plugins.exam_scheduler':
            raise ImportError('broken plugin')
        return real_import(name, *args)

    monkeypatch.setattr(importlib, 'import_module', failing)
    host = Flask(__name__)
    assert register_plugins(host) == []
    assert host.test_client().get(B + '/config').status_code == 404


def test_app_requires_admin_for_the_exam_planner():
    client = app.app.test_client()
    assert client.get(B + '/config').status_code == 401
    assert client.get(B + '/config', headers=AUTH).status_code == 200


def test_app_plans_a_session_in_its_own_database(monkeypatch):
    services = app.app.extensions['timetable_services']
    monkeypatch.setitem(services, 'room_availability', FIXTURE.simulated_availability)
    monkeypatch.setitem(services, 'room_inventory', FIXTURE.inventory)
    client = app.app.test_client()
    assert client.post(B + '/sessions', json={}, headers=AUTH).status_code == 400   # no CSRF token
    token = client.get(B + '/session', headers=AUTH).get_json()['csrf_token']
    headers = {**AUTH, 'X-CSRF-Token': token, 'X-Faculty': 'AC'}
    rooms = client.post(B + '/rooms/sync', json={}, headers=headers).get_json()['rooms']
    for email, *_, capacity, faculties in FIXTURE.rooms:
        room = next(r for r in rooms if r['email'] == email)
        client.post(f'{B}/rooms/{room["id"]}', json={'capacity': capacity, 'faculties': list(faculties)},
                    headers=headers)
    sid = client.post(B + '/sessions', json={'date_from': '2027-01-25', 'date_to': '2027-01-29'},
                      headers=headers).get_json()['session']['id']
    files = [{'filename': f, 'content': FIXTURE.read_sample(f)} for f in ('ac-cti2-a.csv', 'ac-cti2-b.csv')]
    assert client.post(f'{B}/sessions/{sid}/import', json={'files': files}, headers=headers).status_code == 200
    response = client.post(f'{B}/sessions/{sid}/run', json={}, headers=headers)
    assert response.status_code == 200
    assert response.get_json()['run']['stats']['scheduled'] == 7


def test_room_inventory_comes_from_the_calendars_table():
    app.init_db()
    app.add_calendar_url('https://outlook.office365.com/owa/calendar/x/calendar.ics', 'UTCN - Sala 9')
    with app.get_db_connection() as conn:
        conn.execute("UPDATE calendars SET email_address = 'room9@campus.utcluj.ro' WHERE name = 'UTCN - Sala 9'")
    [item] = [i for i in app._room_inventory_for_plugins() if i['email'] == 'room9@campus.utcluj.ro']
    assert item['url'].endswith('/calendar.ics') and item['name'] == 'UTCN - Sala 9'


def test_availability_for_plugins_fails_closed(monkeypatch):
    monkeypatch.setattr(app, 'ensure_schedule', lambda start, end: (None, None))
    with pytest.raises(RuntimeError):
        app._availability_for_plugins(date(2027, 1, 25), date(2027, 1, 29))


def test_app_names_its_single_admin_the_platform_administrator():
    # Until per-user login exists, the one admin account may name sessions.
    client = app.app.test_client()
    assert client.get(B + '/config', headers=AUTH).get_json()['can_name_sessions'] is True

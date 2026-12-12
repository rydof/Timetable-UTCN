import base64
import pytest

import app
from plugins.installed.exam_scheduler import availability as avail_mod
from plugins.installed.exam_scheduler.synthetic_data import get_scenario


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


def test_plugin_discovered_and_enabled_by_default(client):
    res = client.get('/api/plugins')
    assert res.status_code == 200
    plugins = res.get_json()['plugins']
    p = next((x for x in plugins if x['id'] == 'exam_scheduler'), None)
    assert p is not None
    assert p['enabled'] is True
    assert p['name'] == 'Planificator Sesiune Examene'


def test_scenarios_and_csv_endpoints(client):
    res = client.get('/api/plugins/exam_scheduler/scenarios')
    assert res.status_code == 200
    scenarios = res.get_json()['scenarios']
    assert [s['id'] for s in scenarios] == [
        'full_session',
        'one_exam_too_large',
        'room_closed',
    ]

    csv_res = client.get('/api/plugins/exam_scheduler/scenarios/full_session/csv')
    assert csv_res.status_code == 200
    assert 'text/csv' in csv_res.content_type
    assert 'EX-01' in csv_res.get_data(as_text=True)

    missing_res = client.get('/api/plugins/exam_scheduler/scenarios/unknown/csv')
    assert missing_res.status_code == 404


def test_validate_endpoint_json_and_csv(client):
    sc = get_scenario('full_session')
    ok_res = client.post('/api/plugins/exam_scheduler/validate', json={
        'exams': sc['exams'],
        'rooms': sc['rooms'],
        'calendar': sc['calendar'],
    })
    assert ok_res.status_code == 200
    assert ok_res.get_json()['valid'] is True

    bad_csv = client.post('/api/plugins/exam_scheduler/validate', json={
        'text': 'disciplină;grupe;profesor;studenți;durată\nAlgoritmi;;Prof. X;0;60',
        'format': 'csv',
        'rooms': sc['rooms'],
        'calendar': sc['calendar'],
    })
    assert bad_csv.status_code == 200
    data = bad_csv.get_json()
    assert data['valid'] is False
    assert len(data['errors']) >= 2


def test_availability_endpoint_chunks_over_7_days_and_fails_closed_on_503(client, monkeypatch):
    calls = []

    def fake_fetcher(from_s, to_s):
        calls.append((from_s, to_s))
        return 503, {'error': 'Schedule unavailable'}

    monkeypatch.setattr(avail_mod, 'default_availability_fetcher', fake_fetcher)

    res = client.get('/api/plugins/exam_scheduler/availability?from=2026-06-15&to=2026-06-24')
    assert res.status_code == 200
    data = res.get_json()
    assert len(calls) == 2
    assert calls[0] == ('2026-06-15', '2026-06-22')
    assert calls[1] == ('2026-06-23', '2026-06-24')
    assert len(data['unverified_intervals']) == 10


def test_solve_endpoint_ok_and_409_invalid_pins(client):
    sc = get_scenario('full_session')
    res = client.post('/api/plugins/exam_scheduler/solve', json={
        'exams': sc['exams'],
        'rooms': sc['rooms'],
        'calendar': sc['calendar'],
    })
    assert res.status_code == 200
    data = res.get_json()
    assert data['status'] == 'ok'
    assert data['stats']['scheduled_count'] == 24
    by_id = {s['exam_id']: s for s in data['scheduled']}
    assert by_id['EX-02']['room_id'] == 'D-204'
    assert by_id['EX-01']['room_id'] == 'D-101'

    # Pin EX-01 in a closed room -> 409 invalid_pins
    rooms_closed = [dict(r, closed=(r['id'] == 'D-101')) for r in sc['rooms']]
    res_409 = client.post('/api/plugins/exam_scheduler/solve', json={
        'exams': sc['exams'],
        'rooms': rooms_closed,
        'calendar': sc['calendar'],
        'pins': [{
            'exam_id': 'EX-01',
            'date': '2026-06-15',
            'start': '09:00',
            'end': '11:00',
            'room_id': 'D-101',
        }],
    })
    assert res_409.status_code == 409
    assert res_409.get_json()['status'] == 'invalid_pins'


def test_solve_endpoint_returns_400_on_invalid_input(client):
    res = client.post('/api/plugins/exam_scheduler/solve', json={'exams': []})
    assert res.status_code == 400
    assert res.get_json()['valid'] is False


def test_plugin_toggle_gates_exam_scheduler_routes(client, auth):
    assert client.get('/api/plugins/exam_scheduler/scenarios').status_code == 200

    off = client.post(
        '/admin/api/plugins/exam_scheduler/toggle',
        json={'enabled': False},
        headers=auth,
    )
    assert off.status_code == 200
    assert client.get('/api/plugins/exam_scheduler/scenarios').status_code == 404
    assert client.post('/api/plugins/exam_scheduler/solve', json={}).status_code == 404

    on = client.post(
        '/admin/api/plugins/exam_scheduler/toggle',
        json={'enabled': True},
        headers=auth,
    )
    assert on.status_code == 200
    assert client.get('/api/plugins/exam_scheduler/scenarios').status_code == 200

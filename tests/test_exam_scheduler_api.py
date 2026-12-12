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
    assert p['name'] == 'Exam Session Scheduler'


def test_scenarios_csv_and_campus_rooms_endpoints(client):
    res = client.get('/api/plugins/exam_scheduler/scenarios')
    assert res.status_code == 200
    scenarios = res.get_json()['scenarios']
    assert [s['id'] for s in scenarios] == [
        'standard_session',
        'missing_capacities',
        'reshuffle_workflow',
    ]

    csv_res = client.get('/api/plugins/exam_scheduler/scenarios/standard_session/csv')
    assert csv_res.status_code == 200
    assert 'text/csv' in csv_res.content_type
    assert 'EX-01' in csv_res.get_data(as_text=True)

    assert client.get('/api/plugins/exam_scheduler/scenarios/unknown/csv').status_code == 404

    rooms_res = client.get('/api/plugins/exam_scheduler/campus-rooms')
    assert rooms_res.status_code == 200
    rooms = rooms_res.get_json()['rooms']
    assert len(rooms) > 40
    buildings = {r['building'] for r in rooms}
    assert len(buildings) >= 4
    assert all(r['capacity'] > 0 and r['capacity_source'] for r in rooms)


def test_rooms_config_persists_faculty_rules_and_custom_rooms(client):
    res0 = client.get('/api/plugins/exam_scheduler/rooms-config')
    assert res0.status_code == 200
    data0 = res0.get_json()
    assert 'AC' in data0['faculties']
    assert len(data0['campus_rooms']) > 40

    put_res = client.put('/api/plugins/exam_scheduler/rooms-config', json={
        'faculties': ['AC', 'ETTI', 'MECH'],
        'rooms': [
            {
                'id': 'CUSTOM-99',
                'building': 'Baritiu',
                'capacity': 55,
                'allowed_faculties': ['MECH'],
                'custom': True,
            }
        ],
    })
    assert put_res.status_code == 200
    assert put_res.get_json()['ok'] is True

    res1 = client.get('/api/plugins/exam_scheduler/rooms-config')
    data1 = res1.get_json()
    assert data1['faculties'] == ['AC', 'ETTI', 'MECH']
    custom = next((r for r in data1['campus_rooms'] if r['id'] == 'CUSTOM-99'), None)
    assert custom is not None
    assert custom['allowed_faculties'] == ['MECH']


def test_validate_endpoint_json_csv_and_missing_capacity_enrichment(client):
    sc = get_scenario('missing_capacities')
    ok_res = client.post('/api/plugins/exam_scheduler/validate', json={
        'exams': sc['exams'],
        'rooms': sc['rooms'],
        'calendar': sc['calendar'],
    })
    assert ok_res.status_code == 200
    ok_data = ok_res.get_json()
    assert ok_data['valid'] is True
    assert len(ok_data['warnings']) >= 1

    bad_csv = client.post('/api/plugins/exam_scheduler/validate', json={
        'text': 'subject,date,groups,professor,students\nAlgorithms,,30211,Prof. X,0',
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


def test_solve_endpoint_rejections_and_409_invalid_pins(client):
    sc = get_scenario('standard_session')
    res = client.post('/api/plugins/exam_scheduler/solve', json={
        'exams': sc['exams'],
        'rooms': sc['rooms'],
        'calendar': sc['calendar'],
    })
    assert res.status_code == 200
    data = res.get_json()
    assert data['status'] == 'ok'
    assert data['stats']['scheduled_count'] == 24

    ex01 = next(s for s in data['scheduled'] if s['exam_id'] == 'EX-01')
    # Reject EX-01's assigned building and hour
    res_rej = client.post('/api/plugins/exam_scheduler/solve', json={
        'exams': sc['exams'],
        'rooms': sc['rooms'],
        'calendar': sc['calendar'],
        'rejections': [
            {'exam_id': 'EX-01', 'building': ex01['building']},
            {'exam_id': 'EX-01', 'start': ex01['start']},
        ],
        'previous_schedule': data['scheduled'],
    })
    assert res_rej.status_code == 200
    ex01_after = next(s for s in res_rej.get_json()['scheduled'] if s['exam_id'] == 'EX-01')
    assert ex01_after['building'] != ex01['building']
    assert ex01_after['start'] != ex01['start']

    # Pin EX-01 in a closed room -> 409 invalid_pins
    closed_id = ex01['room_ids'][0]
    rooms_closed = [dict(r, closed=(r['id'] == closed_id)) for r in sc['rooms']]
    res_409 = client.post('/api/plugins/exam_scheduler/solve', json={
        'exams': sc['exams'],
        'rooms': rooms_closed,
        'calendar': sc['calendar'],
        'pins': [{
            'exam_id': 'EX-01',
            'date': ex01['date'],
            'start': ex01['start'],
            'end': ex01['end'],
            'room_ids': ex01['room_ids'],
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

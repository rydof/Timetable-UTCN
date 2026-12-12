import copy
import pytest

from plugins.installed.exam_scheduler.solver import solve_schedule
from plugins.installed.exam_scheduler.synthetic_data import get_scenario
from plugins.installed.exam_scheduler.validator import validate_payload


def _cal(dates=None, day_start='08:00', day_end='20:00', step=180, **extra):
    cal = {
        'dates': dates or ['2026-06-15', '2026-06-16'],
        'day_start': day_start,
        'day_end': day_end,
        'slot_step_minutes': step,
        'room_reservations': [],
        'professor_unavailability': [],
        'unverified_intervals': [],
    }
    cal.update(extra)
    return cal


def test_fixed_exam_days_and_3h_increments_from_8am():
    rooms = [{'id': 'R1', 'building': 'Baritiu', 'capacity': 60, 'equipment': []}]
    exams = [
        {
            'id': 'E1',
            'subject': 'Algorithms',
            'date': '2026-06-15',
            'groups': ['30211'],
            'professor': 'Prof. A',
            'students': 40,
            'duration_minutes': 180,
            'capacity_multiplier': 1,
            'allow_multi_room': False,
            'max_rooms': 1,
            'required_equipment': [],
        },
        {
            'id': 'E2',
            'subject': 'Databases',
            'date': '2026-06-15',
            'groups': ['30211'],
            'professor': 'Prof. B',
            'students': 40,
            'duration_minutes': 180,
            'capacity_multiplier': 1,
            'allow_multi_room': False,
            'max_rooms': 1,
            'required_equipment': [],
        },
        {
            'id': 'E3',
            'subject': 'Networks',
            'date': '2026-06-16',
            'groups': ['30211'],
            'professor': 'Prof. C',
            'students': 40,
            'duration_minutes': 180,
            'capacity_multiplier': 1,
            'allow_multi_room': False,
            'max_rooms': 1,
            'required_equipment': [],
        },
    ]
    res = solve_schedule(exams, rooms, _cal())
    assert res['status'] == 'ok'
    assert res['optimal'] is True
    assert len(res['scheduled']) == 3

    by_id = {s['exam_id']: s for s in res['scheduled']}
    # Fixed dates respected strictly
    assert by_id['E1']['date'] == '2026-06-15'
    assert by_id['E2']['date'] == '2026-06-15'
    assert by_id['E3']['date'] == '2026-06-16'

    # 3-hour increments starting at 08:00 (08:00-11:00 and 11:00-14:00)
    day1_slots = sorted((by_id['E1']['start'], by_id['E1']['end']) if eid == 'E1' else (by_id['E2']['start'], by_id['E2']['end']) for eid in ('E1', 'E2'))
    assert day1_slots == [('08:00', '11:00'), ('11:00', '14:00')]
    assert (by_id['E3']['start'], by_id['E3']['end']) == ('08:00', '11:00')


def test_multi_room_same_building_and_closest_proximity():
    rooms = [
        # Different building — must never be mixed with Observator rooms
        {'id': 'Bar-101', 'building': 'Baritiu', 'capacity': 50, 'equipment': []},
        # Observator Floor 2 adjacent rooms + Floor 5 distant room
        {'id': 'Obs-202', 'building': 'Observator', 'capacity': 40, 'equipment': []},
        {'id': 'Obs-203', 'building': 'Observator', 'capacity': 40, 'equipment': []},
        {'id': 'Obs-515', 'building': 'Observator', 'capacity': 45, 'equipment': []},
    ]
    # 75 students: cannot fit in any single room, cannot mix Bar-101 + Obs-202,
    # MUST pick Obs-202 + Obs-203 (same floor, adjacent) over Obs-202 + Obs-515 (3 floors apart)!
    exams = [
        {
            'id': 'E-MULTI',
            'subject': 'Operating Systems',
            'date': '2026-06-15',
            'groups': ['30221', '30222'],
            'professor': 'Prof. Moldovan',
            'students': 75,
            'duration_minutes': 180,
            'capacity_multiplier': 1,
            'allow_multi_room': True,
            'max_rooms': 2,
            'required_equipment': [],
        }
    ]
    res = solve_schedule(exams, rooms, _cal(day_start='08:00', day_end='11:00'))
    assert res['status'] == 'ok'
    assert len(res['scheduled']) == 1
    sched = res['scheduled'][0]
    assert sched['building'] == 'Observator'
    assert sorted(sched['room_ids']) == ['Obs-202', 'Obs-203']

    # Verify cross-building split is strictly forbidden when no single building has >= 75 seats
    rooms_cross_only = [
        {'id': 'Bar-101', 'building': 'Baritiu', 'capacity': 50, 'equipment': []},
        {'id': 'Obs-202', 'building': 'Observator', 'capacity': 50, 'equipment': []},
    ]
    res_fail = solve_schedule(exams, rooms_cross_only, _cal(day_start='08:00', day_end='11:00'))
    assert len(res_fail['scheduled']) == 0
    assert len(res_fail['unscheduled']) == 1


def test_spaced_seating_capacity_multiplier_single_and_multi_room():
    rooms = [
        {'id': 'R-60', 'building': 'Baritiu', 'capacity': 60, 'equipment': []},
        {'id': 'R-90', 'building': 'Baritiu', 'capacity': 90, 'equipment': []},
    ]
    # 45 students with 2x spacing (1 free chair between students) requires 90 seats!
    exams = [
        {
            'id': 'E-SPACED',
            'subject': 'Cryptography',
            'date': '2026-06-15',
            'groups': ['30231'],
            'professor': 'Prof. Luca',
            'students': 45,
            'duration_minutes': 180,
            'capacity_multiplier': 2,
            'allow_multi_room': False,
            'max_rooms': 1,
            'required_equipment': [],
        }
    ]
    res = solve_schedule(exams, rooms, _cal(day_start='08:00', day_end='11:00'))
    assert len(res['scheduled']) == 1
    assert res['scheduled'][0]['room_ids'] == ['R-90']
    assert res['scheduled'][0]['required_seats'] == 90

    # With 70 students and 2x spacing (140 seats needed), single room fails, multi-room (60 + 90 = 150 -> 30 + 45 = 75 effective) succeeds!
    exams_big = [dict(exams[0], students=70, allow_multi_room=True, max_rooms=2)]
    res_multi = solve_schedule(exams_big, rooms, _cal(day_start='08:00', day_end='11:00'))
    assert len(res_multi['scheduled']) == 1
    assert sorted(res_multi['scheduled'][0]['room_ids']) == ['R-60', 'R-90']


def test_professor_rejection_of_building_and_hour_moves_exam_on_rerun():
    rooms = [
        {'id': 'Bar-50', 'building': 'Baritiu', 'capacity': 50, 'equipment': []},
        {'id': 'Obs-60', 'building': 'Observator', 'capacity': 60, 'equipment': []},
    ]
    exams = [
        {
            'id': 'E1',
            'subject': 'Software Engineering',
            'date': '2026-06-15',
            'groups': ['30231'],
            'professor': 'Prof. Stan',
            'students': 45,
            'duration_minutes': 180,
            'capacity_multiplier': 1,
            'allow_multi_room': False,
            'max_rooms': 1,
            'required_equipment': [],
        }
    ]
    cal = _cal(dates=['2026-06-15'], day_start='08:00', day_end='17:00')
    first = solve_schedule(exams, rooms, cal)
    assert len(first['scheduled']) == 1
    s0 = first['scheduled'][0]
    assert s0['building'] == 'Baritiu'
    assert s0['start'] == '08:00'

    # Professor rejects assigned building Baritiu AND assigned hour 08:00
    rejections = [
        {'exam_id': 'E1', 'building': 'Baritiu'},
        {'exam_id': 'E1', 'start': '08:00'},
    ]
    second = solve_schedule(
        exams,
        rooms,
        cal,
        rejections=rejections,
        previous_schedule=first['scheduled'],
    )
    assert len(second['scheduled']) == 1
    s1 = second['scheduled'][0]
    assert s1['building'] == 'Observator'
    assert s1['start'] == '11:00'
    assert s1['diff'] == 'both_changed'
    assert s1['previous']['room_ids'] == ['Bar-50']


@pytest.mark.parametrize('order', ['60_first', '75_first'])
def test_tight_60_75_matching_regardless_of_input_order(order):
    rooms = [
        {'id': 'R60', 'building': 'Baritiu', 'capacity': 60, 'equipment': []},
        {'id': 'R80', 'building': 'Baritiu', 'capacity': 80, 'equipment': []},
    ]
    e60 = {
        'id': 'E60', 'subject': 'S60', 'date': '2026-06-15', 'groups': ['G1'],
        'professor': 'P1', 'students': 60, 'duration_minutes': 180,
        'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': [],
    }
    e75 = {
        'id': 'E75', 'subject': 'S75', 'date': '2026-06-15', 'groups': ['G2'],
        'professor': 'P2', 'students': 75, 'duration_minutes': 180,
        'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': [],
    }
    exams = [e60, e75] if order == '60_first' else [e75, e60]

    res = solve_schedule(exams, rooms, _cal(dates=['2026-06-15'], day_start='08:00', day_end='11:00'))
    assert res['status'] == 'ok'
    assert res['optimal'] is True
    by_id = {s['exam_id']: s['room_ids'] for s in res['scheduled']}
    assert by_id['E75'] == ['R80']
    assert by_id['E60'] == ['R60']


def test_pinning_multi_room_and_invalid_pin_on_closed_room():
    rooms = [
        {'id': 'Obs-202', 'building': 'Observator', 'capacity': 40, 'equipment': []},
        {'id': 'Obs-203', 'building': 'Observator', 'capacity': 40, 'equipment': []},
        {'id': 'Obs-204', 'building': 'Observator', 'capacity': 80, 'equipment': []},
    ]
    exams = [
        {
            'id': 'E1', 'subject': 'AI', 'date': '2026-06-15', 'groups': ['30232'],
            'professor': 'Prof. Vancea', 'students': 70, 'duration_minutes': 180,
            'capacity_multiplier': 1, 'allow_multi_room': True, 'max_rooms': 2, 'required_equipment': [],
        }
    ]
    pins = [{
        'exam_id': 'E1',
        'date': '2026-06-15',
        'start': '11:00',
        'end': '14:00',
        'room_ids': ['Obs-202', 'Obs-203'],
    }]
    ok_res = solve_schedule(exams, rooms, _cal(), pins=pins)
    assert ok_res['status'] == 'ok'
    assert ok_res['scheduled'][0]['pinned'] is True
    assert ok_res['scheduled'][0]['room_ids'] == ['Obs-202', 'Obs-203']
    assert ok_res['scheduled'][0]['start'] == '11:00'

    # Now close Obs-203 -> pin becomes invalid (409 status='invalid_pins')
    closed_rooms = [dict(r, closed=(r['id'] == 'Obs-203')) for r in rooms]
    bad_res = solve_schedule(exams, closed_rooms, _cal(), pins=pins)
    assert bad_res['status'] == 'invalid_pins'
    assert bad_res['invalid_pins'][0]['exam_id'] == 'E1'
    assert 'closed' in ' '.join(bad_res['invalid_pins'][0]['reasons']).lower()


def test_all_three_demo_scenarios():
    # Scenario 1: standard_session
    s1 = validate_payload(get_scenario('standard_session'))['normalized']
    r1 = solve_schedule(s1['exams'], s1['rooms'], s1['calendar'])
    assert r1['status'] == 'ok'
    assert r1['stats']['scheduled_count'] == 24
    assert r1['stats']['multi_room_count'] >= 1
    assert r1['stats']['spaced_count'] >= 1

    # Scenario 2: missing_capacities (rooms with capacity=None enriched + 1 oversized exam)
    raw_s2 = get_scenario('missing_capacities')
    assert any(r.get('capacity') is None for r in raw_s2['rooms'])
    v2 = validate_payload(raw_s2)
    assert v2['valid'] is True
    assert len(v2['warnings']) >= 1
    s2 = v2['normalized']
    r2 = solve_schedule(s2['exams'], s2['rooms'], s2['calendar'])
    assert r2['stats']['scheduled_count'] == 23
    assert r2['stats']['unscheduled_count'] == 1

    # Scenario 3: reshuffle_workflow (pin 1 exam, close another exam's room, reject a 3rd exam's hour)
    s3 = validate_payload(get_scenario('reshuffle_workflow'))['normalized']
    init = solve_schedule(s3['exams'], s3['rooms'], s3['calendar'])
    assert init['stats']['scheduled_count'] == 24
    by_id = {x['exam_id']: x for x in init['scheduled']}
    p_ex = by_id['EX-01']
    d_ex = next(x for x in init['scheduled'] if x['exam_id'] != 'EX-01' and set(x['room_ids']).isdisjoint(p_ex['room_ids']))

    rooms_after = [dict(r, closed=(r['id'] == d_ex['room_ids'][0])) for r in s3['rooms']]
    pins = [{
        'exam_id': p_ex['exam_id'],
        'date': p_ex['date'],
        'start': p_ex['start'],
        'end': p_ex['end'],
        'room_ids': p_ex['room_ids'],
    }]
    rerun = solve_schedule(
        s3['exams'],
        rooms_after,
        s3['calendar'],
        pins=pins,
        previous_schedule=init['scheduled'],
    )
    assert rerun['status'] == 'ok'
    by_id2 = {x['exam_id']: x for x in rerun['scheduled']}
    assert by_id2['EX-01']['room_ids'] == p_ex['room_ids']
    assert by_id2['EX-01']['start'] == p_ex['start']
    assert d_ex['room_ids'][0] not in by_id2[d_ex['exam_id']]['room_ids']


def test_faculty_room_access_constraint_and_pin_validation():
    rooms = [
        {'id': 'AC-Only', 'building': 'Baritiu', 'capacity': 80, 'equipment': [], 'allowed_faculties': ['AC']},
        {'id': 'ETTI-Room', 'building': 'Observator', 'capacity': 50, 'equipment': [], 'allowed_faculties': ['ETTI']},
        {'id': 'Shared-Aula', 'building': 'Dorobantilor', 'capacity': 60, 'equipment': [], 'allowed_faculties': []},
    ]
    exams = [
        {
            'id': 'E-ETTI',
            'subject': 'Signal Processing',
            'faculty': 'ETTI',
            'date': '2026-06-15',
            'groups': ['30241'],
            'professor': 'Prof. ETTI',
            'students': 45,
            'duration_minutes': 180,
            'capacity_multiplier': 1,
            'allow_multi_room': False,
            'max_rooms': 1,
            'required_equipment': [],
        }
    ]
    res = solve_schedule(exams, rooms, _cal(dates=['2026-06-15'], day_start='08:00', day_end='11:00'))
    assert res['status'] == 'ok'
    assert res['scheduled'][0]['room_ids'][0] in ('ETTI-Room', 'Shared-Aula')

    # Pinning E-ETTI into AC-Only must fail with 409 invalid_pins
    bad_pin = [{
        'exam_id': 'E-ETTI',
        'date': '2026-06-15',
        'start': '08:00',
        'end': '11:00',
        'room_ids': ['AC-Only'],
    }]
    res_bad = solve_schedule(exams, rooms, _cal(dates=['2026-06-15'], day_start='08:00', day_end='11:00'), pins=bad_pin)
    assert res_bad['status'] == 'invalid_pins'
    assert 'restricted to faculties' in ' '.join(res_bad['invalid_pins'][0]['reasons']).lower()

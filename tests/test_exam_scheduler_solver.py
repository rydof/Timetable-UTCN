import copy
import pytest

from plugins.installed.exam_scheduler.solver import solve_schedule
from plugins.installed.exam_scheduler.synthetic_data import get_scenario


def _simple_cal(dates=None, day_start='08:00', day_end='12:00', step=60, **extra):
    cal = {
        'dates': dates or ['2026-06-15'],
        'day_start': day_start,
        'day_end': day_end,
        'slot_step_minutes': step,
        'room_reservations': [],
        'professor_unavailability': [],
        'unverified_intervals': [],
    }
    cal.update(extra)
    return cal


def test_consecutive_exams_allowed_same_room_prof_group():
    rooms = [{'id': 'R1', 'building': 'B1', 'capacity': 50, 'equipment': []}]
    exams = [
        {'id': 'E1', 'subject': 'S1', 'groups': ['G1'], 'professor': 'P1', 'students': 30, 'duration_minutes': 120, 'required_equipment': []},
        {'id': 'E2', 'subject': 'S2', 'groups': ['G1'], 'professor': 'P1', 'students': 30, 'duration_minutes': 120, 'required_equipment': []},
    ]
    res = solve_schedule(exams, rooms, _simple_cal(day_start='08:00', day_end='12:00'))
    assert res['status'] == 'ok'
    assert res['optimal'] is True
    assert len(res['scheduled']) == 2
    times = sorted((s['start'], s['end']) for s in res['scheduled'])
    assert times == [('08:00', '10:00'), ('10:00', '12:00')]


@pytest.mark.parametrize('order', ['60_first', '75_first'])
def test_tight_60_75_matching_regardless_of_input_order(order):
    rooms = [
        {'id': 'R60', 'building': 'B1', 'capacity': 60, 'equipment': []},
        {'id': 'R80', 'building': 'B1', 'capacity': 80, 'equipment': []},
    ]
    e60 = {'id': 'E60', 'subject': 'S60', 'groups': ['G1'], 'professor': 'P1', 'students': 60, 'duration_minutes': 120, 'required_equipment': []}
    e75 = {'id': 'E75', 'subject': 'S75', 'groups': ['G2'], 'professor': 'P2', 'students': 75, 'duration_minutes': 120, 'required_equipment': []}
    exams = [e60, e75] if order == '60_first' else [e75, e60]

    res = solve_schedule(exams, rooms, _simple_cal(day_start='09:00', day_end='11:00'))
    assert res['status'] == 'ok'
    assert res['optimal'] is True
    assert len(res['scheduled']) == 2
    by_id = {s['exam_id']: s['room_id'] for s in res['scheduled']}
    assert by_id['E75'] == 'R80'
    assert by_id['E60'] == 'R60'


def test_same_day_penalty_calculation_and_spreading():
    rooms = [{'id': 'R1', 'building': 'B1', 'capacity': 50, 'equipment': []}]
    exams = [
        {'id': 'E1', 'subject': 'S1', 'groups': ['G1'], 'professor': 'P1', 'students': 20, 'duration_minutes': 60, 'required_equipment': []},
        {'id': 'E2', 'subject': 'S2', 'groups': ['G1'], 'professor': 'P2', 'students': 20, 'duration_minutes': 60, 'required_equipment': []},
        {'id': 'E3', 'subject': 'S3', 'groups': ['G1'], 'professor': 'P3', 'students': 20, 'duration_minutes': 60, 'required_equipment': []},
    ]
    # 1 day -> 3 exams in 1 day => penalty = 2
    res_1day = solve_schedule(exams, rooms, _simple_cal(dates=['2026-06-15'], day_start='08:00', day_end='12:00'))
    assert len(res_1day['scheduled']) == 3
    assert res_1day['stats']['same_day_penalty'] == 2

    # 3 days -> solver spreads them across 3 days => penalty = 0
    res_3days = solve_schedule(
        exams,
        rooms,
        _simple_cal(dates=['2026-06-15', '2026-06-16', '2026-06-17'], day_start='08:00', day_end='12:00'),
    )
    assert len(res_3days['scheduled']) == 3
    assert res_3days['stats']['same_day_penalty'] == 0


def test_unverified_intervals_and_closed_rooms_excluded():
    rooms = [
        {'id': 'R1', 'building': 'B1', 'capacity': 50, 'equipment': [], 'closed': True},
        {'id': 'R2', 'building': 'B1', 'capacity': 50, 'equipment': []},
    ]
    exams = [
        {'id': 'E1', 'subject': 'S1', 'groups': ['G1'], 'professor': 'P1', 'students': 30, 'duration_minutes': 120, 'required_equipment': []},
    ]
    cal = _simple_cal(
        day_start='08:00',
        day_end='12:00',
        unverified_intervals=[{'room_id': None, 'date': '2026-06-15', 'start': '08:00', 'end': '10:00', 'reason': 'Neverificat'}],
    )
    res = solve_schedule(exams, rooms, cal)
    assert len(res['scheduled']) == 1
    assert res['scheduled'][0]['room_id'] == 'R2'
    assert res['scheduled'][0]['start'] == '10:00'


def test_invalid_pins_returns_409_status_with_romanian_reasons():
    rooms = [
        {'id': 'R1', 'building': 'B1', 'capacity': 30, 'equipment': [], 'closed': True},
        {'id': 'R2', 'building': 'B1', 'capacity': 50, 'equipment': []},
    ]
    exams = [
        {'id': 'E1', 'subject': 'S1', 'groups': ['G1'], 'professor': 'P1', 'students': 40, 'duration_minutes': 120, 'required_equipment': []},
    ]
    pins = [{'exam_id': 'E1', 'date': '2026-06-15', 'start': '08:00', 'end': '10:00', 'room_id': 'R1'}]
    res = solve_schedule(exams, rooms, _simple_cal(), pins=pins)
    assert res['status'] == 'invalid_pins'
    assert len(res['invalid_pins']) == 1
    assert res['invalid_pins'][0]['exam_id'] == 'E1'
    assert len(res['invalid_pins'][0]['reasons']) >= 2  # closed + capacity


def test_demo_scenario_1_full_session():
    sc = get_scenario('full_session')
    res = solve_schedule(sc['exams'], sc['rooms'], sc['calendar'], time_limit_sec=2.0)
    assert res['status'] == 'ok'
    assert res['optimal'] is True
    assert res['stats']['scheduled_count'] == 24
    assert res['stats']['unscheduled_count'] == 0
    by_id = {s['exam_id']: s for s in res['scheduled']}
    assert by_id['EX-02']['room_id'] == 'D-204'  # 75 students -> 80-seat room
    assert by_id['EX-01']['room_id'] == 'D-101'  # 60 students -> 60-seat room


def test_demo_scenario_2_one_exam_too_large():
    sc = get_scenario('one_exam_too_large')
    res = solve_schedule(sc['exams'], sc['rooms'], sc['calendar'], time_limit_sec=2.0)
    assert res['status'] == 'ok'
    assert res['optimal'] is True
    assert res['stats']['scheduled_count'] == 23
    assert res['stats']['unscheduled_count'] == 1
    assert res['unscheduled'][0]['exam_id'] == 'EX-24'
    assert 'capacit' in ' '.join(res['unscheduled'][0]['reasons']).lower()


def test_demo_scenario_3_pin_close_room_and_recalculate_diffs():
    sc = get_scenario('room_closed')
    initial = solve_schedule(sc['exams'], sc['rooms'], sc['calendar'], time_limit_sec=2.0)
    assert initial['status'] == 'ok'
    assert initial['stats']['scheduled_count'] == 24

    by_id = {s['exam_id']: s for s in initial['scheduled']}
    pinned_item = by_id['EX-01']
    displaced_item = by_id['EX-03']

    # Ensure we close the displaced exam's room (and it's different from pinned_item's room)
    rooms2 = copy.deepcopy(sc['rooms'])
    for r in rooms2:
        if r['id'] == displaced_item['room_id']:
            r['closed'] = True

    pins = [{
        'exam_id': pinned_item['exam_id'],
        'date': pinned_item['date'],
        'start': pinned_item['start'],
        'end': pinned_item['end'],
        'room_id': pinned_item['room_id'],
    }]
    recalc = solve_schedule(
        sc['exams'],
        rooms2,
        sc['calendar'],
        pins=pins,
        previous_schedule=initial['scheduled'],
        time_limit_sec=2.0,
    )
    assert recalc['status'] == 'ok'
    by_id2 = {s['exam_id']: s for s in recalc['scheduled']}
    assert by_id2['EX-01']['date'] == pinned_item['date']
    assert by_id2['EX-01']['start'] == pinned_item['start']
    assert by_id2['EX-01']['room_id'] == pinned_item['room_id']
    assert by_id2['EX-01']['diff'] == 'unchanged'
    assert by_id2['EX-03']['room_id'] != displaced_item['room_id']
    assert by_id2['EX-03']['diff'] in ('room_changed', 'both_changed')
    assert by_id2['EX-03']['previous']['room_id'] == displaced_item['room_id']

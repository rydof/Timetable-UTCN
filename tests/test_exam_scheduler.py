"""Exam-session planner: parser, rules (README.md), objective,
reasons, pins, shared register, scenarios (a)-(g) and routes.

``check_plan`` re-checks the hard rules from the raw fixture, independently
of the solver's own candidate filter.
"""
import io
import itertools
import json
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone

import pytest
from flask import Flask

from plugins import register_plugins
from plugins.exam_scheduler import samples, store
from tests.exam_fixtures import FIXTURE
from plugins.exam_scheduler.availability import blocked_slots, source_key
from plugins.exam_scheduler.importer import parse_file, parse_files
from plugins.exam_scheduler.model import Exam, Problem, Room, parse_slot
from plugins.exam_scheduler.planner import exam_units
from plugins.exam_scheduler.solver import compare, solve

DAY = date(2027, 1, 25)
SLOTS = ['08:00-11:00', '11:00-14:00', '14:00-17:00', '17:00-20:00']
TIMETABLE = ('timetable', 'booked in the Timetable (Lecture)', 'the Timetable')


def exam(id, subject=None, professor=None, groups=None, students=20, spacing=0, day=DAY, duration=180):
    return Exam(id, f'k{id}', subject or f'Subject {id}', professor or f'Prof {id}',
                tuple(groups or (f'G{id}',)), students, day, duration, spacing)


def rooms(*capacities):
    return [Room(i + 1, f'R{i + 1}', capacity) for i, capacity in enumerate(capacities)]


def problem(exams, room_list, slots=None, **extra):
    return Problem(exams=exams, rooms=room_list, slots=slots or list(SLOTS), **extra)


def check_plan(p, result):
    """The hard rules (README.md, "Rules"), checked from the fixture."""
    by_id = {e.id: e for e in p.exams}
    room_by_id = {r.id: r for r in p.rooms}
    seen = {}
    for pl in result.placements:
        e, r = by_id[pl.exam_id], room_by_id[pl.room_id]
        assert r.capacity is not None and r.capacity >= e.students * (e.spacing + 1), pl   # rules 4, 6
        assert pl.slot in p.slots, pl
        assert (pl.room_id, e.day, pl.slot) not in p.blocked, pl                    # rule 7
        assert (e.professor_key, e.day, pl.slot) not in p.professor_busy, pl
        fixed = p.locked.get(e.id) or p.pins.get(e.id)
        if fixed:                                                                    # rule 8
            assert fixed[0] in (None, pl.slot) and fixed[1] in (None, pl.room_id), pl
        for other_pl in seen.get((e.day, pl.slot), []):
            other = by_id[other_pl.exam_id]
            assert other_pl.room_id != pl.room_id, (pl, other_pl)                    # rule 1
            assert not set(other.groups) & set(e.groups), (pl, other_pl)             # rule 2
            assert other.professor_key != e.professor_key or other.subject_key == e.subject_key  # rule 3
        seen.setdefault((e.day, pl.slot), []).append(pl)


def placed(result):
    return {p.exam_id: (p.slot, p.room_id) for p in result.placements}


# ── Scenarios ─────────────────────────────────────────────────────────────

def test_a_75_students_get_the_80_seat_room_when_both_share_one_interval():
    p = problem([exam(1, students=60), exam(2, students=75)], rooms(60, 80), slots=['08:00-11:00'])
    result = solve(p)
    assert placed(result) == {1: ('08:00-11:00', 1), 2: ('08:00-11:00', 2)}
    check_plan(p, result)


def test_b_exam_larger_than_every_room_is_unscheduled_with_reason():
    p = problem([exam(1, students=180), exam(2)], rooms(60, 120))
    result = solve(p)
    assert set(placed(result)) == {2}
    [reason] = result.unscheduled
    assert reason['code'] == 'capacity' and '180 seats' in reason['reason'] and 'R2 with 120' in reason['reason']


def test_c_closing_a_room_moves_only_its_exam_and_keeps_the_pin():
    p = problem([exam(1), exam(2), exam(3)], rooms(30, 30, 30), slots=['08:00-11:00'])
    first = solve(p)
    before = placed(first)
    pinned_exam = 1
    moved_exam = next(e for e in (2, 3))
    closed_room = before[moved_exam][1]
    p.pins = {pinned_exam: before[pinned_exam]}
    p.previous = before
    p.rooms = [r for r in p.rooms if r.id != closed_room] + rooms(30, 30, 30, 30)[3:]
    second = solve(p)
    after = placed(second)
    assert after[pinned_exam] == before[pinned_exam]
    assert after[moved_exam][1] != closed_room
    changes = compare(second.placements, before, [1, 2, 3])
    assert set(changes) == {moved_exam}
    check_plan(p, second)


def test_d_occupied_favourite_falls_back_to_another_room():
    p = problem([exam(1)], rooms(30, 30), slots=['08:00-11:00'], favorites={1: {2}})
    assert placed(solve(p)) == {1: ('08:00-11:00', 2)}
    p.blocked = {(2, DAY, '08:00-11:00'): TIMETABLE}
    result = solve(p)
    assert placed(result) == {1: ('08:00-11:00', 1)} and not result.unscheduled


def test_e_one_free_seat_between_students_doubles_the_seats_needed():
    p = problem([exam(1, students=40, spacing=1)], rooms(60, 80))
    result = solve(p)
    assert placed(result)[1][1] == 2
    p = problem([exam(1, students=40, spacing=1)], rooms(60, 70))
    result = solve(p)
    assert not result.placements and '80 seats (40 students, 1 free seat between them)' in result.unscheduled[0]['reason']


def test_f_halves_of_a_series_run_in_parallel_rooms():
    halves = [exam(1, 'Algorithms', 'A. Pop', ('30221',), 30), exam(2, 'Algorithms', 'A. Pop', ('30222',), 30)]
    p = problem(halves, rooms(30, 30), slots=['08:00-11:00'])
    result = solve(p)
    assert len(result.placements) == 2
    check_plan(p, result)
    other = [exam(1, 'Algorithms', 'A. Pop', ('30221',)), exam(2, 'Physics', 'A. Pop', ('30222',))]
    result = solve(problem(other, rooms(30, 30), slots=['08:00-11:00']))
    assert len(result.placements) == 1     # one subject per professor and interval


def test_whole_series_exam_clashes_with_both_halves_but_halves_do_not_clash():
    rows = [{'id': 1, 'series': 'CTI2-A', 'groups': []},
            {'id': 2, 'series': 'CTI2-A', 'groups': ['30221', '30222']},
            {'id': 3, 'series': 'cti2-a', 'groups': ['30223']},
            {'id': 4, 'series': 'CTI2-A', 'groups': []},
            {'id': 5, 'series': 'CTI2-B', 'groups': []}]
    units = exam_units(rows)
    assert units[1] == ('series CTI2-A', '30221', '30222', '30223')
    assert units[2] == ('30221', '30222') and units[5] == ('series CTI2-B',)
    clash = lambda a, b: bool(set(units[a]) & set(units[b]))
    assert clash(1, 2) and clash(1, 3) and clash(1, 4)      # whole series vs halves / another whole
    assert not clash(2, 3) and not clash(1, 5)              # two halves; two different series
    exams = [exam(i, f'S{i}', f'P{i}', units[i], 20) for i in (1, 2, 3, 5)]
    p = problem(exams, rooms(30, 30, 30), slots=['08:00-11:00', '11:00-14:00'])
    result = solve(p)
    check_plan(p, result)
    assert len(result.placements) == 4
    slot = {pl.exam_id: pl.slot for pl in result.placements}
    assert slot[1] != slot[2] and slot[1] != slot[3]


def test_empty_groups_mean_the_whole_series():
    content = ('disciplina,profesor,data,serie,grupe,studenti\n'
               'Algoritmi,A. Pop,2027-01-25,CTI2-A,,78\n'
               'POO,M. Ion,2027-01-26,CTI2-A,30221|30222,52\n')
    rows, errors = parse_file('cti.csv', content, *PERIOD)
    assert not errors
    assert rows[0]['groups'] == [] and rows[0]['series'] == 'CTI2-A'
    assert rows[0]['key'] == 'auto:algoritmi|a. pop|series cti2-a'
    assert rows[1]['groups'] == ['30221', '30222']
    # Without "serie": specialization + year, else the file name.
    rows, _ = parse_file('x.csv', 'disciplina,profesor,data,studenti,specializare,an\nA,B,2027-01-25,10,IS,3\n',
                         *PERIOD)
    assert rows[0]['series'] == 'IS 3' and rows[0]['groups'] == []
    rows, _ = parse_file('ie-an1.csv', 'disciplina,profesor,data,studenti\nA,B,2027-01-25,10\n', *PERIOD)
    assert rows[0]['series'] == 'ie-an1'


def test_g_two_faculties_confirming_the_same_room_cannot_both_succeed(tmp_path):
    path = tmp_path / 'register.db'
    db = samples.sqlite_db(path)
    with db() as conn:
        FIXTURE.seed(conn)
        sessions = []
        for faculty in ('AC', 'IE'):
            sid = store.create_session(conn, faculty, '2027-01-25', '2027-01-29')
            conn.execute("""INSERT INTO exam_exams (session_id, key, subject, professor, groups_json, students,
                            duration, spacing, date, source_file) VALUES (?, ?, ?, ?, '["G"]', 30, 180, 0,
                            '2027-01-25', 'f.csv')""", (sid, f'k-{faculty}', f'Exam {faculty}', f'Prof {faculty}'))
            exam_id = conn.execute('SELECT id FROM exam_exams WHERE session_id = ?', (sid,)).fetchone()['id']
            conn.execute("INSERT INTO exam_assignments VALUES (?, '2027-01-25', '08:00-11:00', 1)", (exam_id,))
            sessions.append(store.get_session(conn, sid))
    results, barrier = {}, threading.Barrier(2)

    def confirm(session):
        conn = sqlite3.connect(str(path), timeout=10, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        barrier.wait()
        results[session['faculty_code']] = store.confirm(conn, session)
        conn.commit()
        conn.close()

    threads = [threading.Thread(target=confirm, args=(s,)) for s in sessions]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    booked = sorted(r['booked'] for r in results.values())
    assert booked == [0, 1]
    loser = next(r for r in results.values() if not r['booked'])
    assert 'was confirmed meanwhile by' in loser['conflicts'][0]['message']


# ── Rules ────────────────────────────────────────────────────────────────

def test_room_group_and_professor_take_one_exam_per_interval():
    exams = [exam(1, groups=('G',)), exam(2, groups=('G',)), exam(3, professor='P'), exam(4, professor='P'),
             exam(5), exam(6)]
    p = problem(exams, rooms(30), slots=['08:00-11:00', '11:00-14:00'])
    result = solve(p)
    check_plan(p, result)
    assert len(result.placements) == 2      # one room, two intervals


def test_timetable_bookings_and_other_faculties_block_rooms_and_professors():
    p = problem([exam(1, professor='Ana Pop')], rooms(30), slots=['08:00-11:00', '11:00-14:00'],
                blocked={(1, DAY, '08:00-11:00'): TIMETABLE},
                professor_busy={('ana pop', DAY, '11:00-14:00'): 'Physics at faculty IE'})
    result = solve(p)
    assert not result.placements
    assert result.unscheduled[0]['code'] in ('rooms_taken', 'professor_elsewhere', 'conflicts')
    p.professor_busy = {}
    assert placed(solve(p)) == {1: ('11:00-14:00', 1)}


def test_duration_must_fit_the_interval_and_rooms_need_a_capacity():
    p = problem([exam(1, duration=150)], rooms(None, 30), slots=['08:00-10:00', '10:00-13:00'])
    assert placed(solve(p)) == {1: ('10:00-13:00', 2)}
    result = solve(problem([exam(1)], rooms(None)))
    assert result.unscheduled[0]['code'] == 'no_capacity'


def test_partial_pins_fix_only_the_interval_or_only_the_room():
    p = problem([exam(1)], rooms(30, 30), pins={1: ('14:00-17:00', None)})
    assert placed(solve(p))[1][0] == '14:00-17:00'
    p.pins = {1: (None, 2)}
    assert placed(solve(p))[1][1] == 2


# ── Objective order ──────────────────────────────────────────────────────

def test_more_exams_beats_stability():
    p = problem([exam(1, students=50), exam(2, students=75)], rooms(60, 80), slots=['08:00-11:00'],
                previous={1: ('08:00-11:00', 2)})
    assert placed(solve(p)) == {1: ('08:00-11:00', 1), 2: ('08:00-11:00', 2)}


def test_favourites_beat_stability_and_stability_beats_best_fit():
    # A favourite ticked after a run moves the exam there on the next run.
    p = problem([exam(1, students=20)], rooms(25, 90, 30), slots=['08:00-11:00'],
                previous={1: ('08:00-11:00', 3)}, favorites={1: {2}})
    assert placed(solve(p)) == {1: ('08:00-11:00', 2)}        # favourite, though it was in 3
    p.favorites = {}
    assert placed(solve(p)) == {1: ('08:00-11:00', 3)}        # stays where it was
    p.previous = {}
    assert placed(solve(p)) == {1: ('08:00-11:00', 1)}        # best fit


def test_an_exam_already_in_a_favourite_room_stays_there():
    p = problem([exam(1, students=20)], rooms(25, 90, 30), slots=['08:00-11:00', '11:00-14:00'],
                previous={1: ('11:00-14:00', 3)}, favorites={1: {2, 3}})
    assert placed(solve(p)) == {1: ('11:00-14:00', 3)}


def test_own_rooms_beat_rooms_other_faculties_share():
    # Room 1 fits best but two other faculties list it too: the exam takes
    # the faculty's own room 2 and leaves the shared hall for them.
    p = problem([exam(1, students=20)], rooms(25, 40), slots=['08:00-11:00'], shared={1: 2})
    assert placed(solve(p)) == {1: ('08:00-11:00', 2)}
    p.shared = {1: 2, 2: 1}                                    # the less shared room wins
    assert placed(solve(p)) == {1: ('08:00-11:00', 2)}
    p.shared = {}
    assert placed(solve(p)) == {1: ('08:00-11:00', 1)}        # best fit again


def test_a_shared_room_in_the_morning_beats_an_own_room_in_the_evening():
    p = problem([exam(1, students=20)], rooms(25, 25), slots=['08:00-11:00', '17:00-20:00'],
                shared={1: 3}, blocked={(2, DAY, '08:00-11:00'): TIMETABLE})
    assert placed(solve(p)) == {1: ('08:00-11:00', 1)}


def test_favourite_shared_room_still_wins():
    p = problem([exam(1, students=20)], rooms(25, 40), slots=['08:00-11:00'], shared={1: 2},
                favorites={1: {1}})
    assert placed(solve(p)) == {1: ('08:00-11:00', 1)}


def test_two_short_parts_of_a_series_share_one_room_one_after_the_other():
    halves = [exam(1, 'Fizica', 'P. Pop', groups=('G1', 'G2'), students=39, spacing=1, duration=90),
              exam(2, 'Fizica', 'P. Pop', groups=('G3', 'G4'), students=39, spacing=1, duration=90)]
    assert len(set(placed(solve(problem(halves, rooms(80, 80)))).values())) == 1   # one interval, one room


def test_two_long_parts_of_a_series_take_consecutive_intervals_in_one_room():
    halves = [exam(1, 'Fizica', 'P. Pop', groups=('G1', 'G2'), students=39, spacing=1),
              exam(2, 'Fizica', 'P. Pop', groups=('G3', 'G4'), students=39, spacing=1)]
    places = placed(solve(problem(halves, rooms(80, 80))))
    assert places[1][1] == places[2][1]                              # the same room
    assert sorted(slot for slot, _ in places.values()) == ['08:00-11:00', '11:00-14:00']


def test_long_parts_stay_together_even_into_the_evening():
    halves = [exam(1, 'Fizica', 'P. Pop', groups=('G1',), students=39),
              exam(2, 'Fizica', 'P. Pop', groups=('G2',), students=39)]
    places = placed(solve(problem(halves, rooms(80, 80), slots=['14:00-17:00', '17:00-20:00'])))
    assert places[1][1] == places[2][1]
    assert {slot for slot, _ in places.values()} == {'14:00-17:00', '17:00-20:00'}


def test_consecutive_means_one_interval_ends_where_the_next_begins():
    halves = [exam(1, 'Fizica', 'P. Pop', groups=('G1',), students=39),
              exam(2, 'Fizica', 'P. Pop', groups=('G2',), students=39)]
    gap = problem(halves, rooms(80, 80), slots=['08:00-11:00', '12:00-15:00'])
    places = placed(solve(gap))                                      # no consecutive pair: earliest wins
    assert {slot for slot, _ in places.values()} == {'08:00-11:00'}


def series_exams(series, days, first_id=1):
    return [Exam(first_id + i, f'k{first_id + i}', f'Subject {i}', f'Prof {first_id + i}', (f'series {series}',),
                 30, DAY + timedelta(days=d), series=series) for i, d in enumerate(days)]


def test_a_series_rotates_through_the_intervals_with_the_evening_half_as_often():
    from plugins.exam_scheduler.solver import hour_cycle
    cycle = hour_cycle(SLOTS)
    assert cycle == SLOTS + SLOTS[:3]                  # 08 11 14 17 08 11 14
    exams = series_exams('CTI2-A', [0, 2, 4, 6, 8, 10, 12])
    slots = [placed(solve(problem(exams, rooms(40))))[e.id][0] for e in exams]
    start = next(i for i in range(7) if [cycle[(i + k) % 7] for k in range(7)] == slots)
    assert start is not None
    assert sorted(slots.count(s) for s in SLOTS) == [1, 2, 2, 2]       # 17:00 once, the others twice
    assert slots == [placed(solve(problem(exams, rooms(40))))[e.id][0] for e in exams]   # same every run


def test_series_start_their_rotation_at_different_hours():
    names = ['CTI2-A', 'CTI2-B', 'IE2', 'ARH1', 'ARH2', 'IS3-A']
    firsts = set()
    for n, name in enumerate(names):
        [only] = series_exams(name, [n], first_id=n + 1)
        firsts.add(placed(solve(problem([only], rooms(40))))[only.id][0])
    assert len(firsts) > 1


def test_a_common_exam_of_several_series_sits_at_once_in_parallel_rooms():
    # IE year 3: Echipamente electrice for every specialisation, one lecturer, one day
    common = [Exam(n, f'k{n}', 'Echipamente electrice', 'A. Botezan', (f'series S{n}',), 25, DAY, series=f'S{n}')
              for n in range(1, 6)]
    places = placed(solve(problem(common, rooms(30, 30, 30, 30, 30, 30))))
    assert len({slot for slot, _ in places.values()}) == 1
    assert len({room for _, room in places.values()}) == 5


def test_split_parts_share_their_series_hour():
    a = Exam(1, 'k1', 'Fizica', 'P', ('G1',), 30, DAY, 90, series='S1')
    b = Exam(2, 'k2', 'Fizica', 'P', ('G2',), 30, DAY, 90, series='S1')
    places = placed(solve(problem([a, b], rooms(80))))
    assert places[1] == places[2]


# ── Reasons and invalid pins ─────────────────────────────────────────────

def test_reason_names_the_group_with_an_exam_in_every_free_interval():
    exams = [exam(1, groups=('30221',), students=30), exam(2, groups=('30221',), students=30)]
    result = solve(problem(exams, rooms(30), slots=['08:00-11:00']))
    assert 'Group 30221 has another exam in every free interval' in result.unscheduled[0]['reason']


def test_unverified_occupancy_is_reported_and_never_used():
    unverified = ('unverified', 'availability unverified (last timetable import failed)', 'unverified availability')
    p = problem([exam(1)], rooms(30), blocked={(1, DAY, s): unverified for s in SLOTS})
    result = solve(p)
    assert result.unscheduled[0]['code'] == 'unverified'


def test_invalid_pin_stops_the_run_and_names_the_reason():
    p = problem([exam(1), exam(2)], rooms(30, 30), pins={1: ('08:00-11:00', 1)},
                blocked={(1, DAY, '08:00-11:00'): TIMETABLE})
    result = solve(p)
    assert result.status == 'pinned_invalid' and not result.placements
    [item] = result.invalid
    assert item['exam_id'] == 1 and item['kind'] == 'pin' and 'Timetable' in item['reasons'][0]


def test_confirmed_exam_is_locked_and_reported_as_confirmed_when_invalid():
    p = problem([exam(1)], rooms(30, 30), locked={1: ('11:00-14:00', 2)})
    assert placed(solve(p)) == {1: ('11:00-14:00', 2)}
    p.rooms = rooms(30)
    result = solve(p)
    assert result.invalid[0]['kind'] == 'confirmed'


def test_fixed_exams_that_clash_are_both_reported():
    p = problem([exam(1, groups=('G',)), exam(2, groups=('G',))], rooms(30, 30),
                pins={1: ('08:00-11:00', 1), 2: ('08:00-11:00', 2)})
    result = solve(p)
    assert {i['exam_id'] for i in result.invalid} == {1, 2}


# ── Availability from the timetable ──────────────────────────────────────

def availability_case(**freshness):
    email = 'r@x'
    url = 'https://outlook.office365.com/owa/calendar/r@x/c.ics'
    info = {'status': 'success', 'last_success': datetime.now(timezone.utc).isoformat(),
            'window': {'from': '2027-01-01', 'to': '2027-12-31'}, **freshness}
    payload = {'calendars': {source_key(url): {'freshness': info}},
               'events': [{'title': 'Lecture', 'start': '2027-01-25T09:00:00', 'end': '2027-01-25T10:00:00',
                           'source': source_key(url)}]}
    inventory = [{'email': 'R@X', 'url': url}]
    return blocked_slots([{'id': 1, 'email': email}], inventory, payload, [DAY], SLOTS)


def test_timetable_booking_blocks_only_the_overlapping_interval():
    blocked = availability_case()
    assert set(blocked) == {(1, DAY, '08:00-11:00')}
    assert blocked[(1, DAY, '08:00-11:00')][0] == 'timetable'


@pytest.mark.parametrize('freshness', [
    {'status': 'failed'},
    {'last_success': (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()},
    {'window': {'from': '2027-02-01', 'to': '2027-12-31'}},
])
def test_unverified_days_block_every_interval(freshness):
    blocked = availability_case(**freshness)
    assert len(blocked) == 4 and {v[0] for v in blocked.values()} == {'unverified'}


def test_room_without_timetable_calendar_is_never_used():
    blocked = blocked_slots([{'id': 1, 'email': 'none@x'}], [], {}, [DAY], SLOTS)
    assert len(blocked) == 4


# ── Import ───────────────────────────────────────────────────────────────

PERIOD = (date(2027, 1, 25), date(2027, 1, 29))


def test_csv_with_semicolons_bom_and_romanian_dates():
    content = ('﻿disciplină;profesor;data;grupe;studenți;spațiere\n'
               'Algoritmi;A. Pop;25.01.2027;30221,30222;54;2\n')
    rows, errors = parse_file('s.csv', content, *PERIOD)
    assert not errors
    assert rows[0]['groups'] == ['30221', '30222'] and rows[0]['date'] == '2027-01-25'
    assert rows[0]['spacing'] == 2 and rows[0]['duration'] == 180


def test_every_error_has_file_and_row_and_the_file_is_rejected_whole():
    content = ('disciplina,profesor,data,grupe,studenti,durata,spatiere\n'
               'Algoritmi,A. Pop,2027-01-25,30221,54,180,1\n'
               'Fizica,B. Pop,2027-03-01,30222,abc,240,3\n')
    rows, errors = parse_file('s.csv', content, *PERIOD)
    assert rows == []
    assert all(e['file'] == 's.csv' and e['row'] == 'row 3' for e in errors)
    messages = ' '.join(e['message'] for e in errors)
    for part in ('outside the session', 'studenti', 'durata', 'spatiere'):
        assert part in messages


def test_missing_columns_and_json_input():
    rows, errors = parse_file('s.csv', 'disciplina,profesor\nA,B\n', *PERIOD)
    assert 'Missing column(s): data, studenti.' in errors[0]['message']
    rows, errors = parse_file('s.json', '[{"disciplina": "A", "profesor": "B", "data": "2027-01-26", '
                              '"grupe": "G1|G2", "studenti": 10}]', *PERIOD)
    assert not errors and rows[0]['groups'] == ['G1', 'G2']


def test_a_series_may_sit_two_exams_on_one_day_in_different_intervals():
    header = 'serie,disciplina,profesor,data,studenti\n'
    content = header + 'S1,Algebra,P,2027-01-25,10\nS1,Fizica,Q,2027-01-25,10\n'
    by_file, errors = parse_files([{'filename': 'a.csv', 'content': content}], *PERIOD)
    assert not errors and len(by_file['a.csv']) == 2
    units = exam_units([dict(r, id=i) for i, r in enumerate(by_file['a.csv'])])
    exams = [exam(i + 1, subject=r['subject'], professor=r['professor'], groups=units[i])
             for i, r in enumerate(by_file['a.csv'])]
    slots = {s for s, _ in placed(solve(problem(exams, rooms(30, 30)))).values()}
    assert len(slots) == 2


def test_the_section_is_read_from_the_zone_and_named_in_the_default_series():
    rows, errors = parse_file('x.csv', 'specializare;CTI\nan;2\nsectie;engleza\n\n'
                                       'disciplina;profesor;data;studenti\nAlgorithms;R. Potolea;25.01.2027;60\n', *PERIOD)
    assert not errors and rows[0]['section'] == 'EN' and rows[0]['series'] == 'CTI 2 EN'
    rows, _ = parse_file('y.csv', 'serie;CTI2-A\nsectie;Română\n\ndisciplina;profesor;data;studenti\n'
                                  'Algoritmi;R. Portase;25.01.2027;78\n', *PERIOD)
    assert rows[0]['section'] == 'RO' and rows[0]['series'] == 'CTI2-A'
    rows, _ = parse_file('z.csv', 'disciplina;profesor;data;studenti\nA;B;25.01.2027;10\n', *PERIOD)
    assert rows[0]['section'] is None
    _, errors = parse_file('w.csv', 'sectie;germana\n\ndisciplina;profesor;data;studenti\nA;B;25.01.2027;10\n', *PERIOD)
    assert '"sectie" is romana (RO) or engleza (EN)' in errors[0]['message']


def test_one_series_name_cannot_belong_to_two_sections():
    ro = 'serie;CTI2-A\nsectie;RO\n\ndisciplina;profesor;data;studenti\nAlgoritmi;R. Portase;25.01.2027;78\n'
    en = 'serie;CTI2-A\nsectie;EN\n\ndisciplina;profesor;data;studenti\nAlgorithms;R. Potolea;26.01.2027;60\n'
    by_file, errors = parse_files([{'filename': 'ro.csv', 'content': ro}, {'filename': 'en.csv', 'content': en}], *PERIOD)
    assert 'ro.csv' in by_file and 'en.csv' not in by_file
    assert 'Series CTI2-A is already in the Romanian section (ro.csv)' in errors[0]['message']


def test_duplicate_code_across_files_is_an_error():
    header = 'cod,disciplina,profesor,data,grupe,studenti\n'
    files = [{'filename': 'a.csv', 'content': header + 'X1,A,P,2027-01-25,G1,10\n'},
             {'filename': 'b.csv', 'content': header + 'X1,B,Q,2027-01-26,G2,10\n'}]
    by_file, errors = parse_files(files, *PERIOD)
    assert 'a.csv' in by_file and 'b.csv' not in by_file
    assert 'Duplicate of an exam in a.csv, row 2' in errors[0]['message']


# ── Routes and the full flow ─────────────────────────────────────────────

@pytest.fixture
def client(tmp_path):
    return make_client(tmp_path)


def make_client(tmp_path, admin=True, csrf=True, availability=FIXTURE.simulated_availability,
                platform_admin=True):
    tmp_path.mkdir(parents=True, exist_ok=True)
    db = samples.sqlite_db(tmp_path / 'routes.db')
    with db() as conn:
        FIXTURE.seed(conn)
    app = Flask(__name__)
    register_plugins(app, services={'is_admin': lambda: admin, 'csrf_valid': lambda: csrf,
                                    'is_platform_admin': lambda: platform_admin,
                                    'csrf_token': lambda: 't', 'db': db, 'demo': True,
                                    'room_inventory': FIXTURE.inventory, 'room_availability': availability,
                                    'samples': FIXTURE})
    return app.test_client()


B = '/api/plugins/exam_scheduler'


def call(client, faculty, path, body=None):
    headers = {'X-Faculty': faculty}
    response = client.post(B + path, json=body, headers=headers) if body is not None else \
        client.get(B + path, headers=headers)
    return response.status_code, response.get_json(silent=True)


def new_session(client, faculty, files):
    status, data = call(client, faculty, '/sessions', {'date_from': '2027-01-25', 'date_to': '2027-01-29'})
    assert status == 200
    sid = data['session']['id']
    payload = [{'filename': f, 'content': FIXTURE.read_sample(f)} for f in files]
    status, data = call(client, faculty, f'/sessions/{sid}/import', {'files': payload})
    assert status == 200, data
    return sid


def test_problem_counts_the_other_faculties_that_list_each_room(tmp_path):
    from plugins.exam_scheduler import store
    from plugins.exam_scheduler.planner import build_problem
    db = samples.sqlite_db(tmp_path / 'shared.db')
    with db() as conn:
        FIXTURE.seed(conn)
        a, b, c = [r['id'] for r in store.rooms(conn)[:3]]
        for room in (a, b, c):
            for faculty in store.rooms(conn, ids=[room])[0]['faculties']:
                store.set_room_faculty(conn, room, faculty, False)
        for faculty, room in (('AC', a), ('AC', b), ('IE', b), ('AC', c), ('IE', c), ('ETTI', c)):
            store.set_room_faculty(conn, room, faculty, True)
        session = {'id': 0, 'faculty_code': 'AC', 'date_from': '2027-01-25', 'date_to': '2027-01-29'}
        p = build_problem(conn, session, FIXTURE.inventory(), {})
    assert a not in p.shared and p.shared[b] == 1 and p.shared[c] == 2


def test_overview_shows_and_filters_the_section(client):
    sid = call(client, 'AC', '/sessions', {'date_from': '2027-01-25', 'date_to': '2027-01-29'})[1]['session']['id']
    files = [{'filename': 'en.csv', 'content': 'serie;CTI2-E\nsectie;engleza\n\ndisciplina;profesor;data;studenti\n'
                                              'Algorithms;R. Potolea;25.01.2027;40\n'},
             {'filename': 'ro.csv', 'content': 'serie;CTI2-A\n\ndisciplina;profesor;data;studenti\n'
                                              'Algoritmi;R. Portase;26.01.2027;40\n'}]
    assert call(client, 'AC', f'/sessions/{sid}/import', {'files': files})[0] == 200
    exams = call(client, 'AC', '/overview')[1]['exams']
    assert {e['series']: e['section'] for e in exams} == {'CTI2-E': 'EN', 'CTI2-A': None}
    assert [e['series'] for e in call(client, 'AC', '/overview?section=EN')[1]['exams']] == ['CTI2-E']
    assert [e['series'] for e in call(client, 'AC', '/overview?section=-')[1]['exams']] == ['CTI2-A']
    rows = read_csv(client.get(B + '/overview.csv?section=EN'))
    assert rows[0][2] == 'sectie' and rows[1][2] == 'EN'
    rows = read_csv(client.get(f'{B}/sessions/{sid}/export.csv?faculty=AC'))
    assert 'sectie' in rows[0]


def test_routes_require_admin_csrf_and_the_right_faculty(tmp_path, client):
    assert make_client(tmp_path / 'a', admin=False).get(B + '/config').status_code == 401
    assert make_client(tmp_path / 'b', csrf=False).post(B + '/sessions', json={}).status_code == 400
    sid = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    assert call(client, 'IE', f'/sessions/{sid}')[0] == 403


def test_full_flow_two_faculties_share_rooms_without_conflicts(client):
    ac = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv', 'ac-is3.csv'])
    status, data = call(client, 'AC', f'/sessions/{ac}/run', {})
    assert status == 200 and data['run']['stats']['scheduled'] == 12
    [too_big] = data['run']['unscheduled']
    assert too_big['subject'] == 'Electronica digitala' and too_big['reason'].startswith('Needs 140 seats')
    status, data = call(client, 'AC', f'/sessions/{ac}/confirm', {})
    assert data['booked'] == 12 and not data['conflicts']

    ie = new_session(client, 'IE', ['ie-an1.csv'])
    status, data = call(client, 'IE', f'/sessions/{ie}/run', {})
    assert data['run']['stats']['scheduled'] == 4
    ac_rooms = {(e['date'], e['confirmed']['slot'], e['confirmed']['room_id'])
                for e in call(client, 'AC', f'/sessions/{ac}')[1]['exams'] if e['confirmed']}
    ie_rooms = {(e['date'], e['assignment']['slot'], e['assignment']['room_id'])
                for e in data['detail']['exams']}
    assert not ac_rooms & ie_rooms
    # D. Muresan examines at AC and IE on the same day: never in the same interval.
    ac_detail = call(client, 'AC', f'/sessions/{ac}')[1]
    ac_slot = next(e['confirmed']['slot'] for e in ac_detail['exams'] if e['professor'] == 'D. Muresan')
    ie_slot = next(e['assignment']['slot'] for e in data['detail']['exams'] if e['professor'] == 'D. Muresan')
    assert ac_slot != ie_slot
    status, data = call(client, 'IE', f'/sessions/{ie}/confirm', {})
    assert data['booked'] == 4 and not data['conflicts']


def test_confirmed_exams_stay_until_retracted(client):
    ac = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    call(client, 'AC', f'/sessions/{ac}/run', {})
    call(client, 'AC', f'/sessions/{ac}/confirm', {})
    before = {e['id']: e['confirmed'] for e in call(client, 'AC', f'/sessions/{ac}')[1]['exams']}
    status, data = call(client, 'AC', f'/sessions/{ac}/run', {})
    after = {e['id']: e['assignment'] for e in data['detail']['exams']}
    for exam_id, booking in before.items():
        if booking:
            assert (after[exam_id]['slot'], after[exam_id]['room_id']) == (booking['slot'], booking['room_id'])
    status, data = call(client, 'AC', f'/sessions/{ac}/retract', {})
    assert data['retracted'] == sum(1 for b in before.values() if b)


def test_reimport_keeps_pins_and_asks_before_removing_pinned_exams(client):
    ac = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    exams = call(client, 'AC', f'/sessions/{ac}')[1]['exams']
    alg = next(e for e in exams if e['subject'] == 'Algoritmi')
    bd = next(e for e in exams if e['subject'] == 'Baze de date')
    call(client, 'AC', f'/sessions/{ac}/exams/{alg["id"]}/pin', {'slot': '11:00-14:00', 'room_id': None})
    call(client, 'AC', f'/sessions/{ac}/exams/{bd["id"]}/pin', {'slot': '08:00-11:00', 'room_id': None})
    content = FIXTURE.read_sample('ac-cti2-a.csv')
    shorter = '\n'.join(line for line in content.splitlines() if not line.startswith('Baze de date'))
    files = [{'filename': 'ac-cti2-a.csv', 'content': shorter}]
    status, data = call(client, 'AC', f'/sessions/{ac}/import', {'files': files})
    assert status == 409 and data['removed'][0]['subject'] == 'Baze de date'
    status, data = call(client, 'AC', f'/sessions/{ac}/import', {'files': files, 'confirm_removals': True})
    assert status == 200 and data['removed'] == 1
    kept = next(e for e in data['detail']['exams'] if e['subject'] == 'Algoritmi')
    assert kept['pin'] == {'slot': '11:00-14:00', 'room_id': None}


def test_run_fails_closed_when_occupancy_is_unknown(tmp_path):
    def unknown(start, end):
        raise RuntimeError('import running')
    client = make_client(tmp_path, availability=unknown)
    ac = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    assert call(client, 'AC', f'/sessions/{ac}/run', {})[0] == 503


def read_csv(response):
    """The rows of an exported file, checked the way Excel reads it."""
    import csv as csv_module
    raw = response.get_data()
    assert raw.startswith(b'\xef\xbb\xbf')                       # UTF-8 BOM: diacritics intact
    assert response.headers['Content-Type'].startswith('text/csv')
    text = raw.decode('utf-8-sig')
    rows = list(csv_module.reader(io.StringIO(text), delimiter=';'))
    assert len({len(r) for r in rows}) == 1                        # every row has every column
    return rows


def test_export_and_template(client):
    ac = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    call(client, 'AC', f'/sessions/{ac}/run', {})
    rows = read_csv(client.get(f'{B}/sessions/{ac}/export.csv?faculty=AC'))
    header, body = rows[0], rows[1:]
    assert header[:3] == ['data', 'interval', 'sala']
    col = {name: i for i, name in enumerate(header)}
    by_subject = {r[col['disciplina']]: r for r in body}
    big = by_subject['Electronica digitala']
    assert big[col['status']] == 'neplanificat' and big[col['motiv']].startswith('Needs 140 seats')
    groups = {r[col['grupe']] for r in body}
    assert '30221, 30222' in groups and 'toata seria' in groups
    rooms_in_csv = {r[col['sala']] for r in body} - {''}
    assert rooms_in_csv and all(' - ' not in r and 'UTCN' not in r for r in rooms_in_csv)
    assert rooms_in_csv <= {'Sala 40', 'Sala BT 503', 'Sala P03', 'Sala P04', 'Aula A1', 'Sala 11'}
    template = client.get(B + '/template.csv')
    assert template.get_data().startswith(b'\xef\xbb\xbfserie;')
    parsed, errors = parse_file('t.csv', template.get_data(as_text=True), *PERIOD)
    assert not errors and len(parsed) == 4 and parsed[0]["groups"] == []
    assert parsed[1]['groups'] == ['30221', '30222']


def test_session_export_says_not_planned_yet_and_is_safe_in_excel(client, tmp_path):
    ac = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    # Text Excel would run as a formula is written as plain text.
    db = samples.sqlite_db(tmp_path / 'routes.db')
    with db() as conn:
        conn.execute("UPDATE exam_exams SET professor = '=HYPERLINK(\"x\")', subject = 'Analiză; matematică' "
                     "WHERE session_id = ? AND subject = 'Algoritmi'", (ac,))
    rows = read_csv(client.get(f'{B}/sessions/{ac}/export.csv?faculty=AC'))
    col = {name: i for i, name in enumerate(rows[0])}
    assert {r[col['status']] for r in rows[1:]} == {'neplanificat încă'}      # never run: not "unscheduled"
    odd = next(r for r in rows[1:] if r[col['disciplina']] == 'Analiză; matematică')
    assert odd[col['profesor']] == "'=HYPERLINK(\"x\")"
    over = read_csv(client.get(B + '/overview.csv'))
    assert any(r[over[0].index('profesor')] == "'=HYPERLINK(\"x\")" for r in over[1:])


def test_room_capacity_and_faculty_lists_are_saved(client):
    rooms_list = call(client, 'AC', '/rooms')[1]['rooms']
    room = next(r for r in rooms_list if r['capacity'] is None)
    status, data = call(client, 'AC', f'/rooms/{room["id"]}', {'capacity': 33, 'faculties': ['AC', 'IE']})
    assert status == 200 and data['room']['capacity'] == 33 and data['room']['faculties'] == ['AC', 'IE']
    assert call(client, 'AC', f'/rooms/{room["id"]}', {'capacity': -1})[0] == 400


def test_blocked_room_is_never_used_and_named_in_the_reasons(client):
    ac = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    detail = call(client, 'AC', f'/sessions/{ac}/run', {})[1]['detail']
    exams = {e['subject']: e for e in detail['exams']}
    a1 = next(r for r in detail['rooms'] if r['label'] == 'A1')
    status, data = call(client, 'AC', f'/rooms/{a1["id"]}', {'blocked': True})
    assert status == 200 and data['room']['blocked'] is True
    assert call(client, 'AC', f'/rooms/{a1["id"]}', {'blocked': 'yes'})[0] == 400
    detail = call(client, 'AC', f'/sessions/{ac}/run', {})[1]['detail']
    assert all((e['assignment'] or {}).get('room_id') != a1['id'] for e in detail['exams'])
    # Fixing an exam in the blocked room stops the run with the block as the reason.
    call(client, 'AC', f'/sessions/{ac}/exams/{exams["Algoritmi"]["id"]}/pin', {'room_id': a1['id']})
    status, data = call(client, 'AC', f'/sessions/{ac}/run', {})
    assert status == 409 and 'blocked on the Rooms screen' in str(data)
    call(client, 'AC', f'/rooms/{a1["id"]}', {'blocked': False})
    assert call(client, 'AC', f'/sessions/{ac}/run', {})[0] == 200


def test_spacing_counts_empty_seats_between_students():
    assert [exam(1, students=30, spacing=s).seats for s in (0, 1, 2)] == [30, 60, 90]
    rows, errors = parse_file('s.csv', 'disciplina,profesor,data,studenti,spatiere\nA,B,2027-01-25,10,0\n', *PERIOD)
    assert not errors and rows[0]['spacing'] == 0
    rows, _ = parse_file('s.csv', 'disciplina,profesor,data,studenti\nA,B,2027-01-25,10\n', *PERIOD)
    assert rows[0]['spacing'] == 0          # default: side by side


def test_blocked_or_too_small_room_can_be_a_favourite_but_is_never_used(client):
    ac = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    detail = call(client, 'AC', f'/sessions/{ac}')[1]
    alg = next(e for e in detail['exams'] if e['subject'] == 'Algoritmi')      # 78 students
    p04 = next(r for r in detail['rooms'] if r['label'] == 'P04')          # 30 seats
    p03 = next(r for r in detail['rooms'] if r['label'] == 'P03')
    call(client, 'AC', f'/rooms/{p03["id"]}', {'blocked': True})
    for room in (p04, p03):
        status, data = call(client, 'AC', f'/sessions/{ac}/exams/{alg["id"]}/favorite', {'room_id': room['id']})
        assert status == 200
    assert next(e for e in data['exams'] if e['id'] == alg['id'])['favorites'] == sorted([p04['id'], p03['id']])
    data = call(client, 'AC', f'/sessions/{ac}/run', {})[1]
    placed = next(e for e in data['detail']['exams'] if e['id'] == alg['id'])['assignment']
    assert placed and placed['room_id'] not in (p04['id'], p03['id'])


def test_deleting_a_session_releases_its_bookings(client):
    ac = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    scheduled = call(client, 'AC', f'/sessions/{ac}/run', {})[1]['run']['stats']['scheduled']
    call(client, 'AC', f'/sessions/{ac}/confirm', {})
    assert call(client, 'AC', '/sessions')[1]['sessions'][0]['confirmed'] == scheduled
    assert call(client, 'IE', f'/sessions/{ac}/delete', {})[0] == 403
    status, data = call(client, 'AC', f'/sessions/{ac}/delete', {})
    assert status == 200 and data['sessions'] == []
    assert call(client, 'AC', f'/sessions/{ac}')[0] == 404
    # Its rooms are free again for another session.
    again = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    assert call(client, 'AC', f'/sessions/{again}/run', {})[1]['run']['stats']['scheduled'] == scheduled


def test_a_new_database_lists_every_utcn_faculty(client):
    codes = [f['code'] for f in call(client, 'AC', '/config')[1]['faculties']]
    assert codes == sorted(['AC', 'ARMM', 'FAU', 'CONS', 'ETTI', 'IE', 'IIRMP', 'IMM', 'INST',
                            'ING', 'LIT', 'STI'])


def test_an_older_database_gains_the_missing_faculties_once(tmp_path):
    from plugins.exam_scheduler import store
    db = samples.sqlite_db(tmp_path / 'old.db')
    with db() as conn:
        store.ensure_schema(conn)
        conn.execute("DELETE FROM exam_faculties WHERE code NOT IN ('AC', 'ETTI', 'IE')")
        conn.execute("UPDATE exam_faculties SET name = 'Calculatoare' WHERE code = 'AC'")
        conn.execute("UPDATE exam_settings SET value = '3' WHERE key = 'schema_version'")
    with db() as conn:
        store.ensure_schema(conn)
        faculties = {f['code']: f['name'] for f in store.faculties(conn)}
        assert len(faculties) == 12 and faculties['AC'] == 'Calculatoare'   # renames are kept
        conn.execute("DELETE FROM exam_faculties WHERE code = 'LIT'")
    with db() as conn:
        store.ensure_schema(conn)
        assert 'LIT' not in {f['code'] for f in store.faculties(conn)}    # a deleted one stays deleted


def test_architecture_code_au_becomes_fau_with_its_rooms_sessions_and_bookings(tmp_path):
    db = samples.sqlite_db(tmp_path / 'au.db')
    with db() as conn:
        samples.SCENARIOS.seed(conn)
        conn.execute("UPDATE exam_faculties SET code = 'AU' WHERE code = 'FAU'")
        conn.execute("UPDATE exam_faculty_rooms SET faculty_code = 'AU' WHERE faculty_code = 'FAU'")
        conn.execute("INSERT INTO exam_sessions (faculty_code, date_from, date_to, created_at) VALUES ('AU', '2027-01-25', '2027-02-14', 'x')")
        conn.execute("INSERT INTO exam_favorites VALUES ('AU', 'a', 'b', 1)")
        conn.execute("UPDATE exam_settings SET value = '5' WHERE key = 'schema_version'")
    with db() as conn:
        store.ensure_schema(conn)
        assert 'AU' not in {f['code'] for f in store.faculties(conn)}
        assert {f['code']: f['name'] for f in store.faculties(conn)}['FAU'] == 'Architecture and Urban Planning'
        for table in ('exam_faculty_rooms', 'exam_sessions', 'exam_favorites'):
            codes = {r[0] for r in conn.execute(f'SELECT faculty_code FROM {table}')}
            assert 'AU' not in codes and 'FAU' in codes, table


def test_a_faculty_can_be_deleted_only_without_sessions(client):
    status, data = call(client, 'AC', '/faculties', {'code': 'ARH', 'name': 'Architecture'})
    assert status == 200
    room = call(client, 'AC', '/rooms')[1]['rooms'][0]
    call(client, 'AC', f'/rooms/{room["id"]}', {'faculties': room['faculties'] + ['ARH']})
    sid = call(client, 'ARH', '/sessions', {'date_from': '2027-01-25', 'date_to': '2027-01-29'})[1]['session']['id']
    files = [{'filename': 'arh.csv', 'content': 'disciplina;profesor;data;studenti\nIstoria arhitecturii;M. Pop;25.01.2027;40\n'}]
    assert call(client, 'ARH', f'/sessions/{sid}/import', {'files': files})[0] == 200
    status, data = call(client, 'AC', '/faculties/ARH/delete', {})
    assert status == 409 and 'session' in data['error']
    call(client, 'ARH', f'/sessions/{sid}/delete', {})
    status, data = call(client, 'AC', '/faculties/ARH/delete', {})
    assert status == 200 and 'ARH' not in [f['code'] for f in data['faculties']]
    assert all('ARH' not in r['faculties'] for r in call(client, 'AC', '/rooms')[1]['rooms'])
    assert call(client, 'AC', '/faculties/ARH/delete', {})[0] == 404


def test_demo_database_keeps_changes_across_restarts(tmp_path):
    from plugins.exam_scheduler import demo
    path = tmp_path / 'demo.db'
    first = demo.create_app(path).test_client()
    room = first.get(B + '/rooms').get_json()['rooms'][0]
    first.post(B + f'/rooms/{room["id"]}', json={'capacity': 7, 'blocked': True})
    first.post(B + '/faculties', json={'code': 'ARH', 'name': 'Architecture'})
    again = demo.create_app(path).test_client().get(B + '/rooms').get_json()
    kept = next(r for r in again['rooms'] if r['id'] == room['id'])
    assert (kept['capacity'], kept['blocked']) == (7, True)
    assert 'ARH' in [f['code'] for f in again['faculties']]
    fresh = demo.create_app(path, fresh=True).test_client().get(B + '/rooms').get_json()
    assert next(r for r in fresh['rooms'] if r['id'] == room['id'])['capacity'] != 7


def test_demo_real_mode_plans_on_the_timetables_rooms_and_shows_its_timetable(tmp_path):
    """--real: rooms and occupancy come from the Timetable (a stand-in here);
    sample rooms with a real calendar keep their capacity and faculties."""
    from types import SimpleNamespace
    from plugins.exam_scheduler import demo
    real = [{'email': samples.REAL_ROOMS['ac-40@campus.example'], 'url': 'https://example.test/40.ics',
             'name': 'UTCN - AC Bar - Sala 40', 'room': '40', 'building': 'AC Bar', 'enabled': 1},
            {'email': 'utcn_room_other@campus.utcluj.ro', 'url': 'https://example.test/o.ics',
             'name': 'UTCN - Other', 'room': 'O', 'building': 'X', 'enabled': 1}]
    asked = []
    timetable_app = Flask('timetable')
    timetable_app.add_url_rule('/calendars.json', 'calendars', lambda: {'real': True})
    timetable = SimpleNamespace(
        app=timetable_app, _room_inventory_for_plugins=lambda: real,
        _availability_for_plugins=lambda start, end: asked.append((start, end)) or {'calendars': {}, 'events': []})
    client = demo.create_app(tmp_path / 'real.db', timetable=timetable).test_client()
    rooms = {r['email']: r for r in client.get(B + '/rooms').get_json()['rooms']}
    assert set(rooms) == {r['email'] for r in real}
    assert (rooms[real[0]['email']]['capacity'], rooms[real[0]['email']]['faculties']) == (150, ['AC'])
    assert rooms['utcn_room_other@campus.utcluj.ro']['capacity'] is None
    assert client.get('/calendars.json').get_json() == {'real': True}
    services = client.application.extensions['timetable_services']
    services['room_availability'](date(2027, 1, 25), date(2027, 1, 31))
    assert asked == [(date(2027, 1, 25), date(2027, 1, 31))]


# ── The demo's real-data scenarios (demo_files/README.md) ────────────────

def sample_client(tmp_path, sample_set):
    db = samples.sqlite_db(tmp_path / 'demo.db')
    with db() as conn:
        sample_set.seed(conn)
    app = Flask(__name__)
    register_plugins(app, services={'is_admin': lambda: True, 'csrf_valid': lambda: True,
                                    'is_platform_admin': lambda: True,
                                    'csrf_token': lambda: 't', 'db': db, 'demo': True,
                                    'samples': sample_set, 'room_inventory': sample_set.inventory,
                                    'room_availability': sample_set.simulated_availability})
    return app.test_client()


@pytest.fixture
def demo_client(tmp_path):
    return sample_client(tmp_path, samples.SCENARIOS)


def demo_session(client, faculty, sample_set=samples.SCENARIOS):
    start, end = sample_set.session
    sid = call(client, faculty, '/sessions', {'date_from': start, 'date_to': end})[1]['session']['id']
    names = [s['filename'] for s in call(client, faculty, '/samples')[1] if s['faculty'] == faculty]
    files = [{'filename': n, 'content': call(client, faculty, f'/samples/{n}')[1]['content']} for n in names]
    status, data = call(client, faculty, f'/sessions/{sid}/import', {'files': files})
    assert status == 200 and not data.get('errors'), data
    return sid


def test_demo_set_is_24_exams_12_groups_8_rooms_5_exam_days_a_series(demo_client):
    exams = []
    for faculty in ('AC', 'IE', 'FAU'):
        exams += call(demo_client, faculty, f'/sessions/{demo_session(demo_client, faculty)}')[1]['exams']
    rooms = call(demo_client, 'AC', '/rooms')[1]['rooms']
    # An exam is a subject of a series; two of them sit in two parts (26 rows).
    # A series counts the groups it lists where it splits, else as one group.
    subjects = {(e['series'], e['subject']) for e in exams}
    listed = {s: {g for e in exams if e['series'] == s for g in e['groups']} for s, _ in subjects}
    groups = sum(len(g) or 1 for g in listed.values())
    assert len(exams) == 26 and len(subjects) == 24 and groups == 12
    days = {s: {e['date'] for e in exams if e['series'] == s} for s, _ in subjects}
    assert max(len(d) for d in days.values()) == 5
    # Series of one faculty take different days; the two architecture years
    # share one (the 75 and the 60 of the same interval).
    assert not days['CTI2-A'] & days['CTI2-E'] and days['ARH1'] & days['ARH2'] == {'2027-02-03'}
    assert len(rooms) == 8 and all(r['capacity'] and not r['blocked'] for r in rooms)
    assert {e['series']: e['section'] for e in exams if e['series'].startswith('CTI')} == {'CTI2-A': 'RO', 'CTI2-E': 'EN'}
    # One exam a day per series, about evenly spread over the three weeks.
    for series in {e['series'] for e in exams}:
        days = sorted({date.fromisoformat(e['date']) for e in exams if e['series'] == series})
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        assert min(gaps) >= 4 and max(gaps) <= 6, (series, gaps)


def test_demo_two_exams_in_the_same_interval_get_the_60_and_80_seat_rooms(demo_client):
    sid = demo_session(demo_client, 'FAU')
    data = call(demo_client, 'FAU', f'/sessions/{sid}/run', {})[1]
    assert data['run']['stats']['scheduled'] == 9 and not data['run']['unscheduled']
    rooms = {r['id']: r for r in data['detail']['rooms']}
    day = {e['students']: e['assignment'] for e in data['detail']['exams'] if e['date'] == '2027-02-03'}
    assert day[75]['slot'] == day[60]['slot'] == '08:00-11:00'
    assert (rooms[day[75]['room_id']]['capacity'], rooms[day[60]['room_id']]['capacity']) == (80, 60)


def test_demo_exactly_one_exam_fits_no_room_and_says_why(demo_client):
    unscheduled = []
    for faculty in ('AC', 'IE', 'FAU'):
        sid = demo_session(demo_client, faculty)
        unscheduled += call(demo_client, faculty, f'/sessions/{sid}/run', {})[1]['run']['unscheduled']
    [only] = unscheduled
    assert only['subject'] == 'Masurari electrice si electronice'
    assert only['reason'].startswith('Needs 140 seats')


def test_demo_closing_a_room_moves_its_exam_and_keeps_the_fixed_one(demo_client):
    sid = demo_session(demo_client, 'AC')
    detail = call(demo_client, 'AC', f'/sessions/{sid}/run', {})[1]['detail']
    fixed = next(e for e in detail['exams'] if e['date'] == '2027-01-25')   # Algoritmi fundamentali, CTI2-A
    moved = next(e for e in detail['exams'] if e['date'] == '2027-01-26')   # Fundamental algorithms, CTI2-E
    assert fixed['assignment']['room_id'] != moved['assignment']['room_id']
    call(demo_client, 'AC', f'/sessions/{sid}/exams/{fixed["id"]}/pin', dict(fixed['assignment']))
    call(demo_client, 'AC', f'/rooms/{moved["assignment"]["room_id"]}', {'blocked': True})
    after = {e['id']: e['assignment'] for e in call(demo_client, 'AC', f'/sessions/{sid}/run', {})[1]['detail']['exams']}
    assert (after[fixed['id']]['slot'], after[fixed['id']]['room_id']) == (
        fixed['assignment']['slot'], fixed['assignment']['room_id'])
    assert after[moved['id']] and after[moved['id']]['room_id'] != moved['assignment']['room_id']


def test_demo_split_series_sit_their_parts_one_after_the_other_in_one_room(demo_client):
    # Two 90-minute parts share one interval; two 3-hour parts take two in a row.
    def parts(faculty, subject):
        sid = demo_session(demo_client, faculty)
        found = [e['assignment'] for e in call(demo_client, faculty, f'/sessions/{sid}/run', {})[1]['detail']['exams']
                 if e['subject'] == subject]
        assert len(found) == 2 and len({p['room_id'] for p in found}) == 1, subject
        return found
    short = parts('AC', 'Baze de date')
    assert short[0]['slot'] == short[1]['slot'] and None not in {p['sub_slot'] for p in short}
    long = sorted(parse_slot(p['slot']) for p in parts('IE', 'Electronica'))
    assert long[0][1] == long[1][0] and {p['sub_slot'] for p in parts('IE', 'Electronica')} == {None}


def test_a_room_confirmed_by_another_faculty_cannot_be_fixed_at_that_interval(client):
    ac = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv', 'ac-is3.csv'])
    call(client, 'AC', f'/sessions/{ac}/run', {})
    call(client, 'AC', f'/sessions/{ac}/confirm', {})
    ie = new_session(client, 'IE', ['ie-an1.csv'])
    detail = call(client, 'IE', f'/sessions/{ie}')[1]
    ie_rooms = {r['id'] for r in detail['rooms']}
    dates = {e['date'] for e in detail['exams']}
    taken = next(t for t in detail['taken'] if t['room_id'] in ie_rooms and t['date'] in dates)
    assert taken['faculty_code'] == 'AC'
    exam_ = next(e for e in detail['exams'] if e['date'] == taken['date'])
    pin = f'/sessions/{ie}/exams/{exam_["id"]}/pin'
    status, data = call(client, 'IE', pin, {'slot': taken['slot'], 'room_id': taken['room_id']})
    assert status == 409 and 'confirmed by AC' in data['error']
    taken_slots = {t['slot'] for t in detail['taken'] if t['room_id'] == taken['room_id'] and t['date'] == taken['date']}
    other = next(s for s in detail['slots'] if s not in taken_slots)
    assert call(client, 'IE', pin, {'slot': other, 'room_id': taken['room_id']})[0] == 200
    # Its own confirmed exams never count as taken for AC.
    assert call(client, 'AC', f'/sessions/{ac}')[1]['taken'] == []


# ── All exams, by faculty and series ─────────────────────────────────────

def test_overview_lists_every_faculty_by_faculty_then_series(client):
    ac = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv', 'ac-is3.csv'])
    call(client, 'AC', f'/sessions/{ac}/run', {})
    call(client, 'AC', f'/sessions/{ac}/confirm', {})
    ie = new_session(client, 'IE', ['ie-an1.csv'])
    # No faculty header: the overview is for every secretary.
    status, data = call(client, '', '/overview')
    assert status == 200
    exams = data['exams']
    order = [(e['faculty_code'], e['series']) for e in exams]
    assert order == sorted(order, key=lambda fs: (fs[0], fs[1] == '(no series)'))
    assert [f for f, _ in order] == sorted(f for f, _ in order)
    ac_series = [s for f, s in order if f == 'AC']
    assert ac_series.index('CTI2-B') > max(i for i, s in enumerate(ac_series) if s == 'CTI2-A')
    # Each series is sorted by day, then interval.
    cti = [e for e in exams if e['series'] == 'CTI2-A']
    assert [(e['date'], e['slot'] or '~') for e in cti] == sorted((e['date'], e['slot'] or '~') for e in cti)
    by_subject = {e['subject']: e for e in exams}
    assert by_subject['Algoritmi']['status'] == 'confirmed' and by_subject['Algoritmi']['room']
    big = by_subject['Electronica digitala']
    assert big['status'] == 'unscheduled' and big['reason'].startswith('Needs 140 seats')
    assert by_subject['Analiza matematica']['status'] == 'not_planned'   # IE never ran
    # IE's file has no "serie" column and no specialization: the file name is the series.
    assert by_subject['Fizica']['series'] == 'ie-an1'
    # A draft is not a booking.
    call(client, 'IE', f'/sessions/{ie}/run', {})
    ie_exams = [e for e in call(client, '', '/overview')[1]['exams'] if e['faculty_code'] == 'IE']
    assert {e['status'] for e in ie_exams} == {'planned'}


def test_overview_filters_by_period_and_faculty_and_exports_csv(client):
    new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    new_session(client, 'IE', ['ie-an1.csv'])
    _, data = call(client, '', '/overview?from=2027-01-27&to=2027-01-27')
    assert {e['date'] for e in data['exams']} == {'2027-01-27'}
    assert {e['faculty_code'] for e in data['exams']} == {'AC', 'IE'}
    _, data = call(client, '', '/overview?only=IE')
    assert {e['faculty_code'] for e in data['exams']} == {'IE'} and len(data['exams']) == 4
    assert {s['faculty_code'] for s in data['sessions']} == {'AC', 'IE'}
    response = client.get(B + '/overview.csv?only=AC')
    text = response.get_data(as_text=True)
    assert response.status_code == 200 and 'filename="AC exams.csv"' in response.headers['Content-Disposition']
    header, first = read_csv(response)[:2]
    assert header[:8] == ['facultate', 'serie', 'sectie', 'specializare', 'an', 'data', 'interval', 'sala']
    assert first[:2] == ['AC', 'CTI2-A'] and first[5] == '2027-01-25' and 'neplanificat încă' in first


def test_overview_filters_by_series_specialization_and_status_like_the_screen(client):
    new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv', 'ac-is3.csv'])
    new_session(client, 'IE', ['ie-an1.csv'])
    every = call(client, '', '/overview')[1]['exams']
    specs = {e['specialization'] for e in every}
    assert None in specs and len(specs - {None}) >= 1
    spec = next(s for s in specs if s)
    _, data = call(client, '', '/overview?spec=' + spec.upper())       # case-insensitive
    assert data['exams'] and {e['specialization'] for e in data['exams']} == {spec}
    _, data = call(client, '', '/overview?spec=-')
    assert data['exams'] and {e['specialization'] for e in data['exams']} == {None}
    _, data = call(client, '', '/overview?year=3')
    assert data['exams'] and {e['year'] for e in data['exams']} == {'3'}
    _, data = call(client, '', '/overview?year=-')
    assert data['exams'] and {e['faculty_code'] for e in data['exams']} == {'IE'}     # IE gives no year
    assert len(read_csv(client.get(B + '/overview.csv?year=2'))) - 1 == len(call(client, '', '/overview?year=2')[1]['exams'])
    _, data = call(client, '', '/overview?series=cti2-b')
    assert data['exams'] and {e['series'] for e in data['exams']} == {'CTI2-B'}
    _, data = call(client, '', '/overview?status=not_planned&only=IE')
    assert len(data['exams']) == 4
    assert call(client, '', '/overview?status=confirmed')[1]['exams'] == []
    assert call(client, '', '/overview?status=bogus')[1]['exams'] == every
    _, data = call(client, '', '/overview?q=algoritmi%20POPESCU')
    assert [e['subject'] for e in data['exams']] == ['Algoritmi']
    rows = read_csv(client.get(B + '/overview.csv?series=CTI2-B'))[1:]
    assert rows and all(r[:2] == ['AC', 'CTI2-B'] for r in rows)


def test_overview_export_is_named_after_its_filters(client):
    new_session(client, 'AC', ['ac-cti2-a.csv'])

    def name(query=''):
        disposition = client.get(B + '/overview.csv' + query).headers['Content-Disposition']
        return disposition.split('filename="')[1].rstrip('"')

    assert name() == 'All exams.csv'
    assert name('?from=2027-01-25') == 'All exams - from 2027-01-25.csv'
    assert name('?from=2027-01-25&to=2027-01-29') == 'All exams - 2027-01-25 to 2027-01-29.csv'
    assert name('?only=AC&from=2027-01-25') == 'AC exams - from 2027-01-25.csv'
    assert name('?only=AC&spec=Calculatoare&year=2&section=en&status=planned&from=2027-01-25') == \
        'AC exams - Calculatoare, Year 2, English - draft - from 2027-01-25.csv'
    # The series already says the specialization, year and section.
    assert name('?only=AC&section=en&spec=Calculatoare&year=2&series=CTI2-A&status=confirmed') == \
        'AC exams - CTI2-A - confirmed.csv'
    assert name('?q=Algoritmi%20Popescu') == 'Exams - matching Algoritmi Popescu.csv'
    assert name('?q=' + '%20'.join(['programare'] * 6)) == 'Exams - matching programare programare.csv'
    assert name('?spec=-&year=-&section=-') == 'Exams - no specialization, no year, no section.csv'
    assert name('?spec=Inginerie%20%C8%99i%20Management') == 'Exams - Inginerie si Management.csv'
    assert name('?q=a/b:c%3F') == 'Exams - matching a b c.csv'
    assert name('?status=bogus') == 'All exams.csv'
    period = call(client, '', '/overview')[1]['periods'][0]
    expected = period['name'] or f"{period['date_from']} to {period['date_to']}"
    assert name(f"?period={period['id']}&only=AC&status=unscheduled") == f'AC exams - not scheduled - {expected}.csv'


def test_sessions_can_be_named_and_renamed(client):
    status, data = call(client, 'AC', '/sessions', {'date_from': '2027-01-25', 'date_to': '2027-02-05',
                                                    'name': '  Sesiune de  iarna AC '})
    assert status == 200 and data['session']['name'] == 'Sesiune de iarna AC'
    sid = data['session']['id']
    assert call(client, 'AC', '/sessions')[1]['sessions'][0]['name'] == 'Sesiune de iarna AC'
    status, data = call(client, 'AC', f'/sessions/{sid}/rename', {'name': 'Sesiunea de iarnă 2027'})
    assert status == 200 and data['session']['name'] == 'Sesiunea de iarnă 2027'
    assert call(client, 'AC', f'/sessions/{sid}')[1]['session']['name'] == 'Sesiunea de iarnă 2027'
    assert call(client, 'AC', f'/sessions/{sid}/rename', {'name': 'x' * 200})[1]['session']['name'] == 'x' * 80
    # Empty: the period is shown instead.
    assert call(client, 'AC', f'/sessions/{sid}/rename', {'name': '   '})[1]['session']['name'] is None
    assert call(client, 'AC', f'/sessions/{sid}/rename', {'name': 5})[0] == 400
    # Only the faculty's own sessions.
    assert call(client, 'IE', f'/sessions/{sid}/rename', {'name': 'Mine'})[0] == 403
    assert {s['name'] for s in call(client, '', '/overview')[1]['sessions']} == {None}


def test_a_faculty_adds_and_removes_one_room_without_touching_the_others(client):
    rooms = call(client, 'AC', '/rooms')[1]['rooms']
    room = next(r for r in rooms if 'AC' not in r['faculties'] and r['faculties'])
    others = room['faculties']
    status, data = call(client, 'AC', f'/rooms/{room["id"]}/faculty', {'on': True})
    assert status == 200 and data['room']['faculties'] == sorted(others + ['AC'])
    status, data = call(client, 'AC', f'/rooms/{room["id"]}/faculty', {'on': False})
    assert status == 200 and data['room']['faculties'] == others
    assert call(client, '', f'/rooms/{room["id"]}/faculty', {'on': True})[0] == 400
    assert call(client, 'AC', f'/rooms/{room["id"]}/faculty', {'on': 'yes'})[0] == 400
    assert call(client, 'AC', '/rooms/99999/faculty', {'on': True})[0] == 404


def test_a_room_with_confirmed_exams_cannot_leave_the_list_and_a_fixed_one_asks(client, monkeypatch):
    monkeypatch.setattr(store, '_today', lambda: '2026-12-01')
    sid = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    call(client, 'AC', f'/sessions/{sid}/run', {})
    call(client, 'AC', f'/sessions/{sid}/confirm', {})
    detail = call(client, 'AC', f'/sessions/{sid}')[1]
    booked = detail['exams'][0]['confirmed']['room_id']
    status, data = call(client, 'AC', f'/rooms/{booked}/faculty', {'on': False})
    assert status == 409 and data['booked'] >= 1 and 'Retract' in data['error']
    assert next(r for r in detail['rooms'] if r['id'] == booked)['booked']['AC'] >= 1
    # Retracted, it can go; the plan still names it (no longer in the list).
    call(client, 'AC', f'/sessions/{sid}/retract', {})
    exam_ = detail['exams'][1]
    free = next(r['id'] for r in detail['rooms'] if r['id'] != booked and r['capacity']
                and r['capacity'] >= exam_['students'])
    call(client, 'AC', f'/sessions/{sid}/exams/{exam_["id"]}/pin', {'slot': '08:00-11:00', 'room_id': free})
    status, data = call(client, 'AC', f'/rooms/{free}/faculty', {'on': False})
    assert status == 409 and data['needs_confirmation'] and data['pinned'] == [exam_['subject']]
    status, _ = call(client, 'AC', f'/rooms/{free}/faculty', {'on': False, 'force': True})
    assert status == 200
    after = call(client, 'AC', f'/sessions/{sid}')[1]
    pinned = next(e for e in after['exams'] if e['id'] == exam_['id'])['pin']
    assert pinned == {'slot': '08:00-11:00', 'room_id': None}       # the interval stays fixed
    first = detail['exams'][0]
    call(client, 'AC', f'/sessions/{sid}/exams/{first["id"]}/favorite', {'room_id': booked, 'on': True})
    assert call(client, 'AC', f'/rooms/{booked}/faculty', {'on': False})[0] == 200
    # Its drafts are dropped; a favourite still names it, marked as out of the list.
    after = call(client, 'AC', f'/sessions/{sid}')[1]
    assert all((e['assignment'] or {}).get('room_id') != booked for e in after['exams'])
    rooms = {r['id']: r for r in after['rooms']}
    assert rooms[booked]['in_list'] is False and rooms[booked]['name']
    assert all(r['in_list'] for i, r in rooms.items() if i != booked)


def test_booking_intervals_are_fixed(client):
    assert client.post(B + '/settings/slots', json={'slots': ['08:00-10:00']},
                       headers={'X-CSRF-Token': 'ok'}).status_code in (404, 405)
    assert call(client, 'AC', '/config')[1]['slots'] == ['08:00-11:00', '11:00-14:00', '14:00-17:00',
                                                          '17:00-20:00']


def test_overview_needs_admin_and_handles_a_missing_series(tmp_path, client):
    assert make_client(tmp_path / 'x', admin=False).get(B + '/overview').status_code == 401
    sid = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    # Databases made before the "series" column have NULL there.
    db = samples.sqlite_db(tmp_path / 'routes.db')
    with db() as conn:
        conn.execute('UPDATE exam_exams SET series = NULL WHERE session_id = ? AND subject = ?',
                     (sid, 'Algoritmi'))
    exams = call(client, '', '/overview')[1]['exams']
    assert exams[-1]['subject'] == 'Algoritmi' and exams[-1]['series'] == '(no series)'


def test_a_faculty_without_rooms_is_told_to_add_rooms():
    p = problem([exam(1)], [])
    [reason] = solve(p).unscheduled
    assert reason['code'] == 'no_rooms' and 'Rooms screen' in reason['reason']


def test_reimport_that_moves_an_exam_to_another_day_releases_its_old_place(client):
    sid = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    call(client, 'AC', f'/sessions/{sid}/run', {})
    call(client, 'AC', f'/sessions/{sid}/confirm', {})
    moved = FIXTURE.read_sample('ac-cti2-b.csv').replace(
        'Matematici speciale;C. Rusu;25.01.2027', 'Matematici speciale;C. Rusu;26.01.2027')
    payload = {'files': [{'filename': 'ac-cti2-b.csv', 'content': moved}]}
    status, data = call(client, 'AC', f'/sessions/{sid}/import', payload)
    # Its room on the old day is confirmed: the secretary is asked first.
    assert status == 409 and [r['subject'] for r in data['removed']] == ['Matematici speciale']
    assert data['removed'][0]['date_changed']
    status, data = call(client, 'AC', f'/sessions/{sid}/import', {**payload, 'confirm_removals': True})
    assert status == 200
    algo = next(e for e in data['detail']['exams'] if e['subject'] == 'Matematici speciale')
    assert algo['date'] == '2027-01-26' and algo['confirmed'] is None and algo['assignment'] is None
    assert not any(t['subject'] == 'Matematici speciale' for t in call(client, 'IE', '/overview')[1]['exams']
                   if t['status'] == 'confirmed')
    # The run places it on its new day and Confirm books that day.
    call(client, 'AC', f'/sessions/{sid}/run', {})
    assert call(client, 'AC', f'/sessions/{sid}/confirm', {})[1]['booked'] == 1
    over = next(e for e in call(client, '', '/overview')[1]['exams'] if e['subject'] == 'Matematici speciale')
    assert over['status'] == 'confirmed' and over['date'] == '2027-01-26'


def test_reimport_with_a_new_date_drops_a_draft_place_without_asking(client):
    sid = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    call(client, 'AC', f'/sessions/{sid}/run', {})
    moved = FIXTURE.read_sample('ac-cti2-b.csv').replace(
        'Matematici speciale;C. Rusu;25.01.2027', 'Matematici speciale;C. Rusu;26.01.2027')
    status, data = call(client, 'AC', f'/sessions/{sid}/import',
                        {'files': [{'filename': 'ac-cti2-b.csv', 'content': moved}]})
    assert status == 200
    algo = next(e for e in data['detail']['exams'] if e['subject'] == 'Matematici speciale')
    assert algo['assignment'] is None


def test_confirm_skips_drafts_made_stale_on_the_rooms_screen(client, monkeypatch):
    monkeypatch.setattr(store, '_today', lambda: '2026-12-01')
    sid = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    detail = call(client, 'AC', f'/sessions/{sid}/run', {})[1]['detail']
    placed = [e for e in detail['exams'] if e['assignment']]
    blocked_room = placed[0]['assignment']['room_id']
    call(client, 'AC', f'/rooms/{blocked_room}', {'blocked': True})
    status, data = call(client, 'AC', f'/sessions/{sid}/confirm', {})
    assert status == 200
    stale = {c['exam_id'] for c in data['conflicts']}
    assert placed[0]['id'] in stale and all('blocked' in c['message'] for c in data['conflicts'])
    assert data['booked'] == len(placed) - len(stale)
    assert all(e['confirmed'] is None for e in data['detail']['exams'] if e['id'] in stale)
    # A room taken out of the list drops its drafts: those exams wait for the next run.
    call(client, 'AC', f'/rooms/{blocked_room}', {'blocked': False})
    call(client, 'AC', f'/rooms/{blocked_room}/faculty', {'on': False, 'force': True})
    exams = call(client, 'AC', f'/sessions/{sid}')[1]['exams']
    assert all((e['assignment'] or {}).get('room_id') != blocked_room for e in exams if not e['confirmed'])


def test_a_booking_on_a_past_day_of_an_open_session_still_guards_the_room(client, monkeypatch):
    sid = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv'])
    call(client, 'AC', f'/sessions/{sid}/run', {})
    call(client, 'AC', f'/sessions/{sid}/confirm', {})
    exams = call(client, 'AC', f'/sessions/{sid}')[1]['exams']
    first = min((e for e in exams if e['confirmed']), key=lambda e: e['date'])
    # The session is in progress and that exam's day is over.
    monkeypatch.setattr(store, '_today', lambda: '2027-01-29')
    room = first['confirmed']['room_id']
    status, data = call(client, 'AC', f'/rooms/{room}/faculty', {'on': False})
    assert status == 409 and data['booked'] >= 1
    # Once the session is over the room may leave the list.
    monkeypatch.setattr(store, '_today', lambda: '2027-01-30')
    assert call(client, 'AC', f'/rooms/{room}/faculty', {'on': False})[0] == 200


def test_the_series_is_written_once_in_a_zone_above_the_table():
    content = ('serie;CTI2-A\n'
               'specializare;CTI\n'
               'an;2\n'
               '\n'
               'disciplina;profesor;data;studenti;serie\n'
               'A;P1;25.01.2027;30;\n'
               'B;P2;26.01.2027;30;CTI2-B\n')          # a row may still say otherwise
    rows, errors = parse_file('cti.csv', content, *PERIOD)
    assert not errors
    assert [(r['series'], r['specialization'], r['year']) for r in rows] == [
        ('CTI2-A', 'CTI', '2'), ('CTI2-B', 'CTI', '2')]
    assert rows[0]['row'] == 'row 6'                    # errors name the real line
    # Excel pads the zone lines with empty cells; a comma file works the same.
    padded = 'serie;IS3-A;;;\n;;;;\ndisciplina;profesor;data;studenti\nA;P;25.01.2027;40\n'
    assert parse_file('x.csv', padded, *PERIOD)[0][0]['series'] == 'IS3-A'
    comma = 'serie,IS3-B\n\ndisciplina,profesor,data,studenti\nA,P,25.01.2027,40\n'
    assert parse_file('x.csv', comma, *PERIOD)[0][0]['series'] == 'IS3-B'
    # Anything else above the table is a clear error.
    rows, errors = parse_file('x.csv', 'Lista examene\ndisciplina;profesor;data;studenti\nA;P;25.01.2027;40\n', *PERIOD)
    assert not rows and errors[0]['row'] == 'row 1' and 'Above the table' in errors[0]['message']
    # JSON: the same values next to the list.
    rows, errors = parse_file('x.json', '{"serie": "CTI3-A", "exams": [{"disciplina": "A", "profesor": "P", '
                                        '"data": "2027-01-25", "studenti": 10}]}', *PERIOD)
    assert not errors and rows[0]['series'] == 'CTI3-A'
    # Only the four needed columns: the file name is the series, defaults fill the rest.
    rows, errors = parse_file('IS3-A.csv', 'disciplina;profesor;data;studenti\nA;P;25.01.2027;40\n', *PERIOD)
    assert not errors and rows[0]['series'] == 'IS3-A'
    assert (rows[0]['duration'], rows[0]['spacing'], rows[0]['groups']) == (180, 0, [])


def test_the_template_needs_nothing_twice():
    from plugins.exam_scheduler.importer import TEMPLATE
    lines = TEMPLATE.strip().splitlines()
    assert lines[:4] == ['serie;CTI2-A', 'specializare;CTI', 'an;2', '']
    header = lines[4].split(';')
    assert header[:4] == ['disciplina', 'profesor', 'data', 'studenti']
    assert not {'serie', 'specializare', 'an', 'cod'} & set(header)
    rows, errors = parse_file('t.csv', TEMPLATE, *PERIOD)
    assert not errors and {r['series'] for r in rows} == {'CTI2-A'} and len(rows) == 4


# ── Shared sessions (one per period, for every faculty) ──────────────────

def test_a_shared_session_is_created_once_and_each_faculty_plans_its_own_part(client):
    status, data = call(client, 'AC', '/periods', {'name': 'Sesiunea de iarnă 2027', 'date_from': '2027-01-25',
                                                   'date_to': '2027-01-29'})
    assert status == 200
    pid = data['period']['id']
    # The same days twice: refused, the existing one is named.
    status, data = call(client, 'IE', '/periods', {'date_from': '2027-01-25', 'date_to': '2027-01-29'})
    assert status == 409 and data['period_id'] == pid and 'Sesiunea de iarnă 2027' in data['error']
    # Opening is idempotent and gives each faculty its own part.
    ac = call(client, 'AC', f'/periods/{pid}/open', {})[1]['session']
    assert call(client, 'AC', f'/periods/{pid}/open', {})[1]['session']['id'] == ac['id']
    ie = call(client, 'IE', f'/periods/{pid}/open', {})[1]['session']
    assert ie['id'] != ac['id'] and ie['period_id'] == ac['period_id'] == pid
    assert ac['name'] == 'Sesiunea de iarnă 2027' and ac['date_from'] == '2027-01-25'
    assert call(client, '', f'/periods/{pid}/open', {})[0] == 400                    # a faculty is needed
    # The old route joins the same shared session.
    assert new_session(client, 'AC', ['ac-cti2-a.csv']) == ac['id']
    assert new_session(client, 'IE', ['ie-an1.csv']) == ie['id']
    # Runs, confirmations and pins stay each faculty's own.
    call(client, 'AC', f"/sessions/{ac['id']}/run", {})
    call(client, 'AC', f"/sessions/{ac['id']}/confirm", {})
    ie_detail = call(client, 'IE', f"/sessions/{ie['id']}")[1]
    assert {e['source_file'] for e in ie_detail['exams']} == {'ie-an1.csv'}
    assert all(e['confirmed'] is None and e['assignment'] is None for e in ie_detail['exams'])
    assert call(client, 'IE', f"/sessions/{ac['id']}")[0] == 403
    # Renamed once, renamed for everyone.
    status, _ = call(client, 'IE', f"/sessions/{ie['id']}/rename", {'name': 'Sesiune Iarna'})
    assert status == 200
    assert call(client, 'AC', f"/sessions/{ac['id']}")[1]['session']['name'] == 'Sesiune Iarna'
    listed = call(client, 'AC', '/periods')[1]['periods']
    [mine] = [p for p in listed if p['id'] == pid]
    assert mine['session_id'] == ac['id'] and mine['exams'] == 6 and mine['confirmed'] > 0
    assert {f['code'] for f in mine['faculties']} == {'AC', 'IE'}
    # It cannot be deleted while a faculty has exams in it; each removes its own.
    status, data = call(client, 'AC', f'/periods/{pid}/delete', {})
    assert status == 409 and 'exam' in data['error']
    call(client, 'AC', f"/sessions/{ac['id']}/delete", {})
    assert call(client, 'AC', f'/periods/{pid}/delete', {})[0] == 409            # IE's exams remain
    call(client, 'IE', f"/sessions/{ie['id']}/delete", {})
    assert call(client, 'AC', f'/periods/{pid}/delete', {})[0] == 200
    assert call(client, 'AC', '/periods')[1]['periods'] == []


def test_overview_filters_by_shared_session(client):
    ac = new_session(client, 'AC', ['ac-cti2-a.csv'])
    ie = new_session(client, 'IE', ['ie-an1.csv'])
    pid = call(client, 'AC', f'/sessions/{ac}')[1]['session']['period_id']
    assert call(client, 'IE', f'/sessions/{ie}')[1]['session']['period_id'] == pid
    data = call(client, '', f'/overview?period={pid}')[1]
    assert {e['faculty_code'] for e in data['exams']} == {'AC', 'IE'}
    assert [p['id'] for p in data['periods']] == [pid]
    other = call(client, 'AC', '/periods', {'date_from': '2027-06-14', 'date_to': '2027-07-02'})[1]['period']['id']
    assert call(client, '', f'/overview?period={other}')[1]['exams'] == []
    assert len(read_csv(client.get(B + f'/overview.csv?period={pid}'))) - 1 == len(data['exams'])


def test_old_sessions_become_shared_sessions_only_when_their_days_match(tmp_path):
    conn = sqlite3.connect(tmp_path / 'old.db')
    conn.row_factory = sqlite3.Row
    # A database from before shared sessions: the old table, no period_id.
    conn.execute("""CREATE TABLE exam_sessions (id INTEGER PRIMARY KEY, faculty_code TEXT NOT NULL,
                    date_from TEXT NOT NULL, date_to TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft',
                    created_at TEXT NOT NULL, last_run TEXT, name TEXT)""")
    conn.executemany('INSERT INTO exam_sessions (faculty_code, date_from, date_to, created_at, name) '
                     'VALUES (?, ?, ?, ?, ?)', [
                         ('AC', '2027-01-25', '2027-02-12', 't', None),
                         ('IE', '2027-01-25', '2027-02-12', 't', 'Sesiunea de iarnă IE'),
                         ('ETTI', '2027-01-26', '2027-02-12', 't', 'Iarna ETTI'),
                         ('AC', '2027-01-25', '2027-02-12', 't', 'Al doilea AC')])
    store.ensure_schema(conn)
    store.ensure_schema(conn)                                             # runs on every request
    rows = {r['id']: r['period_id'] for r in conn.execute('SELECT id, period_id FROM exam_sessions')}
    assert rows[1] == rows[2] != rows[3]                                  # same days: one shared session
    assert rows[4] not in (rows[1], rows[3])                              # a faculty never twice in one
    names = {r['id']: r['name'] for r in conn.execute('SELECT id, name FROM exam_periods')}
    assert names[rows[1]] == 'Sesiunea de iarnă IE' and names[rows[3]] == 'Iarna ETTI'
    assert len(names) == 3
    assert store.get_session(conn, 2)['name'] == 'Sesiunea de iarnă IE'


# ── Regression tests for audit fixes ─────────────────────────────────────

def test_confirm_prevents_cross_faculty_professor_double_booking(client):
    ac = call(client, 'AC', '/sessions', {'date_from': '2027-01-25', 'date_to': '2027-01-29'})[1]['session']['id']
    ie = call(client, 'IE', '/sessions', {'date_from': '2027-01-25', 'date_to': '2027-01-29'})[1]['session']['id']
    call(client, 'AC', f'/sessions/{ac}/import', {'files': [
        {'filename': 'ac.csv', 'content': 'disciplina;profesor;data;studenti;grupe\nLimbaje;D. Muresan;27.01.2027;30;30221\nLimbaje;D. Muresan;27.01.2027;30;30222\n'}
    ]})
    call(client, 'IE', f'/sessions/{ie}/import', {'files': [
        {'filename': 'ie.csv', 'content': 'disciplina;profesor;data;studenti\nFizica;D. Muresan;27.01.2027;40\n'}
    ]})
    rooms = call(client, 'AC', '/rooms')[1]['rooms']
    bt503 = next(r['id'] for r in rooms if r['label'] == 'BT 503')
    p03 = next(r['id'] for r in rooms if r['label'] == 'P03')
    mem101 = next(r['id'] for r in rooms if r['label'] == '101')
    ac_exams = call(client, 'AC', f'/sessions/{ac}')[1]['exams']
    ie_eid = call(client, 'IE', f'/sessions/{ie}')[1]['exams'][0]['id']
    call(client, 'AC', f'/sessions/{ac}/exams/{ac_exams[0]["id"]}/pin', {'slot': '08:00-11:00', 'room_id': bt503})
    call(client, 'AC', f'/sessions/{ac}/exams/{ac_exams[1]["id"]}/pin', {'slot': '08:00-11:00', 'room_id': p03})
    call(client, 'IE', f'/sessions/{ie}/exams/{ie_eid}/pin', {'slot': '08:00-11:00', 'room_id': mem101})
    assert call(client, 'AC', f'/sessions/{ac}/run', {})[0] == 200
    assert call(client, 'IE', f'/sessions/{ie}/run', {})[0] == 200
    # Same-faculty same-subject parallel rooms for one professor both confirm.
    res_ac = call(client, 'AC', f'/sessions/{ac}/confirm', {})[1]
    assert res_ac['booked'] == 2 and not res_ac['conflicts']
    # Cross-faculty professor double-booking is blocked on confirm.
    res_ie = call(client, 'IE', f'/sessions/{ie}/confirm', {})[1]
    assert res_ie['booked'] == 0 and len(res_ie['conflicts']) == 1
    assert 'D. Muresan' in res_ie['conflicts'][0]['message'] and 'AC' in res_ie['conflicts'][0]['message']


def test_confirm_rechecks_timetable_occupancy_and_fails_closed(tmp_path):
    extra = []
    fail_now = [False]

    def avail(start=None, end=None, now=None):
        if fail_now[0]:
            raise RuntimeError('import running')
        data = FIXTURE.simulated_availability(start, end, now)
        data['events'] = list(data['events']) + extra
        return data

    c = make_client(tmp_path / 'tt', availability=avail)
    sid = call(c, 'AC', '/sessions', {'date_from': '2027-01-25', 'date_to': '2027-01-29'})[1]['session']['id']
    call(c, 'AC', f'/sessions/{sid}/import', {'files': [
        {'filename': 'ac.csv', 'content': 'disciplina;profesor;data;studenti\nAlgoritmi;A. Popescu;25.01.2027;40\n'}
    ]})
    eid = call(c, 'AC', f'/sessions/{sid}')[1]['exams'][0]['id']
    bt503 = next(r['id'] for r in call(c, 'AC', '/rooms')[1]['rooms'] if r['label'] == 'BT 503')
    call(c, 'AC', f'/sessions/{sid}/exams/{eid}/pin', {'slot': '08:00-11:00', 'room_id': bt503})
    assert call(c, 'AC', f'/sessions/{sid}/run', {})[0] == 200
    extra.append({'title': 'Urgent Lecture', 'start': '2027-01-25T08:00:00', 'end': '2027-01-25T10:00:00',
                  'source': source_key(samples.calendar_url('bt503@campus.example'))})
    status, data = call(c, 'AC', f'/sessions/{sid}/confirm', {})
    assert status == 200 and data['booked'] == 0 and len(data['conflicts']) == 1
    assert 'Timetable' in data['conflicts'][0]['message']
    fail_now[0] = True
    assert call(c, 'AC', f'/sessions/{sid}/confirm', {})[0] == 503


def test_reimport_releases_outgrown_or_professor_clashing_confirmed_bookings_and_syncs_metadata(client, tmp_path):
    ac = call(client, 'AC', '/sessions', {'date_from': '2027-01-25', 'date_to': '2027-01-29'})[1]['session']['id']
    ie = call(client, 'IE', '/sessions', {'date_from': '2027-01-25', 'date_to': '2027-01-29'})[1]['session']['id']
    rooms = call(client, 'AC', '/rooms')[1]['rooms']
    bt503 = next(r['id'] for r in rooms if r['label'] == 'BT 503')  # 60 seats
    mem101 = next(r['id'] for r in rooms if r['label'] == '101')
    call(client, 'IE', f'/sessions/{ie}/import', {'files': [
        {'filename': 'ie.csv', 'content': 'disciplina;profesor;data;studenti\nFizica;D. Muresan;25.01.2027;40\n'}
    ]})
    ie_eid = call(client, 'IE', f'/sessions/{ie}')[1]['exams'][0]['id']
    call(client, 'IE', f'/sessions/{ie}/exams/{ie_eid}/pin', {'slot': '08:00-11:00', 'room_id': mem101})
    call(client, 'IE', f'/sessions/{ie}/run', {})
    call(client, 'IE', f'/sessions/{ie}/confirm', {})

    call(client, 'AC', f'/sessions/{ac}/import', {'files': [
        {'filename': 'ac.csv', 'content': 'cod;disciplina;profesor;data;studenti\nE1;Algoritmi;A. Popescu;25.01.2027;50\nE2;Baze;I. Pop;26.01.2027;30\nE3;Big;X. Y;29.01.2027;200\n'}
    ]})
    ac_exams = {e['code']: e['id'] for e in call(client, 'AC', f'/sessions/{ac}')[1]['exams']}
    call(client, 'AC', f'/sessions/{ac}/exams/{ac_exams["E1"]}/pin', {'slot': '08:00-11:00', 'room_id': bt503})
    call(client, 'AC', f'/sessions/{ac}/run', {})
    call(client, 'AC', f'/sessions/{ac}/confirm', {})

    # 1) Increasing students beyond room capacity asks first, then releases booking + prunes deleted E3 from last_run
    over = 'cod;disciplina;profesor;data;studenti\nE1;Algoritmi;A. Popescu;25.01.2027;78\nE2;Baze Nou;V. Marin;26.01.2027;30\n'
    status, data = call(client, 'AC', f'/sessions/{ac}/import', {'files': [{'filename': 'ac.csv', 'content': over}]})
    assert status == 409 and data['needs_confirmation'] and any(r['code'] if 'code' in r else r['subject'] == 'Algoritmi' for r in data['removed'])
    status, data = call(client, 'AC', f'/sessions/{ac}/import', {'files': [{'filename': 'ac.csv', 'content': over}], 'confirm_removals': True})
    assert status == 200
    e1_after = next(e for e in data['detail']['exams'] if e['code'] == 'E1')
    assert e1_after['confirmed'] is None and e1_after['assignment'] is None
    assert not any(u['exam_id'] == ac_exams['E3'] for u in (data['detail']['last_run'] or {}).get('unscheduled', []))

    # 2) Updating professor/subject on a confirmed exam syncs exam_bookings metadata
    db = samples.sqlite_db(tmp_path / 'routes.db')
    with db() as conn:
        bk = dict(conn.execute('SELECT professor_norm, subject FROM exam_bookings WHERE exam_id = ?', (ac_exams['E2'],)).fetchone())
        assert bk == {'professor_norm': 'v. marin', 'subject': 'Baze Nou'}


def test_availability_does_not_false_match_empty_labels_or_other_buildings():
    url1 = 'https://outlook.office365.com/owa/calendar/r1@x/c.ics'
    url2 = 'https://outlook.office365.com/owa/calendar/r2@x/c.ics'
    stamp = datetime.now(timezone.utc).isoformat()
    fresh = {'status': 'success', 'last_success': stamp, 'window': {'from': '2027-01-01', 'to': '2027-12-31'}}
    payload = {
        'calendars': {source_key(url1): {'freshness': fresh}, source_key(url2): {'freshness': fresh}},
        'events': [
            {'title': 'Online Meeting', 'start': '2027-01-25T09:00:00', 'end': '2027-01-25T10:00:00',
             'source': source_key(url2), 'room': None, 'building': None},
            {'title': 'Other Bldg Lecture', 'start': '2027-01-25T12:00:00', 'end': '2027-01-25T13:00:00',
             'source': source_key(url2), 'room': '11', 'building': None},
        ],
    }
    inv = [{'email': 'r1@x', 'url': url1, 'enabled': 1}, {'email': 'r2@x', 'url': url2, 'enabled': 1},
           {'email': 'dis@x', 'url': 'https://outlook.office365.com/owa/calendar/dis@x/c.ics', 'enabled': 0}]
    assert blocked_slots([{'id': 1, 'email': 'r1@x', 'label': None, 'building': None}], inv, payload, [DAY], SLOTS) == {}
    assert blocked_slots([{'id': 2, 'email': 'r1@x', 'label': '11', 'building': 'Observatorului'}], inv, payload, [DAY], SLOTS) == {}
    dis = blocked_slots([{'id': 3, 'email': 'dis@x', 'label': '9', 'building': 'Baritiu'}], inv, payload, [DAY], SLOTS)
    assert 'disabled' in dis[(3, DAY, '08:00-11:00')][1]


def test_importer_handles_semicolon_csv_with_many_commas_and_rejects_extra_unquoted_columns():
    semi = 'disciplina;profesor;data;studenti;grupe\n"Analiza, algebra, geometrie";"Pop, Ion, dr.";25.01.2027;50;30221, 30222, 30223, 30224, 30225\n'
    rows, errors = parse_file('s.csv', semi, *PERIOD)
    assert not errors and len(rows) == 1 and len(rows[0]['groups']) == 5
    extra = 'disciplina,profesor,data,studenti,grupe\nAlgoritmi,A. Pop,2027-01-25,50,30221,30222\n'
    rows, errors = parse_file('s.csv', extra, *PERIOD)
    assert not rows and errors and 'Too many columns' in errors[0]['message']


def test_partial_pin_clash_blames_only_clashing_exams_and_blocked_rooms_have_dedicated_code():
    p = problem(
        [exam(1, 'Confirmed', 'P1', ('G9',)), exam(2, 'PinA', 'P2', ('30221',)), exam(3, 'PinB', 'P3', ('30221',))],
        rooms(40, 40), slots=['08:00-11:00', '11:00-14:00'],
        locked={1: ('11:00-14:00', 1)}, pins={2: ('08:00-11:00', None), 3: ('08:00-11:00', None)},
    )
    res = solve(p)
    assert res.status == 'pinned_invalid' and {i['exam_id'] for i in res.invalid} == {2, 3}
    p_blk = problem([exam(1)], rooms(40), slots=['08:00-11:00'],
                    blocked={(1, DAY, '08:00-11:00'): ('room_blocked', 'blocked on the Rooms screen', 'a block on the Rooms screen')})
    assert solve(p_blk).unscheduled[0]['code'] == 'room_blocked'
    p_ses = problem([exam(1, professor='D. Muresan')], rooms(40), slots=['08:00-11:00'],
                    professor_busy={('d. muresan', DAY, '08:00-11:00'): 'Sub1 at another AC session'})
    assert 'another faculty' not in solve(p_ses).unscheduled[0]['reason']


def test_pin_endpoint_rejects_confirmed_exams_and_batch_room_faculty_links_atomically(client):
    ac = new_session(client, 'AC', ['ac-cti2-a.csv'])
    call(client, 'AC', f'/sessions/{ac}/run', {})
    call(client, 'AC', f'/sessions/{ac}/confirm', {})
    eid = next(e['id'] for e in call(client, 'AC', f'/sessions/{ac}')[1]['exams'] if e['confirmed'])
    assert call(client, 'AC', f'/sessions/{ac}/exams/{eid}/pin', {'slot': '14:00-17:00', 'room_id': None})[0] == 409
    all_rooms = call(client, 'AC', '/rooms')[1]['rooms']
    not_ac = [r['id'] for r in all_rooms if 'AC' not in r['faculties']][:2]
    status, data = call(client, 'AC', '/rooms/faculty', {'room_ids': not_ac, 'on': True})
    assert status == 200
    for rid in not_ac:
        assert 'AC' in next(r for r in data['rooms'] if r['id'] == rid)['faculties']


def test_ensure_schema_caches_via_exam_settings_in_one_query():
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    store.ensure_schema(conn)
    queries = []
    conn.set_trace_callback(queries.append)
    store.ensure_schema(conn)
    conn.set_trace_callback(None)
    assert len(queries) <= 2


# ── Sub-slot packing & daytime preference tests ──────────────────────────

def test_prefers_morning_and_avoids_17_00_evening_slot():
    # 70 students: 75-seat room is only free at 17:00-20:00, 80-seat room is free at 08:00 and 14:00.
    # Should avoid 17:00-20:00 and pick 08:00-11:00 over 14:00-17:00.
    p = problem(
        [exam(1, students=70)],
        rooms(75, 80),
        blocked={(1, DAY, '08:00-11:00'): TIMETABLE, (1, DAY, '11:00-14:00'): TIMETABLE,
                 (1, DAY, '14:00-17:00'): TIMETABLE, (2, DAY, '11:00-14:00'): TIMETABLE,
                 (2, DAY, '17:00-20:00'): TIMETABLE},
    )
    assert placed(solve(p)) == {1: ('08:00-11:00', 2)}


def test_same_professor_short_exams_pack_into_one_room_slot_including_3x60_and_two_subjects():
    # Two 90m halves of POO -> pack into 1 shared 60-seat room at 08:00-11:00
    halves = [
        exam(1, 'POO', 'M. Ionescu', ('30221', '30222'), students=52, duration=90),
        exam(2, 'POO', 'M. Ionescu', ('30223',), students=26, duration=90),
    ]
    res = solve(problem(halves, rooms(60, 30)))
    assert placed(res) == {1: ('08:00-11:00', 1), 2: ('08:00-11:00', 1)}

    # Three 60m cohorts of same professor -> pack into 1 room-slot
    three = [exam(i, 'Oral', 'A. Pop', (f'G{i}',), students=25, duration=60) for i in (1, 2, 3)]
    res3 = solve(problem(three, rooms(30), slots=['08:00-11:00']))
    assert len(res3.placements) == 3 and {p.room_id for p in res3.placements} == {1}

    # Same professor, two different 90m subjects -> allowed in the SAME room
    diff_subj = [
        exam(1, 'SubjA', 'A. Pop', ('G1',), students=20, duration=90),
        exam(2, 'SubjB', 'A. Pop', ('G2',), students=20, duration=90),
    ]
    res_ds = solve(problem(diff_subj, rooms(30, 30), slots=['08:00-11:00']))
    assert len(res_ds.placements) == 2 and len({p.room_id for p in res_ds.placements}) == 1

    # Same professor, two different subjects summing > 180 -> cannot share 1 room or run in 2 rooms
    too_long = [
        exam(1, 'SubjA', 'A. Pop', ('G1',), students=20, duration=120),
        exam(2, 'SubjB', 'A. Pop', ('G2',), students=20, duration=90),
    ]
    assert len(solve(problem(too_long, rooms(30, 30), slots=['08:00-11:00'])).placements) == 1

    # Different professors -> NEVER share a room-slot
    diff_prof = [
        exam(1, 'SubjA', 'Prof 1', ('G1',), students=20, duration=60),
        exam(2, 'SubjB', 'Prof 2', ('G2',), students=20, duration=60),
    ]
    assert len(solve(problem(diff_prof, rooms(30), slots=['08:00-11:00'])).placements) == 1


def test_validate_pins_allows_same_professor_fitting_room_share_and_rejects_overflow_or_different_professors():
    ok_p = problem(
        [exam(1, 'POO', 'M. Ionescu', ('30221',), duration=90),
         exam(2, 'POO', 'M. Ionescu', ('30222',), duration=90)],
        rooms(40), slots=['08:00-11:00'],
        pins={1: ('08:00-11:00', 1), 2: ('08:00-11:00', 1)},
    )
    assert solve(ok_p).status == 'ok'

    over_p = problem(
        [exam(1, 'POO', 'M. Ionescu', ('30221',), duration=120),
         exam(2, 'POO', 'M. Ionescu', ('30222',), duration=90)],
        rooms(40), slots=['08:00-11:00'],
        pins={1: ('08:00-11:00', 1), 2: ('08:00-11:00', 1)},
    )
    assert solve(over_p).status == 'pinned_invalid'

    diff_p = problem(
        [exam(1, 'A', 'Prof 1', ('G1',), duration=90),
         exam(2, 'B', 'Prof 2', ('G2',), duration=90)],
        rooms(40), slots=['08:00-11:00'],
        pins={1: ('08:00-11:00', 1), 2: ('08:00-11:00', 1)},
    )
    res = solve(diff_p)
    assert res.status == 'pinned_invalid' and any('the same room' in r for i in res.invalid for r in i['reasons'])


def test_sub_slots_for_computes_sub_times_only_for_shared_room_slots():
    from plugins.exam_scheduler.model import sub_slots_for
    assert sub_slots_for([(1, '2027-01-26', '08:00-11:00', 2, 90)]) == {}
    assert sub_slots_for([
        (1, '2027-01-26', '08:00-11:00', 2, 90),
        (2, '2027-01-26', '08:00-11:00', 2, 90),
        (3, '2027-01-26', '11:00-14:00', 1, 180),
    ]) == {1: '08:00-09:30', 2: '09:30-11:00'}


def test_demo_poo_halves_pack_and_confirm_in_one_room_with_sub_slots_in_detail_overview_and_csv(client):
    ac = new_session(client, 'AC', ['ac-cti2-a.csv', 'ac-cti2-b.csv', 'ac-is3.csv'])
    status, data = call(client, 'AC', f'/sessions/{ac}/run', {})
    assert status == 200 and data['run']['stats']['scheduled'] == 12
    poo = [e for e in data['detail']['exams'] if e['subject'] == 'Programare orientata pe obiecte']
    assert len(poo) == 2
    assert poo[0]['assignment']['room_id'] == poo[1]['assignment']['room_id']
    slot = poo[0]['assignment']['slot']
    assert poo[1]['assignment']['slot'] == slot
    start, end = slot.split('-')
    middle = f'{int(start[:2]) + 1:02d}:30'
    assert {e['assignment']['sub_slot'] for e in poo} == {f'{start}-{middle}', f'{middle}-{end}'}
    # Single 180m exam has sub_slot=None
    algo = next(e for e in data['detail']['exams'] if e['subject'] == 'Algoritmi')
    assert algo['assignment']['sub_slot'] is None

    conf = call(client, 'AC', f'/sessions/{ac}/confirm', {})[1]
    assert conf['booked'] == 12 and not conf['conflicts']
    over = call(client, '', '/overview')[1]['exams']
    over_poo = [e for e in over if e['subject'] == 'Programare orientata pe obiecte']
    assert {e['sub_slot'] for e in over_poo} == {e['assignment']['sub_slot'] for e in poo}

    rows = read_csv(client.get(f'{B}/sessions/{ac}/export.csv?faculty=AC'))
    col = {name: i for i, name in enumerate(rows[0])}
    csv_poo = [r[col['interval']] for r in rows[1:] if r[col['disciplina']] == 'Programare orientata pe obiecte']
    assert set(csv_poo) == {e['assignment']['sub_slot'] for e in poo}


def test_migrates_v2_exam_bookings_unique_constraint_and_guards_shared_reimport_overflow(tmp_path):
    db_path = tmp_path / 'v2.db'
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE exam_bookings (
        id INTEGER PRIMARY KEY, room_id INTEGER NOT NULL, date TEXT NOT NULL, slot TEXT NOT NULL,
        faculty_code TEXT NOT NULL, exam_id INTEGER NOT NULL UNIQUE, professor_norm TEXT NOT NULL,
        subject TEXT NOT NULL, confirmed_at TEXT NOT NULL, confirmed_by TEXT,
        UNIQUE (room_id, date, slot))""")
    conn.execute("""INSERT INTO exam_bookings (room_id, date, slot, faculty_code, exam_id, professor_norm, subject, confirmed_at)
                    VALUES (1, '2027-01-26', '08:00-11:00', 'AC', 101, 'm. ionescu', 'POO', 't')""")
    store.ensure_schema(conn)
    assert conn.execute('SELECT COUNT(*) FROM exam_bookings').fetchone()[0] == 1
    conn.execute("""INSERT INTO exam_bookings (room_id, date, slot, faculty_code, exam_id, professor_norm, subject, confirmed_at)
                    VALUES (1, '2027-01-26', '08:00-11:00', 'AC', 102, 'm. ionescu', 'POO', 't')""")
    conn.close()

    c = make_client(tmp_path / 'reimp')
    sid = call(c, 'AC', '/sessions', {'date_from': '2027-01-25', 'date_to': '2027-01-29'})[1]['session']['id']
    csv_in = ('disciplina;profesor;data;studenti;grupe;durata;cod\n'
              'POO;M. Ionescu;26.01.2027;25;30221;90;P1\n'
              'POO;M. Ionescu;26.01.2027;25;30222;90;P2\n')
    call(c, 'AC', f'/sessions/{sid}/import', {'files': [{'filename': 'poo.csv', 'content': csv_in}]})
    bt503 = next(r['id'] for r in call(c, 'AC', '/rooms')[1]['rooms'] if r['label'] == 'BT 503')
    for e in call(c, 'AC', f'/sessions/{sid}')[1]['exams']:
        call(c, 'AC', f'/sessions/{sid}/exams/{e["id"]}/pin', {'slot': '08:00-11:00', 'room_id': bt503})
    call(c, 'AC', f'/sessions/{sid}/run', {})
    call(c, 'AC', f'/sessions/{sid}/confirm', {})
    csv_over = ('disciplina;profesor;data;studenti;grupe;durata;cod\n'
                'POO;M. Ionescu;26.01.2027;25;30221;120;P1\n'
                'POO;M. Ionescu;26.01.2027;25;30222;90;P2\n')
    status, data = call(c, 'AC', f'/sessions/{sid}/import', {'files': [{'filename': 'poo.csv', 'content': csv_over}]})
    assert status == 409 and data['needs_confirmation']


def test_pins_that_only_clash_together_are_reported_not_crashed_on():
    # Pairwise fine (each pair finds two rooms), but three exams pinned to one
    # interval cannot fit two rooms: the run names them instead of failing.
    p = problem([exam(1, 'A', 'P1', ('1',)), exam(2, 'B', 'P2', ('2',)), exam(3, 'C', 'P3', ('3',)),
                 exam(4, 'D', 'P4', ('4',))],
                rooms(40, 40), slots=['08:00-11:00', '11:00-14:00'],
                pins={1: ('08:00-11:00', None), 2: ('08:00-11:00', None), 3: ('08:00-11:00', None)})
    res = solve(p)
    assert res.status == 'pinned_invalid' and {i['exam_id'] for i in res.invalid} == {1, 2, 3}


# ── The full demo set: every series of AC (CTI), IE and FAU ──────────────

def test_full_demo_set_imports_cleanly_and_plans_every_exam_but_the_drawing_one(tmp_path):
    assert samples.DEMO is samples.FULL
    client = sample_client(tmp_path, samples.FULL)
    left, total = [], 0
    for faculty in ('AC', 'IE', 'FAU'):
        sid = demo_session(client, faculty, samples.FULL)
        status, data = call(client, faculty, f'/sessions/{sid}/run', {})
        assert status == 200, data
        exams = data['detail']['exams']
        total += len(exams)
        left += [e['subject'] for e in exams if not e['assignment']]
        for a, b in itertools.combinations([e for e in exams if e['assignment']], 2):   # no room shared at once
            if a['date'] == b['date'] and a['assignment']['room_id'] == b['assignment']['room_id']:
                assert a['assignment']['slot'] != b['assignment']['slot'] or \
                    (a['assignment']['sub_slot'] and a['assignment']['sub_slot'] != b['assignment']['sub_slot'])
        if faculty == 'IE':
            # Year 3's common exam: seven series at once, in seven rooms
            common = [e['assignment'] for e in exams if e['subject'] == 'Echipamente electrice']
            assert len(common) == 7 and len({a['slot'] for a in common}) == 1
            assert len({a['room_id'] for a in common}) == 7
        status, confirmed = call(client, faculty, f'/sessions/{sid}/confirm', {})
        assert status == 200 and not confirmed['conflicts']
    assert total > 240 and left == ['Geometrie descriptiva']          # 180 seats with free seats


# ── Exams added and deleted by hand ──────────────────────────────────────

MANUAL = {'subject': 'Retele de calculatoare', 'professor': 'D. Pop', 'series': 'CTI2-A', 'date': '2027-01-28',
          'students': '60', 'specialization': 'CTI', 'year': '2'}


def test_an_exam_can_be_added_by_hand_and_is_checked_like_a_file_row(client):
    sid = new_session(client, 'AC', ['ac-cti2-a.csv'])
    before = len(call(client, 'AC', f'/sessions/{sid}')[1]['exams'])
    status, data = call(client, 'AC', f'/sessions/{sid}/exams', MANUAL)
    assert status == 200, data
    exams = data['detail']['exams']
    added = next(e for e in exams if e['id'] == data['exam_id'])
    assert len(exams) == before + 1
    assert added['source_file'] == '(added by hand)' and added['students'] == 60 and added['duration'] == 180
    assert added['series'] == 'CTI2-A' and added['groups'] == []
    # The same exam twice is refused, like a duplicate row.
    status, data = call(client, 'AC', f'/sessions/{sid}/exams', MANUAL)
    assert status == 400 and 'already in the session (added by hand)' in data['error']
    status, data = call(client, 'AC', f'/sessions/{sid}/exams', {**MANUAL, 'subject': 'Algoritmi',
                                                                   'professor': 'A. Popescu'})
    assert status == 400 and 'from ac-cti2-a.csv' in data['error']
    # The form's own labels in the errors.
    status, data = call(client, 'AC', f'/sessions/{sid}/exams', {**MANUAL, 'subject': 'Fizica', 'students': '0',
                                                                   'date': '2027-03-01', 'series': ''})
    assert status == 400
    assert 'Give the series' in data['error'] and 'Students must be' in data['error']
    assert 'outside the session' in data['error'] and '"' not in data['error'].split('2027-03-01')[0]
    # One series, one section.
    status, data = call(client, 'AC', f'/sessions/{sid}/exams', {**MANUAL, 'subject': 'Fizica', 'section': 'EN'})
    assert status == 400 and 'Series CTI2-A is in the' in data['error']
    # Another faculty cannot add to this session.
    assert call(client, 'IE', f'/sessions/{sid}/exams', {**MANUAL, 'subject': 'Fizica'})[0] in (403, 404)


def test_an_exam_added_by_hand_is_planned_and_taken_over_by_a_later_file(client):
    sid = new_session(client, 'AC', ['ac-cti2-a.csv'])
    exam_id = call(client, 'AC', f'/sessions/{sid}/exams', MANUAL)[1]['exam_id']
    call(client, 'AC', f'/sessions/{sid}/exams/{exam_id}/pin', {'slot': '08:00-11:00', 'room_id': None})
    _, data = call(client, 'AC', f'/sessions/{sid}/run', {})
    assert next(e for e in data['detail']['exams'] if e['id'] == exam_id)['assignment']
    # The complete file arrives with this exam in it: no duplicate error, the
    # exam (and its fixed interval) now belongs to the file.
    content = FIXTURE.read_sample('ac-cti2-a.csv').rstrip('\r\n') + '\r\nRetele de calculatoare;D. Pop;2027-01-28;60;;;\r\n'
    status, data = call(client, 'AC', f'/sessions/{sid}/import',
                        {'files': [{'filename': 'ac-cti2-a.csv', 'content': content}]})
    assert status == 200, data
    exam = next(e for e in data['detail']['exams'] if e['id'] == exam_id)
    assert exam['source_file'] == 'ac-cti2-a.csv' and exam['pin']['slot'] == '08:00-11:00'
    assert sum(e['subject'] == 'Retele de calculatoare' for e in data['detail']['exams']) == 1


def test_re_importing_a_file_keeps_the_exams_added_by_hand(client):
    sid = new_session(client, 'AC', ['ac-cti2-a.csv'])
    exam_id = call(client, 'AC', f'/sessions/{sid}/exams', MANUAL)[1]['exam_id']
    status, data = call(client, 'AC', f'/sessions/{sid}/import',
                        {'files': [{'filename': 'ac-cti2-a.csv', 'content': FIXTURE.read_sample('ac-cti2-a.csv')}]})
    assert status == 200 and any(e['id'] == exam_id for e in data['detail']['exams'])
    status, data = call(client, 'AC', f'/sessions/{sid}/import',
                        {'files': [{'filename': '(added by hand)', 'content': FIXTURE.read_sample('ac-cti2-a.csv')}]})
    assert status == 400


def test_deleting_an_exam_releases_its_room_and_drops_it_from_the_plan(client):
    sid = new_session(client, 'AC', ['ac-cti2-a.csv'])
    call(client, 'AC', f'/sessions/{sid}/run', {})
    _, data = call(client, 'AC', f'/sessions/{sid}/confirm', {})
    exam = next(e for e in data['detail']['exams'] if e['confirmed'])
    status, data = call(client, 'AC', f'/sessions/{sid}/exams/{exam["id"]}/delete', {})
    assert status == 200 and all(e['id'] != exam['id'] for e in data['detail']['exams'])
    overview = call(client, '', '/overview')[1]['exams']
    assert all(e['id'] != exam['id'] for e in overview)
    assert call(client, 'AC', f'/sessions/{sid}/exams/{exam["id"]}/delete', {})[0] == 404
    other = new_session(client, 'IE', ['ie-an1.csv'])
    some = data['detail']['exams'][0]['id']
    assert call(client, 'IE', f'/sessions/{other}/exams/{some}/delete', {})[0] == 404


def test_a_retracted_exam_stays_in_the_plan_as_a_draft_in_its_booked_place(tmp_path):
    client = make_client(tmp_path)
    sid = new_session(client, 'AC', ['ac-cti2-a.csv'])
    call(client, 'AC', f'/sessions/{sid}/run', {})
    _, data = call(client, 'AC', f'/sessions/{sid}/confirm', {})
    first, second = [e for e in data['detail']['exams'] if e['confirmed']][:2]
    # Even with no draft place left, the booked place becomes the draft.
    with samples.sqlite_db(tmp_path / 'routes.db')() as conn:
        conn.execute('DELETE FROM exam_assignments WHERE exam_id = ?', (first['id'],))
    _, data = call(client, 'AC', f'/sessions/{sid}/retract', {'exam_ids': [first['id']]})
    after = {e['id']: e for e in data['detail']['exams']}
    assert not after[first['id']]['confirmed'] and after[second['id']]['confirmed']
    for exam in (first,):
        assert after[exam['id']]['assignment']['slot'] == exam['confirmed']['slot']
        assert after[exam['id']]['assignment']['room_id'] == exam['confirmed']['room_id']
    _, data = call(client, 'AC', f'/sessions/{sid}/retract', {})
    assert all(not e['confirmed'] and e['assignment'] for e in data['detail']['exams'] if e['id'] in (first['id'], second['id']))
    statuses = {e['id']: e['status'] for e in call(client, '', '/overview')[1]['exams']}
    assert statuses[first['id']] == statuses[second['id']] == 'planned'


# ── A fix moves the draft at once when the place is free ─────────────────

def _planned(client, sid):
    _, data = call(client, 'AC', f'/sessions/{sid}/run', {})
    return data['detail']


def test_fixing_a_free_place_moves_the_draft_without_a_run(client):
    sid = new_session(client, 'AC', ['ac-cti2-a.csv'])
    detail = _planned(client, sid)
    exam = next(e for e in detail['exams'] if e['subject'] == 'Algoritmi')
    ran_at = detail['last_run']['ran_at']
    slot = next(s for s in detail['slots'] if s != exam['assignment']['slot'])
    status, data = call(client, 'AC', f'/sessions/{sid}/exams/{exam["id"]}/pin', {'slot': slot, 'room_id': None})
    assert status == 200 and data['placed']['moved'] and not data['placed']['conflicts']
    after = next(e for e in data['exams'] if e['id'] == exam['id'])
    assert after['assignment']['slot'] == slot
    # Only the interval was fixed: the room stays when it is free there.
    assert after['assignment']['room_id'] == exam['assignment']['room_id']
    assert data['last_run']['ran_at'] == ran_at                  # no planning run
    # Now a room too, the biggest one: the draft follows.
    big = max((r for r in data['rooms'] if r['capacity']), key=lambda r: r['capacity'])
    _, data = call(client, 'AC', f'/sessions/{sid}/exams/{exam["id"]}/pin', {'slot': slot, 'room_id': big['id']})
    after = next(e for e in data['exams'] if e['id'] == exam['id'])
    assert (after['assignment']['slot'], after['assignment']['room_id']) == (slot, big['id'])
    # Unfixing leaves the draft where it is.
    _, data = call(client, 'AC', f'/sessions/{sid}/exams/{exam["id"]}/pin', {'slot': None, 'room_id': None})
    assert data['placed'] is None
    assert next(e for e in data['exams'] if e['id'] == exam['id'])['assignment']['room_id'] == big['id']


def test_fixing_a_place_that_clashes_keeps_the_draft_and_says_why(client):
    sid = new_session(client, 'AC', ['ac-cti2-a.csv'])
    call(client, 'AC', f'/sessions/{sid}/exams', {**MANUAL, 'date': '2027-01-25'})     # same series, same day
    detail = _planned(client, sid)
    algo = next(e for e in detail['exams'] if e['subject'] == 'Algoritmi')
    other = next(e for e in detail['exams'] if e['subject'] == MANUAL['subject'])
    assert algo['assignment']['slot'] != other['assignment']['slot']
    target = algo['assignment']['slot']
    status, data = call(client, 'AC', f'/sessions/{sid}/exams/{other["id"]}/pin',
                        {'slot': target, 'room_id': None})
    assert status == 200 and not data['placed']['moved']
    assert any('Clashes with "Algoritmi"' in c and 'CTI2-A' in c for c in data['placed']['conflicts'])
    after = next(e for e in data['exams'] if e['id'] == other['id'])
    assert after['pin']['slot'] == target and after['assignment'] == other['assignment']
    # A room too small is a conflict too.
    small = min((r for r in data['rooms'] if r['capacity']), key=lambda r: r['capacity'])
    free = next(s for s in data['slots'] if s != target)
    _, data = call(client, 'AC', f'/sessions/{sid}/exams/{algo["id"]}/pin', {'slot': free, 'room_id': small['id']})
    if small['capacity'] < algo['students']:
        assert any('seats' in c for c in data['placed']['conflicts']) and not data['placed']['moved']


def test_fixing_places_an_exam_the_last_run_could_not(tmp_path):
    client = make_client(tmp_path)
    sid = new_session(client, 'AC', ['ac-cti2-a.csv'])
    detail = _planned(client, sid)
    exam = next(e for e in detail['exams'] if e['assignment'])
    with samples.sqlite_db(tmp_path / 'routes.db')() as conn:     # as if the run had left it out
        conn.execute('DELETE FROM exam_assignments WHERE exam_id = ?', (exam['id'],))
        run = json.loads(conn.execute('SELECT last_run FROM exam_sessions WHERE id = ?', (sid,)).fetchone()[0])
        run['unscheduled'] = [{'exam_id': exam['id'], 'reason': 'no room'}]
        conn.execute('UPDATE exam_sessions SET last_run = ? WHERE id = ?', (json.dumps(run), sid))
    _, data = call(client, 'AC', f'/sessions/{sid}/exams/{exam["id"]}/pin',
                   {'slot': exam['assignment']['slot'], 'room_id': None})
    assert data['placed']['moved']
    assert next(e for e in data['exams'] if e['id'] == exam['id'])['assignment']
    assert data['last_run']['unscheduled'] == []


def test_fixing_parts_of_a_split_exam_counts_their_combined_length(client):
    sid = new_session(client, 'AC', ['ac-cti2-a.csv'])
    third = call(client, 'AC', f'/sessions/{sid}/exams', {
        'subject': 'Programare orientata pe obiecte', 'professor': 'M. Ionescu', 'series': 'CTI2-A',
        'specialization': 'CTI', 'year': '2', 'date': '2027-01-26', 'students': '20', 'groups': '30224',
        'duration': '90'})[1]['exam_id']
    detail = _planned(client, sid)
    parts = [e for e in detail['exams'] if e['subject'] == 'Programare orientata pe obiecte' and e['id'] != third]
    room = min((r for r in detail['rooms'] if (r['capacity'] or 0) >= 60), key=lambda r: r['capacity'])
    slot = detail['slots'][0]
    for part in parts:                         # two 90-min parts fill the 180-min interval
        _, data = call(client, 'AC', f'/sessions/{sid}/exams/{part["id"]}/pin', {'slot': slot, 'room_id': room['id']})
        assert not data['placed']['conflicts'], data['placed']
    _, data = call(client, 'AC', f'/sessions/{sid}/exams/{third}/pin', {'slot': slot, 'room_id': room['id']})
    assert not data['placed']['moved']
    assert any('Combined duration (270 min)' in c for c in data['placed']['conflicts'])
    assert str(parts[0]['id']) not in (data['last_run'].get('changes') or {})


# ── Security hardening (SECURITY_AUDIT.md P2-P6) ─────────────────────────

def test_only_the_platform_administrator_names_sessions(tmp_path):
    admin = make_client(tmp_path / 'shared')
    assert call(admin, 'AC', '/config')[1]['can_name_sessions'] is True
    secretary = make_client(tmp_path / 'shared', platform_admin=False)
    assert call(secretary, 'AC', '/config')[1]['can_name_sessions'] is False
    days = {'date_from': '2027-01-25', 'date_to': '2027-02-05'}
    # Secretaries cannot create, rename, edit dates, or delete sessions.
    assert call(secretary, 'AC', '/periods', {**days, 'name': 'Mine'})[0] == 403
    assert call(secretary, 'AC', '/periods', days)[0] == 403
    assert call(secretary, 'AC', '/sessions', {**days, 'name': 'Mine'})[0] == 403
    assert call(secretary, 'AC', '/sessions', {**days, 'name': '  '})[0] == 403
    # Admin creates the session; secretary can open its faculty part, but not rename/edit dates/delete.
    status, data = call(admin, 'AC', '/periods', days)
    assert status == 200 and data['period']['name'] is None
    period = data['period']['id']
    status, data = call(secretary, 'AC', '/sessions', days)
    assert status == 200 and data['session']['name'] is None
    sid = data['session']['id']
    assert call(secretary, 'AC', f'/periods/{period}/dates', {'date_from': '2027-01-25', 'date_to': '2027-02-06'})[0] == 403
    assert call(secretary, 'AC', f'/periods/{period}/delete', {})[0] == 403
    # Renaming, even to nothing, is refused and changes nothing.
    for path in (f'/sessions/{sid}/rename', f'/periods/{period}/rename'):
        status, data = call(secretary, 'AC', path, {'name': 'Renamed'})
        assert status == 403 and 'platform administrator' in data['error']
        assert call(secretary, 'AC', path, {'name': ''})[0] == 403
    assert call(secretary, 'AC', f'/sessions/{sid}')[1]['session']['name'] is None


def test_without_a_platform_admin_check_nobody_names_sessions(tmp_path):
    db = samples.sqlite_db(tmp_path / 'host.db')
    with db() as conn:
        FIXTURE.seed(conn)
    app = Flask(__name__)
    register_plugins(app, services={'is_admin': lambda: True, 'csrf_valid': lambda: True,
                                    'csrf_token': lambda: 't', 'db': db})
    client = app.test_client()
    assert call(client, 'AC', '/config')[1]['can_name_sessions'] is False
    assert call(client, 'AC', '/periods', {'date_from': '2027-01-25', 'date_to': '2027-01-29',
                                           'name': 'Iarna'})[0] == 403


def test_the_loader_guards_every_plugin_route_before_the_plugin_runs(tmp_path):
    from plugins.exam_scheduler import blueprint
    hits = []
    app = Flask(__name__)
    register_plugins(app, services={'is_admin': lambda: False, 'csrf_valid': lambda: True,
                                    'db': samples.sqlite_db(tmp_path / 'g.db')})
    app.before_request_funcs.setdefault(blueprint.name, []).insert(0, lambda: hits.append(1))
    response = app.test_client().get(B + '/config')
    assert response.status_code == 401 and response.get_json()['login'] == '/admin'
    assert app.test_client().get(B + '/public/overview').status_code == 200
    # Admin but no valid CSRF token: reads work, changes are refused.
    client = make_client(tmp_path / 'csrf', csrf=False)
    assert call(client, 'AC', '/config')[0] == 200
    status, data = call(client, 'AC', '/faculties', {'code': 'X', 'name': 'X'})
    assert status == 400 and 'CSRF' in data['error']
    ok = make_client(tmp_path / 'site')
    response = ok.post(B + '/faculties', json={'code': 'X', 'name': 'X'}, headers={'Sec-Fetch-Site': 'cross-site'})
    assert response.status_code == 400
    # No is_admin service at all: nothing is allowed.
    bare = Flask(__name__)
    register_plugins(bare, services={})
    assert bare.test_client().get(B + '/config').status_code == 401


def test_malformed_ids_are_refused_instead_of_crashing(client):
    sid = new_session(client, 'AC', ['ac-cti2-a.csv'])
    detail = call(client, 'AC', f'/sessions/{sid}')[1]
    exam_id, room_id = detail['exams'][0]['id'], detail['rooms'][0]['id']
    pin = f'/sessions/{sid}/exams/{exam_id}/pin'
    assert call(client, 'AC', pin, {'slot': ['08:00-11:00'], 'room_id': None})[0] == 400
    assert call(client, 'AC', pin, {'slot': None, 'room_id': [room_id]})[0] == 400
    assert call(client, 'AC', pin, {'slot': None, 'room_id': True})[0] == 400
    favorite = f'/sessions/{sid}/exams/{exam_id}/favorite'
    assert call(client, 'AC', favorite, {'room_id': [room_id], 'on': True})[0] == 404
    assert call(client, 'AC', favorite, {'room_id': {'id': room_id}, 'on': False})[0] == 404
    retract = f'/sessions/{sid}/retract'
    assert call(client, 'AC', retract, {'exam_ids': [True]})[0] == 400
    assert call(client, 'AC', retract, {'exam_ids': list(range(100000))})[0] == 400
    assert call(client, 'AC', retract, {'exam_ids': [exam_id]})[0] == 200
    assert call(client, 'AC', '/rooms/faculty', {'room_ids': list(range(100000)), 'on': True})[0] == 400
    assert call(client, 'AC', '/rooms/faculty', {'room_ids': [True], 'on': True})[0] == 400
    assert call(client, 'AC', f'/rooms/{room_id}', {'faculties': [['AC']]})[0] == 400
    # Well-formed requests still work.
    assert call(client, 'AC', pin, {'slot': detail['slots'][0], 'room_id': None})[0] == 200
    assert call(client, 'AC', favorite, {'room_id': room_id, 'on': False})[0] == 200


def test_csv_cells_cannot_start_a_formula_even_after_spaces():
    from plugins.exam_scheduler import _cell
    assert _cell(' =HYPERLINK("http://x")') == "' =HYPERLINK(\"http://x\")"
    assert _cell('\t+1') == "'\t+1" and _cell('  @SUM(A1)') == "'  @SUM(A1)"
    assert _cell('=1+1') == "'=1+1"
    assert _cell('Algoritmi - curs') == 'Algoritmi - curs' and _cell(30) == 30 and _cell(None) == ''


def test_the_demo_answers_only_on_localhost(tmp_path):
    from plugins.exam_scheduler import demo
    app = demo.create_app(tmp_path / 'demo.db')
    for base in ('http://localhost', 'http://127.0.0.1:5050', 'http://[::1]:5050', 'http://LOCALHOST:5050'):
        assert app.test_client().get(B + '/config', base_url=base).status_code == 200, base
    for base in ('http://evil.example', 'http://127.0.0.1.evil.example:5050', 'http://localhost.evil:5050'):
        assert app.test_client().get(B + '/config', base_url=base).status_code == 403, base
    # Still passwordless: no login, no CSRF token needed.
    client = app.test_client()
    assert client.post(B + '/faculties', json={'code': 'ZZ', 'name': 'Zed'}).status_code == 200


def test_calendar_problem_handles_utc_freshness_across_dst_fallback():
    from datetime import datetime, timezone
    from plugins.exam_scheduler.availability import calendar_problem
    # 2026-10-25 00:30 UTC is 03:30 EEST; 01:30 UTC is 03:30 EET (1h elapsed, not 0h/2h)
    cal = {'freshness': {'status': 'ok', 'last_success': '2026-10-25T00:30:00Z',
                         'window': {'from': '2026-10-25', 'to': '2026-10-25'}}}
    assert calendar_problem(cal, date(2026, 10, 25), datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc)) is None


def test_import_plan_excludes_removed_exams_from_shared_overflow_and_flags_duration(tmp_path):
    from plugins.exam_scheduler import samples, store
    with samples.sqlite_db(tmp_path / 'imp.db')() as conn:
        store.ensure_schema(conn)
        sid = store.create_session(conn, 'AC', '2027-01-25', '2027-01-29')
        r1 = conn.execute("INSERT INTO exam_rooms (email, name, capacity) VALUES ('r1@u', 'R1', 100)").lastrowid
        conn.execute("INSERT INTO exam_faculty_rooms (faculty_code, room_id) VALUES ('AC', ?)", (r1,))
        rows = [
            {'key': 'k1', 'code': None, 'subject': 'S1', 'professor': 'P1', 'series': 'CTI',
             'groups': ['30221'], 'students': 20, 'duration': 90, 'spacing': 0, 'date': '2027-01-25',
             'specialization': None, 'year': None, 'section': None, 'source_file': 'a.csv'},
            {'key': 'k2', 'code': None, 'subject': 'S2', 'professor': 'P1', 'series': 'CTI',
             'groups': ['30222'], 'students': 20, 'duration': 90, 'spacing': 0, 'date': '2027-01-25',
             'specialization': None, 'year': None, 'section': None, 'source_file': 'a.csv'},
        ]
        store.apply_import(conn, sid, {'a.csv': rows})
        e1, e2 = [e['id'] for e in store.exams(conn, sid)]
        for eid in (e1, e2):
            conn.execute("INSERT INTO exam_assignments (exam_id, date, slot, room_id) VALUES (?, '2027-01-25', '08:00-11:00', ?)", (eid, r1))
        store.confirm(conn, store.get_session(conn, sid))

        # Removing S2 and increasing S1 to 120 min fits 180 min -> no overflow
        plan_ok = store.import_plan(conn, sid, {'a.csv': [{**rows[0], 'duration': 120}]})
        assert plan_ok['moved'] == []
        assert len(plan_ok['removed']) == 1

        # Keeping S2 (90 min) and increasing S1 to 120 min -> 210 > 180 -> duration_exceeded
        plan_over = store.import_plan(conn, sid, {'a.csv': [{**rows[0], 'duration': 120}, rows[1]]})
        assert len(plan_over['moved']) == 2
        assert all(m.get('duration_exceeded') and m.get('outgrown') for m in plan_over['moved'])


def test_overview_does_not_merge_drafts_from_other_faculties_into_sub_slots(tmp_path):
    from plugins.exam_scheduler import samples, store
    with samples.sqlite_db(tmp_path / 'ov.db')() as conn:
        store.ensure_schema(conn)
        s_ac = store.create_session(conn, 'AC', '2027-01-25', '2027-01-29')
        s_ie = store.create_session(conn, 'IE', '2027-01-25', '2027-01-29')
        r1 = conn.execute("INSERT INTO exam_rooms (email, name, capacity) VALUES ('r1@u', 'R1', 100)").lastrowid
        e_ac = store.add_exam(conn, s_ac, {
            'key': 'k1', 'code': None, 'subject': 'S1', 'professor': 'P1', 'series': 'CTI',
            'groups': ['30221'], 'students': 20, 'duration': 60, 'spacing': 0, 'date': '2027-01-25',
            'specialization': None, 'year': None, 'section': None, 'source_file': '(added by hand)',
        })
        e_ie = store.add_exam(conn, s_ie, {
            'key': 'k2', 'code': None, 'subject': 'S2', 'professor': 'P1', 'series': 'IE1',
            'groups': ['101'], 'students': 20, 'duration': 60, 'spacing': 0, 'date': '2027-01-25',
            'specialization': None, 'year': None, 'section': None, 'source_file': '(added by hand)',
        })
        conn.execute("INSERT INTO exam_assignments (exam_id, date, slot, room_id) VALUES (?, '2027-01-25', '08:00-11:00', ?)", (e_ac, r1))
        store.confirm(conn, store.get_session(conn, s_ac))
        conn.execute("INSERT INTO exam_assignments (exam_id, date, slot, room_id) VALUES (?, '2027-01-25', '08:00-11:00', ?)", (e_ie, r1))
        ov = store.overview(conn)
        assert all(item['sub_slot'] is None for item in ov)


def test_admin_only_rooms_and_period_dates_and_faculty_removal_guard(tmp_path):
    admin = make_client(tmp_path / 'shared')
    secretary = make_client(tmp_path / 'shared', platform_admin=False)
    rid = call(admin, 'AC', '/rooms')[1]['rooms'][0]['id']
    assert call(secretary, 'AC', f'/rooms/{rid}', {'capacity': 50})[0] == 403
    assert call(admin, 'AC', f'/rooms/{rid}', {'capacity': 50})[0] == 200

    # Period date extension & shrinking guard
    p_id = call(admin, 'AC', '/periods', {'date_from': '2027-01-25', 'date_to': '2027-01-29'})[1]['period']['id']
    sid = call(secretary, 'AC', f'/periods/{p_id}/open', {})[1]['session']['id']
    call(secretary, 'AC', f'/sessions/{sid}/exams', {
        'subject': 'Algoritmi', 'professor': 'A. Popescu', 'series': 'CTI2-A',
        'date': '2027-01-29', 'students': '30',
    })
    assert call(admin, 'AC', f'/periods/{p_id}/dates', {'date_from': '2027-01-25', 'date_to': '2027-01-28'})[0] == 409
    assert call(admin, 'AC', f'/periods/{p_id}/dates', {'date_from': '2027-01-25', 'date_to': '2027-02-02'})[0] == 200


def test_cross_session_group_clashes_and_selective_confirm_and_inline_edit(tmp_path):
    admin = make_client(tmp_path / 'cs')
    p1 = call(admin, 'AC', '/periods', {'date_from': '2027-01-25', 'date_to': '2027-01-29', 'name': 'Regular'})[1]['period']['id']
    p2 = call(admin, 'AC', '/periods', {'date_from': '2027-01-25', 'date_to': '2027-01-30', 'name': 'Retake'})[1]['period']['id']
    s1 = call(admin, 'AC', f'/periods/{p1}/open', {})[1]['session']['id']
    s2 = call(admin, 'AC', f'/periods/{p2}/open', {})[1]['session']['id']

    call(admin, 'AC', f'/sessions/{s1}/exams', {
        'subject': 'Algoritmi', 'professor': 'A. Popescu', 'series': 'CTI2-A',
        'groups': '30221', 'date': '2027-01-25', 'students': '20',
    })
    call(admin, 'AC', f'/sessions/{s1}/run', {})
    e1 = call(admin, 'AC', f'/sessions/{s1}')[1]['exams'][0]['id']
    # Selective confirm
    st, res = call(admin, 'AC', f'/sessions/{s1}/confirm', {'exam_ids': [e1]})
    assert st == 200 and res['booked'] == 1
    slot1 = res['detail']['exams'][0]['confirmed']['slot']

    # Retake session with same group 30221 on same day must avoid slot1
    call(admin, 'AC', f'/sessions/{s2}/exams', {
        'subject': 'Fizica', 'professor': 'B. Ionescu', 'series': 'CTI2-A',
        'groups': '30221', 'date': '2027-01-25', 'students': '20',
    })
    call(admin, 'AC', f'/sessions/{s2}/run', {})
    d2 = call(admin, 'AC', f'/sessions/{s2}')[1]
    assert d2['exams'][0]['assignment']['slot'] != slot1

    # Inline edit keeping valid booking
    st, ed = call(admin, 'AC', f'/sessions/{s1}/exams/{e1}', {
        'subject': 'Algoritmi II', 'professor': 'A. Popescu', 'series': 'CTI2-A',
        'groups': '30221', 'date': '2027-01-25', 'students': '22',
    })
    assert st == 200 and not ed['booking_released']
    assert ed['detail']['exams'][0]['confirmed'] is not None

    # Inline edit changing day requires confirmation
    st, ed_req = call(admin, 'AC', f'/sessions/{s1}/exams/{e1}', {
        'subject': 'Algoritmi II', 'professor': 'A. Popescu', 'series': 'CTI2-A',
        'groups': '30221', 'date': '2027-01-26', 'students': '22',
    })
    assert st == 409 and ed_req['needs_confirmation'] is True


def test_delete_file_and_professor_warnings(tmp_path):
    admin = make_client(tmp_path / 'df')
    p_id = call(admin, 'AC', '/periods', {'date_from': '2027-01-25', 'date_to': '2027-01-29'})[1]['period']['id']
    s_ac = call(admin, 'AC', f'/periods/{p_id}/open', {})[1]['session']['id']
    s_ie = call(admin, 'IE', f'/periods/{p_id}/open', {})[1]['session']['id']
    call(admin, 'IE', f'/sessions/{s_ie}/exams', {
        'subject': 'Electrotehnica', 'professor': 'A. Popescu', 'series': 'IE1',
        'date': '2027-01-25', 'students': '30',
    })
    st, imp = call(admin, 'AC', f'/sessions/{s_ac}/import', {
        'files': [{'filename': 'cti.csv', 'content': 'disciplina;profesor;data;studenti\nAlgoritmi;Conf. dr. Popescu A.;25.01.2027;30\n'}]
    })
    assert st == 200 and len(imp['warnings']) == 1
    st, rem = call(admin, 'AC', f'/sessions/{s_ac}/files/delete', {'filename': 'cti.csv'})
    assert st == 200 and rem['removed'] == 1
    assert rem['detail']['exams'] == []


def test_demo_role_header_switches_admin_secretary_and_user(tmp_path):
    from plugins.exam_scheduler import demo
    app = demo.create_app(tmp_path / 'demo_roles.db')
    client = app.test_client()
    base = 'http://127.0.0.1:5050'

    # Default / admin
    r = client.get(B + '/config', base_url=base, headers={'X-Demo-Role': 'admin'})
    assert r.status_code == 200 and r.get_json()['can_manage_sessions'] is True and r.get_json()['can_manage_rooms'] is True
    assert client.post(B + '/periods', base_url=base, headers={'X-Demo-Role': 'admin'},
                       json={'date_from': '2027-01-25', 'date_to': '2027-01-29'}).status_code == 200

    # Secretary
    r = client.get(B + '/config', base_url=base, headers={'X-Demo-Role': 'secretary'})
    assert r.status_code == 200 and r.get_json()['can_manage_sessions'] is False and r.get_json()['can_manage_rooms'] is False
    assert client.post(B + '/periods', base_url=base, headers={'X-Demo-Role': 'secretary'},
                       json={'date_from': '2027-02-01', 'date_to': '2027-02-05'}).status_code == 403
    assert client.get(B + '/periods', base_url=base, headers={'X-Demo-Role': 'secretary'}).status_code == 200

    # Normal user
    assert client.get(B + '/config', base_url=base, headers={'X-Demo-Role': 'user'}).status_code == 401


def test_secretary_locked_to_linked_outlook_email_and_cannot_manage_faculties(tmp_path):
    from plugins.exam_scheduler import demo
    app = demo.create_app(tmp_path / 'outlook.db')
    client = app.test_client()
    base = 'http://127.0.0.1:5050'

    # Secretary cannot add/delete faculties or link emails
    assert client.post(B + '/faculties', base_url=base, headers={'X-Demo-Role': 'secretary'},
                       json={'code': 'ZZ', 'name': 'Zed'}).status_code == 403
    assert client.post(B + '/faculties/IE/delete', base_url=base,
                       headers={'X-Demo-Role': 'secretary'}, json={}).status_code == 403
    assert client.post(B + '/faculties/AC/secretaries', base_url=base,
                       headers={'X-Demo-Role': 'secretary'}, json={'email': 'x@utcluj.ro'}).status_code == 403

    # Secretary linked to AC is locked to AC even if they spoof X-Faculty: IE
    cfg = client.get(B + '/config', base_url=base,
                     headers={'X-Demo-Role': 'secretary', 'X-Demo-Email': 'secretariat.ac@utcluj.ro', 'X-Faculty': 'IE'}).get_json()
    assert cfg['locked_faculty'] == 'AC' and cfg['can_manage_faculties'] is False

    # Admin creates a period and opens IE's part; AC secretary cannot access IE's session
    p_id = client.post(B + '/periods', base_url=base, headers={'X-Demo-Role': 'admin'},
                       json={'date_from': '2027-01-25', 'date_to': '2027-01-29'}).get_json()['period']['id']
    ie_sid = client.post(B + f'/periods/{p_id}/open', base_url=base,
                         headers={'X-Demo-Role': 'admin', 'X-Faculty': 'IE'}, json={}).get_json()['session']['id']
    assert client.get(B + f'/sessions/{ie_sid}', base_url=base,
                      headers={'X-Demo-Role': 'secretary', 'X-Demo-Email': 'secretariat.ac@utcluj.ro', 'X-Faculty': 'IE'}).status_code == 403

    # Admin can link and unlink a new Outlook email
    res = client.post(B + '/faculties/AC/secretaries', base_url=base,
                      headers={'X-Demo-Role': 'admin'}, json={'email': 'nou@utcluj.ro'})
    assert res.status_code == 200 and any(s['email'] == 'nou@utcluj.ro' for s in res.get_json()['secretaries'])
    res = client.post(B + '/faculties/AC/secretaries/delete', base_url=base,
                      headers={'X-Demo-Role': 'admin'}, json={'email': 'nou@utcluj.ro'})
    assert res.status_code == 200 and not any(s['email'] == 'nou@utcluj.ro' for s in res.get_json()['secretaries'])


def test_public_overview_shows_only_confirmed_exams_without_auth(tmp_path):
    from plugins.exam_scheduler import demo
    app = demo.create_app(tmp_path / 'pub.db')
    client = app.test_client()
    base = 'http://127.0.0.1:5050'

    p_id = client.post(B + '/periods', base_url=base, headers={'X-Demo-Role': 'admin'},
                       json={'date_from': '2027-01-25', 'date_to': '2027-01-29'}).get_json()['period']['id']
    sid = client.post(B + f'/periods/{p_id}/open', base_url=base,
                      headers={'X-Demo-Role': 'admin', 'X-Faculty': 'AC'}, json={}).get_json()['session']['id']
    client.post(B + f'/sessions/{sid}/import', base_url=base,
                headers={'X-Demo-Role': 'admin', 'X-Faculty': 'AC'},
                json={'files': [{'filename': 'ac-cti2-a.csv', 'content': FIXTURE.read_sample('ac-cti2-a.csv')}]})
    client.post(B + f'/sessions/{sid}/run', base_url=base, headers={'X-Demo-Role': 'admin', 'X-Faculty': 'AC'}, json={})

    # Before confirming: normal user sees 0 exams
    pub0 = client.get(B + '/public/overview', base_url=base, headers={'X-Demo-Role': 'user'})
    assert pub0.status_code == 200 and pub0.get_json()['exams'] == []

    # Confirm 1 exam: normal user sees only that 1 confirmed exam
    e1 = client.get(B + f'/sessions/{sid}', base_url=base,
                    headers={'X-Demo-Role': 'admin', 'X-Faculty': 'AC'}).get_json()['exams'][0]['id']
    client.post(B + f'/sessions/{sid}/confirm', base_url=base,
                headers={'X-Demo-Role': 'admin', 'X-Faculty': 'AC'}, json={'exam_ids': [e1]})
    pub1 = client.get(B + '/public/overview', base_url=base, headers={'X-Demo-Role': 'user'})
    assert pub1.status_code == 200 and len(pub1.get_json()['exams']) == 1
    assert pub1.get_json()['exams'][0]['status'] == 'confirmed'


def test_admin_can_hide_and_unhide_sessions_without_deleting_data(tmp_path):
    from plugins.exam_scheduler import demo
    app = demo.create_app(tmp_path / 'hide.db')
    client = app.test_client()
    base = 'http://127.0.0.1:5050'

    p_id = client.post(B + '/periods', base_url=base, headers={'X-Demo-Role': 'admin'},
                       json={'date_from': '2027-01-25', 'date_to': '2027-01-29', 'name': 'Winter 2027'}).get_json()['period']['id']
    sid = client.post(B + f'/periods/{p_id}/open', base_url=base,
                      headers={'X-Demo-Role': 'admin', 'X-Faculty': 'AC'}, json={}).get_json()['session']['id']
    client.post(B + f'/sessions/{sid}/import', base_url=base,
                headers={'X-Demo-Role': 'admin', 'X-Faculty': 'AC'},
                json={'files': [{'filename': 'ac-cti2-a.csv', 'content': FIXTURE.read_sample('ac-cti2-a.csv')}]})
    client.post(B + f'/sessions/{sid}/run', base_url=base, headers={'X-Demo-Role': 'admin', 'X-Faculty': 'AC'}, json={})
    client.post(B + f'/sessions/{sid}/confirm', base_url=base, headers={'X-Demo-Role': 'admin', 'X-Faculty': 'AC'}, json={})

    # Secretary cannot hide
    assert client.post(B + f'/periods/{p_id}/hide', base_url=base,
                       headers={'X-Demo-Role': 'secretary'}, json={'hidden': True}).status_code == 403

    # Admin hides
    res = client.post(B + f'/periods/{p_id}/hide', base_url=base,
                      headers={'X-Demo-Role': 'admin'}, json={'hidden': True})
    assert res.status_code == 200 and res.get_json()['period']['hidden'] is True

    # Hidden from secretary, overview, and public overview
    assert client.get(B + '/periods', base_url=base, headers={'X-Demo-Role': 'secretary'}).get_json()['periods'] == []
    assert client.get(B + '/overview', base_url=base, headers={'X-Demo-Role': 'secretary'}).get_json()['exams'] == []
    assert client.get(B + '/public/overview', base_url=base, headers={'X-Demo-Role': 'user'}).get_json()['exams'] == []

    # Still visible to admin with include_hidden=1
    admin_periods = client.get(B + '/periods?include_hidden=1', base_url=base,
                               headers={'X-Demo-Role': 'admin'}).get_json()['periods']
    assert len(admin_periods) == 1 and admin_periods[0]['hidden'] is True

    # Unhide restores everything intact
    res = client.post(B + f'/periods/{p_id}/hide', base_url=base,
                      headers={'X-Demo-Role': 'admin'}, json={'hidden': False})
    assert res.status_code == 200 and res.get_json()['period']['hidden'] is False
    assert len(client.get(B + '/public/overview', base_url=base,
                          headers={'X-Demo-Role': 'user'}).get_json()['exams']) > 0



def test_public_and_staff_ics_export_with_guardrails(tmp_path):
    import importlib
    csv_export = importlib.import_module('plugins.exam_scheduler.export')

    from plugins.exam_scheduler.demo import create_app

    app = create_app(db_path=tmp_path / 'ics.db')
    client = app.test_client()
    base = 'http://localhost'

    # Public endpoint works without auth, staff endpoint requires auth.
    assert client.get(B + '/overview.ics', base_url=base, headers={'X-Demo-Role': 'user'}).status_code == 401

    pub = client.get(B + '/public/overview.ics?series=CTI2-A', base_url=base, headers={'X-Demo-Role': 'user'})
    if pub.status_code == 400:
        # No confirmed exams yet in fresh demo; confirm one session's draft or test export helper directly.
        pass

    # Unit-test RFC 5545 formatting, UTC conversion (EET +2h in Jan), escaping, and UTF-8 folding.
    exams = [{
        'id': 42,
        'faculty_code': 'AC',
        'series': 'CTI2-A',
        'date': '2027-01-25',
        'slot': '08:00-11:00',
        'sub_slot': None,
        'room': 'Sala 40',
        'room_name': 'UTCN - Baritiu - Sala 40',
        'building': 'Baritiu',
        'subject': 'Programare, Algoritmi; Structuri de Date și Tehnici Avansate Îmbunătățite',
        'professor': 'Prof. Ștefan Popescu',
        'groups': ['30221', '30222'],
        'session_name': 'Sesiunea de iarnă',
        'status': 'confirmed',
    }]
    resp = csv_export.overview_export_ics(exams, 'test.ics', cal_name='Examene AC')
    assert resp.mimetype == 'text/calendar'
    text = resp.get_data(as_text=True)
    assert '\r\n' in text
    assert 'BEGIN:VCALENDAR\r\n' in text
    assert 'UID:exam-42@timetable.utcluj.ro\r\n' in text
    assert 'DTSTART:20270125T060000Z\r\n' in text
    assert 'DTEND:20270125T090000Z\r\n' in text
    assert 'SUMMARY:Examen: Programare\\, Algoritmi\\; Structuri' in text
    for line in text.split('\r\n'):
        assert len(line.encode('utf-8')) <= 75

    # Test guardrails on /public/overview.ics via fake _public_exams.
    import plugins.exam_scheduler as mod
    orig_public = mod._public_exams
    try:
        many = [{**exams[0], 'id': i + 1} for i in range(18)]
        mod._public_exams = lambda conn: many
        # > 15 without series or q -> 400
        r_unfiltered = client.get(B + '/public/overview.ics', base_url=base, headers={'X-Demo-Role': 'user'})
        assert r_unfiltered.status_code == 400
        # With series -> 200
        r_series = client.get(B + '/public/overview.ics?series=CTI2-A', base_url=base, headers={'X-Demo-Role': 'user'})
        assert r_series.status_code == 200
        # With explicit ids -> 200 and only selected ids
        r_ids = client.get(B + '/public/overview.ics?ids=1,3', base_url=base, headers={'X-Demo-Role': 'user'})
        assert r_ids.status_code == 200
        body_ids = r_ids.get_data(as_text=True)
        assert 'UID:exam-1@timetable.utcluj.ro' in body_ids
        assert 'UID:exam-3@timetable.utcluj.ro' in body_ids
        assert 'UID:exam-2@timetable.utcluj.ro' not in body_ids

        # > 30 even with series -> 400
        too_many = [{**exams[0], 'id': i + 1} for i in range(35)]
        mod._public_exams = lambda conn: too_many
        r_over_30 = client.get(B + '/public/overview.ics?series=CTI2-A', base_url=base, headers={'X-Demo-Role': 'user'})
        assert r_over_30.status_code == 400
    finally:
        mod._public_exams = orig_public

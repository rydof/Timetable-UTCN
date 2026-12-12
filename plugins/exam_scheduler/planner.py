"""One planning run: database + timetable + shared register -> solver -> saved draft."""
from __future__ import annotations

from datetime import date, datetime, timezone

from . import store
from .availability import blocked_slots
from .model import Exam, Problem, Room, norm, room_display, series_unit
from .solver import compare, solve


def exam_units(rows):
    """{exam id: conflict units}. Two exams clash when their units overlap.

    An exam with groups listed is sat by those groups only, so the halves of a
    split series can run at the same time. An exam with no groups is sat by the
    whole series: its units are the series itself plus every group listed for
    that series anywhere in the session, so it clashes with each half too.
    """
    names, members = {}, {}
    for row in rows:
        key = norm(row.get('series') or '')
        names.setdefault(key, row.get('series') or '')
        if row['groups']:
            members.setdefault(key, set()).update(row['groups'])
    units = {}
    for row in rows:
        if row['groups']:
            units[row['id']] = tuple(row['groups'])
        else:
            key = norm(row.get('series') or '')
            units[row['id']] = (series_unit(names[key]),) + tuple(sorted(members.get(key, ())))
    return units


def build_problem(conn, session, inventory, payload, now=None):
    faculty = session['faculty_code']
    slots = store.get_slots(conn)
    rows = store.exams(conn, session['id'])
    units = exam_units(rows)
    exams = [Exam(e['id'], e['key'], e['subject'], e['professor'], units[e['id']], e['students'],
                  date.fromisoformat(e['date']), e['duration'], e['spacing'], e['series'] or '')
             for e in rows]
    room_rows = store.rooms(conn, faculty)
    rooms = [Room(r['id'], room_display(r['name'], r['building']), r['capacity'], r['building'] or '')
             for r in room_rows]
    days = sorted({e.day for e in exams})
    blocked = blocked_slots(room_rows, inventory, payload, days, slots, now)
    for room in room_rows:          # blocked on the Rooms screen: unusable in every interval
        if room['blocked']:
            for day in days:
                for slot in slots:
                    blocked[(room['id'], day, slot)] = (
                        'room_blocked', 'blocked on the Rooms screen', 'a block on the Rooms screen')

    ids = {e.id for e in exams}
    locked, professor_busy = {}, {}
    for booking in store.bookings_in(conn, session['date_from'], session['date_to']):
        if booking['exam_id'] in ids:          # our own confirmed exam: locked in place
            locked[booking['exam_id']] = (booking['slot'], booking['room_id'])
            continue
        who = (f'faculty {booking["faculty_code"]}' if booking['faculty_code'] != faculty
               else f'another {faculty} session')
        day = date.fromisoformat(booking['date'])
        blocked[(booking['room_id'], day, booking['slot'])] = (
            'faculty', f'confirmed by {who} ({booking["subject"]})', who)
        professor_busy[(booking['professor_norm'], day, booking['slot'])] = f'{booking["subject"]} at {who}'

    favorites = store.favorites(conn, faculty)
    problem = Problem(
        exams=exams, rooms=rooms, slots=slots, blocked=blocked, professor_busy=professor_busy,
        pins={k: v for k, v in store.pins(conn, session['id']).items() if k not in locked},
        locked=locked, previous=store.assignments(conn, session['id']),
        favorites={e.id: favorites.get((e.subject_key, e.professor_key), set()) for e in exams},
        shared={r['id']: len(set(r['faculties']) - {faculty}) for r in room_rows
                if set(r['faculties']) - {faculty}})
    return problem


def run(conn, session, inventory, payload, now=None, time_limit=5.0):
    """Plan the session's draft and save it. Returns the run summary."""
    problem = build_problem(conn, session, inventory, payload, now)
    ran_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
    names = {e.id: e.subject for e in problem.exams}
    if not problem.exams:
        return {'status': 'empty', 'ran_at': ran_at}
    result = solve(problem, time_limit=time_limit)
    if result.status == 'pinned_invalid':
        return {'status': 'pinned_invalid', 'ran_at': ran_at,
                'invalid': [{**item, 'subject': names.get(item['exam_id'])} for item in result.invalid]}
    changes = compare(result.placements, problem.previous, [e.id for e in problem.exams])
    summary = {
        'status': 'ok', 'ran_at': ran_at, 'optimal': result.optimal, 'solve_ms': result.solve_ms,
        'unscheduled': [{**u, 'subject': names[u['exam_id']]} for u in result.unscheduled],
        'changes': {str(k): v for k, v in changes.items()},
        'stats': {
            'exams': len(problem.exams), 'scheduled': len(result.placements),
            'moved': sum(1 for c in changes.values() if c['kinds'] not in (['new'],)),
            'favorites': sum(1 for p in result.placements if p.favorite),
            'with_favorites': sum(1 for e in problem.exams if problem.favorites.get(e.id)),
        },
    }
    store.save_run(conn, session['id'], result.placements, summary)
    return summary

"""One planning run: database + timetable + shared register -> solver -> saved draft."""
from __future__ import annotations

from datetime import date, datetime, timezone
import json

from . import store
from .availability import blocked_slots
from .model import Exam, Problem, Room, norm, room_display, series_unit, slot_minutes
from .solver import _clash, compare, room_problems, solve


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
    locked, professor_busy, group_busy = {}, {}, {}
    series_members = {}
    for e in exams:
        if e.series:
            series_members.setdefault(norm(e.series), set()).update(
                u for u in e.groups if not u.startswith('series '))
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
        if booking['faculty_code'] == faculty:
            b_groups = json.loads(booking['groups_json'] or '[]') if booking.get('groups_json') else []
            b_series = (booking.get('series') or '').strip()
            reason = f'{booking["subject"]} at {who}'
            if b_groups:
                for g in b_groups:
                    group_busy[(g, day, booking['slot'])] = reason
            elif b_series:
                group_busy[(series_unit(b_series), day, booking['slot'])] = reason
                for g in series_members.get(norm(b_series), ()):
                    group_busy[(g, day, booking['slot'])] = reason
            if b_series:
                group_busy.setdefault((series_unit(b_series), day, booking['slot']), reason)

    favorites = store.favorites(conn, faculty)
    problem = Problem(
        exams=exams, rooms=rooms, slots=slots, blocked=blocked,
        professor_busy=professor_busy, group_busy=group_busy,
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


def place_now(conn, session, exam_id, inventory, payload, now=None):
    """After a fix (pin) of one exam: put its draft where the fix says when
    that place is free, without a planning run.

    The place is the fixed interval and room; what the fix leaves open comes
    from the current draft when it is still free there, else from the free
    ones (favourite rooms first, then the closest fit). Checked like a run:
    room size and length, the timetable, other faculties' bookings, the
    professor's other bookings, and clashes with the session's other exams in
    their current places (same groups, professor or room).

    Returns {'moved': bool, 'slot', 'room_id', 'conflicts': [reasons]}; with
    conflicts the draft is left as it was (a run is needed).
    """
    problem = build_problem(conn, session, inventory, payload, now)
    exam = problem.exam(exam_id)
    pin = problem.pins.get(exam_id)
    if exam is None or pin is None or exam_id in problem.locked:
        return {'moved': False, 'conflicts': []}
    current = problem.previous.get(exam_id) or (None, None)
    pin_slot, pin_room = pin
    favorites = problem.favorites.get(exam_id) or set()

    def first(preferred, others):
        return ([preferred] if preferred else []) + [o for o in others if o != preferred]

    slots = [pin_slot] if pin_slot else first(current[0], problem.slots)
    by_fit = sorted(problem.rooms, key=lambda r: (r.id not in favorites,
                                                  (r.capacity or 0) < exam.seats, r.capacity or 0))
    rooms = [pin_room] if pin_room else first(current[1], [r.id for r in by_fit])
    others = []
    for other in problem.exams:
        place = problem.locked.get(other.id) or problem.previous.get(other.id)
        if other.id != exam_id and other.day == exam.day and place:
            others.append((other, place))

    def problems(slot, room_id):
        reasons = room_problems(problem, exam, slot, room_id)
        sharing = []                      # the professor's other parts packed in this room and interval
        for other, (other_slot, other_room) in others:
            if other_slot == slot:
                what = _clash(exam, other, room_id, other_room, slot_minutes(slot))
                if what:
                    reasons.append(f'Clashes with "{other.subject}" in {slot} ({what}).')
                elif other_room == room_id:
                    sharing.append(other)
        total = exam.duration + sum(o.duration for o in sharing)
        if sharing and total > slot_minutes(slot):
            reasons.append(f'Combined duration ({total} min) with the other parts in this room exceeds '
                           f'{slot} ({slot_minutes(slot)} min).')
        return reasons

    for slot in slots:
        for room_id in rooms:
            if problems(slot, room_id):
                continue
            moved = (slot, room_id) != tuple(current)
            if moved:
                conn.execute("""INSERT INTO exam_assignments (exam_id, date, slot, room_id) VALUES (?, ?, ?, ?)
                                ON CONFLICT(exam_id) DO UPDATE SET date = excluded.date, slot = excluded.slot,
                                room_id = excluded.room_id""", (exam_id, exam.day.isoformat(), slot, room_id))
                store.placed_by_hand(conn, session['id'], exam_id)
            return {'moved': moved, 'slot': slot, 'room_id': room_id, 'conflicts': []}
    slot = slots[0] if slots else None
    room_id = rooms[0] if rooms else None
    conflicts = []
    if pin_slot and pin_room:
        conflicts = problems(pin_slot, pin_room)
    elif pin_slot:
        if not problem.rooms:
            conflicts = ['The faculty has no rooms yet.']
        elif (exam.professor_key, exam.day, pin_slot) in problem.professor_busy:
            conflicts = [f'{exam.professor} in {pin_slot}: '
                         f'{problem.professor_busy[(exam.professor_key, exam.day, pin_slot)]}']
        elif pin_slot not in problem.slots or exam.duration > slot_minutes(pin_slot):
            conflicts = [f'The exam lasts {exam.duration} min; {pin_slot} is shorter.']
        else:
            conflicts = problems(pin_slot, room_id) if room_id else []
            if not conflicts:
                conflicts = [f'No faculty room is free in {pin_slot} with the seats it needs.']
    elif pin_room:
        room = problem.room(pin_room)
        if room is None:
            conflicts = ["The room is no longer in the faculty's list."]
        elif room.capacity is None:
            conflicts = [f'{room.name} has no capacity filled in.']
        elif room.capacity < exam.seats:
            conflicts = [f'{room.name} has {room.capacity} seats; the exam needs {exam.seats} seats.']
        elif any((problem.blocked.get((pin_room, exam.day, s)) or (None,))[0] == 'room_blocked'
                 for s in problem.slots):
            conflicts = [f'{room.name} is blocked on the Rooms screen.']
        else:
            conflicts = ['The room is not free in any interval that day.']
    return {'moved': False, 'slot': slot, 'room_id': room_id, 'conflicts': conflicts}

"""Concrete reasons for unscheduled exams (the rules in README.md).

Filters run in the order a secretary would check them; the first one that
removes every option is the reason shown.
"""
from __future__ import annotations

from .model import slot_minutes, who_label
from .solver import _seat_text, free_options

SOURCE_NAMES = {'timetable': 'the Timetable', 'unverified': 'unverified availability'}


def _reason(exam, code, message):
    return {'exam_id': exam.id, 'code': code, 'reason': message}


def explain_unscheduled(problem, exam, placements, optimal=True):
    if not problem.rooms:
        return _reason(exam, 'no_rooms', 'The faculty has no rooms yet: add the rooms it may use '
                       'on the Rooms screen (+ Add rooms).')
    sized = [r for r in problem.rooms if r.capacity is not None]
    if not sized:
        return _reason(exam, 'no_capacity',
                       "None of the faculty's rooms has a capacity filled in (Rooms screen).")
    largest = max(sized, key=lambda r: r.capacity)
    if largest.capacity < exam.seats:
        return _reason(exam, 'capacity', f'Needs {_seat_text(exam)}; no faculty room has that many. '
                       f'The largest is {largest.name} with {largest.capacity}.')
    if all(exam.duration > slot_minutes(s) for s in problem.slots):
        return _reason(exam, 'duration', f'It lasts {exam.duration} min, longer than every '
                       'booking interval.')
    fitting = [r for r in sized if r.capacity >= exam.seats]
    busy_slots = [s for s in problem.slots
                  if (exam.professor_key, exam.day, s) in problem.professor_busy]
    if len(busy_slots) == len(problem.slots):
        where = sorted({problem.professor_busy[(exam.professor_key, exam.day, s)] for s in busy_slots})
        if all('another ' in w and ' session' in w for w in where):
            return _reason(exam, 'professor_elsewhere', f'{exam.professor} already has a confirmed exam in '
                           f'every interval of {exam.day.isoformat()}: {"; ".join(where)}.')
        return _reason(exam, 'professor_elsewhere', f'{exam.professor} has an exam at another '
                       f'faculty in every interval of {exam.day.isoformat()}: {"; ".join(where)}.')
    group_busy_slots = [s for s in problem.slots
                        if any((u, exam.day, s) in problem.group_busy for u in exam.groups)]
    if group_busy_slots and len(group_busy_slots) == len(problem.slots):
        where = sorted({problem.group_busy[(u, exam.day, s)]
                        for s in group_busy_slots for u in exam.groups
                        if (u, exam.day, s) in problem.group_busy})
        return _reason(exam, 'group_elsewhere', f'Students already have a confirmed exam in another '
                       f'session in every interval of {exam.day.isoformat()}: {"; ".join(where)}.')
    options = free_options(problem, exam)
    if not options:
        sources = {}
        for slot in problem.slots:
            if slot in busy_slots:
                continue
            for room in fitting:
                blocked = problem.blocked.get((room.id, exam.day, slot))
                if blocked:
                    sources.setdefault(blocked[2], None)
        if list(sources) == [SOURCE_NAMES['unverified']]:
            return _reason(exam, 'unverified', f'Room occupancy for {exam.day.isoformat()} could not '
                           'be verified for the suitable rooms, so they are not used.')
        if list(sources) == ['a block on the Rooms screen']:
            return _reason(exam, 'room_blocked', f'The suitable rooms ({len(fitting)}) are blocked on the Rooms screen.')
        if not sources:
            return _reason(exam, 'duration', f'No interval fits {exam.duration} min when {exam.professor} is free.')
        return _reason(exam, 'rooms_taken', f'The suitable rooms ({len(fitting)}) are occupied in '
                       f'every free interval, by {", ".join(sources)}.')
    return _conflict_reason(problem, exam, options, placements, optimal)


def _conflict_reason(problem, exam, options, placements, optimal):
    same_day = [p for p in placements if p.day == exam.day]
    blockers = {}
    for slot, room_id in options:
        for placed in same_day:
            if placed.slot != slot:
                continue
            other = problem.exam(placed.exam_id)
            common = set(other.groups) & set(exam.groups)
            if common:
                key = who_label(common)
            elif other.professor_key == exam.professor_key and other.subject_key != exam.subject_key:
                key = f'professor {exam.professor}'
            elif placed.room_id == room_id:
                key = 'the suitable rooms'
            else:
                continue
            blockers.setdefault(key, set()).add(other.subject)
    people = [k for k in blockers if k != 'the suitable rooms']
    if people:
        who = ' / '.join(people[:2])
        message = f'{who[0].upper() + who[1:]} has another exam in every free interval.'
    else:
        message = ('The suitable rooms are taken by other exams of the faculty in every '
                   'free interval.')
    if not optimal:
        message += ' (No better plan was found within the time limit.)'
    return _reason(exam, 'conflicts', message)

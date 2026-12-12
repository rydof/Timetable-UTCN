"""Exam-session solver (OR-Tools CP-SAT). No Flask, no database.

The professor has already fixed each exam's day, so the problem splits into
one small model per day: choose a booking interval and a room per exam.

Hard rules (design §6), and where each is enforced:
  1. a room hosts at most one exam per interval          -> AtMostOne per (interval, room)
  2. a group sits at most one exam per interval          -> AtMostOne per (group, interval)
  3. a professor gives at most one *subject* per interval
     (rows with the same subject and professor may run in
     parallel rooms: a series split across rooms)        -> subject indicators per professor
  4. room capacity >= students x (spacing+1)                -> room_problems()
  5. duration fits the interval (<= 180 min)             -> room_problems()
  6. the room is in the faculty's list and has a capacity -> Problem.rooms / room_problems()
  7. the room is free: no timetable booking, availability
     verified, no confirmed booking of another faculty   -> Problem.blocked
  8. pins and confirmed bookings are kept exactly; one
     that cannot be kept stops the run                   -> validate_pins()
Objective, strictly in this order (lexicographic weights):
  1. most exams scheduled
  2. fewest moves against the previous run
  3. most exams in a favourite room
  4. fewest wasted seats (best fit keeps big rooms for big series)
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from ortools.sat.python import cp_model

from .model import slot_minutes, who_label


@dataclass
class Placement:
    exam_id: int
    day: object
    slot: str
    room_id: int
    pinned: bool = False
    locked: bool = False
    favorite: bool = False


@dataclass
class Result:
    status: str                                   # 'ok' | 'pinned_invalid'
    placements: list = field(default_factory=list)
    unscheduled: list = field(default_factory=list)
    invalid: list = field(default_factory=list)   # [{exam_id, kind, reasons}]
    optimal: bool = True
    solve_ms: int = 0


def _seat_text(exam):
    if exam.spacing == 0:
        return f'{exam.seats} seats'
    free = '1 free seat' if exam.spacing == 1 else f'{exam.spacing} free seats'
    return f'{exam.seats} seats ({exam.students} students, {free} between them)'


def room_problems(problem, exam, slot, room_id):
    """Every reason why ``exam`` cannot use ``room_id`` in ``slot`` on its own day."""
    reasons = []
    if slot not in problem.slots:
        return [f'{slot} is no longer a booking interval.']
    room = problem.room(room_id)
    if room is None:
        return ["The room is no longer in the faculty's list."]
    if room.capacity is None:
        reasons.append(f'{room.name} has no capacity filled in.')
    elif room.capacity < exam.seats:
        reasons.append(f'{room.name} has {room.capacity} seats; the exam needs {_seat_text(exam)}.')
    if exam.duration > slot_minutes(slot):
        reasons.append(f'The exam lasts {exam.duration} min; {slot} is shorter.')
    blocked = problem.blocked.get((room_id, exam.day, slot))
    if blocked:
        reasons.append(f'{room.name} in {slot}: {blocked[1]}')
    busy = problem.professor_busy.get((exam.professor_key, exam.day, slot))
    if busy:
        reasons.append(f'{exam.professor} in {slot}: {busy}')
    return reasons


def free_options(problem, exam):
    """(slot, room_id) pairs the exam could use on its own, ignoring pins."""
    return [(slot, room.id) for slot in problem.slots for room in problem.rooms
            if not room_problems(problem, exam, slot, room.id)]


def candidates(problem, exam):
    """Options allowed by the exam's confirmed booking or pin."""
    options = free_options(problem, exam)
    if exam.id in problem.locked:
        return [o for o in options if o == problem.locked[exam.id]]
    slot, room_id = problem.pins.get(exam.id, (None, None))
    return [(s, r) for s, r in options
            if (slot is None or s == slot) and (room_id is None or r == room_id)]


def _clash(a, b, a_room, b_room):
    if a_room == b_room:
        return 'the same room'
    common = set(a.groups) & set(b.groups)
    if common:
        return who_label(common)
    if a.professor_key == b.professor_key and a.subject_key != b.subject_key:
        return f'professor {a.professor}'
    return None


def validate_pins(problem):
    """Pins and confirmed bookings that cannot be honoured, with reasons."""
    invalid = {}

    def add(exam_id, kind, reason):
        entry = invalid.setdefault(exam_id, {'exam_id': exam_id, 'kind': kind, 'reasons': []})
        entry['reasons'].append(reason)

    for exam in problem.exams:
        if exam.id in problem.locked:
            slot, room_id = problem.locked[exam.id]
            for reason in room_problems(problem, exam, slot, room_id):
                add(exam.id, 'confirmed', reason)
        elif exam.id in problem.pins and not candidates(problem, exam):
            slot, room_id = problem.pins[exam.id]
            if slot and room_id:
                for reason in room_problems(problem, exam, slot, room_id):
                    add(exam.id, 'pin', reason)
            elif slot:
                add(exam.id, 'pin', f'No faculty room with {_seat_text(exam)} is free in {slot}.')
            else:
                room = problem.room(room_id)
                if room is None:
                    add(exam.id, 'pin', "The room is no longer in the faculty's list.")
                elif room.capacity is None:
                    add(exam.id, 'pin', f'{room.name} has no capacity filled in.')
                elif room.capacity < exam.seats:
                    add(exam.id, 'pin', f'{room.name} has {room.capacity} seats; '
                                        f'the exam needs {_seat_text(exam)}.')
                else:
                    add(exam.id, 'pin', f'{room.name} is not free in any interval on '
                                        f'{exam.day.isoformat()}.')
                    for slot in problem.slots:
                        for reason in room_problems(problem, exam, slot, room_id):
                            add(exam.id, 'pin', reason)
    fixed = {e.id: problem.locked.get(e.id) or problem.pins.get(e.id) for e in problem.exams}
    full = [e for e in problem.exams if fixed[e.id] and all(fixed[e.id]) and e.id not in invalid]
    for i, a in enumerate(full):
        for b in full[i + 1:]:
            if a.day != b.day or fixed[a.id][0] != fixed[b.id][0]:
                continue
            what = _clash(a, b, fixed[a.id][1], fixed[b.id][1])
            if what:
                add(a.id, 'confirmed' if a.id in problem.locked else 'pin',
                    f'Clashes with fixed exam "{b.subject}" ({what}).')
                add(b.id, 'confirmed' if b.id in problem.locked else 'pin',
                    f'Clashes with fixed exam "{a.subject}" ({what}).')
    return list(invalid.values())


def _solve_day(problem, exams, time_limit, workers):
    """Returns (chosen {exam_id: (slot, room_id)}, optimal) or None if infeasible."""
    model = cp_model.CpModel()
    x = {}
    by_room, by_group, by_prof = {}, {}, {}
    count, keep, fav, waste = [], [], [], []
    max_waste = 0
    for exam in exams:
        options = candidates(problem, exam)
        literals = []
        worst = 0
        for slot, room_id in options:
            literal = model.NewBoolVar(f'{exam.id}:{slot}:{room_id}')
            x[(exam.id, slot, room_id)] = literal
            literals.append(literal)
            by_room.setdefault((slot, room_id), []).append(literal)
            for group in exam.groups:
                by_group.setdefault((group, slot), []).append(literal)
            by_prof.setdefault((exam.professor_key, slot), {}).setdefault(exam.subject_key, []).append(literal)
            extra = problem.room(room_id).capacity - exam.seats
            worst = max(worst, extra)
            waste.append((extra, literal))
            if problem.previous.get(exam.id) == (slot, room_id):
                keep.append(literal)
            if room_id in problem.favorites.get(exam.id, ()):
                fav.append(literal)
        max_waste += worst
        if exam.id in problem.pins or exam.id in problem.locked:
            model.AddExactlyOne(literals)
        elif literals:
            model.AddAtMostOne(literals)
        count.extend(literals)
    for literals in (*by_room.values(), *by_group.values()):
        if len(literals) > 1:
            model.AddAtMostOne(literals)
    for subjects in by_prof.values():
        if len(subjects) > 1:      # one subject per professor and interval
            indicators = []
            for literals in subjects.values():
                teaches = model.NewBoolVar('')
                for literal in literals:
                    model.AddImplication(literal, teaches)
                indicators.append(teaches)
            model.AddAtMostOne(indicators)

    n = len(exams)
    w_fav = max_waste + 1
    w_keep = n * w_fav + max_waste + 1
    w_count = n * w_keep + n * w_fav + max_waste + 1
    model.Maximize(w_count * sum(count) + w_keep * sum(keep) + w_fav * sum(fav)
                   - sum(extra * literal for extra, literal in waste))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_workers = workers
    solver.parameters.random_seed = 7
    status = solver.Solve(model)
    if status == cp_model.INFEASIBLE:
        return None
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError('No plan found within the time limit.')
    chosen = {exam_id: (slot, room_id) for (exam_id, slot, room_id), literal in x.items()
              if solver.Value(literal)}
    return chosen, status == cp_model.OPTIMAL


def solve(problem, time_limit=5.0, workers=8):
    started = time.monotonic()
    invalid = validate_pins(problem)
    if invalid:
        return Result('pinned_invalid', invalid=invalid)

    result = Result('ok')
    days = sorted({e.day for e in problem.exams})
    for day in days:
        exams = [e for e in problem.exams if e.day == day]
        solved = _solve_day(problem, exams, time_limit, workers)
        if solved is None:   # only fixed exams can make a day infeasible
            for exam in exams:
                if exam.id in problem.pins or exam.id in problem.locked:
                    result.invalid.append({
                        'exam_id': exam.id,
                        'kind': 'confirmed' if exam.id in problem.locked else 'pin',
                        'reasons': [f'The fixed exams of {day.isoformat()} cannot all be kept together '
                                    '(they compete for the same rooms or groups).']})
            continue
        chosen, optimal = solved
        result.optimal = result.optimal and optimal
        for exam in exams:
            if exam.id in chosen:
                slot, room_id = chosen[exam.id]
                result.placements.append(Placement(
                    exam.id, day, slot, room_id, pinned=exam.id in problem.pins,
                    locked=exam.id in problem.locked,
                    favorite=room_id in problem.favorites.get(exam.id, ())))
    if result.invalid:
        return Result('pinned_invalid', invalid=result.invalid)

    from .explain import explain_unscheduled
    placed = {p.exam_id for p in result.placements}
    result.unscheduled = [explain_unscheduled(problem, exam, result.placements, result.optimal)
                          for exam in problem.exams if exam.id not in placed]
    result.placements.sort(key=lambda p: (p.day, p.slot, p.room_id))
    result.solve_ms = int((time.monotonic() - started) * 1000)
    return result


def compare(placements, previous, exam_ids):
    """What changed against the previous run, per exam id."""
    if not previous:
        return {}
    now = {p.exam_id: (p.slot, p.room_id) for p in placements}
    changes = {}
    for exam_id in exam_ids:
        before, after = previous.get(exam_id), now.get(exam_id)
        if before == after:
            continue
        if before is None:
            changes[exam_id] = {'kinds': ['new']}
        elif after is None:
            changes[exam_id] = {'kinds': ['unscheduled'], 'from': {'slot': before[0], 'room_id': before[1]}}
        else:
            kinds = [k for k, i in (('time', 0), ('room', 1)) if before[i] != after[i]]
            changes[exam_id] = {'kinds': kinds, 'from': {'slot': before[0], 'room_id': before[1]}}
    return changes

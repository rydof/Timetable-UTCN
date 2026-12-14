"""Exam-session solver (OR-Tools CP-SAT). No Flask, no database.

The professor has already fixed each exam's day, so the problem splits into
one small model per day: choose a booking interval and a room per exam.

Hard rules (README.md, "Rules"), and where each is enforced:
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
  2. most exams in a favourite room
  3. fewest moves against the previous run
  4. parts of one exam (a series split by groups: same subject, professor
     and day) one after the other in the same room, as the professor would
     sit them: short parts in one interval, long ones in consecutive ones;
     the same exam of several series (a common exam) in one interval, in
     parallel rooms
  5. each exam at its series' hour: a series rotates through the intervals
     across its exams, in day order (08:00, 11:00, 14:00, 17:00, 08:00,
     11:00, 14:00, then again), so the evening comes up half as often as a
     daytime hour; it starts at a point of its own (from its name, so every
     run agrees). The nearer an interval to that hour the better; the
     evening, when not the series' hour, a step further. An exam with no
     series prefers the earliest interval.
  6. fewest 3-hour room blocks opened
  7. own rooms before rooms other faculties also list (an early faculty
     leaves the shared halls to the others)
  8. fewest wasted seats (best fit keeps big rooms for big series)
"""
from __future__ import annotations

import time
import zlib
from collections import defaultdict
from dataclasses import dataclass, field

from ortools.sat.python import cp_model

from .model import MAX_DURATION, Problem, norm, parse_slot, slot_minutes, who_label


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
    seen_group_reasons = set()
    for unit in exam.groups:
        g_busy = problem.group_busy.get((unit, exam.day, slot))
        if g_busy and g_busy not in seen_group_reasons:
            seen_group_reasons.add(g_busy)
            reasons.append(f'{who_label({unit})} in {slot}: {g_busy}')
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


def _clash(a, b, a_room, b_room, limit=MAX_DURATION):
    if a_room is not None and a_room == b_room:
        if a.professor_key != b.professor_key:
            return 'the same room'
        if a.duration + b.duration > limit:
            return 'the same room'
    common = set(a.groups) & set(b.groups)
    if common:
        return who_label(common)
    if a.professor_key == b.professor_key and a.subject_key != b.subject_key:
        if a_room is None or b_room is None or a_room != b_room or a.duration + b.duration > limit:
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
    with_slot = [e for e in problem.exams if fixed[e.id] and fixed[e.id][0] and e.id not in invalid]
    by_room = defaultdict(list)
    for e in with_slot:
        if fixed[e.id][1] is not None:
            by_room[(e.day, fixed[e.id][0], fixed[e.id][1])].append(e)
    for (_day, slot, _room_id), group in sorted(by_room.items(), key=lambda item: item[0]):
        if len(group) > 1 and len({e.professor_key for e in group}) == 1:
            total = sum(e.duration for e in group)
            limit = slot_minutes(slot)
            if total > limit:
                for e in group:
                    add(e.id, 'confirmed' if e.id in problem.locked else 'pin',
                        f'Combined duration ({total} min) exceeds {slot} ({limit} min).')
    for i, a in enumerate(with_slot):
        for b in with_slot[i + 1:]:
            if a.day != b.day or fixed[a.id][0] != fixed[b.id][0]:
                continue
            what = _clash(a, b, fixed[a.id][1], fixed[b.id][1], slot_minutes(fixed[a.id][0]))
            if what:
                add(a.id, 'confirmed' if a.id in problem.locked else 'pin',
                    f'Clashes with fixed exam "{b.subject}" ({what}).')
                add(b.id, 'confirmed' if b.id in problem.locked else 'pin',
                    f'Clashes with fixed exam "{a.subject}" ({what}).')
    return list(invalid.values())


def _is_evening(slot):
    parsed = parse_slot(slot)
    return bool(parsed) and parsed[0] >= 17 * 60


def hour_cycle(slots):
    """The hours a series takes in turn: every daytime interval twice for
    each evening one (08, 11, 14, 17, 08, 11, 14)."""
    daytime = [s for s in slots if not _is_evening(s)]
    evening = [s for s in slots if _is_evening(s)]
    return daytime + evening + daytime if daytime else list(slots)


def hour_costs(problem):
    """{exam_id: {slot: cost}}: how far each interval is from the hour the
    exam's series has reached in its rotation (0 = that hour)."""
    order = {s: i for i, s in enumerate(problem.slots)}
    cycle = hour_cycle(problem.slots)
    days = {}
    for exam in problem.exams:
        days.setdefault(norm(exam.series), set()).add(exam.day)
    costs = {}
    for exam in problem.exams:
        key = norm(exam.series)
        if key:
            turn = sorted(days[key]).index(exam.day)
            hour = cycle[(zlib.crc32(key.encode()) + turn) % len(cycle)]
        else:
            hour = problem.slots[0]
        costs[exam.id] = {s: abs(order[s] - order[hour]) + (1 if s != hour and _is_evening(s) else 0)
                          for s in problem.slots}
    return costs


def _consecutive_parts(model, problem, exams, x):
    """Indicators for exams that belong together (same subject and professor,
    no common group):

    - parts of one series (a split exam): one after the other in one room,
      in one interval (short parts, packed) or in two where the second starts
      as the first ends;
    - the same exam of different series (a common exam): in one interval, in
      parallel rooms, as a faculty seats a whole year at once."""
    bounds = {s: parse_slot(s) for s in problem.slots}
    follows = [(a, b) for a in problem.slots for b in problem.slots
               if a == b or (bounds[a] and bounds[b] and bounds[a][1] == bounds[b][0])]
    rooms = {room_id for (_, _, room_id) in x}
    at = {}
    for (exam_id, slot, _), literal in x.items():
        at.setdefault((exam_id, slot), []).append(literal)
    result = []
    pair_count = 0
    for i, first in enumerate(exams):
        for second in exams[i + 1:]:
            if (first.subject_key, first.professor_key) != (second.subject_key, second.professor_key) \
                    or set(first.groups) & set(second.groups):
                continue
            before = len(result)
            if norm(first.series) and norm(second.series) and norm(first.series) != norm(second.series):
                for slot in problem.slots:
                    lits_a, lits_b = at.get((first.id, slot)), at.get((second.id, slot))
                    if lits_a and lits_b:
                        both = model.NewBoolVar('')
                        model.AddBoolOr(lits_a).OnlyEnforceIf(both)
                        model.AddBoolOr(lits_b).OnlyEnforceIf(both)
                        result.append(both)
                if len(result) > before:
                    pair_count += 1
                continue
            for a, b in follows:
                for room_id in rooms:
                    for one, two in ((first, second),) if a == b else ((first, second), (second, first)):
                        lit_a, lit_b = x.get((one.id, a, room_id)), x.get((two.id, b, room_id))
                        if lit_a is None or lit_b is None:
                            continue
                        both = model.NewBoolVar('')
                        model.AddImplication(both, lit_a)
                        model.AddImplication(both, lit_b)
                        result.append(both)
            if len(result) > before:
                pair_count += 1
    return result, pair_count


def _solve_day(problem, exams, time_limit, workers):
    """Returns (chosen {exam_id: (slot, room_id)}, optimal) or None if infeasible."""
    model = cp_model.CpModel()
    x = {}
    by_room_prof, by_group, by_prof_subj_room = {}, {}, {}
    count, keep, fav, waste, early, share = [], [], [], [], [], []
    costs = hour_costs(problem)
    max_waste = max_share = 0
    for exam in exams:
        options = candidates(problem, exam)
        literals = []
        worst = worst_share = 0
        for slot, room_id in options:
            literal = model.NewBoolVar(f'{exam.id}:{slot}:{room_id}')
            x[(exam.id, slot, room_id)] = literal
            literals.append(literal)
            by_room_prof.setdefault((slot, room_id), {}).setdefault(exam.professor_key, []).append((exam, literal))
            for group in exam.groups:
                by_group.setdefault((group, slot), []).append(literal)
            by_prof_subj_room.setdefault((exam.professor_key, slot), {}).setdefault(
                (exam.subject_key, room_id), []).append(literal)
            extra = problem.room(room_id).capacity - exam.seats
            worst = max(worst, extra)
            waste.append((extra, literal))
            others = problem.shared.get(room_id, 0)
            if others:
                share.append((others, literal))
                worst_share = max(worst_share, others)
            if problem.previous.get(exam.id) == (slot, room_id):
                keep.append(literal)
            if room_id in problem.favorites.get(exam.id, ()):
                fav.append(literal)
            cost = costs[exam.id][slot]
            if cost:
                early.append((cost, literal))
        max_waste += worst
        max_share += worst_share
        if exam.id in problem.pins or exam.id in problem.locked:
            model.AddExactlyOne(literals)
        elif literals:
            model.AddAtMostOne(literals)
        count.extend(literals)

    for literals in by_group.values():
        if len(literals) > 1:
            model.AddAtMostOne(literals)

    room_blocks = []
    for (slot, _room_id), prof_map in by_room_prof.items():
        limit = slot_minutes(slot)
        prof_indicators = []
        for prof_items in prof_map.values():
            if len(prof_items) == 1:
                prof_indicators.append(prof_items[0][1])
            else:
                ind = model.NewBoolVar('')
                for _ex, lit in prof_items:
                    model.AddImplication(lit, ind)
                model.Add(sum(ex.duration * lit for ex, lit in prof_items) <= limit)
                prof_indicators.append(ind)
        if len(prof_indicators) > 1:
            model.AddAtMostOne(prof_indicators)
        room_blocks.extend(prof_indicators)

    for pairs in by_prof_subj_room.values():
        if len({subj for subj, _ in pairs}) <= 1:
            continue
        indicators = {}
        for (subj, room_id), literals in pairs.items():
            if len(literals) == 1:
                indicators[(subj, room_id)] = literals[0]
            else:
                ind = model.NewBoolVar('')
                for lit in literals:
                    model.AddImplication(lit, ind)
                indicators[(subj, room_id)] = ind
        items = list(indicators.items())
        for i, ((s1, r1), ind1) in enumerate(items):
            for (s2, r2), ind2 in items[i + 1:]:
                if s1 != s2 and r1 != r2:
                    model.AddBoolOr([ind1.Not(), ind2.Not()])

    together, pair_count = _consecutive_parts(model, problem, exams, x)

    # 2-stage lexicographic solve (avoids 64-bit integer overflow on large days):
    # Stage 1: maximize 1. count, 2. fav, 3. keep, 4. together
    max_tog = pair_count
    max_keep = len(exams)
    max_fav = len(exams)
    w_tog = 1
    w_keep = max_tog + 1
    w_fav = (max_keep + 1) * w_keep
    w_count = (max_fav + 1) * w_fav
    model.Maximize(
        w_count * sum(count)
        + w_fav * sum(fav)
        + w_keep * sum(keep)
        + w_tog * sum(together)
    )

    started = time.monotonic()
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_workers = workers
    solver.parameters.random_seed = 7
    status = solver.Solve(model)
    if status == cp_model.INFEASIBLE:
        return None
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError('No plan found within the time limit.')
    stage1_opt = (status == cp_model.OPTIMAL)
    stage1_chosen = {exam_id: (slot, room_id) for (exam_id, slot, room_id), literal in x.items()
                     if solver.Value(literal)}

    # Stage 2: lock Stage 1 totals, hint Stage 1 assignment, and minimize
    # 5. hour, 6. room_blocks, 7. shared, 8. waste
    v_count = sum(solver.Value(l) for l in count)
    v_fav = sum(solver.Value(l) for l in fav)
    v_keep = sum(solver.Value(l) for l in keep)
    v_tog = sum(solver.Value(l) for l in together)
    model.Add(sum(count) >= v_count)
    model.Add(sum(fav) >= v_fav)
    model.Add(sum(keep) >= v_keep)
    model.Add(sum(together) >= v_tog)
    for lit in x.values():
        model.AddHint(lit, solver.Value(lit))

    w_share = max_waste + 1
    w_block = (max_share + 1) * w_share
    w_hour = (len(exams) + 1) * w_block
    model.Minimize(
        w_hour * sum(cost * literal for cost, literal in early)
        + w_block * sum(room_blocks)
        + w_share * sum(others * literal for others, literal in share)
        + sum(extra * literal for extra, literal in waste)
    )
    elapsed = time.monotonic() - started
    solver2 = cp_model.CpSolver()
    solver2.parameters.max_time_in_seconds = max(0.5, time_limit - elapsed)
    solver2.parameters.num_workers = workers
    solver2.parameters.random_seed = 7
    status2 = solver2.Solve(model)
    if status2 in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        chosen = {exam_id: (slot, room_id) for (exam_id, slot, room_id), literal in x.items()
                  if solver2.Value(literal)}
        return chosen, stage1_opt and (status2 == cp_model.OPTIMAL)
    return stage1_chosen, False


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
            fixed_exams = [e for e in exams if e.id in problem.pins or e.id in problem.locked]
            culprits = set(e.id for e in fixed_exams)
            for candidate in fixed_exams:
                # Chinneck deletion filter: if removing this exam's pin/lock makes the day feasible, it's in the IIS
                sub = Problem(
                    exams=exams,
                    rooms=problem.rooms, slots=problem.slots, blocked=problem.blocked,
                    professor_busy=problem.professor_busy, group_busy=problem.group_busy,
                    pins={k: v for k, v in problem.pins.items() if k in culprits and k != candidate.id},
                    locked={k: v for k, v in problem.locked.items() if k in culprits and k != candidate.id},
                    shared=problem.shared,
                )
                if _solve_day(sub, exams, min(time_limit, 1.0), 1) is None:
                    culprits.discard(candidate.id)
            for exam in fixed_exams:
                if exam.id in culprits:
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

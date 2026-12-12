import itertools
import math
import time
from collections import defaultdict, deque

from plugins.installed.exam_scheduler.room_catalog import room_set_spread


def _to_min(hhmm):
    h, m = map(int, str(hhmm).strip().split(':'))
    return h * 60 + m


def _to_hhmm(minutes):
    return f'{minutes // 60:02d}:{minutes % 60:02d}'


def _overlaps(s1, e1, s2, e2):
    return s1 < e2 and s2 < e1


def _room_allows_faculty(room, exam_faculty):
    fac = str(exam_faculty or '').strip().upper()
    allowed = [str(f).strip().upper() for f in (room.get('allowed_faculties') or []) if str(f).strip()]
    if not fac or not allowed:
        return True
    return fac in allowed


def _build_interval_maps(calendar):
    room_res = defaultdict(list)
    for r in calendar.get('room_reservations') or []:
        room_res[(r['room_id'], r['date'])].append((_to_min(r['start']), _to_min(r['end'])))

    prof_unavail = defaultdict(list)
    for p in calendar.get('professor_unavailability') or []:
        prof_unavail[(p['professor'], p['date'])].append((_to_min(p['start']), _to_min(p['end'])))

    unverified_room = defaultdict(list)
    unverified_global = defaultdict(list)
    for u in calendar.get('unverified_intervals') or []:
        iv = (_to_min(u['start']), _to_min(u['end']))
        if u.get('room_id'):
            unverified_room[(u['room_id'], u['date'])].append(iv)
        else:
            unverified_global[u['date']].append(iv)

    return room_res, prof_unavail, unverified_room, unverified_global


def _build_rejection_map(rejections):
    by_exam = defaultdict(list)
    for rej in rejections or []:
        if not isinstance(rej, dict):
            continue
        eid = rej.get('exam_id')
        if eid:
            by_exam[eid].append(rej)
    return by_exam


def _matches_rejection(rej_list, building, start_str, room_ids):
    for rej in rej_list:
        r_bld = rej.get('building')
        r_start = rej.get('start')
        r_room = rej.get('room_id')
        if r_bld and r_start:
            if building == r_bld and start_str == r_start:
                return True
        elif r_bld:
            if building == r_bld:
                return True
        elif r_start:
            if start_str == r_start:
                return True
        elif r_room:
            if r_room in room_ids:
                return True
    return False


def _pin_room_ids(pin):
    if isinstance(pin.get('room_ids'), list) and pin['room_ids']:
        return [str(r).strip() for r in pin['room_ids'] if str(r).strip()]
    if pin.get('room_id'):
        return [str(pin['room_id']).strip()]
    return []


def _validate_pins(pins, exam_by_id, room_by_id, dates_set, day_start_m, day_end_m,
                   room_res, prof_unavail, unverified_room, unverified_global, rej_by_exam):
    invalid = []
    valid_pins = []

    for pin in pins or []:
        ex_id = pin.get('exam_id')
        rm_ids = _pin_room_ids(pin)
        d_str = pin.get('date')
        s_str = pin.get('start')
        e_str = pin.get('end')
        reasons = []

        exam = exam_by_id.get(ex_id)
        if exam is None:
            reasons.append(f'Pinned exam "{ex_id}" does not exist.')
        elif exam.get('date') and d_str != exam['date']:
            reasons.append(f'Pinned date {d_str} does not match assigned exam date {exam["date"]}.')

        if not rm_ids:
            reasons.append('Pinned assignment has no room_ids specified.')

        rooms_objs = []
        for rm_id in rm_ids:
            rm = room_by_id.get(rm_id)
            if rm is None:
                reasons.append(f'Room "{rm_id}" does not exist.')
            elif rm.get('closed'):
                reasons.append(f'Room {rm_id} is closed.')
            else:
                rooms_objs.append(rm)

        if len(rooms_objs) > 1:
            buildings = {r['building'] for r in rooms_objs}
            if len(buildings) > 1:
                reasons.append(f'Pinned rooms must be in the same building (found: {", ".join(sorted(buildings))}).')

        if d_str not in dates_set:
            reasons.append(f'Date {d_str} is outside the eligible session period.')

        try:
            s_m = _to_min(s_str)
            e_m = _to_min(e_str)
        except Exception:
            s_m, e_m = None, None
            reasons.append('Invalid pinned time interval.')

        if s_m is not None and e_m is not None:
            if e_m <= s_m:
                reasons.append('End time must be after start time.')
            if s_m < day_start_m or e_m > day_end_m:
                reasons.append(f'Pinned interval {s_str}–{e_str} is outside eligible hours ({_to_hhmm(day_start_m)}–{_to_hhmm(day_end_m)}).')

        if exam is not None and rooms_objs:
            mult = max(1, int(exam.get('capacity_multiplier', 1)))
            eff_cap = sum(r['capacity'] // mult for r in rooms_objs)
            if eff_cap < exam['students']:
                reasons.append(
                    f'Pinned room(s) {", ".join(rm_ids)} provide {eff_cap} effective seats '
                    f'({mult}x spacing), but {exam["students"]} students are enrolled.'
                )
            req_eq = set(exam.get('required_equipment') or [])
            ex_fac = exam.get('faculty') or ''
            for r in rooms_objs:
                if not _room_allows_faculty(r, ex_fac):
                    reasons.append(f'Room {r["id"]} is restricted to faculties {", ".join(r["allowed_faculties"])}, so {ex_fac} cannot take exams there.')
                missing_eq = req_eq - set(r.get('equipment') or [])
                if missing_eq:
                    reasons.append(f'Room {r["id"]} is missing required equipment: {", ".join(sorted(missing_eq))}.')

        if s_m is not None and e_m is not None and d_str in dates_set:
            for rm_id in rm_ids:
                if any(_overlaps(s_m, e_m, rs, re) for rs, re in room_res.get((rm_id, d_str), [])):
                    reasons.append(f'Room {rm_id} is reserved during {s_str}–{e_str} on {d_str}.')
                if any(_overlaps(s_m, e_m, us, ue) for us, ue in unverified_room.get((rm_id, d_str), [])):
                    reasons.append(f'Room {rm_id} has unverified availability on {d_str} ({s_str}–{e_str}).')
            if any(_overlaps(s_m, e_m, us, ue) for us, ue in unverified_global.get(d_str, [])):
                reasons.append(f'Live availability is unverified on {d_str} ({s_str}–{e_str}).')
            if exam is not None:
                prof = exam['professor']
                if any(_overlaps(s_m, e_m, ps, pe) for ps, pe in prof_unavail.get((prof, d_str), [])):
                    reasons.append(f'Professor {prof} is unavailable on {d_str} ({s_str}–{e_str}).')
                bld = rooms_objs[0]['building'] if rooms_objs else ''
                if _matches_rejection(rej_by_exam.get(ex_id, []), bld, s_str, set(rm_ids)):
                    reasons.append(f'Pinned assignment conflicts with professor feedback/rejection for {ex_id}.')

        if reasons:
            invalid.append({'exam_id': ex_id, 'reasons': reasons})
        else:
            valid_pins.append({
                'exam_id': ex_id,
                'date': d_str,
                'start': s_str,
                'end': e_str,
                'start_min': s_m,
                'end_min': e_m,
                'room_ids': tuple(rm_ids),
                'building': rooms_objs[0]['building'],
            })

    # Pairwise conflicts among valid pins
    if not invalid and len(valid_pins) > 1:
        conflict_reasons = defaultdict(list)
        for i in range(len(valid_pins)):
            a = valid_pins[i]
            ex_a = exam_by_id[a['exam_id']]
            for j in range(i + 1, len(valid_pins)):
                b = valid_pins[j]
                if a['date'] != b['date'] or not _overlaps(a['start_min'], a['end_min'], b['start_min'], b['end_min']):
                    continue
                ex_b = exam_by_id[b['exam_id']]
                shared_rooms = set(a['room_ids']) & set(b['room_ids'])
                if shared_rooms:
                    r_str = ', '.join(sorted(shared_rooms))
                    conflict_reasons[a['exam_id']].append(f'Room conflict ({r_str}) with pinned exam {b["exam_id"]}.')
                    conflict_reasons[b['exam_id']].append(f'Room conflict ({r_str}) with pinned exam {a["exam_id"]}.')
                if ex_a['professor'] == ex_b['professor']:
                    conflict_reasons[a['exam_id']].append(f'Professor conflict ({ex_a["professor"]}) with pinned exam {b["exam_id"]}.')
                    conflict_reasons[b['exam_id']].append(f'Professor conflict ({ex_b["professor"]}) with pinned exam {a["exam_id"]}.')
                shared_g = set(ex_a['groups']) & set(ex_b['groups'])
                if shared_g:
                    g_str = ', '.join(sorted(shared_g))
                    conflict_reasons[a['exam_id']].append(f'Group conflict ({g_str}) with pinned exam {b["exam_id"]}.')
                    conflict_reasons[b['exam_id']].append(f'Group conflict ({g_str}) with pinned exam {a["exam_id"]}.')

        for ex_id, r_list in conflict_reasons.items():
            invalid.append({'exam_id': ex_id, 'reasons': r_list})

    return invalid, valid_pins


def _generate_building_room_subsets(eq_rooms, students, mult, max_rooms):
    """Generate minimal same-building room subsets ordered by (extra_rooms, proximity_spread, slack)."""
    by_building = defaultdict(list)
    for r in eq_rooms:
        if r['capacity'] // mult > 0:
            by_building[r['building']].append(r)

    subsets = []
    for bld, b_rooms in by_building.items():
        # Sort by capacity desc so we can prune combinations early
        b_sorted = sorted(b_rooms, key=lambda r: (-r['capacity'], r['id']))
        limit_k = min(max_rooms, len(b_sorted))
        for k in range(1, limit_k + 1):
            for comb in itertools.combinations(b_sorted, k):
                eff_caps = [r['capacity'] // mult for r in comb]
                total_eff = sum(eff_caps)
                if total_eff < students:
                    continue
                # Minimal subset check: removing the smallest room must drop below students
                if k > 1 and (total_eff - min(eff_caps)) >= students:
                    continue
                spread = room_set_spread(comb)
                slack = total_eff - students
                rm_ids = tuple(sorted(r['id'] for r in comb))
                subsets.append((rm_ids, bld, k - 1, spread, slack))

    subsets.sort(key=lambda x: (x[2], x[3], x[4], x[0]))
    return subsets


def _compute_static_domain(exam, rooms, day_start_m, day_end_m, block_m,
                           room_res, prof_unavail, unverified_room, unverified_global,
                           pinned_by_room, pinned_by_prof, pinned_by_group, rej_list):
    open_rooms = [r for r in rooms if not r.get('closed')]
    if not open_rooms:
        return [], ['All rooms are currently closed.']

    ex_fac = exam.get('faculty') or ''
    fac_rooms = [r for r in open_rooms if _room_allows_faculty(r, ex_fac)]
    if not fac_rooms:
        return [], [f'No open room is permitted for faculty {ex_fac}.']

    req_eq = set(exam.get('required_equipment') or [])
    eq_rooms = [r for r in fac_rooms if req_eq <= set(r.get('equipment') or [])]
    if not eq_rooms:
        return [], [f'No open room has the required equipment: {", ".join(sorted(req_eq))}.']

    mult = max(1, int(exam.get('capacity_multiplier', 1)))
    max_rooms = int(exam.get('max_rooms', 1)) if exam.get('allow_multi_room') else 1
    subsets = _generate_building_room_subsets(eq_rooms, exam['students'], mult, max_rooms)
    if not subsets:
        req_seats = exam['students'] * mult
        if max_rooms == 1:
            max_cap = max(r['capacity'] for r in eq_rooms)
            return [], [f'No single open room fits {req_seats} required seats ({exam["students"]} students x {mult} spacing; max room capacity is {max_cap}).']
        return [], [f'No combination of up to {max_rooms} rooms in the same building provides {req_seats} required seats ({exam["students"]} students x {mult} spacing).']

    d_str = exam['date']
    dur = max(1, math.ceil(exam['duration_minutes'] / block_m)) * block_m
    prof = exam['professor']
    groups = exam['groups']

    candidates = []
    rejected_hits = 0
    s_m = day_start_m
    while s_m + dur <= day_end_m:
        e_m = s_m + dur
        s_str = _to_hhmm(s_m)
        prof_blocked = (
            any(_overlaps(s_m, e_m, ps, pe) for ps, pe in prof_unavail.get((prof, d_str), []))
            or any(_overlaps(s_m, e_m, ps, pe) for ps, pe in pinned_by_prof.get((prof, d_str), []))
        )
        group_blocked = any(
            any(_overlaps(s_m, e_m, gs, ge) for gs, ge in pinned_by_group.get((g, d_str), []))
            for g in groups
        )
        unverified_all = any(_overlaps(s_m, e_m, us, ue) for us, ue in unverified_global.get(d_str, []))

        if not prof_blocked and not group_blocked and not unverified_all:
            for rm_ids, bld, extra_rm, spread, slack in subsets:
                if _matches_rejection(rej_list, bld, s_str, set(rm_ids)):
                    rejected_hits += 1
                    continue
                room_busy = False
                for rm_id in rm_ids:
                    if (
                        any(_overlaps(s_m, e_m, rs, re) for rs, re in room_res.get((rm_id, d_str), []))
                        or any(_overlaps(s_m, e_m, us, ue) for us, ue in unverified_room.get((rm_id, d_str), []))
                        or any(_overlaps(s_m, e_m, ps, pe) for ps, pe in pinned_by_room.get((rm_id, d_str), []))
                    ):
                        room_busy = True
                        break
                if not room_busy:
                    candidates.append((s_m, e_m, rm_ids, bld, extra_rm, spread, slack))
        s_m += block_m

    if not candidates:
        if rejected_hits > 0:
            return [], ['All otherwise-valid 3-hour slots/buildings were excluded by professor feedback rejections.']
        return [], [f'No available 3-hour slot on {d_str} without room reservations, professor unavailability, or unverified intervals.']

    return candidates, []


def _solve_day_component(comp_exams, domains_by_exam, prev_by_exam, deadline):
    """Exact Branch-and-Bound for a single connected component on a fixed day."""
    n = len(comp_exams)
    exam_map = {ex['id']: ex for ex in comp_exams}
    exam_ids = list(exam_map.keys())

    def _matches_prev(eid, cand):
        prev = prev_by_exam.get(eid)
        if prev is None:
            return False
        s_m, _, rm_ids, _, _, _, _ = cand
        return prev['start_min'] == s_m and prev['room_ids'] == rm_ids

    def _run_greedy(order_ids):
        assign = {}
        used_room = defaultdict(list)
        used_prof = defaultdict(list)
        used_group = defaultdict(list)
        for eid in order_ids:
            ex = exam_map[eid]
            prof = ex['professor']
            groups = ex['groups']
            best_cand = None
            best_key = None
            for cand in domains_by_exam[eid]:
                s_m, e_m, rm_ids, _, extra_rm, spread, slack = cand
                if any(any(_overlaps(s_m, e_m, rs, re) for rs, re in used_room[rm]) for rm in rm_ids):
                    continue
                if any(_overlaps(s_m, e_m, ps, pe) for ps, pe in used_prof[prof]):
                    continue
                if any(any(_overlaps(s_m, e_m, gs, ge) for gs, ge in used_group[g]) for g in groups):
                    continue
                diff_pen = 0 if _matches_prev(eid, cand) else 1
                key = (diff_pen, extra_rm, spread, slack, s_m, rm_ids)
                if best_key is None or key < best_key:
                    best_key = key
                    best_cand = cand
            if best_cand is not None:
                s_m, e_m, rm_ids, _, _, _, _ = best_cand
                assign[eid] = best_cand
                for rm in rm_ids:
                    used_room[rm].append((s_m, e_m))
                used_prof[prof].append((s_m, e_m))
                for g in groups:
                    used_group[g].append((s_m, e_m))
        return assign

    def _score_assign(assign):
        diffs = 0
        extra_rooms = 0
        spread_sum = 0
        slack_sum = 0
        for eid, cand in assign.items():
            _, _, _, _, extra_rm, spread, slack = cand
            if eid in prev_by_exam and not _matches_prev(eid, cand):
                diffs += 1
            extra_rooms += extra_rm
            spread_sum += spread
            slack_sum += slack
        return (len(assign), -diffs, -extra_rooms, -spread_sum, -slack_sum)

    orders = [
        sorted(exam_ids, key=lambda eid: len(domains_by_exam[eid])),
        sorted(exam_ids, key=lambda eid: (-exam_map[eid]['students'] * exam_map[eid].get('capacity_multiplier', 1), len(domains_by_exam[eid]))),
        sorted(exam_ids, key=lambda eid: (0 if eid in prev_by_exam else 1, len(domains_by_exam[eid]))),
    ]
    best_assign = {}
    best_score = (-1, -10**9, -10**9, -10**9, -10**9)
    for ord_ids in orders:
        cand_a = _run_greedy(ord_ids)
        sc = _score_assign(cand_a)
        if sc > best_score:
            best_score = sc
            best_assign = cand_a

    # Early exit if all exams scheduled with 0 diffs, 0 extra rooms, 0 spread
    if best_score[:4] == (n, 0, 0, 0):
        return best_assign, True

    used_room = defaultdict(list)
    used_prof = defaultdict(list)
    used_group = defaultdict(list)
    cur_assign = {}
    timed_out = False

    def _is_valid(eid, cand):
        s_m, e_m, rm_ids, _, _, _, _ = cand
        ex = exam_map[eid]
        for rm in rm_ids:
            if any(_overlaps(s_m, e_m, rs, re) for rs, re in used_room[rm]):
                return False
        if any(_overlaps(s_m, e_m, ps, pe) for ps, pe in used_prof[ex['professor']]):
            return False
        for g in ex['groups']:
            if any(_overlaps(s_m, e_m, gs, ge) for gs, ge in used_group[g]):
                return False
        return True

    def _search(remaining_ids, cur_diffs, cur_extra, cur_spread, cur_slack):
        nonlocal best_assign, best_score, timed_out
        if time.monotonic() > deadline:
            timed_out = True
            return

        if not remaining_ids:
            sc = (len(cur_assign), -cur_diffs, -cur_extra, -cur_spread, -cur_slack)
            if sc > best_score:
                best_score = sc
                best_assign = dict(cur_assign)
            return

        feasible_map = {}
        for eid in remaining_ids:
            cands = [c for c in domains_by_exam[eid] if _is_valid(eid, c)]
            if cands:
                feasible_map[eid] = cands

        ub_sched = len(cur_assign) + len(feasible_map)
        if ub_sched < best_score[0]:
            return
        if not feasible_map:
            sc = (len(cur_assign), -cur_diffs, -cur_extra, -cur_spread, -cur_slack)
            if sc > best_score:
                best_score = sc
                best_assign = dict(cur_assign)
            return

        next_eid = min(feasible_map.keys(), key=lambda eid: (len(feasible_map[eid]), -exam_map[eid]['students']))
        ex = exam_map[next_eid]
        rest_ids = [eid for eid in remaining_ids if eid != next_eid]

        ordered_cands = sorted(
            feasible_map[next_eid],
            key=lambda c: (0 if _matches_prev(next_eid, c) else 1, c[4], c[5], c[6], c[0]),
        )
        for cand in ordered_cands:
            s_m, e_m, rm_ids, _, extra_rm, spread, slack = cand
            diff_inc = 1 if (next_eid in prev_by_exam and not _matches_prev(next_eid, cand)) else 0

            cur_assign[next_eid] = cand
            for rm in rm_ids:
                used_room[rm].append((s_m, e_m))
            used_prof[ex['professor']].append((s_m, e_m))
            for g in ex['groups']:
                used_group[g].append((s_m, e_m))

            _search(rest_ids, cur_diffs + diff_inc, cur_extra + extra_rm, cur_spread + spread, cur_slack + slack)

            for g in ex['groups']:
                used_group[g].pop()
            used_prof[ex['professor']].pop()
            for rm in rm_ids:
                used_room[rm].pop()
            del cur_assign[next_eid]

            if timed_out:
                return

        if len(cur_assign) + len(rest_ids) >= best_score[0]:
            _search(rest_ids, cur_diffs, cur_extra, cur_spread, cur_slack)

    _search(exam_ids, 0, 0, 0, 0)
    return best_assign, (not timed_out)


def solve_schedule(exams, rooms, calendar, pins=None, rejections=None, previous_schedule=None, time_limit_sec=2.0):
    """Exact Branch-and-Bound solver for pre-assigned exam days and 3-hour room/time slots."""
    exam_by_id = {ex['id']: ex for ex in exams}
    room_by_id = {rm['id']: rm for rm in rooms}
    dates = list(calendar.get('dates') or sorted({ex['date'] for ex in exams if ex.get('date')}))
    dates_set = set(dates)
    day_start_m = _to_min(calendar.get('day_start', '08:00'))
    day_end_m = _to_min(calendar.get('day_end', '20:00'))
    block_m = int(calendar.get('slot_step_minutes', 180))

    room_res, prof_unavail, unverified_room, unverified_global = _build_interval_maps(calendar)
    rej_by_exam = _build_rejection_map(rejections)

    # 1. Validate pins
    invalid_pins, valid_pins = _validate_pins(
        pins, exam_by_id, room_by_id, dates_set, day_start_m, day_end_m,
        room_res, prof_unavail, unverified_room, unverified_global, rej_by_exam,
    )
    if invalid_pins:
        return {
            'status': 'invalid_pins',
            'optimal': False,
            'invalid_pins': invalid_pins,
            'scheduled': [],
            'unscheduled': [],
            'stats': {
                'total_exams': len(exams),
                'scheduled_count': 0,
                'unscheduled_count': len(exams),
                'multi_room_count': 0,
                'spaced_count': 0,
                'changes_count': 0,
            },
        }

    pinned_ids = {p['exam_id'] for p in valid_pins}
    pinned_by_room = defaultdict(list)
    pinned_by_prof = defaultdict(list)
    pinned_by_group = defaultdict(list)

    for p in valid_pins:
        ex = exam_by_id[p['exam_id']]
        d_str = p['date']
        iv = (p['start_min'], p['end_min'])
        for rm_id in p['room_ids']:
            pinned_by_room[(rm_id, d_str)].append(iv)
        pinned_by_prof[(ex['professor'], d_str)].append(iv)
        for g in ex['groups']:
            pinned_by_group[(g, d_str)].append(iv)

    prev_by_exam = {}
    for item in previous_schedule or []:
        eid = item.get('exam_id')
        if not eid:
            continue
        rm_ids = tuple(sorted(_pin_room_ids(item)))
        if item.get('start') and rm_ids:
            prev_by_exam[eid] = {
                'date': item.get('date'),
                'start': item['start'],
                'end': item.get('end'),
                'room_ids': rm_ids,
                'building': item.get('building', ''),
                'start_min': _to_min(item['start']),
            }

    # 2. Static domains for unpinned exams
    domains_by_exam = {}
    static_unscheduled = {}
    active_by_date = defaultdict(list)

    for ex in exams:
        if ex['id'] in pinned_ids:
            continue
        dom, reasons = _compute_static_domain(
            ex, rooms, day_start_m, day_end_m, block_m,
            room_res, prof_unavail, unverified_room, unverified_global,
            pinned_by_room, pinned_by_prof, pinned_by_group, rej_by_exam.get(ex['id'], []),
        )
        if not dom:
            static_unscheduled[ex['id']] = reasons
        else:
            domains_by_exam[ex['id']] = dom
            active_by_date[ex['date']].append(ex)

    # 3. Decompose each day into connected components and solve
    deadline = time.monotonic() + max(0.1, float(time_limit_sec))
    all_optimal = True
    chosen = {}

    for d_str in sorted(active_by_date.keys()):
        day_exams = active_by_date[d_str]
        adj = defaultdict(set)
        by_group = defaultdict(list)
        by_prof = defaultdict(list)
        by_room = defaultdict(list)
        for ex in day_exams:
            eid = ex['id']
            for g in ex['groups']:
                by_group[g].append(eid)
            by_prof[ex['professor']].append(eid)
            for cand in domains_by_exam[eid]:
                for rm_id in cand[2]:
                    by_room[rm_id].append(eid)

        for bucket in list(by_group.values()) + list(by_prof.values()) + list(by_room.values()):
            for i in range(len(bucket)):
                for j in range(i + 1, len(bucket)):
                    adj[bucket[i]].add(bucket[j])
                    adj[bucket[j]].add(bucket[i])

        visited = set()
        for ex in day_exams:
            eid = ex['id']
            if eid in visited:
                continue
            comp = []
            q = deque([eid])
            visited.add(eid)
            while q:
                cur = q.popleft()
                comp.append(exam_by_id[cur])
                for nxt in adj[cur]:
                    if nxt not in visited:
                        visited.add(nxt)
                        q.append(nxt)
            comp_assign, comp_opt = _solve_day_component(comp, domains_by_exam, prev_by_exam, deadline)
            chosen.update(comp_assign)
            if not comp_opt:
                all_optimal = False

    # 4. Build output
    scheduled_raw = []
    for p in valid_pins:
        scheduled_raw.append((p['exam_id'], p['date'], p['start'], p['end'], list(p['room_ids']), p['building'], True))
    for eid, cand in chosen.items():
        s_m, e_m, rm_ids, bld, _, _, _ = cand
        scheduled_raw.append((eid, exam_by_id[eid]['date'], _to_hhmm(s_m), _to_hhmm(e_m), list(rm_ids), bld, False))

    scheduled_out = []
    changes_count = 0
    multi_room_count = 0
    spaced_count = 0

    for eid, d_str, s_str, e_str, rm_ids, bld, is_pinned in scheduled_raw:
        ex = exam_by_id[eid]
        mult = max(1, int(ex.get('capacity_multiplier', 1)))
        alloc_cap = sum(room_by_id[r]['capacity'] for r in rm_ids)
        eff_seats = sum(room_by_id[r]['capacity'] // mult for r in rm_ids)
        if len(rm_ids) > 1:
            multi_room_count += 1
        if mult > 1:
            spaced_count += 1

        rm_tuple = tuple(sorted(rm_ids))
        prev = prev_by_exam.get(eid)
        if prev is None:
            diff = 'newly_scheduled' if previous_schedule is not None else 'unchanged'
            prev_info = None
        else:
            time_diff = (prev['date'] != d_str or prev['start'] != s_str)
            room_diff = (prev['room_ids'] != rm_tuple)
            if time_diff and room_diff:
                diff = 'both_changed'
            elif time_diff:
                diff = 'time_changed'
            elif room_diff:
                diff = 'room_changed'
            else:
                diff = 'unchanged'
            prev_info = {
                'date': prev['date'],
                'start': prev['start'],
                'end': prev['end'],
                'room_ids': list(prev['room_ids']),
                'room_id': ' + '.join(prev['room_ids']),
                'building': prev['building'],
            }
            if diff != 'unchanged':
                changes_count += 1

        scheduled_out.append({
            'exam_id': eid,
            'subject': ex['subject'],
            'faculty': ex.get('faculty') or '',
            'groups': ex['groups'],
            'professor': ex['professor'],
            'students': ex['students'],
            'duration_minutes': ex['duration_minutes'],
            'capacity_multiplier': mult,
            'required_seats': ex['students'] * mult,
            'allow_multi_room': bool(ex.get('allow_multi_room')),
            'max_rooms': int(ex.get('max_rooms', 1)),
            'date': d_str,
            'start': s_str,
            'end': e_str,
            'room_ids': rm_ids,
            'room_id': ' + '.join(rm_ids),
            'building': bld,
            'allocated_capacity': alloc_cap,
            'effective_seats': eff_seats,
            'pinned': is_pinned,
            'diff': diff,
            'previous': prev_info,
        })

    scheduled_out.sort(key=lambda x: (x['date'], x['start'], x['building'], x['room_id'], x['exam_id']))

    unscheduled_out = []
    for ex in exams:
        eid = ex['id']
        if eid in pinned_ids or eid in chosen:
            continue
        reasons = static_unscheduled.get(eid)
        if not reasons:
            reasons = [f'All eligible 3-hour slots on {ex["date"]} conflicted dynamically (room, professor, or student group) with other scheduled exams.']
        unscheduled_out.append({
            'exam_id': eid,
            'subject': ex['subject'],
            'faculty': ex.get('faculty') or '',
            'date': ex['date'],
            'groups': ex['groups'],
            'professor': ex['professor'],
            'students': ex['students'],
            'capacity_multiplier': ex.get('capacity_multiplier', 1),
            'reasons': reasons,
        })

    return {
        'status': 'ok',
        'optimal': all_optimal,
        'invalid_pins': [],
        'scheduled': scheduled_out,
        'unscheduled': unscheduled_out,
        'stats': {
            'total_exams': len(exams),
            'scheduled_count': len(scheduled_out),
            'unscheduled_count': len(unscheduled_out),
            'multi_room_count': multi_room_count,
            'spaced_count': spaced_count,
            'changes_count': changes_count,
        },
    }

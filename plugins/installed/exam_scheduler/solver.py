import time
from collections import defaultdict, deque


def _to_min(hhmm):
    h, m = map(int, str(hhmm).strip().split(':'))
    return h * 60 + m


def _to_hhmm(minutes):
    return f'{minutes // 60:02d}:{minutes % 60:02d}'


def _overlaps(s1, e1, s2, e2):
    return s1 < e2 and s2 < e1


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


def _validate_pins(pins, exam_by_id, room_by_id, dates_set, day_start_m, day_end_m,
                   room_res, prof_unavail, unverified_room, unverified_global):
    invalid = []
    valid_pins = []

    for pin in pins or []:
        ex_id = pin.get('exam_id')
        rm_id = pin.get('room_id')
        d_str = pin.get('date')
        s_str = pin.get('start')
        e_str = pin.get('end')
        reasons = []

        exam = exam_by_id.get(ex_id)
        if exam is None:
            reasons.append(f'Examenul fixat "{ex_id}" nu există în lista de examene.')
        room = room_by_id.get(rm_id)
        if room is None:
            reasons.append(f'Sala "{rm_id}" nu există.')
        elif room.get('closed'):
            reasons.append(f'Sala {rm_id} este închisă.')

        if d_str not in dates_set:
            reasons.append(f'Data {d_str} nu este în perioada eligibilă.')

        try:
            s_m = _to_min(s_str)
            e_m = _to_min(e_str)
        except Exception:
            s_m, e_m = None, None
            reasons.append('Interval orar invalid.')

        if s_m is not None and e_m is not None:
            if e_m <= s_m:
                reasons.append('Ora de sfârșit trebuie să fie după ora de început.')
            if s_m < day_start_m or e_m > day_end_m:
                reasons.append(f'Intervalul {s_str}–{e_str} depășește orele eligibile ({_to_hhmm(day_start_m)}–{_to_hhmm(day_end_m)}).')
            if exam is not None and (e_m - s_m) != exam['duration_minutes']:
                reasons.append(f'Durata fixată ({e_m - s_m} min) nu corespunde duratei examenului ({exam["duration_minutes"]} min).')

        if exam is not None and room is not None:
            if room['capacity'] < exam['students']:
                reasons.append(f'Sala {rm_id} are {room["capacity"]} locuri, dar examenul are {exam["students"]} studenți.')
            missing_eq = set(exam.get('required_equipment') or []) - set(room.get('equipment') or [])
            if missing_eq:
                reasons.append(f'Sălii {rm_id} îi lipsesc dotările necesare: {", ".join(sorted(missing_eq))}.')

        if s_m is not None and e_m is not None and d_str in dates_set:
            if rm_id and any(_overlaps(s_m, e_m, rs, re) for rs, re in room_res.get((rm_id, d_str), [])):
                reasons.append(f'Sala {rm_id} este rezervată în intervalul {s_str}–{e_str} pe {d_str}.')
            if rm_id and any(_overlaps(s_m, e_m, us, ue) for us, ue in unverified_room.get((rm_id, d_str), [])):
                reasons.append(f'Disponibilitatea sălii {rm_id} este neverificată pe {d_str} ({s_str}–{e_str}).')
            if any(_overlaps(s_m, e_m, us, ue) for us, ue in unverified_global.get(d_str, [])):
                reasons.append(f'Disponibilitatea live este neverificată pe {d_str} ({s_str}–{e_str}).')
            if exam is not None:
                prof = exam['professor']
                if any(_overlaps(s_m, e_m, ps, pe) for ps, pe in prof_unavail.get((prof, d_str), [])):
                    reasons.append(f'Profesorul {prof} este indisponibil pe {d_str} ({s_str}–{e_str}).')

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
                'room_id': rm_id,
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
                if a['room_id'] == b['room_id']:
                    conflict_reasons[a['exam_id']].append(f'Conflict de sală ({a["room_id"]}) cu examenul fixat {b["exam_id"]}.')
                    conflict_reasons[b['exam_id']].append(f'Conflict de sală ({b["room_id"]}) cu examenul fixat {a["exam_id"]}.')
                if ex_a['professor'] == ex_b['professor']:
                    conflict_reasons[a['exam_id']].append(f'Conflict de profesor ({ex_a["professor"]}) cu examenul fixat {b["exam_id"]}.')
                    conflict_reasons[b['exam_id']].append(f'Conflict de profesor ({ex_b["professor"]}) cu examenul fixat {a["exam_id"]}.')
                shared_g = set(ex_a['groups']) & set(ex_b['groups'])
                if shared_g:
                    g_str = ', '.join(sorted(shared_g))
                    conflict_reasons[a['exam_id']].append(f'Conflict de grupă ({g_str}) cu examenul fixat {b["exam_id"]}.')
                    conflict_reasons[b['exam_id']].append(f'Conflict de grupă ({g_str}) cu examenul fixat {a["exam_id"]}.')

        for ex_id, r_list in conflict_reasons.items():
            invalid.append({'exam_id': ex_id, 'reasons': r_list})

    return invalid, valid_pins


def _compute_static_domain(exam, rooms, dates, day_start_m, day_end_m, step_m,
                           room_res, prof_unavail, unverified_room, unverified_global,
                           pinned_by_room, pinned_by_prof, pinned_by_group):
    open_rooms = [r for r in rooms if not r.get('closed')]
    if not open_rooms:
        return [], ['Toate sălile sunt închise.']

    cap_rooms = [r for r in open_rooms if r['capacity'] >= exam['students']]
    if not cap_rooms:
        max_cap = max(r['capacity'] for r in open_rooms)
        return [], [f'Nicio sală deschisă nu are capacitate suficientă ({exam["students"]} studenți > maxim {max_cap} locuri).']

    req_eq = set(exam.get('required_equipment') or [])
    eq_rooms = [r for r in cap_rooms if req_eq <= set(r.get('equipment') or [])]
    if not eq_rooms:
        return [], [f'Nicio sală cu capacitate suficientă nu are dotările necesare: {", ".join(sorted(req_eq))}.']

    dur = exam['duration_minutes']
    prof = exam['professor']
    groups = exam['groups']
    candidates = []

    for d_idx, d_str in enumerate(dates):
        s_m = day_start_m
        while s_m + dur <= day_end_m:
            e_m = s_m + dur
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
                for r in eq_rooms:
                    rm_id = r['id']
                    if any(_overlaps(s_m, e_m, rs, re) for rs, re in room_res.get((rm_id, d_str), [])):
                        continue
                    if any(_overlaps(s_m, e_m, us, ue) for us, ue in unverified_room.get((rm_id, d_str), [])):
                        continue
                    if any(_overlaps(s_m, e_m, ps, pe) for ps, pe in pinned_by_room.get((rm_id, d_str), [])):
                        continue
                    candidates.append((d_idx, s_m, e_m, rm_id, r['capacity'] - exam['students']))
            s_m += step_m

    if not candidates:
        return [], ['Nu există niciun interval disponibil fără suprapuneri cu rezervările sălilor, indisponibilitatea profesorului sau intervalele neverificate.']
    return candidates, []


def _waterfill_penalty_lb(group_counts_by_day, remaining_exams, domains_by_exam, num_days):
    """Tight admissible lower bound on additional same-day penalties."""
    # For each group, count how many remaining exams it has and how many distinct days they can use
    rem_by_group = defaultdict(int)
    days_by_group = defaultdict(set)
    for ex_id in remaining_exams:
        dom = domains_by_exam[ex_id]
        if not dom:
            continue
        ex_days = {c[0] for c in dom}
        for g in remaining_exams[ex_id]['groups']:
            rem_by_group[g] += 1
            days_by_group[g].update(ex_days)

    lb = 0
    for g, k in rem_by_group.items():
        avail_days = sorted(days_by_group[g])
        if not avail_days:
            continue
        # Water-fill k exams into avail_days starting from current counts
        counts = sorted(group_counts_by_day[g].get(d, 0) for d in avail_days)
        for _ in range(k):
            # Add 1 to the day with minimum current count
            if counts[0] >= 1:
                lb += 1
            counts[0] += 1
            counts.sort()
    return lb


def _solve_component(comp_exams, domains_by_exam, prev_by_exam, num_days,
                     init_group_day_counts, deadline):
    """Exact Branch-and-Bound for a single connected component."""
    n = len(comp_exams)
    exam_map = {ex['id']: ex for ex in comp_exams}
    exam_ids = list(exam_map.keys())

    # Quick greedy warm-start across multiple orderings
    def _run_greedy(order_ids):
        assign = {}
        used_room = defaultdict(list)
        used_prof = defaultdict(list)
        used_group = defaultdict(list)
        g_counts = defaultdict(lambda: defaultdict(int))
        for g, dmap in init_group_day_counts.items():
            for d, cnt in dmap.items():
                g_counts[g][d] = cnt

        for ex_id in order_ids:
            ex = exam_map[ex_id]
            prof = ex['professor']
            groups = ex['groups']
            prev = prev_by_exam.get(ex_id)

            best_cand = None
            best_key = None
            for cand in domains_by_exam[ex_id]:
                d_idx, s_m, e_m, rm_id, slack = cand
                if any(_overlaps(s_m, e_m, rs, re) for rs, re in used_room[(rm_id, d_idx)]):
                    continue
                if any(_overlaps(s_m, e_m, ps, pe) for ps, pe in used_prof[(prof, d_idx)]):
                    continue
                if any(any(_overlaps(s_m, e_m, gs, ge) for gs, ge in used_group[(g, d_idx)]) for g in groups):
                    continue
                marg_pen = sum(1 for g in groups if g_counts[g][d_idx] >= 1)
                diff_pen = 0 if (prev and prev['d_idx'] == d_idx and prev['start_min'] == s_m and prev['room_id'] == rm_id) else 1
                key = (marg_pen, diff_pen, slack, d_idx, s_m, rm_id)
                if best_key is None or key < best_key:
                    best_key = key
                    best_cand = cand

            if best_cand is not None:
                d_idx, s_m, e_m, rm_id, _ = best_cand
                assign[ex_id] = best_cand
                used_room[(rm_id, d_idx)].append((s_m, e_m))
                used_prof[(prof, d_idx)].append((s_m, e_m))
                for g in groups:
                    used_group[(g, d_idx)].append((s_m, e_m))
                    g_counts[g][d_idx] += 1
        return assign

    def _score_assign(assign):
        sched_cnt = len(assign)
        g_counts = defaultdict(lambda: defaultdict(int))
        for g, dmap in init_group_day_counts.items():
            for d, cnt in dmap.items():
                g_counts[g][d] = cnt
        diffs = 0
        for ex_id, cand in assign.items():
            d_idx, s_m, _, rm_id, _ = cand
            for g in exam_map[ex_id]['groups']:
                g_counts[g][d_idx] += 1
            prev = prev_by_exam.get(ex_id)
            if prev is not None and not (prev['d_idx'] == d_idx and prev['start_min'] == s_m and prev['room_id'] == rm_id):
                diffs += 1
        pen = sum(max(0, cnt - 1) for dmap in g_counts.values() for cnt in dmap.values())
        return (sched_cnt, -pen, -diffs)

    orders = [
        sorted(exam_ids, key=lambda eid: len(domains_by_exam[eid])),
        sorted(exam_ids, key=lambda eid: (-exam_map[eid]['students'], len(domains_by_exam[eid]))),
        sorted(exam_ids, key=lambda eid: (-len(exam_map[eid]['groups']), len(domains_by_exam[eid]))),
        sorted(exam_ids, key=lambda eid: (0 if eid in prev_by_exam else 1, len(domains_by_exam[eid]))),
    ]

    best_assign = {}
    best_score = (-1, -10**9, -10**9)
    for ord_ids in orders:
        cand_assign = _run_greedy(ord_ids)
        sc = _score_assign(cand_assign)
        if sc > best_score:
            best_score = sc
            best_assign = cand_assign

    # Check theoretical optimum early exit
    root_pen_lb = _waterfill_penalty_lb(init_group_day_counts, exam_map, domains_by_exam, num_days)
    if best_score == (n, -root_pen_lb, 0):
        return best_assign, True

    # Exact Branch-and-Bound
    used_room = defaultdict(list)
    used_prof = defaultdict(list)
    used_group = defaultdict(list)
    g_counts = defaultdict(lambda: defaultdict(int))
    for g, dmap in init_group_day_counts.items():
        for d, cnt in dmap.items():
            g_counts[g][d] = cnt

    cur_assign = {}
    timed_out = False

    def _is_valid(ex_id, cand):
        d_idx, s_m, e_m, rm_id, _ = cand
        ex = exam_map[ex_id]
        if any(_overlaps(s_m, e_m, rs, re) for rs, re in used_room[(rm_id, d_idx)]):
            return False
        if any(_overlaps(s_m, e_m, ps, pe) for ps, pe in used_prof[(ex['professor'], d_idx)]):
            return False
        for g in ex['groups']:
            if any(_overlaps(s_m, e_m, gs, ge) for gs, ge in used_group[(g, d_idx)]):
                return False
        return True

    def _search(remaining_ids, cur_pen, cur_diffs):
        nonlocal best_assign, best_score, timed_out
        if time.monotonic() > deadline:
            timed_out = True
            return

        if not remaining_ids:
            sc = (len(cur_assign), -cur_pen, -cur_diffs)
            if sc > best_score:
                best_score = sc
                best_assign = dict(cur_assign)
            return

        # Forward check & MRV
        feasible_map = {}
        for eid in remaining_ids:
            cands = [c for c in domains_by_exam[eid] if _is_valid(eid, c)]
            if cands:
                feasible_map[eid] = cands

        schedulable_ub = len(cur_assign) + len(feasible_map)
        if schedulable_ub < best_score[0]:
            return
        if schedulable_ub == best_score[0]:
            rem_map = {eid: exam_map[eid] for eid in feasible_map}
            pen_lb = cur_pen + _waterfill_penalty_lb(g_counts, rem_map, feasible_map, num_days)
            if -pen_lb < best_score[1]:
                return
            if -pen_lb == best_score[1] and -cur_diffs <= best_score[2]:
                return

        if not feasible_map:
            sc = (len(cur_assign), -cur_pen, -cur_diffs)
            if sc > best_score:
                best_score = sc
                best_assign = dict(cur_assign)
            return

        # Pick MRV exam
        next_eid = min(feasible_map.keys(), key=lambda eid: (len(feasible_map[eid]), -exam_map[eid]['students']))
        ex = exam_map[next_eid]
        prev = prev_by_exam.get(next_eid)
        rest_ids = [eid for eid in remaining_ids if eid != next_eid]

        def _cand_key(c):
            d_idx, s_m, _, rm_id, slack = c
            marg_pen = sum(1 for g in ex['groups'] if g_counts[g][d_idx] >= 1)
            diff_pen = 0 if (prev is not None and prev['d_idx'] == d_idx and prev['start_min'] == s_m and prev['room_id'] == rm_id) else 1
            return (marg_pen, diff_pen, slack, d_idx, s_m)

        ordered_cands = sorted(feasible_map[next_eid], key=_cand_key)
        for cand in ordered_cands:
            d_idx, s_m, e_m, rm_id, _ = cand
            marg_pen = sum(1 for g in ex['groups'] if g_counts[g][d_idx] >= 1)
            diff_inc = 1 if (prev is not None and not (prev['d_idx'] == d_idx and prev['start_min'] == s_m and prev['room_id'] == rm_id)) else 0

            cur_assign[next_eid] = cand
            used_room[(rm_id, d_idx)].append((s_m, e_m))
            used_prof[(ex['professor'], d_idx)].append((s_m, e_m))
            for g in ex['groups']:
                used_group[(g, d_idx)].append((s_m, e_m))
                g_counts[g][d_idx] += 1

            _search(rest_ids, cur_pen + marg_pen, cur_diffs + diff_inc)

            for g in ex['groups']:
                g_counts[g][d_idx] -= 1
                used_group[(g, d_idx)].pop()
            used_prof[(ex['professor'], d_idx)].pop()
            used_room[(rm_id, d_idx)].pop()
            del cur_assign[next_eid]

            if timed_out:
                return

        # Option: leave next_eid unscheduled (only if we can still beat or tie best_score[0])
        if len(cur_assign) + len(rest_ids) >= best_score[0]:
            _search(rest_ids, cur_pen, cur_diffs)

    init_pen = sum(max(0, cnt - 1) for dmap in init_group_day_counts.values() for cnt in dmap.values())
    _search(exam_ids, init_pen, 0)
    return best_assign, (not timed_out)


def solve_schedule(exams, rooms, calendar, pins=None, previous_schedule=None, time_limit_sec=2.0):
    """Exact Branch-and-Bound exam session scheduler."""
    exam_by_id = {ex['id']: ex for ex in exams}
    room_by_id = {rm['id']: rm for rm in rooms}
    dates = list(calendar.get('dates') or [])
    dates_set = set(dates)
    date_to_idx = {d: i for i, d in enumerate(dates)}
    day_start_m = _to_min(calendar.get('day_start', '08:00'))
    day_end_m = _to_min(calendar.get('day_end', '18:00'))
    step_m = int(calendar.get('slot_step_minutes', 60))

    room_res, prof_unavail, unverified_room, unverified_global = _build_interval_maps(calendar)

    # 1. Validate pins
    invalid_pins, valid_pins = _validate_pins(
        pins, exam_by_id, room_by_id, dates_set, day_start_m, day_end_m,
        room_res, prof_unavail, unverified_room, unverified_global,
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
                'same_day_penalty': 0,
                'changes_count': 0,
            },
        }

    pinned_ids = {p['exam_id'] for p in valid_pins}
    pinned_by_room = defaultdict(list)
    pinned_by_prof = defaultdict(list)
    pinned_by_group = defaultdict(list)
    group_day_counts = defaultdict(lambda: defaultdict(int))

    for p in valid_pins:
        ex = exam_by_id[p['exam_id']]
        d_str = p['date']
        d_idx = date_to_idx[d_str]
        iv = (p['start_min'], p['end_min'])
        pinned_by_room[(p['room_id'], d_str)].append(iv)
        pinned_by_prof[(ex['professor'], d_str)].append(iv)
        for g in ex['groups']:
            pinned_by_group[(g, d_str)].append(iv)
            group_day_counts[g][d_idx] += 1

    # Previous schedule lookup
    prev_by_exam = {}
    for item in previous_schedule or []:
        eid = item.get('exam_id')
        if eid and item.get('date') in date_to_idx:
            prev_by_exam[eid] = {
                'date': item['date'],
                'start': item['start'],
                'end': item['end'],
                'room_id': item['room_id'],
                'd_idx': date_to_idx[item['date']],
                'start_min': _to_min(item['start']),
            }

    # 2. Precompute static domains for unpinned exams
    domains_by_exam = {}
    static_unscheduled = {}
    active_exams = []
    for ex in exams:
        if ex['id'] in pinned_ids:
            continue
        dom, reasons = _compute_static_domain(
            ex, rooms, dates, day_start_m, day_end_m, step_m,
            room_res, prof_unavail, unverified_room, unverified_global,
            pinned_by_room, pinned_by_prof, pinned_by_group,
        )
        if not dom:
            static_unscheduled[ex['id']] = reasons
        else:
            domains_by_exam[ex['id']] = dom
            active_exams.append(ex)

    # 3. Connected components (shared group, professor, or candidate room)
    adj = defaultdict(set)
    by_group = defaultdict(list)
    by_prof = defaultdict(list)
    by_room = defaultdict(list)
    for ex in active_exams:
        eid = ex['id']
        for g in ex['groups']:
            by_group[g].append(eid)
        by_prof[ex['professor']].append(eid)
        for rm_id in {c[3] for c in domains_by_exam[eid]}:
            by_room[rm_id].append(eid)

    for bucket in list(by_group.values()) + list(by_prof.values()) + list(by_room.values()):
        for i in range(len(bucket)):
            for j in range(i + 1, len(bucket)):
                adj[bucket[i]].add(bucket[j])
                adj[bucket[j]].add(bucket[i])

    visited = set()
    components = []
    for ex in active_exams:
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
        components.append(comp)

    # 4. Solve each component
    deadline = time.monotonic() + max(0.1, float(time_limit_sec))
    all_optimal = True
    chosen = {}
    for comp in components:
        comp_assign, comp_opt = _solve_component(
            comp, domains_by_exam, prev_by_exam, len(dates), group_day_counts, deadline
        )
        chosen.update(comp_assign)
        if not comp_opt:
            all_optimal = False

    # 5. Build output, diffs, and unscheduled diagnostics
    scheduled = []
    for p in valid_pins:
        ex = exam_by_id[p['exam_id']]
        rm = room_by_id[p['room_id']]
        scheduled.append((ex['id'], p['date'], p['start'], p['end'], p['room_id'], rm.get('building', ''), True))

    for eid, cand in chosen.items():
        d_idx, s_m, e_m, rm_id, _ = cand
        rm = room_by_id[rm_id]
        scheduled.append((eid, dates[d_idx], _to_hhmm(s_m), _to_hhmm(e_m), rm_id, rm.get('building', ''), False))

    scheduled_out = []
    changes_count = 0
    final_g_counts = defaultdict(lambda: defaultdict(int))

    for eid, d_str, s_str, e_str, rm_id, bld, is_pinned in scheduled:
        ex = exam_by_id[eid]
        for g in ex['groups']:
            final_g_counts[g][d_str] += 1

        prev = prev_by_exam.get(eid)
        if prev is None:
            diff = 'newly_scheduled' if previous_schedule is not None else 'unchanged'
            prev_info = None
        else:
            time_diff = (prev['date'] != d_str or prev['start'] != s_str)
            room_diff = (prev['room_id'] != rm_id)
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
                'room_id': prev['room_id'],
            }
            if diff != 'unchanged':
                changes_count += 1

        scheduled_out.append({
            'exam_id': eid,
            'subject': ex['subject'],
            'groups': ex['groups'],
            'professor': ex['professor'],
            'students': ex['students'],
            'duration_minutes': ex['duration_minutes'],
            'date': d_str,
            'start': s_str,
            'end': e_str,
            'room_id': rm_id,
            'building': bld,
            'pinned': is_pinned,
            'diff': diff,
            'previous': prev_info,
        })

    scheduled_out.sort(key=lambda x: (x['date'], x['start'], x['room_id'], x['exam_id']))

    unscheduled_out = []
    for ex in exams:
        eid = ex['id']
        if eid in pinned_ids or eid in chosen:
            continue
        reasons = static_unscheduled.get(eid)
        if not reasons:
            reasons = ['Toate intervalele eligibile au intrat în conflict dinamic (sală, profesor sau grupă) cu alte examene programate.']
        unscheduled_out.append({
            'exam_id': eid,
            'subject': ex['subject'],
            'groups': ex['groups'],
            'professor': ex['professor'],
            'students': ex['students'],
            'reasons': reasons,
        })

    same_day_penalty = sum(max(0, cnt - 1) for dmap in final_g_counts.values() for cnt in dmap.values())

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
            'same_day_penalty': same_day_penalty,
            'changes_count': changes_count,
        },
    }

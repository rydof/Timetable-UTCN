"""Exam-session planner plugin: HTTP routes (mounted at /api/plugins/exam_scheduler).

Every route needs an administrator session; POST routes also need the CSRF
token from GET /session. The host provides, via
``app.extensions['timetable_services']``:

  is_admin(), csrf_valid(), csrf_token()
  is_platform_admin()           -> True for the platform administrator, the only
                                   one who may name sessions (absent: nobody may)
  db()                          -> context manager yielding a sqlite3 connection
  room_inventory()              -> [{email, url, name, room, building, enabled}]
  room_availability(start, end) -> /availability-data.json payload (raises if unknown)
  demo (optional)               -> True to offer the synthetic sample files
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date

from flask import Blueprint, current_app, jsonify, request

from . import availability, export as csv_export, planner, store
from .export import CSV_DELIMITER, STATUS_TEXT, _cell, groups_text, short_room_name  # noqa: F401
from .importer import find_professor_warnings, manual_exam, parse_files, parse_period
from .model import norm, sub_slots_for

blueprint = Blueprint('exam_scheduler', __name__)
PUBLIC = True
_PUBLIC_ENDPOINTS = frozenset({
    'exam_scheduler.public_overview',
    'exam_scheduler.public_overview_csv',
    'exam_scheduler.public_overview_ics',
})
MAX_SESSION_DAYS = 62
MAX_IMPORT_FILES = 100
MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_IDS = 5000          # ids in one request (SQLite caps the parameters of a query)


def _services():
    return current_app.extensions.get('timetable_services', {})


@contextmanager
def _db():
    with _services()['db']() as conn:
        store.ensure_schema(conn)
        yield conn


def _body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _error(message, status=400, **extra):
    return jsonify(error=message, **extra), status


def _is_id(value):
    """A JSON whole number used as a database id (true/false are not ids)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _id_list(value):
    """A JSON list of ids of a size one query can hold."""
    return isinstance(value, list) and len(value) <= MAX_IDS and all(_is_id(i) for i in value)


def can_name_sessions():
    """Only the platform administrator names shared sessions; secretaries do not.

    The host decides who that is (``is_platform_admin``); without it nobody may.
    """
    check = _services().get('is_platform_admin')
    return bool(check and check())


can_manage_sessions = can_name_sessions
can_manage_rooms = can_name_sessions
can_manage_faculties = can_name_sessions


NAMING_FORBIDDEN = 'Only the platform administrator can name or rename a session.'
SESSIONS_FORBIDDEN = 'Only the platform administrator can create, edit or delete sessions.'
ROOMS_FORBIDDEN = 'Only the platform administrator can edit room capacity or block rooms.'
FACULTIES_FORBIDDEN = 'Only the platform administrator can manage faculties and linked emails.'


def current_user_email():
    fn = _services().get('current_user_email')
    return (fn() or '').strip().lower() or None if callable(fn) else None


def current_faculty(conn):
    """The faculty the secretary works for. The only place that decides it."""
    if not can_manage_faculties() and callable(_services().get('current_user_email')):
        return store.secretary_faculty(conn, current_user_email())
    code = (request.headers.get('X-Faculty') or request.args.get('faculty') or '').strip()
    return code if code and store.faculty_exists(conn, code) else None


@blueprint.before_request
def _require_coordinator():
    """Fail closed: without host-provided checks nothing is allowed."""
    services = _services()
    if request.method == 'GET' and request.endpoint in _PUBLIC_ENDPOINTS:
        if 'db' not in services:
            return _error('Database unavailable.', 503)
        return None
    is_admin = services.get('is_admin')
    if not is_admin or not is_admin() or 'db' not in services:
        return _error('Sign in as an administrator to plan exam sessions.', 401, login='/admin')
    if request.method == 'POST':
        csrf_valid = services.get('csrf_valid')
        if request.headers.get('Sec-Fetch-Site') == 'cross-site' or not csrf_valid or not csrf_valid():
            return _error('Invalid CSRF token. Reload the page.')
    return None


def _session_or_error(conn, session_id):
    session = store.get_session(conn, session_id)
    if session is None:
        return None, _error('Session not found.', 404)
    if session['faculty_code'] != current_faculty(conn):
        return None, _error(f'This session belongs to faculty {session["faculty_code"]}.', 403)
    return session, None


def _require_faculty(conn):
    faculty = current_faculty(conn)
    if not faculty:
        return None, _error('Choose your faculty first.', 400)
    return faculty, None


def _load_availability(date_from, date_to):
    services = _services()
    provider, inventory = services.get('room_availability'), services.get('room_inventory')
    if provider is None or inventory is None:
        raise RuntimeError('No timetable is connected.')
    return provider(date_from, date_to), inventory()


def _sync_rooms(conn):
    inventory = _services().get('room_inventory')
    return store.sync_rooms(conn, inventory() if inventory else [])


# ── Setup: session token, configuration, faculties, rooms ────────────────

@blueprint.get('/session')
def session_token():
    return jsonify(csrf_token=_services()['csrf_token']())


@blueprint.get('/config')
def config():
    with _db() as conn:
        if not conn.execute('SELECT 1 FROM exam_rooms LIMIT 1').fetchone():
            _sync_rooms(conn)
        email = current_user_email()
        locked = (None if can_manage_faculties()
                  else (store.secretary_faculty(conn, email) if callable(_services().get('current_user_email')) else None))
        is_demo = bool(_services().get('demo'))
        return jsonify(faculties=store.faculties(conn), slots=store.get_slots(conn),
                       demo=is_demo, can_name_sessions=can_name_sessions(),
                       can_manage_sessions=can_manage_sessions(), can_manage_rooms=can_manage_rooms(),
                       can_manage_faculties=can_manage_faculties(),
                       user_email=email, locked_faculty=locked,
                       secretaries=store.secretaries(conn) if (can_manage_faculties() or is_demo) else [])


@blueprint.post('/faculties')
def add_faculty():
    if not can_manage_faculties():
        return _error(FACULTIES_FORBIDDEN, 403)
    body = _body()
    code, name = str(body.get('code') or '').strip().upper(), str(body.get('name') or '').strip()
    if not code.isalnum() or len(code) > 12 or not name:
        return _error('Give a short code (letters/digits) and a name.')
    with _db() as conn:
        if store.faculty_exists(conn, code):
            return _error(f'{code} already exists.', 409)
        store.add_faculty(conn, code, name)
        return jsonify(faculties=store.faculties(conn))


@blueprint.post('/faculties/<code>/delete')
def delete_faculty(code):
    if not can_manage_faculties():
        return _error(FACULTIES_FORBIDDEN, 403)
    with _db() as conn:
        try:
            store.delete_faculty(conn, code)
        except KeyError:
            return _error('Faculty not found.', 404)
        except ValueError as exc:
            return _error(str(exc), 409)
        return jsonify(faculties=store.faculties(conn), secretaries=store.secretaries(conn))


@blueprint.post('/faculties/<code>/secretaries')
def add_secretary(code):
    if not can_manage_faculties():
        return _error(FACULTIES_FORBIDDEN, 403)
    email = str(_body().get('email') or '').strip().lower()
    if '@' not in email or '.' not in email.split('@', 1)[1]:
        return _error('Give a valid Outlook email address.')
    with _db() as conn:
        try:
            store.add_secretary(conn, email, code)
        except KeyError:
            return _error('Faculty not found.', 404)
        return jsonify(secretaries=store.secretaries(conn))


@blueprint.post('/faculties/<code>/secretaries/delete')
def delete_secretary(code):
    if not can_manage_faculties():
        return _error(FACULTIES_FORBIDDEN, 403)
    email = str(_body().get('email') or '').strip().lower()
    if not email:
        return _error('Give the email to remove.')
    with _db() as conn:
        store.delete_secretary(conn, email)
        return jsonify(secretaries=store.secretaries(conn))


def _rooms_payload(conn, **extra):
    return jsonify(rooms=store.rooms(conn), **extra)


@blueprint.get('/rooms')
def rooms():
    with _db() as conn:
        return _rooms_payload(conn, faculties=store.faculties(conn), slots=store.get_slots(conn))


@blueprint.post('/rooms/sync')
def sync_rooms():
    with _db() as conn:
        total = _sync_rooms(conn)
        return _rooms_payload(conn, total=total)


@blueprint.post('/rooms/<int:room_id>')
def update_room(room_id):
    if not can_manage_rooms():
        return _error(ROOMS_FORBIDDEN, 403)
    body = _body()
    capacity = ...
    if 'capacity' in body:
        raw = body['capacity']
        capacity = None if raw in (None, '') else raw
        if capacity is not None and (not isinstance(capacity, int) or isinstance(capacity, bool)
                                     or not 0 < capacity <= 2000):
            return _error('Capacity must be a whole number between 1 and 2000, or empty.')
    codes = body.get('faculties')
    blocked = body.get('blocked')
    if blocked is not None and not isinstance(blocked, bool):
        return _error('"blocked" must be true or false.')
    with _db() as conn:
        if codes is not None:
            if (not isinstance(codes, list) or len(codes) > MAX_IDS
                    or not all(isinstance(c, str) and store.faculty_exists(conn, c) for c in codes)):
                return _error('Unknown faculty.')
            existing_rooms = store.rooms(conn, ids=[room_id])
            if not existing_rooms:
                return _error('Room not found.', 404)
            current_faculties = set(existing_rooms[0]['faculties'])
            removed_faculties = sorted(current_faculties - set(codes))
            for fac in removed_faculties:
                booked = existing_rooms[0]['booked'].get(fac, 0)
                if booked:
                    exams = f'{booked} confirmed exam' + ('s' if booked != 1 else '')
                    return _error(f'{fac} has {exams} in this room. Retract them first.', 409, booked=booked)
            for fac in removed_faculties:
                store.set_room_faculty(conn, room_id, fac, False)
            for fac in sorted(set(codes) - current_faculties):
                store.set_room_faculty(conn, room_id, fac, True)
        try:
            store.update_room(conn, room_id, capacity, None, blocked)
        except KeyError:
            return _error('Room not found.', 404)
        room = next(r for r in store.rooms(conn) if r['id'] == room_id)
        return jsonify(room=room)


@blueprint.post('/rooms/<int:room_id>/faculty')
def room_faculty(room_id):
    """Add the room to the current faculty's list ({on: true}) or take it out.

    Only that one link changes, so two secretaries never undo each other.
    A room the faculty has confirmed exams in (from today on) cannot leave
    the list; one fixed on exams needs {force: true} and is unfixed there.
    """
    body = _body()
    on = body.get('on')
    if not isinstance(on, bool):
        return _error('"on" must be true or false.')
    with _db() as conn:
        faculty, error = _require_faculty(conn)
        if error:
            return error
        if not store.room_exists(conn, room_id):
            return _error('Room not found.', 404)
        if not on:
            room = store.rooms(conn, ids=[room_id])[0]
            booked = room['booked'].get(faculty, 0)
            if booked:
                exams = f'{booked} confirmed exam' + ('s' if booked != 1 else '')
                return _error(f'{faculty} has {exams} in this room. Retract them on the '
                              'Plan screen first, then remove the room.', 409, booked=booked)
            pinned = store.room_pins(conn, faculty, room_id)
            if pinned and not body.get('force'):
                return jsonify(needs_confirmation=True, pinned=[s for _, s in pinned]), 409
        store.set_room_faculty(conn, room_id, faculty, on)
        return jsonify(room=store.rooms(conn, ids=[room_id])[0])


@blueprint.post('/rooms/faculty')
def rooms_faculty_batch():
    """Add multiple rooms to the current faculty's list in one transaction."""
    body = _body()
    room_ids = body.get('room_ids')
    on = body.get('on')
    if on is not True or not _id_list(room_ids):
        return _error('Provide "room_ids" (list of ids) and "on": true.')
    with _db() as conn:
        faculty, error = _require_faculty(conn)
        if error:
            return error
        valid_ids = {r['id'] for r in store.rooms(conn, ids=room_ids)}
        if len(valid_ids) != len(set(room_ids)):
            return _error('Unknown room.', 404)
        store.set_rooms_faculty(conn, sorted(valid_ids), faculty, True)
        return _rooms_payload(conn)


# ── Shared sessions: one name and period for every faculty ───────────────
#
# Naming or renaming a shared session is reserved to the platform
# administrator (can_name_sessions).
# TODO(admin-only): any signed-in secretary may still create or delete one;
# with Microsoft 365 login (README.md) this can be limited to the university
# administration.

def _period_dates(body):
    """(start, end, error) from date_from/date_to."""
    start, end = parse_period(body.get('date_from')), parse_period(body.get('date_to'))
    if not start or not end or end < start:
        return None, None, _error('Choose the first and last day of the session.')
    if (end - start).days + 1 > MAX_SESSION_DAYS:
        return None, None, _error(f'A session may last at most {MAX_SESSION_DAYS} days.')
    return start, end, None


def _name_or_error(body, renaming=False):
    """The session name in the body. Only the platform administrator may give
    one: when creating, anyone may leave it out; renaming is theirs alone."""
    name = body.get('name')
    if name is not None and not isinstance(name, str):
        return None, _error('The name must be text.')
    if (renaming or store.clean_session_name(name)) and not can_name_sessions():
        return None, _error(NAMING_FORBIDDEN, 403)
    return name, None


def _period_or_error(conn, period_id):
    period = store.get_period(conn, period_id)
    return (period, None) if period else (None, _error('Session not found.', 404))


@blueprint.get('/periods')
def list_periods():
    """Every shared session, with the current faculty's part when one is chosen."""
    include_hidden = (request.args.get('include_hidden') == '1') and can_manage_sessions()
    with _db() as conn:
        return jsonify(periods=store.periods(conn, current_faculty(conn), include_hidden=include_hidden))


@blueprint.post('/periods')
def create_period():
    if not can_manage_sessions():
        return _error(SESSIONS_FORBIDDEN, 403)
    body = _body()
    start, end, error = _period_dates(body)
    name, name_error = _name_or_error(body)
    if error or name_error:
        return error or name_error
    with _db() as conn:
        same = store.period_with_dates(conn, start.isoformat(), end.isoformat())
        if same:
            existing = store.get_period(conn, same)
            return _error(f'"{existing["name"] or "A session"}" already has these days: open it instead.',
                          409, period_id=same)
        period_id = store.create_period(conn, start.isoformat(), end.isoformat(), name)
        return jsonify(period=store.get_period(conn, period_id),
                       periods=store.periods(conn, current_faculty(conn), include_hidden=True))


@blueprint.post('/periods/<int:period_id>/dates')
def update_period_dates(period_id):
    if not can_manage_sessions():
        return _error(SESSIONS_FORBIDDEN, 403)
    start, end, error = _period_dates(_body())
    if error:
        return error
    with _db() as conn:
        _, error = _period_or_error(conn, period_id)
        if error:
            return error
        same = store.period_with_dates(conn, start.isoformat(), end.isoformat())
        if same and same != period_id:
            existing = store.get_period(conn, same)
            return _error(f'"{existing["name"] or "Another session"}" already has these days.', 409, period_id=same)
        try:
            store.update_period_dates(conn, period_id, start.isoformat(), end.isoformat())
        except ValueError as exc:
            return _error(str(exc), 409)
        return jsonify(period=store.get_period(conn, period_id),
                       periods=store.periods(conn, current_faculty(conn), include_hidden=True))


@blueprint.post('/periods/<int:period_id>/rename')
def rename_period(period_id):
    name, error = _name_or_error(_body(), renaming=True)
    if error:
        return error
    with _db() as conn:
        _, error = _period_or_error(conn, period_id)
        if error:
            return error
        store.rename_period(conn, period_id, name)
        return jsonify(period=store.get_period(conn, period_id),
                       periods=store.periods(conn, current_faculty(conn), include_hidden=True))


@blueprint.post('/periods/<int:period_id>/hide')
def hide_period(period_id):
    if not can_manage_sessions():
        return _error(SESSIONS_FORBIDDEN, 403)
    hidden = _body().get('hidden')
    if not isinstance(hidden, bool):
        return _error('"hidden" must be true or false.')
    with _db() as conn:
        _, error = _period_or_error(conn, period_id)
        if error:
            return error
        store.set_period_hidden(conn, period_id, hidden)
        return jsonify(period=store.get_period(conn, period_id),
                       periods=store.periods(conn, current_faculty(conn), include_hidden=True))


@blueprint.post('/periods/<int:period_id>/delete')
def delete_period(period_id):
    """Only a session no faculty has exams in: it is the others' too."""
    if not can_manage_sessions():
        return _error(SESSIONS_FORBIDDEN, 403)
    with _db() as conn:
        _, error = _period_or_error(conn, period_id)
        if error:
            return error
        count = store.period_exam_count(conn, period_id)
        if count:
            return _error(f'Faculties still have {count} exam(s) in this session. Each faculty removes its '
                          'own exams first.', 409)
        store.delete_period(conn, period_id)
        return jsonify(periods=store.periods(conn, current_faculty(conn), include_hidden=True))


@blueprint.post('/periods/<int:period_id>/open')
def open_period(period_id):
    """The current faculty's part of the shared session, made on first use."""
    with _db() as conn:
        faculty, error = _require_faculty(conn)
        if error:
            return error
        _, error = _period_or_error(conn, period_id)
        if error:
            return error
        session_id = store.open_period(conn, period_id, faculty)
        return jsonify(session=_session_info(store.get_session(conn, session_id)))


# ── A faculty's part of a shared session ─────────────────────────────────

@blueprint.get('/sessions')
def list_sessions():
    with _db() as conn:
        faculty, error = _require_faculty(conn)
        if error:
            return error
        return jsonify(sessions=store.sessions(conn, faculty))


@blueprint.post('/sessions')
def create_session():
    """Open the shared session with exactly these days (made if none has them)."""
    body = _body()
    start, end, error = _period_dates(body)
    name, name_error = _name_or_error(body)
    if error or name_error:
        return error or name_error
    with _db() as conn:
        faculty, error = _require_faculty(conn)
        if error:
            return error
        if not store.period_with_dates(conn, start.isoformat(), end.isoformat()) and not can_manage_sessions():
            return _error(SESSIONS_FORBIDDEN, 403)
        session_id = store.create_session(conn, faculty, start.isoformat(), end.isoformat(), name)
        return jsonify(session=_session_info(store.get_session(conn, session_id)))


@blueprint.post('/sessions/<int:session_id>/rename')
def rename_session(session_id):
    """Rename the shared session (for every faculty); empty shows the period."""
    name, error = _name_or_error(_body(), renaming=True)
    if error:
        return error
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        if error:
            return error
        store.rename_session(conn, session_id, name)
        return jsonify(session=_session_info(store.get_session(conn, session_id)))


@blueprint.post('/sessions/<int:session_id>/delete')
def delete_session(session_id):
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        if error:
            return error
        store.delete_session(conn, session_id)
        return jsonify(sessions=store.sessions(conn, session['faculty_code']),
                       periods=store.periods(conn, session['faculty_code']))


def _taken(conn, session, exam_ids):
    """Rooms confirmed by other exams (another faculty or another session) in
    the session's period: they cannot be fixed at that day and interval."""
    return [{'date': b['date'], 'slot': b['slot'], 'room_id': b['room_id'],
             'faculty_code': b['faculty_code'], 'subject': b['subject']}
            for b in store.bookings_in(conn, session['date_from'], session['date_to'])
            if b['exam_id'] not in exam_ids]


def _pin_conflict(conn, session, exam, slot, room_id):
    """Why the room cannot be fixed (confirmed by someone else), or None."""
    if room_id is None:
        return None
    ids = {e['id'] for e in store.exams(conn, session['id'])}
    taken = [t for t in _taken(conn, session, ids) if t['room_id'] == room_id and t['date'] == exam['date']]
    slots = store.get_slots(conn)
    if slot is not None:
        hit = next((t for t in taken if t['slot'] == slot), None)
        if hit:
            return (f'The room is confirmed by {hit["faculty_code"]} ({hit["subject"]}) at {hit["slot"]} '
                    f'on {exam["date"]}. Choose another room or interval.')
    elif slots and {t['slot'] for t in taken} >= set(slots):
        return f'The room is confirmed by other exams in every interval on {exam["date"]}.'
    return None


def _session_info(session):
    return {k: session[k] for k in ('id', 'faculty_code', 'period_id', 'name', 'date_from', 'date_to', 'created_at')}


def _detail(conn, session):
    exams = store.exams(conn, session['id'])
    pins = store.pins(conn, session['id'])
    assigned = store.assignments(conn, session['id'])
    booked = {b['exam_id']: b for b in store.bookings_in(conn, session['date_from'], session['date_to'])}
    favorites = store.favorites(conn, session['faculty_code'])
    last_run = json.loads(session['last_run']) if session.get('last_run') else None
    changes = (last_run or {}).get('changes') or {}
    sub_map = sub_slots_for([
        (e['id'], e['date'], (booked.get(e['id']) or {}).get('slot') or (assigned.get(e['id']) or (None, None))[0],
         (booked.get(e['id']) or {}).get('room_id') or (assigned.get(e['id']) or (None, None))[1], e['duration'])
        for e in exams
    ])
    for exam in exams:
        pin = pins.get(exam['id'])
        exam['pin'] = {'slot': pin[0], 'room_id': pin[1]} if pin else None
        slot_room = assigned.get(exam['id'])
        exam['assignment'] = {'slot': slot_room[0], 'room_id': slot_room[1],
                              'sub_slot': sub_map.get(exam['id'])} if slot_room else None
        booking = booked.get(exam['id'])
        exam['confirmed'] = ({'slot': booking['slot'], 'room_id': booking['room_id'],
                              'sub_slot': sub_map.get(exam['id']), 'at': booking['confirmed_at']}
                             if booking else None)
        exam['favorites'] = sorted(favorites.get((norm(exam['subject']), norm(exam['professor'])), ()))
        exam['change'] = changes.get(str(exam['id']))
    # The faculty's rooms, plus any room the session still uses that left the
    # list (confirmed, planned or fixed there, or a favourite): it keeps its name on screen.
    rooms = [{**r, 'in_list': True} for r in store.rooms(conn, session['faculty_code'])]
    listed = {r['id'] for r in rooms}
    used = {place['room_id'] for e in exams for place in (e['pin'], e['assignment'], e['confirmed'])
            if place and place['room_id']} | {i for e in exams for i in e['favorites']}
    rooms += [{**r, 'in_list': False} for r in store.rooms(conn, ids=used - listed)]
    profs = [p for p, _fac in store.period_professors(conn, session['period_id'])]
    timetable_busy = []
    days = sorted({date.fromisoformat(e['date']) for e in exams})
    if days:
        try:
            payload, rooms_inventory = _load_availability(days[0], days[-1])
            tt_blocked = availability.blocked_slots(
                rooms, rooms_inventory, payload, days, store.get_slots(conn))
            for (rid, d, sl), (kind, detail_msg, _src) in sorted(tt_blocked.items(), key=lambda x: (x[0][1], x[0][2], x[0][0])):
                timetable_busy.append({'date': d.isoformat(), 'slot': sl, 'room_id': rid,
                                       'kind': kind, 'detail': detail_msg})
        except Exception:
            pass
    return {
        'session': _session_info(session),
        'exams': exams, 'rooms': rooms,
        'taken': _taken(conn, session, {e['id'] for e in exams}),
        'timetable_busy': timetable_busy,
        'professors': profs,
        'broken_bookings': store.broken_bookings(conn, session['id']),
        'slots': store.get_slots(conn), 'last_run': last_run,
    }


@blueprint.get('/sessions/<int:session_id>')
def session_detail(session_id):
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        return error or jsonify(_detail(conn, session))


@blueprint.post('/sessions/<int:session_id>/import')
def import_files(session_id):
    body = _body()
    files = body.get('files')
    if not isinstance(files, list) or not files or not all(isinstance(f, dict) for f in files):
        return _error('Choose at least one file.')
    if len(files) > MAX_IMPORT_FILES or sum(len(str(f.get('content') or '')) for f in files) > MAX_IMPORT_BYTES:
        return _error('Too many files or file content too large (limit 2 MB).', 413)
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        if error:
            return error
        existing = store.exams(conn, session_id)
        rows_by_file, errors = parse_files(
            files, parse_period(session['date_from']),
            parse_period(session['date_to']), existing)
        if errors:
            return jsonify(errors=errors, imported=sorted(rows_by_file)), 400
        plan = store.import_plan(conn, session_id, rows_by_file)
        protected = ([r for r in plan['removed'] if r['pinned'] or r['confirmed']]
                     + [m for m in plan['moved'] if m['confirmed']])
        if protected and not body.get('confirm_removals'):
            return jsonify(needs_confirmation=True, removed=protected, plan=plan), 409
        result = store.apply_import(conn, session_id, rows_by_file)
        other_profs = [(p, f) for p, f in store.period_professors(conn, session['period_id'])
                       if f != session['faculty_code']]
        all_rows = [r for rows in rows_by_file.values() for r in rows]
        warnings = find_professor_warnings(all_rows, other_profs)
        return jsonify(added=result['added'], updated=result['updated'],
                       removed=len(result['removed']), warnings=warnings,
                       detail=_detail(conn, store.get_session(conn, session_id)))


@blueprint.post('/sessions/<int:session_id>/files/delete')
def delete_file(session_id):
    """Remove all exams imported from a given file in this session."""
    body = _body()
    filename = str(body.get('filename') or '').strip()
    if not filename:
        return _error('Give the file name.')
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        if error:
            return error
        items = store.file_exams(conn, session_id, filename)
        if not items:
            return _error('No exams from that file in this session.', 404)
        protected = [i for i in items if i['pinned'] or i['confirmed']]
        if protected and not body.get('force'):
            return jsonify(needs_confirmation=True, protected=protected), 409
        removed = store.delete_file(conn, session_id, filename)
        return jsonify(removed=removed, detail=_detail(conn, store.get_session(conn, session_id)))


@blueprint.post('/sessions/<int:session_id>/exams')
def add_exam(session_id):
    """Add one exam by hand (one missing from the files, or sent later)."""
    body = _body()
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        if error:
            return error
        row, errors = manual_exam(body, parse_period(session['date_from']), parse_period(session['date_to']),
                                  store.exams(conn, session_id))
        if errors:
            return _error(' '.join(errors))
        exam_id = store.add_exam(conn, session_id, row)
        return jsonify(exam_id=exam_id, detail=_detail(conn, session))


@blueprint.post('/sessions/<int:session_id>/exams/<int:exam_id>')
def edit_exam(session_id, exam_id):
    """Edit one exam inline, keeping its placement/booking when still valid."""
    body = _body()
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        if error:
            return error
        existing = store.exams(conn, session_id)
        if not any(e['id'] == exam_id for e in existing):
            return _error('This exam is not in the session.', 404)
        row, errors = manual_exam(body, parse_period(session['date_from']), parse_period(session['date_to']),
                                  existing, exclude_id=exam_id)
        if errors:
            return _error(' '.join(errors))
        res = store.update_exam(conn, session_id, exam_id, row, force=bool(body.get('force')))
        if res['needs_confirmation']:
            return jsonify(needs_confirmation=True, reason=res['reason']), 409
        placed = None
        if res['draft_dropped'] and exam_id in store.pins(conn, session_id):
            placed = _place_now(conn, session, exam_id)
        return jsonify(exam_id=exam_id, placed=placed,
                       booking_released=res['booking_released'],
                       detail=_detail(conn, store.get_session(conn, session_id)))


@blueprint.post('/sessions/<int:session_id>/exams/<int:exam_id>/delete')
def delete_exam(session_id, exam_id):
    """Delete one exam: its fixed place, draft and booked room go with it."""
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        if error:
            return error
        if not store.remove_exam(conn, session_id, exam_id):
            return _error('This exam is not in the session.', 404)
        return jsonify(detail=_detail(conn, session))


@blueprint.post('/sessions/<int:session_id>/exams/<int:exam_id>/pin')
def pin_exam(session_id, exam_id):
    body = _body()
    slot = body.get('slot') or None
    room_id = body.get('room_id') or None
    if not (slot is None or isinstance(slot, str)) or not (room_id is None or _is_id(room_id)):
        return _error('Give the interval as text and the room by its id.')
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        if error:
            return error
        exam = next((e for e in store.exams(conn, session_id) if e['id'] == exam_id), None)
        if exam is None:
            return _error('Exam not found.', 404)
        if conn.execute('SELECT 1 FROM exam_bookings WHERE exam_id = ?', (exam_id,)).fetchone():
            return _error('This exam is already confirmed. Retract its booking on the Plan screen first.', 409)
        if slot is not None and slot not in store.get_slots(conn):
            return _error('Unknown interval.')
        if room_id is not None and room_id not in {r['id'] for r in store.rooms(conn, session['faculty_code'])}:
            return _error("The room is not in the faculty's list.")
        conflict = _pin_conflict(conn, session, exam, slot, room_id)
        if conflict:
            return _error(conflict, 409)
        store.set_pin(conn, exam_id, slot, room_id)
        placed = _place_now(conn, session, exam_id) if (slot or room_id) else None
        return jsonify({**_detail(conn, store.get_session(conn, session_id)), 'placed': placed})


def _place_now(conn, session, exam_id):
    """Move the exam's draft to its fixed place when that is free (no run)."""
    try:
        row = conn.execute('SELECT date FROM exam_exams WHERE id = ?', (exam_id,)).fetchone()
        day = parse_period(row['date'])            # only the exam's day is checked
        payload, rooms_inventory = _load_availability(day, day)
    except Exception as exc:
        current_app.logger.warning('Exam planner: availability unknown on pin: %s', exc)
        return {'moved': False, 'conflicts': [], 'unverified': True}
    return planner.place_now(conn, session, exam_id, rooms_inventory, payload)


@blueprint.post('/sessions/<int:session_id>/exams/<int:exam_id>/favorite')
def favorite(session_id, exam_id):
    body = _body()
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        if error:
            return error
        exam = next((e for e in store.exams(conn, session_id) if e['id'] == exam_id), None)
        room_id, on = body.get('room_id'), bool(body.get('on', True))
        if not _is_id(room_id):
            return _error('Unknown exam or room.', 404)
        # Any room of the faculty may be a favourite, even a blocked or too
        # small one (the planner skips it while it cannot hold the exam); one
        # that left the faculty's list can still be unticked.
        if exam is None or (on and room_id not in {r['id'] for r in store.rooms(conn, session['faculty_code'])}):
            return _error('Unknown exam or room.', 404)
        store.set_favorite(conn, session['faculty_code'], exam['subject'], exam['professor'], room_id, on)
        return jsonify(_detail(conn, session))


@blueprint.post('/sessions/<int:session_id>/run')
def run(session_id):
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        if error:
            return error
        try:
            payload, rooms_inventory = _load_availability(
                parse_period(session['date_from']), parse_period(session['date_to']))
        except Exception as exc:
            current_app.logger.warning('Exam planner: availability unknown: %s', exc)
            return _error('Room occupancy cannot be verified right now (a timetable import may be '
                          'running). Nothing was changed; try again in a few minutes.', 503)
        try:
            summary = planner.run(conn, session, rooms_inventory, payload)
        except RuntimeError as exc:
            return _error(str(exc), 500)
        detail = _detail(conn, store.get_session(conn, session_id))
        if summary['status'] == 'pinned_invalid':
            return jsonify(run=summary, detail=detail), 409
        return jsonify(run=summary, detail=detail)


@blueprint.post('/sessions/<int:session_id>/confirm')
def confirm(session_id):
    exam_ids = _body().get('exam_ids')
    if exam_ids is not None and not _id_list(exam_ids):
        return _error(f'exam_ids must be a list of at most {MAX_IDS} exam ids.')
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        if error:
            return error
        try:
            payload, rooms_inventory = _load_availability(
                parse_period(session['date_from']), parse_period(session['date_to']))
        except Exception as exc:
            current_app.logger.warning('Exam planner: availability unknown on confirm: %s', exc)
            return _error('Room occupancy cannot be verified right now (a timetable import may be '
                          'running). Nothing was reserved; try again in a few minutes.', 503)
        days = sorted({date.fromisoformat(e['date']) for e in store.exams(conn, session_id)})
        tt_blocked = availability.blocked_slots(
            store.rooms(conn, session['faculty_code']), rooms_inventory, payload, days, store.get_slots(conn))
        result = store.confirm(conn, session, blocked=tt_blocked, exam_ids=exam_ids)
        conn.commit()
        return jsonify(**result, detail=_detail(conn, session))


@blueprint.post('/sessions/<int:session_id>/retract')
def retract(session_id):
    exam_ids = _body().get('exam_ids')
    if exam_ids is not None and not _id_list(exam_ids):
        return _error(f'exam_ids must be a list of at most {MAX_IDS} exam ids.')
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        if error:
            return error
        count = store.retract(conn, session, exam_ids)
        return jsonify(retracted=count, detail=_detail(conn, session))


@blueprint.get('/sessions/<int:session_id>/export.csv')
def export(session_id):
    with _db() as conn:
        session, error = _session_or_error(conn, session_id)
        if error:
            return error
        detail = _detail(conn, session)
    return csv_export.session_export_csv(session, detail)


# ── All exams of every faculty, by faculty and series (read only) ────────


def _overview_args():
    """(date_from, date_to, faculty) from the query; bad dates are ignored."""
    start = parse_period(request.args.get('from')) if request.args.get('from') else None
    end = parse_period(request.args.get('to')) if request.args.get('to') else None
    code = (request.args.get('only') or '').strip() or None
    return (start.isoformat() if start else None, end.isoformat() if end else None, code)


def _overview_exams(conn):
    """The overview narrowed by every filter of the query (as on screen)."""
    start, end, code = _overview_args()
    status = request.args.get('status') or None
    period = request.args.get('period', type=int)
    return store.filter_overview(store.overview(conn, start, end, code, period),
                                 series=(request.args.get('series') or '').strip() or None,
                                 specialization=(request.args.get('spec') or '').strip() or None,
                                 status=status if status in store.OVERVIEW_STATUSES else None,
                                 query=request.args.get('q'),
                                 year=(request.args.get('year') or '').strip() or None,
                                 section=(request.args.get('section') or '').strip() or None)


@blueprint.get('/overview')
def overview():
    """Every faculty's exams; open to every secretary (no faculty needed)."""
    with _db() as conn:
        return jsonify(exams=_overview_exams(conn), faculties=store.faculties(conn),
                       periods=store.periods(conn), sessions=store.all_sessions(conn),
                       slots=store.get_slots(conn))


@blueprint.get('/overview.csv')
def overview_csv():
    with _db() as conn:
        exams = _overview_exams(conn)
        start, end, code = _overview_args()
        name = csv_export.overview_filename(conn, request.args, start, end, code)
    return csv_export.overview_export_csv(exams, name)


def _parse_ics_ids(raw):
    text = (raw or '').strip()
    if not text:
        return None, None
    parts = [p.strip() for p in text.split(',') if p.strip()]
    if not parts:
        return None, None
    if len(parts) > csv_export.MAX_ICS_EXAMS:
        return None, f'Too many exams selected (max {csv_export.MAX_ICS_EXAMS} exams per calendar file).'
    ids = set()
    for p in parts:
        if not p.isdigit() or int(p) <= 0:
            return None, 'Invalid exam id list.'
        ids.add(int(p))
    return ids, None


def _ics_export_response(conn, exams):
    exams = [e for e in exams if e.get('status') == 'confirmed' and e.get('slot') and e.get('date')]
    wanted_ids, err = _parse_ics_ids(request.args.get('ids'))
    if err:
        return _error(err, 400)
    if wanted_ids is not None:
        exams = [e for e in exams if e['id'] in wanted_ids]
    else:
        if len(exams) > csv_export.MAX_ICS_EXAMS:
            return _error(
                f'Too many exams ({len(exams)}). Narrow the filters by series or search '
                f'(max {csv_export.MAX_ICS_EXAMS} exams per calendar file).',
                400,
            )
        has_narrow = bool((request.args.get('series') or '').strip() or (request.args.get('q') or '').strip())
        if not has_narrow and len(exams) > csv_export.UNFILTERED_ICS_MAX:
            return _error(
                f'Too many exams ({len(exams)}) without a series or search filter. '
                'Select your series or search your group/professor before exporting to calendar.',
                400,
            )
    if not exams:
        return _error('No confirmed exams match the selection.', 400)
    start, end, code = _overview_args()
    filename = csv_export.overview_filename(conn, request.args, start, end, code, ext='.ics')
    cal_name = filename[:-4] if filename.endswith('.ics') else filename
    return csv_export.overview_export_ics(exams, filename, cal_name=cal_name)


@blueprint.get('/overview.ics')
def overview_ics():
    with _db() as conn:
        return _ics_export_response(conn, _overview_exams(conn))


_PUBLIC_FIELDS = (
    'id', 'faculty_code', 'faculty_name', 'period_id', 'session_name', 'series',
    'section', 'specialization', 'year', 'date', 'slot', 'sub_slot', 'room',
    'room_name', 'building', 'subject', 'professor', 'groups', 'students',
    'duration', 'spacing', 'status',
)


def _public_exams(conn):
    return [{k: e.get(k) for k in _PUBLIC_FIELDS}
            for e in _overview_exams(conn) if e['status'] == 'confirmed']


@blueprint.get('/public/overview')
def public_overview():
    """Public read-only schedule of confirmed exams for students and guests."""
    with _db() as conn:
        periods = [{'id': p['id'], 'name': p['name'], 'date_from': p['date_from'], 'date_to': p['date_to']}
                   for p in store.periods(conn)]
        return jsonify(exams=_public_exams(conn), faculties=store.faculties(conn),
                       periods=periods, slots=store.get_slots(conn))


@blueprint.get('/public/overview.csv')
def public_overview_csv():
    with _db() as conn:
        exams = [{**e, 'reason': ''} for e in _public_exams(conn)]
        start, end, code = _overview_args()
        name = csv_export.overview_filename(conn, request.args, start, end, code)
    return csv_export.overview_export_csv(exams, name)


@blueprint.get('/public/overview.ics')
def public_overview_ics():
    with _db() as conn:
        return _ics_export_response(conn, _public_exams(conn))


@blueprint.get('/template.csv')
def template():
    return csv_export.template_csv()


# ── Demo only: sample files ──────────────────────────────────────────────

def _sample_set():
    from .samples import DEMO
    return _services().get('samples') or DEMO


@blueprint.get('/samples')
def list_samples():
    if not _services().get('demo'):
        return _error('Not available.', 404)
    return jsonify([{'faculty': f, 'filename': n} for f, n in _sample_set().files])


@blueprint.get('/samples/<path:filename>')
def get_sample(filename):
    if not _services().get('demo'):
        return _error('Not available.', 404)
    try:
        return jsonify(filename=filename, content=_sample_set().read_sample(filename))
    except KeyError:
        return _error('Unknown sample.', 404)

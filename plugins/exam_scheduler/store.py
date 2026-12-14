"""SQLite storage for exam sessions. No Flask.

Every function takes an open connection (rows as sqlite3.Row); the caller
owns the transaction. Tables are prefixed ``exam_`` and created on demand.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, datetime, timezone

from .model import DEFAULT_SLOTS, norm, room_display, slot_minutes, sub_slots_for

SCHEMA_VERSION = '8'

# The twelve faculties of UTCN: nine in Cluj-Napoca, three at the North
# University Centre in Baia Mare. Codes follow the faculties' own sites
# (ac.utcluj.ro, fau.utcluj.ro, ...); secretaries can add, rename or delete.
DEFAULT_FACULTIES = (
    ('AC', 'Automation and Computer Science'),
    ('ARMM', 'Automotive, Mechatronics and Mechanical Engineering'),
    ('FAU', 'Architecture and Urban Planning'),
    ('CONS', 'Civil Engineering'),
    ('ETTI', 'Electronics, Telecommunications and Information Technology'),
    ('IE', 'Electrical Engineering'),
    ('IIRMP', 'Industrial Engineering, Robotics and Production Management'),
    ('IMM', 'Materials and Environmental Engineering'),
    ('INST', 'Building Services Engineering'),
    ('ING', 'Engineering (Baia Mare)'),
    ('LIT', 'Letters (Baia Mare)'),
    ('STI', 'Sciences (Baia Mare)'),
)

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS exam_faculties (
        code TEXT PRIMARY KEY, name TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS exam_secretaries (
        email TEXT PRIMARY KEY COLLATE NOCASE, faculty_code TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS exam_rooms (
        id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE, name TEXT NOT NULL,
        label TEXT, building TEXT, capacity INTEGER CHECK (capacity IS NULL OR capacity > 0),
        blocked INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS exam_faculty_rooms (
        faculty_code TEXT NOT NULL, room_id INTEGER NOT NULL,
        PRIMARY KEY (faculty_code, room_id))""",
    """CREATE TABLE IF NOT EXISTS exam_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)""",
    # A session of the university ("Sesiunea de iarnă 2027"): the same name
    # and days for every faculty. Each faculty plans its exams in its own part
    # of it (exam_sessions), created when the faculty first opens it.
    """CREATE TABLE IF NOT EXISTS exam_periods (
        id INTEGER PRIMARY KEY, name TEXT, date_from TEXT NOT NULL, date_to TEXT NOT NULL,
        created_at TEXT NOT NULL, hidden INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS exam_sessions (
        id INTEGER PRIMARY KEY, faculty_code TEXT NOT NULL, date_from TEXT NOT NULL,
        date_to TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft', created_at TEXT NOT NULL,
        last_run TEXT)""",
    """CREATE TABLE IF NOT EXISTS exam_exams (
        id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL, key TEXT NOT NULL, code TEXT,
        subject TEXT NOT NULL, professor TEXT NOT NULL, series TEXT, groups_json TEXT NOT NULL,
        students INTEGER NOT NULL, duration INTEGER NOT NULL, spacing INTEGER NOT NULL,
        date TEXT NOT NULL, specialization TEXT, year TEXT, source_file TEXT NOT NULL, section TEXT,
        UNIQUE (session_id, key))""",
    """CREATE TABLE IF NOT EXISTS exam_pins (
        exam_id INTEGER PRIMARY KEY, slot TEXT, room_id INTEGER,
        CHECK (slot IS NOT NULL OR room_id IS NOT NULL))""",
    """CREATE TABLE IF NOT EXISTS exam_favorites (
        faculty_code TEXT NOT NULL, subject_norm TEXT NOT NULL, professor_norm TEXT NOT NULL,
        room_id INTEGER NOT NULL, PRIMARY KEY (faculty_code, subject_norm, professor_norm, room_id))""",
    """CREATE TABLE IF NOT EXISTS exam_assignments (
        exam_id INTEGER PRIMARY KEY, date TEXT NOT NULL, slot TEXT NOT NULL, room_id INTEGER NOT NULL)""",
    # The shared register. confirm() runs in BEGIN IMMEDIATE and enforces that
    # different faculties/professors never share (room_id, date, slot), while
    # the same professor may pack short exams sequentially up to 180 min.
    """CREATE TABLE IF NOT EXISTS exam_bookings (
        id INTEGER PRIMARY KEY, room_id INTEGER NOT NULL, date TEXT NOT NULL, slot TEXT NOT NULL,
        faculty_code TEXT NOT NULL, exam_id INTEGER NOT NULL UNIQUE, professor_norm TEXT NOT NULL,
        subject TEXT NOT NULL, confirmed_at TEXT NOT NULL,
        confirmed_by TEXT  -- empty until Microsoft 365 login (README.md)
        )""",
    'CREATE INDEX IF NOT EXISTS idx_exam_exams_session ON exam_exams(session_id)',
    'CREATE INDEX IF NOT EXISTS idx_exam_bookings_date ON exam_bookings(date)',
    'CREATE INDEX IF NOT EXISTS idx_exam_bookings_prof ON exam_bookings(professor_norm, date, slot)',
    'CREATE INDEX IF NOT EXISTS idx_exam_bookings_room_slot ON exam_bookings(room_id, date, slot)',
)


def _migrate_shared_bookings(conn):
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'exam_bookings'").fetchone()
    if row and 'UNIQUE (room_id, date, slot)' in (row['sql'] or ''):
        conn.execute('ALTER TABLE exam_bookings RENAME TO _exam_bookings_v2')
        conn.execute("""CREATE TABLE exam_bookings (
            id INTEGER PRIMARY KEY, room_id INTEGER NOT NULL, date TEXT NOT NULL, slot TEXT NOT NULL,
            faculty_code TEXT NOT NULL, exam_id INTEGER NOT NULL UNIQUE, professor_norm TEXT NOT NULL,
            subject TEXT NOT NULL, confirmed_at TEXT NOT NULL, confirmed_by TEXT)""")
        conn.execute("""INSERT INTO exam_bookings (id, room_id, date, slot, faculty_code, exam_id,
                        professor_norm, subject, confirmed_at, confirmed_by)
                        SELECT id, room_id, date, slot, faculty_code, exam_id,
                        professor_norm, subject, confirmed_at, confirmed_by FROM _exam_bookings_v2""")
        conn.execute('DROP TABLE _exam_bookings_v2')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_exam_bookings_date ON exam_bookings(date)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_exam_bookings_prof ON exam_bookings(professor_norm, date, slot)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_exam_bookings_room_slot ON exam_bookings(room_id, date, slot)')


def ensure_schema(conn):
    conn.execute('PRAGMA foreign_keys = ON')
    row = None
    try:
        row = conn.execute("SELECT value FROM exam_settings WHERE key = 'schema_version'").fetchone()
        if row and row[0] == SCHEMA_VERSION:
            return
    except sqlite3.OperationalError:
        pass
    old = int(row[0]) if row and str(row[0]).isdigit() else 0
    for statement in SCHEMA:
        conn.execute(statement)
    # Columns added after the first release, for databases made before them.
    for table, column, ddl in (('exam_exams', 'series', 'series TEXT'),
                               ('exam_rooms', 'blocked', 'blocked INTEGER NOT NULL DEFAULT 0'),
                               ('exam_sessions', 'name', 'name TEXT'),
                               ('exam_sessions', 'period_id', 'period_id INTEGER'),
                               ('exam_exams', 'section', 'section TEXT'),
                               ('exam_periods', 'hidden', 'hidden INTEGER NOT NULL DEFAULT 0')):
        if column not in {r[1] for r in conn.execute(f'PRAGMA table_info({table})')}:
            conn.execute(f'ALTER TABLE {table} ADD COLUMN {ddl}')
    _link_sessions_to_periods(conn)
    _migrate_shared_bookings(conn)
    conn.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_exam_sessions_period '
                 'ON exam_sessions(period_id, faculty_code)')
    if old < 4:     # new database, or one made with the first three faculties only:
        # add the missing ones once; names already there are kept, and a
        # faculty deleted later is not brought back by a later start.
        conn.executemany('INSERT OR IGNORE INTO exam_faculties (code, name) VALUES (?, ?)', DEFAULT_FACULTIES)
    if 4 <= old < 6:
        _rename_faculty(conn, 'AU', 'FAU')   # Architecture's own short name (fau.utcluj.ro)
    conn.execute("INSERT OR REPLACE INTO exam_settings (key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,))


def _rename_faculty(conn, old, new):
    """Give a faculty another code everywhere it is stored; nothing happens
    if ``old`` is gone or ``new`` is already taken."""
    if not faculty_exists(conn, old) or faculty_exists(conn, new):
        return
    conn.execute('UPDATE exam_faculties SET code = ? WHERE code = ?', (new, old))
    for table in ('exam_faculty_rooms', 'exam_sessions', 'exam_favorites', 'exam_bookings', 'exam_secretaries'):
        conn.execute(f'UPDATE {table} SET faculty_code = ? WHERE faculty_code = ?', (new, old))


def _link_sessions_to_periods(conn):
    """Sessions made before shared sessions existed: those of different
    faculties with exactly the same days become one shared session (named
    after the first that had a name); different days are never merged."""
    rows = conn.execute('SELECT id, faculty_code, name, date_from, date_to, created_at FROM exam_sessions '
                        'WHERE period_id IS NULL ORDER BY id').fetchall()
    for row in rows:
        period = conn.execute("""SELECT id, name FROM exam_periods p WHERE date_from = ? AND date_to = ?
                                  AND NOT EXISTS (SELECT 1 FROM exam_sessions s
                                                  WHERE s.period_id = p.id AND s.faculty_code = ?)
                                  ORDER BY id LIMIT 1""",
                              (row['date_from'], row['date_to'], row['faculty_code'])).fetchone()
        if period is None:
            period_id = conn.execute('INSERT INTO exam_periods (name, date_from, date_to, created_at) '
                                     'VALUES (?, ?, ?, ?)',
                                     (row['name'], row['date_from'], row['date_to'], row['created_at'])).lastrowid
        else:
            period_id = period['id']
            if not period['name'] and row['name']:
                conn.execute('UPDATE exam_periods SET name = ? WHERE id = ?', (row['name'], period_id))
        conn.execute('UPDATE exam_sessions SET period_id = ? WHERE id = ?', (period_id, row['id']))


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


# ── Faculties, rooms, settings ───────────────────────────────────────────

def faculties(conn):
    return [dict(r) for r in conn.execute('SELECT code, name FROM exam_faculties ORDER BY code')]


def add_faculty(conn, code, name):
    conn.execute('INSERT INTO exam_faculties (code, name) VALUES (?, ?)', (code, name))


def delete_faculty(conn, code):
    """Remove a faculty with no sessions: its room list and favourites go too.

    Raises ValueError (with a message for the secretary) when it cannot go.
    """
    if not faculty_exists(conn, code):
        raise KeyError(code)
    count = conn.execute('SELECT COUNT(DISTINCT s.id) FROM exam_sessions s JOIN exam_exams e ON e.session_id = s.id '
                         'WHERE s.faculty_code = ?', (code,)).fetchone()[0]
    if count:
        raise ValueError(f'{code} still has exams in {count} session(s). Remove them first.')
    if conn.execute('SELECT COUNT(*) FROM exam_faculties').fetchone()[0] <= 1:
        raise ValueError('Keep at least one faculty.')
    for table in ('exam_faculty_rooms', 'exam_favorites', 'exam_sessions', 'exam_secretaries'):   # its sessions are empty
        conn.execute(f'DELETE FROM {table} WHERE faculty_code = ?', (code,))
    conn.execute('DELETE FROM exam_faculties WHERE code = ?', (code,))


def secretary_faculty(conn, email):
    if not email:
        return None
    row = conn.execute('SELECT faculty_code FROM exam_secretaries WHERE email = ?',
                       (str(email).strip().lower(),)).fetchone()
    return row['faculty_code'] if row else None


def secretaries(conn, faculty=None):
    if faculty:
        rows = conn.execute('SELECT email, faculty_code FROM exam_secretaries WHERE faculty_code = ? ORDER BY email',
                            (faculty,))
    else:
        rows = conn.execute('SELECT email, faculty_code FROM exam_secretaries ORDER BY faculty_code, email')
    return [dict(r) for r in rows]


def add_secretary(conn, email, faculty_code):
    if not faculty_exists(conn, faculty_code):
        raise KeyError(faculty_code)
    clean = str(email or '').strip().lower()
    conn.execute('INSERT OR REPLACE INTO exam_secretaries (email, faculty_code) VALUES (?, ?)', (clean, faculty_code))


def delete_secretary(conn, email):
    conn.execute('DELETE FROM exam_secretaries WHERE email = ?', (str(email or '').strip().lower(),))


def faculty_exists(conn, code):
    return bool(conn.execute('SELECT 1 FROM exam_faculties WHERE code = ?', (code,)).fetchone())


def sync_rooms(conn, inventory):
    """Add rooms from the timetable's calendar inventory (by e-mail).

    Names and buildings follow the inventory; capacities and faculty lists
    entered by the secretariat are never touched.
    """
    for item in inventory:
        email = (item.get('email') or '').strip()
        if not email or '@' not in email:
            continue
        conn.execute(
            """INSERT INTO exam_rooms (email, name, label, building) VALUES (?, ?, ?, ?)
               ON CONFLICT(email) DO UPDATE SET name = excluded.name, label = excluded.label,
               building = excluded.building""",
            (email, item.get('name') or email, item.get('room') or None, item.get('building') or None))
    return conn.execute('SELECT COUNT(*) FROM exam_rooms').fetchone()[0]


def _today():
    return date.today().isoformat()


def rooms(conn, faculty=None, ids=None):
    """Rooms (all, a faculty's list, or the given ids), each with the
    faculties that may use it and its confirmed bookings in sessions not over
    yet (``booked``: {faculty code: count}): a run of such a session keeps
    them where they are, even those of days already past."""
    query = 'SELECT id, email, name, label, building, capacity, blocked FROM exam_rooms'
    params = ()
    if faculty:
        query += ' WHERE id IN (SELECT room_id FROM exam_faculty_rooms WHERE faculty_code = ?)'
        params = (faculty,)
    elif ids is not None:
        ids = list(ids)
        if not ids:
            return []
        query += f' WHERE id IN ({",".join("?" * len(ids))})'
        params = tuple(ids)
    result = [dict(r) for r in conn.execute(query + ' ORDER BY building, name', params)]
    links, booked = {}, {}
    for row in conn.execute('SELECT faculty_code, room_id FROM exam_faculty_rooms'):
        links.setdefault(row['room_id'], []).append(row['faculty_code'])
    for row in conn.execute("""SELECT b.room_id, b.faculty_code, COUNT(*) AS n FROM exam_bookings b
                               JOIN exam_exams e ON e.id = b.exam_id JOIN exam_sessions s ON s.id = e.session_id
                               WHERE s.date_to >= ? GROUP BY b.room_id, b.faculty_code""", (_today(),)):
        booked.setdefault(row['room_id'], {})[row['faculty_code']] = row['n']
    for room in result:
        room['faculties'] = sorted(links.get(room['id'], []))
        room['blocked'] = bool(room['blocked'])
        room['booked'] = booked.get(room['id'], {})
    return result


def room_exists(conn, room_id):
    return bool(conn.execute('SELECT 1 FROM exam_rooms WHERE id = ?', (room_id,)).fetchone())


def room_pins(conn, faculty, room_id):
    """Exams of the faculty with this room fixed: [(exam id, subject)]."""
    rows = conn.execute("""SELECT e.id, e.subject FROM exam_pins p JOIN exam_exams e ON e.id = p.exam_id
                           JOIN exam_sessions s ON s.id = e.session_id
                           WHERE s.faculty_code = ? AND p.room_id = ?""", (faculty, room_id))
    return [(r['id'], r['subject']) for r in rows]


def set_room_faculty(conn, room_id, faculty, on):
    """Add the room to the faculty's list, or take it out. Taking it out also
    unfixes it from the faculty's exams (a fixed interval is kept) and drops
    the drafts placed in it: those exams wait for the next run."""
    if on:
        conn.execute('INSERT OR IGNORE INTO exam_faculty_rooms (faculty_code, room_id) VALUES (?, ?)',
                     (faculty, room_id))
        return
    conn.execute('DELETE FROM exam_faculty_rooms WHERE faculty_code = ? AND room_id = ?', (faculty, room_id))
    conn.execute("""DELETE FROM exam_assignments WHERE room_id = ? AND exam_id NOT IN (SELECT exam_id FROM exam_bookings)
                    AND exam_id IN (SELECT e.id FROM exam_exams e JOIN exam_sessions s ON s.id = e.session_id
                                    WHERE s.faculty_code = ?)""", (room_id, faculty))
    for exam_id, _ in room_pins(conn, faculty, room_id):
        conn.execute('UPDATE exam_pins SET room_id = NULL WHERE exam_id = ?', (exam_id,))
        conn.execute('DELETE FROM exam_pins WHERE exam_id = ? AND slot IS NULL', (exam_id,))
    for (sid,) in conn.execute('SELECT id FROM exam_sessions WHERE faculty_code = ?', (faculty,)).fetchall():
        _sync_last_run(conn, sid)


def set_rooms_faculty(conn, room_ids, faculty, on=True):
    """Add or remove multiple rooms for ``faculty`` in one transaction."""
    if on:
        conn.executemany('INSERT OR IGNORE INTO exam_faculty_rooms (faculty_code, room_id) VALUES (?, ?)',
                         [(faculty, rid) for rid in room_ids])
    else:
        for rid in room_ids:
            set_room_faculty(conn, rid, faculty, False)


def placed_by_hand(conn, session_id, exam_id):
    """The exam was just put in its place by a fix: the last run's "could not
    place it" and "moved since the previous run" no longer describe it."""
    row = conn.execute('SELECT last_run FROM exam_sessions WHERE id = ?', (session_id,)).fetchone()
    if not row or not row['last_run']:
        return
    run = json.loads(row['last_run'])
    changed = False
    if isinstance(run.get('unscheduled'), list):
        kept = [u for u in run['unscheduled'] if u.get('exam_id') != exam_id]
        changed = len(kept) != len(run['unscheduled'])
        run['unscheduled'] = kept
    if isinstance(run.get('changes'), dict) and str(exam_id) in run['changes']:
        del run['changes'][str(exam_id)]
        changed = True
    if changed:
        conn.execute('UPDATE exam_sessions SET last_run = ? WHERE id = ?', (json.dumps(run), session_id))


def _sync_last_run(conn, session_id):
    """Prune deleted exams (and dropped assignment changes) from last_run."""
    row = conn.execute('SELECT last_run FROM exam_sessions WHERE id = ?', (session_id,)).fetchone()
    if not row or not row['last_run']:
        return
    run = json.loads(row['last_run'])
    live_ids = {r['id'] for r in conn.execute('SELECT id FROM exam_exams WHERE session_id = ?', (session_id,))}
    changed = False
    if isinstance(run.get('unscheduled'), list):
        kept = [u for u in run['unscheduled'] if u.get('exam_id') in live_ids]
        if len(kept) != len(run['unscheduled']):
            run['unscheduled'] = kept
            changed = True
    if isinstance(run.get('changes'), dict):
        kept_changes = {k: v for k, v in run['changes'].items() if int(k) in live_ids}
        if len(kept_changes) != len(run['changes']):
            run['changes'] = kept_changes
            changed = True
    if changed:
        conn.execute('UPDATE exam_sessions SET last_run = ? WHERE id = ?', (json.dumps(run), session_id))


def update_room(conn, room_id, capacity=..., faculty_codes=None, blocked=None):
    if not conn.execute('SELECT 1 FROM exam_rooms WHERE id = ?', (room_id,)).fetchone():
        raise KeyError(room_id)
    if capacity is not ...:
        conn.execute('UPDATE exam_rooms SET capacity = ? WHERE id = ?', (capacity, room_id))
    if blocked is not None:
        conn.execute('UPDATE exam_rooms SET blocked = ? WHERE id = ?', (int(bool(blocked)), room_id))
    if faculty_codes is not None:
        conn.execute('DELETE FROM exam_faculty_rooms WHERE room_id = ?', (room_id,))
        conn.executemany('INSERT INTO exam_faculty_rooms (faculty_code, room_id) VALUES (?, ?)',
                         [(code, room_id) for code in sorted(set(faculty_codes))])


def get_slots(conn):
    row = conn.execute("SELECT value FROM exam_settings WHERE key = 'slots'").fetchone()
    return json.loads(row['value']) if row else list(DEFAULT_SLOTS)


# ── Sessions and exams ───────────────────────────────────────────────────

_SESSION_COLUMNS = """s.id, s.faculty_code, s.period_id, p.name, p.date_from, p.date_to, s.status,
                      s.created_at, s.last_run"""


def sessions(conn, faculty):
    """The faculty's parts of shared sessions, newest first."""
    rows = conn.execute(f"""SELECT {_SESSION_COLUMNS},
                                  (SELECT COUNT(*) FROM exam_exams e WHERE e.session_id = s.id) AS exams,
                                  (SELECT COUNT(*) FROM exam_bookings b JOIN exam_exams e ON e.id = b.exam_id
                                   WHERE e.session_id = s.id) AS confirmed
                           FROM exam_sessions s JOIN exam_periods p ON p.id = s.period_id
                           WHERE s.faculty_code = ? ORDER BY p.date_from DESC""", (faculty,))
    return [dict(r) for r in rows]


MAX_SESSION_NAME = 80


def clean_session_name(text):
    """Trimmed, single-spaced name; None when empty (the period is shown)."""
    name = ' '.join(str(text or '').split())[:MAX_SESSION_NAME]
    return name or None


# ── Shared sessions (the same for every faculty) ─────────────────────────

def periods(conn, faculty=None, include_hidden=False):
    """Every shared session, newest first, with the faculties that have
    exams in it and, for ``faculty``, its own part (session_id, counts)."""
    parts_by_period = {}
    for p in conn.execute("""SELECT s.id, s.period_id, s.faculty_code,
                                    (SELECT COUNT(*) FROM exam_exams e WHERE e.session_id = s.id) AS exams,
                                    (SELECT COUNT(*) FROM exam_bookings b JOIN exam_exams e ON e.id = b.exam_id
                                     WHERE e.session_id = s.id) AS confirmed
                             FROM exam_sessions s ORDER BY s.faculty_code"""):
        parts_by_period.setdefault(p['period_id'], []).append(p)
    where = '' if include_hidden else ' WHERE hidden = 0'
    result = []
    for row in conn.execute(f'SELECT id, name, date_from, date_to, created_at, hidden FROM exam_periods{where} '
                            'ORDER BY date_from DESC, id DESC').fetchall():
        period = dict(row)
        period['hidden'] = bool(period['hidden'])
        parts = parts_by_period.get(row['id'], [])
        period['faculties'] = [{'code': p['faculty_code'], 'exams': p['exams'], 'confirmed': p['confirmed']}
                               for p in parts if p['exams']]
        mine = next((p for p in parts if p['faculty_code'] == faculty), None)
        period['session_id'] = mine['id'] if mine else None
        period['exams'] = mine['exams'] if mine else 0
        period['confirmed'] = mine['confirmed'] if mine else 0
        result.append(period)
    return result


def get_period(conn, period_id):
    row = conn.execute('SELECT * FROM exam_periods WHERE id = ?', (period_id,)).fetchone()
    if not row:
        return None
    period = dict(row)
    period['hidden'] = bool(period.get('hidden'))
    return period


def set_period_hidden(conn, period_id, hidden):
    conn.execute('UPDATE exam_periods SET hidden = ? WHERE id = ?', (int(bool(hidden)), period_id))


def create_period(conn, date_from, date_to, name=None):
    return conn.execute('INSERT INTO exam_periods (name, date_from, date_to, created_at) VALUES (?, ?, ?, ?)',
                        (clean_session_name(name), date_from, date_to, _now())).lastrowid


def period_with_dates(conn, date_from, date_to):
    row = conn.execute('SELECT id FROM exam_periods WHERE date_from = ? AND date_to = ? ORDER BY id LIMIT 1',
                       (date_from, date_to)).fetchone()
    return row['id'] if row else None


def rename_period(conn, period_id, name):
    conn.execute('UPDATE exam_periods SET name = ? WHERE id = ?', (clean_session_name(name), period_id))


def update_period_dates(conn, period_id, date_from, date_to):
    """Update a shared session's date range; raises ValueError if any faculty's
    exams would fall outside the new range."""
    outside = conn.execute(
        """SELECT s.faculty_code, COUNT(*) AS n
           FROM exam_exams e JOIN exam_sessions s ON s.id = e.session_id
           WHERE s.period_id = ? AND (e.date < ? OR e.date > ?)
           GROUP BY s.faculty_code ORDER BY s.faculty_code""",
        (period_id, date_from, date_to)).fetchall()
    if outside:
        who = ', '.join(f'{r["faculty_code"]} ({r["n"]})' for r in outside)
        raise ValueError(f'Cannot shrink the session: exams fall outside the new dates in {who}.')
    conn.execute('UPDATE exam_periods SET date_from = ?, date_to = ? WHERE id = ?',
                 (date_from, date_to, period_id))
    conn.execute('UPDATE exam_sessions SET date_from = ?, date_to = ? WHERE period_id = ?',
                 (date_from, date_to, period_id))


def period_exam_count(conn, period_id):
    return conn.execute('SELECT COUNT(*) FROM exam_exams e JOIN exam_sessions s ON s.id = e.session_id '
                        'WHERE s.period_id = ?', (period_id,)).fetchone()[0]


def delete_period(conn, period_id):
    """Delete a shared session no faculty has exams in (with its empty parts)."""
    conn.execute('DELETE FROM exam_sessions WHERE period_id = ?', (period_id,))
    conn.execute('DELETE FROM exam_periods WHERE id = ?', (period_id,))


def open_period(conn, period_id, faculty):
    """The faculty's part of the shared session (made on first use): its id."""
    period = get_period(conn, period_id)
    conn.execute('INSERT OR IGNORE INTO exam_sessions (faculty_code, period_id, date_from, date_to, created_at) '
                 'VALUES (?, ?, ?, ?, ?)',
                 (faculty, period_id, period['date_from'], period['date_to'], _now()))
    row = conn.execute('SELECT id FROM exam_sessions WHERE period_id = ? AND faculty_code = ?',
                       (period_id, faculty)).fetchone()
    return row['id']


def create_session(conn, faculty, date_from, date_to, name=None):
    """The faculty's part of the shared session with exactly these days,
    made if none has them yet (a name given names a new or unnamed one)."""
    period_id = period_with_dates(conn, date_from, date_to)
    if period_id is None:
        period_id = create_period(conn, date_from, date_to, name)
    elif clean_session_name(name) and not get_period(conn, period_id)['name']:
        rename_period(conn, period_id, name)
    return open_period(conn, period_id, faculty)


def rename_session(conn, session_id, name):
    """Renames the shared session: the same name for every faculty."""
    conn.execute('UPDATE exam_periods SET name = ? WHERE id = (SELECT period_id FROM exam_sessions WHERE id = ?)',
                 (clean_session_name(name), session_id))


def get_session(conn, session_id):
    """The faculty's part, with the shared session's name and days."""
    row = conn.execute(f'SELECT {_SESSION_COLUMNS} FROM exam_sessions s JOIN exam_periods p ON p.id = s.period_id '
                       'WHERE s.id = ?', (session_id,)).fetchone()
    return dict(row) if row else None


def delete_session(conn, session_id):
    """Remove the faculty's exams from the shared session (their confirmed
    rooms are released); the shared session stays for the other faculties."""
    for (exam_id,) in conn.execute('SELECT id FROM exam_exams WHERE session_id = ?', (session_id,)).fetchall():
        delete_exam(conn, exam_id)
    conn.execute('DELETE FROM exam_sessions WHERE id = ?', (session_id,))


def _exam_dict(row):
    exam = dict(row)
    exam['groups'] = json.loads(exam.pop('groups_json'))
    return exam


def exams(conn, session_id):
    return [_exam_dict(r) for r in conn.execute(
        'SELECT * FROM exam_exams WHERE session_id = ? ORDER BY date, subject, id', (session_id,))]


def _check_confirmed_update(conn, session_id, exam, row, bk):
    """Return a moved-invalidation dict if updating ``exam`` breaks its confirmed booking ``bk``."""
    new_seats = row['students'] * (row['spacing'] + 1)
    cap = bk['capacity']
    slot_min = slot_minutes(bk['slot'])
    if cap is None or cap < new_seats:
        return {
            'id': exam['id'], 'subject': exam['subject'], 'professor': exam['professor'],
            'source_file': exam['source_file'], 'outgrown': True,
            'seats': new_seats, 'capacity': cap, 'pinned': False, 'confirmed': True,
        }
    if slot_min < row['duration']:
        return {
            'id': exam['id'], 'subject': exam['subject'], 'professor': exam['professor'],
            'source_file': exam['source_file'], 'outgrown': True, 'duration_exceeded': True,
            'duration': row['duration'], 'slot_minutes': slot_min,
            'seats': new_seats, 'capacity': cap, 'pinned': False, 'confirmed': True,
        }
    if norm(exam['professor']) != norm(row['professor']):
        new_prof = norm(row['professor'])
        room_clash = conn.execute(
            """SELECT b.id FROM exam_bookings b
               WHERE b.room_id = ? AND b.date = ? AND b.slot = ? AND b.exam_id != ?
                 AND b.professor_norm != ?""",
            (bk['room_id'], exam['date'], bk['slot'], exam['id'], new_prof)).fetchone()
        if room_clash:
            return {
                'id': exam['id'], 'subject': exam['subject'], 'professor': row['professor'],
                'source_file': exam['source_file'], 'professor_conflict': True,
                'pinned': False, 'confirmed': True,
            }
        clash = conn.execute(
            """SELECT b.faculty_code, b.subject, e.session_id FROM exam_bookings b
               LEFT JOIN exam_exams e ON e.id = b.exam_id
               WHERE b.professor_norm = ? AND b.date = ? AND b.slot = ? AND b.exam_id != ?""",
            (new_prof, exam['date'], bk['slot'], exam['id'])).fetchone()
        if clash and (clash['session_id'] != session_id or norm(clash['subject']) != norm(row['subject'])):
            return {
                'id': exam['id'], 'subject': exam['subject'], 'professor': row['professor'],
                'source_file': exam['source_file'], 'professor_conflict': True,
                'pinned': False, 'confirmed': True,
            }
    return None


def _check_shared_slot_overflow(bookings, current_by_id, incoming_by_key, removed_ids, moved, moved_ids):
    """Flag surviving confirmed exams whose shared (date, slot, room) now exceeds slot_minutes."""
    bk_groups = {}
    for exam_id, bk in bookings.items():
        if exam_id in removed_ids or exam_id in moved_ids:
            continue
        ex = current_by_id.get(exam_id)
        if not ex:
            continue
        inc = incoming_by_key.get(ex['key'])
        dur = inc['duration'] if inc else ex['duration']
        d = inc['date'] if inc else ex['date']
        bk_groups.setdefault((d, bk['slot'], bk['room_id']), []).append((exam_id, dur))
    for (_d, sl, _rid), items in bk_groups.items():
        total_dur = sum(dur for _, dur in items)
        limit = slot_minutes(sl)
        if len(items) > 1 and total_dur > limit:
            for exam_id, _ in items:
                if exam_id not in moved_ids:
                    ex = current_by_id[exam_id]
                    moved.append({
                        'id': exam_id, 'subject': ex['subject'], 'professor': ex['professor'],
                        'source_file': ex['source_file'], 'outgrown': True, 'duration_exceeded': True,
                        'combined_minutes': total_dur, 'slot_minutes': limit,
                        'seats': ex['students'] * (ex['spacing'] + 1), 'capacity': bookings[exam_id]['capacity'],
                        'pinned': False, 'confirmed': True,
                    })
                    moved_ids.add(exam_id)


def import_plan(conn, session_id, rows_by_file):
    """What an import would do: {added, updated, removed, moved}.

    removed = exams of the re-imported files that are no longer listed, with
    pin/booking flags; moved = kept exams whose day changes: their place in
    the plan (and their confirmed room, on the old day) no longer holds.
    """
    current = {e['key']: e for e in exams(conn, session_id)}
    current_by_id = {e['id']: e for e in current.values()}
    incoming = {row['key'] for rows in rows_by_file.values() for row in rows}
    bookings = {r['exam_id']: dict(r) for r in conn.execute(
        """SELECT b.exam_id, b.slot, b.room_id, r.capacity, r.name AS room_name, r.building AS room_building
           FROM exam_bookings b JOIN exam_rooms r ON r.id = b.room_id
           JOIN exam_exams e ON e.id = b.exam_id WHERE e.session_id = ?""", (session_id,))}
    drafts = {r['exam_id']: dict(r) for r in conn.execute(
        """SELECT a.exam_id, a.slot, a.room_id, r.capacity
           FROM exam_assignments a JOIN exam_rooms r ON r.id = a.room_id
           JOIN exam_exams e ON e.id = a.exam_id WHERE e.session_id = ?""", (session_id,))}
    moved = []
    stale_drafts = []
    for rows in rows_by_file.values():
        for row in rows:
            exam = current.get(row['key'])
            if not exam:
                continue
            bk = bookings.get(exam['id'])
            dr = drafts.get(exam['id'])
            new_seats = row['students'] * (row['spacing'] + 1)
            if exam['date'] != row['date']:
                moved.append({
                    'id': exam['id'], 'subject': exam['subject'], 'professor': exam['professor'],
                    'source_file': exam['source_file'], 'date_changed': True,
                    'from': exam['date'], 'to': row['date'], 'pinned': False,
                    'confirmed': bool(bk),
                })
                continue
            if bk:
                invalid = _check_confirmed_update(conn, session_id, exam, row, bk)
                if invalid:
                    moved.append(invalid)
                    continue
            elif dr:
                cap = dr['capacity']
                if cap is None or cap < new_seats or slot_minutes(dr['slot']) < row['duration']:
                    stale_drafts.append(exam['id'])
    removed = []
    for key, exam in current.items():
        if exam['source_file'] in rows_by_file and key not in incoming:
            removed.append({
                'id': exam['id'], 'subject': exam['subject'], 'professor': exam['professor'],
                'source_file': exam['source_file'],
                'pinned': bool(conn.execute('SELECT 1 FROM exam_pins WHERE exam_id = ?', (exam['id'],)).fetchone()),
                'confirmed': exam['id'] in bookings,
            })
    incoming_by_key = {row['key']: row for rows in rows_by_file.values() for row in rows}
    _check_shared_slot_overflow(
        bookings, current_by_id, incoming_by_key,
        {r['id'] for r in removed}, moved, {m['id'] for m in moved})
    added = sum(1 for k in incoming if k not in current)
    return {'added': added, 'updated': len(incoming) - added, 'removed': removed, 'moved': moved,
            'stale_drafts': stale_drafts}


def apply_import(conn, session_id, rows_by_file):
    """Insert new exams, update kept ones (their pins stay), delete removed ones."""
    plan = import_plan(conn, session_id, rows_by_file)
    for item in plan['removed']:
        delete_exam(conn, item['id'])
    for item in plan['moved']:          # another day or outgrown/clashing: old place and booking are void
        for table in ('exam_assignments', 'exam_bookings'):
            conn.execute(f'DELETE FROM {table} WHERE exam_id = ?', (item['id'],))
    for exam_id in plan.get('stale_drafts', ()):
        conn.execute('DELETE FROM exam_assignments WHERE exam_id = ?', (exam_id,))
    moved_ids = {m['id'] for m in plan['moved']}
    for rows in rows_by_file.values():
        for row in rows:
            values = (row['code'], row['subject'], row['professor'], row.get('series'), json.dumps(row['groups']),
                      row['students'], row['duration'], row['spacing'], row['date'],
                      row['specialization'], row['year'], row['source_file'], row.get('section'))
            existing = conn.execute('SELECT id FROM exam_exams WHERE session_id = ? AND key = ?',
                                    (session_id, row['key'])).fetchone()
            if existing:
                conn.execute("""UPDATE exam_exams SET code = ?, subject = ?, professor = ?, series = ?, groups_json = ?,
                                students = ?, duration = ?, spacing = ?, date = ?, specialization = ?,
                                year = ?, source_file = ?, section = ? WHERE id = ?""", values + (existing['id'],))
                if existing['id'] not in moved_ids:
                    conn.execute('UPDATE exam_bookings SET professor_norm = ?, subject = ? WHERE exam_id = ?',
                                 (norm(row['professor']), row['subject'], existing['id']))
            else:
                conn.execute("""INSERT INTO exam_exams (code, subject, professor, series, groups_json, students,
                                duration, spacing, date, specialization, year, source_file, section, session_id, key)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                             values + (session_id, row['key']))
    _sync_last_run(conn, session_id)
    return plan


def add_exam(conn, session_id, row):
    """One exam added by hand (``importer.manual_exam``); returns its id."""
    exam_id = conn.execute("""INSERT INTO exam_exams (code, subject, professor, series, groups_json, students,
                              duration, spacing, date, specialization, year, source_file, section, session_id, key)
                              VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                           (row['code'], row['subject'], row['professor'], row['series'], json.dumps(row['groups']),
                            row['students'], row['duration'], row['spacing'], row['date'], row['specialization'],
                            row['year'], row['source_file'], row['section'], session_id, row['key'])).lastrowid
    return exam_id


def remove_exam(conn, session_id, exam_id):
    """Delete one exam of the session, with its fixed place, draft place and
    booking (the room is released). False when it is not in the session."""
    if not conn.execute('SELECT 1 FROM exam_exams WHERE id = ? AND session_id = ?', (exam_id, session_id)).fetchone():
        return False
    delete_exam(conn, exam_id)
    _sync_last_run(conn, session_id)
    return True


def delete_exam(conn, exam_id):
    for table in ('exam_pins', 'exam_assignments', 'exam_bookings'):
        conn.execute(f'DELETE FROM {table} WHERE exam_id = ?', (exam_id,))
    conn.execute('DELETE FROM exam_exams WHERE id = ?', (exam_id,))


def file_exams(conn, session_id, filename):
    """Exams of ``session_id`` imported from ``filename``, with pin/confirmed flags."""
    rows = conn.execute(
        """SELECT e.id, e.subject, e.professor,
                  EXISTS (SELECT 1 FROM exam_pins p WHERE p.exam_id = e.id) AS pinned,
                  EXISTS (SELECT 1 FROM exam_bookings b WHERE b.exam_id = e.id) AS confirmed
           FROM exam_exams e WHERE e.session_id = ? AND e.source_file = ?
           ORDER BY e.date, e.subject, e.id""",
        (session_id, filename)).fetchall()
    return [dict(r) for r in rows]


def delete_file(conn, session_id, filename):
    """Delete every exam of ``session_id`` imported from ``filename``."""
    ids = [r[0] for r in conn.execute(
        'SELECT id FROM exam_exams WHERE session_id = ? AND source_file = ?', (session_id, filename))]
    for exam_id in ids:
        delete_exam(conn, exam_id)
    if ids:
        _sync_last_run(conn, session_id)
    return len(ids)


def update_exam(conn, session_id, exam_id, row, force=False):
    """Update one exam inline, keeping its draft/confirmed booking when still valid.

    Returns {'needs_confirmation': bool, 'reason': str | None,
             'booking_released': bool, 'draft_dropped': bool}.
    """
    exam = conn.execute('SELECT * FROM exam_exams WHERE id = ? AND session_id = ?', (exam_id, session_id)).fetchone()
    if not exam:
        raise KeyError(exam_id)
    bk = conn.execute(
        """SELECT b.*, r.capacity, r.blocked,
                  EXISTS (SELECT 1 FROM exam_faculty_rooms f
                          JOIN exam_sessions s ON s.id = ?
                          WHERE f.room_id = b.room_id AND f.faculty_code = s.faculty_code) AS listed
           FROM exam_bookings b JOIN exam_rooms r ON r.id = b.room_id
           WHERE b.exam_id = ?""",
        (session_id, exam_id)).fetchone()
    dr = conn.execute(
        """SELECT a.*, r.capacity, r.blocked
           FROM exam_assignments a JOIN exam_rooms r ON r.id = a.room_id
           WHERE a.exam_id = ?""",
        (exam_id,)).fetchone()

    new_seats = row['students'] * (row['spacing'] + 1)
    reason = None
    if bk:
        if exam['date'] != row['date']:
            reason = f'Day changed from {exam["date"]} to {row["date"]}: its confirmed room will be released.'
        elif not bk['listed'] or bk['blocked'] or bk['capacity'] is None or bk['capacity'] < new_seats:
            reason = f'Needs {new_seats} seats (room has {bk["capacity"] or "no"} seats): its confirmed room will be released.'
        elif slot_minutes(bk['slot']) < row['duration']:
            reason = f'Duration ({row["duration"]} min) exceeds {bk["slot"]}: its confirmed room will be released.'
        else:
            room_peers = conn.execute(
                """SELECT b.professor_norm, e.duration, e.session_id
                   FROM exam_bookings b LEFT JOIN exam_exams e ON e.id = b.exam_id
                   WHERE b.room_id = ? AND b.date = ? AND b.slot = ? AND b.exam_id != ?""",
                (bk['room_id'], row['date'], bk['slot'], exam_id)).fetchall()
            new_prof = norm(row['professor'])
            if any(p['session_id'] != session_id or p['professor_norm'] != new_prof for p in room_peers):
                reason = 'Another professor is confirmed in that room and interval: its confirmed room will be released.'
            elif room_peers and sum(p['duration'] or 0 for p in room_peers) + row['duration'] > slot_minutes(bk['slot']):
                reason = f'Combined duration exceeds {bk["slot"]}: its confirmed room will be released.'
            elif norm(exam['professor']) != new_prof:
                clash = conn.execute(
                    """SELECT b.subject, e.session_id FROM exam_bookings b
                       LEFT JOIN exam_exams e ON e.id = b.exam_id
                       WHERE b.professor_norm = ? AND b.date = ? AND b.slot = ? AND b.exam_id != ?""",
                    (new_prof, row['date'], bk['slot'], exam_id)).fetchone()
                if clash and (clash['session_id'] != session_id or norm(clash['subject']) != norm(row['subject'])):
                    reason = f'{row["professor"]} already has a confirmed exam in {bk["slot"]}: its confirmed room will be released.'
        if reason and not force:
            return {'needs_confirmation': True, 'reason': reason, 'booking_released': False, 'draft_dropped': False}

    booking_released = False
    draft_dropped = False
    if bk and reason:
        conn.execute('DELETE FROM exam_bookings WHERE exam_id = ?', (exam_id,))
        conn.execute('DELETE FROM exam_assignments WHERE exam_id = ?', (exam_id,))
        booking_released = True
    elif bk:
        conn.execute('UPDATE exam_bookings SET professor_norm = ?, subject = ? WHERE exam_id = ?',
                     (norm(row['professor']), row['subject'], exam_id))
    elif dr:
        invalid_draft = (
            exam['date'] != row['date']
            or dr['blocked'] or dr['capacity'] is None or dr['capacity'] < new_seats
            or slot_minutes(dr['slot']) < row['duration']
        )
        if invalid_draft:
            conn.execute('DELETE FROM exam_assignments WHERE exam_id = ?', (exam_id,))
            draft_dropped = True

    conn.execute(
        """UPDATE exam_exams SET code = ?, subject = ?, professor = ?, series = ?, groups_json = ?,
           students = ?, duration = ?, spacing = ?, date = ?, specialization = ?, year = ?,
           section = ?, key = ? WHERE id = ?""",
        (row['code'], row['subject'], row['professor'], row['series'], json.dumps(row['groups']),
         row['students'], row['duration'], row['spacing'], row['date'], row['specialization'],
         row['year'], row['section'], row['key'], exam_id))
    _sync_last_run(conn, session_id)
    return {'needs_confirmation': False, 'reason': None,
            'booking_released': booking_released, 'draft_dropped': draft_dropped}


def period_professors(conn, period_id):
    """Distinct (professor, faculty_code) pairs across all sessions of ``period_id``."""
    rows = conn.execute(
        """SELECT DISTINCT e.professor, s.faculty_code
           FROM exam_exams e JOIN exam_sessions s ON s.id = e.session_id
           WHERE s.period_id = ? ORDER BY e.professor""",
        (period_id,)).fetchall()
    return [(r['professor'], r['faculty_code']) for r in rows]


def broken_bookings(conn, session_id):
    """Confirmed bookings in ``session_id`` whose room is now blocked, uncapacitated,
    too small, or removed from the faculty's list."""
    rows = conn.execute(
        """SELECT b.exam_id, e.subject, r.name AS room_name, r.building AS room_building,
                  r.capacity, r.blocked, e.students * (e.spacing + 1) AS seats,
                  EXISTS (SELECT 1 FROM exam_faculty_rooms f JOIN exam_sessions s ON s.id = e.session_id
                          WHERE f.room_id = b.room_id AND f.faculty_code = s.faculty_code) AS listed
           FROM exam_bookings b JOIN exam_exams e ON e.id = b.exam_id
           JOIN exam_rooms r ON r.id = b.room_id
           WHERE e.session_id = ?""",
        (session_id,)).fetchall()
    broken = []
    for r in rows:
        room = room_display(r['room_name'], r['room_building'])
        reason = (f"{room} is no longer in the faculty's list" if not r['listed']
                  else f'{room} is blocked' if r['blocked']
                  else f'{room} has no capacity filled in' if r['capacity'] is None
                  else f'{room} has {r["capacity"]} seats; the exam needs {r["seats"]}'
                  if r['capacity'] < r['seats'] else None)
        if reason:
            broken.append({'exam_id': r['exam_id'], 'subject': r['subject'],
                           'room_name': room, 'reason': reason})
    return broken


def exam_in_session(conn, session_id, exam_id):
    return bool(conn.execute('SELECT 1 FROM exam_exams WHERE id = ? AND session_id = ?',
                             (exam_id, session_id)).fetchone())


# ── Pins, favourites, assignments ────────────────────────────────────────

def pins(conn, session_id):
    rows = conn.execute("""SELECT p.exam_id, p.slot, p.room_id FROM exam_pins p
                           JOIN exam_exams e ON e.id = p.exam_id WHERE e.session_id = ?""", (session_id,))
    return {r['exam_id']: (r['slot'], r['room_id']) for r in rows}


def set_pin(conn, exam_id, slot, room_id):
    if slot is None and room_id is None:
        conn.execute('DELETE FROM exam_pins WHERE exam_id = ?', (exam_id,))
    else:
        conn.execute("""INSERT INTO exam_pins (exam_id, slot, room_id) VALUES (?, ?, ?)
                        ON CONFLICT(exam_id) DO UPDATE SET slot = excluded.slot, room_id = excluded.room_id""",
                     (exam_id, slot, room_id))


def favorites(conn, faculty):
    """{(subject_norm, professor_norm): {room_id}} for the faculty (kept across sessions)."""
    result = {}
    for row in conn.execute('SELECT subject_norm, professor_norm, room_id FROM exam_favorites '
                            'WHERE faculty_code = ?', (faculty,)):
        result.setdefault((row['subject_norm'], row['professor_norm']), set()).add(row['room_id'])
    return result


def set_favorite(conn, faculty, subject, professor, room_id, on):
    key = (faculty, norm(subject), norm(professor), room_id)
    if on:
        conn.execute('INSERT OR IGNORE INTO exam_favorites VALUES (?, ?, ?, ?)', key)
    else:
        conn.execute('DELETE FROM exam_favorites WHERE faculty_code = ? AND subject_norm = ? '
                     'AND professor_norm = ? AND room_id = ?', key)


def assignments(conn, session_id):
    rows = conn.execute("""SELECT a.exam_id, a.date, a.slot, a.room_id FROM exam_assignments a
                           JOIN exam_exams e ON e.id = a.exam_id WHERE e.session_id = ?""", (session_id,))
    return {r['exam_id']: (r['slot'], r['room_id']) for r in rows}


def save_run(conn, session_id, placements, summary):
    conn.execute("""DELETE FROM exam_assignments WHERE exam_id IN
                    (SELECT id FROM exam_exams WHERE session_id = ?)""", (session_id,))
    conn.executemany('INSERT INTO exam_assignments (exam_id, date, slot, room_id) VALUES (?, ?, ?, ?)',
                     [(p.exam_id, p.day.isoformat(), p.slot, p.room_id) for p in placements])
    conn.execute('UPDATE exam_sessions SET last_run = ? WHERE id = ?', (json.dumps(summary), session_id))


# ── University-wide overview (every faculty, read only) ──────────────────

NO_SERIES = '(no series)'


def all_sessions(conn, include_hidden=False):
    """Every faculty's part of every shared session, newest first."""
    where = '' if include_hidden else ' WHERE p.hidden = 0'
    rows = conn.execute(f"""SELECT s.id, s.faculty_code, s.period_id, p.name, p.date_from, p.date_to,
                                  (SELECT COUNT(*) FROM exam_exams e WHERE e.session_id = s.id) AS exams
                           FROM exam_sessions s JOIN exam_periods p ON p.id = s.period_id{where}
                           ORDER BY p.date_from DESC, s.faculty_code""")
    return [dict(r) for r in rows]


def _series_sort_key(text):
    """Natural order: 'CTI2-B' before 'CTI10-A'; the missing series goes last."""
    if text == NO_SERIES:
        return (1, [])
    return (0, [(0, int(p), '') if p.isdigit() else (1, 0, p) for p in re.split(r'(\d+)', norm(text)) if p])


def overview(conn, date_from=None, date_to=None, faculty=None, period_id=None, include_hidden=False):
    """Every exam of every faculty, with where it stands, sorted by faculty,
    series, day, interval and subject.

    status: confirmed (room reserved in the shared register), planned (draft
    of the last run, not reserved), unscheduled (the last run could not place
    it; ``reason`` says why) or not_planned (no run since it was imported).
    """
    query = """SELECT e.id, e.subject, e.professor, e.series, e.groups_json, e.students, e.spacing,
                      e.duration, e.date, e.specialization, e.year, e.section, s.faculty_code, s.id AS session_id,
                      p.name AS session_name,
                      s.period_id,
                      s.last_run, b.slot AS b_slot, b.room_id AS b_room, a.slot AS a_slot, a.room_id AS a_room
               FROM exam_exams e JOIN exam_sessions s ON s.id = e.session_id
               JOIN exam_periods p ON p.id = s.period_id
               LEFT JOIN exam_bookings b ON b.exam_id = e.id AND b.date = e.date
               LEFT JOIN exam_assignments a ON a.exam_id = e.id AND a.date = e.date WHERE 1 = 1"""
    params = []
    if not include_hidden:
        query += ' AND p.hidden = 0'
    if date_from:
        query += ' AND e.date >= ?'
        params.append(date_from)
    if date_to:
        query += ' AND e.date <= ?'
        params.append(date_to)
    if faculty:
        query += ' AND s.faculty_code = ?'
        params.append(faculty)
    if period_id:
        query += ' AND s.period_id = ?'
        params.append(period_id)
    room_by_id = {r['id']: r for r in rooms(conn)}
    names = {f['code']: f['name'] for f in faculties(conn)}
    runs = {}
    result = []
    for row in conn.execute(query, params):
        if row['session_id'] not in runs:
            run = json.loads(row['last_run']) if row['last_run'] else {}
            runs[row['session_id']] = {u['exam_id']: u['reason'] for u in run.get('unscheduled') or []}
        reasons = runs[row['session_id']]
        if row['b_slot']:
            status, slot, room_id = 'confirmed', row['b_slot'], row['b_room']
        elif row['a_slot']:
            status, slot, room_id = 'planned', row['a_slot'], row['a_room']
        else:
            status, slot, room_id = ('unscheduled' if row['id'] in reasons else 'not_planned'), None, None
        room = room_by_id.get(room_id) or {}
        result.append({
            'id': row['id'], 'faculty_code': row['faculty_code'],
            'faculty_name': names.get(row['faculty_code'], row['faculty_code']),
            'session_id': row['session_id'], 'session_name': row['session_name'], 'period_id': row['period_id'],
            'series': (row['series'] or '').strip() or NO_SERIES,
            'subject': row['subject'], 'professor': row['professor'],
            'groups': json.loads(row['groups_json']), 'students': row['students'],
            'spacing': row['spacing'], 'duration': row['duration'], 'date': row['date'],
            'specialization': (row['specialization'] or '').strip() or None, 'year': row['year'],
            'section': row['section'],
            'status': status, 'slot': slot, 'room_id': room_id,
            'room': (room.get('label') or room.get('name')) if room else None,
            'room_name': room.get('name'), 'building': room.get('building'),
            'reason': reasons.get(row['id']) if status == 'unscheduled' else None,
        })
    sub_map = sub_slots_for([
        (e['id'], (e['session_id'], norm(e['professor']), e['date']), e['slot'], e['room_id'], e['duration'])
        for e in result if e['slot'] and e['room_id']
    ])
    for e in result:
        e['sub_slot'] = sub_map.get(e['id'])
    result.sort(key=lambda e: (e['faculty_code'], _series_sort_key(e['series']), e['date'],
                               e['sub_slot'] or e['slot'] or '~', norm(e['subject'])))
    return result


NO_SPECIALIZATION = '-'
OVERVIEW_STATUSES = ('confirmed', 'planned', 'unscheduled', 'not_planned')


def filter_overview(exams, series=None, specialization=None, status=None, query=None, year=None, section=None):
    """The overview narrowed like the screen: series and specialization are
    matched ignoring case and accents ('-' = no specialization given); every
    word of ``query`` must appear in the subject, professor, series, groups,
    specialization, room or building."""
    result = exams
    words = norm(query).split()
    if words:
        def hay(e):
            return norm(' '.join([e['subject'], e['professor'], e['series'], ' '.join(e['groups']),
                                  e['specialization'] or '', e['room'] or '', e['building'] or '']))
        result = [e for e in result if all(w in hay(e) for w in words)]
    if specialization:
        want = None if specialization == NO_SPECIALIZATION else norm(specialization)
        result = [e for e in result if (norm(e['specialization']) if e['specialization'] else None) == want]
    if section:                    # 'RO', 'EN' or '-' = no section given
        want = None if section == NO_SPECIALIZATION else section.upper()
        result = [e for e in result if e['section'] == want]
    if year:                       # '-' = no year given
        want = None if year == NO_SPECIALIZATION else norm(year)
        result = [e for e in result if (norm(e['year']) if str(e['year'] or '').strip() else None) == want]
    if series:
        result = [e for e in result if norm(e['series']) == norm(series)]
    if status:
        result = [e for e in result if e['status'] == status]
    return result


# ── Shared register of bookings ──────────────────────────────────────────

def bookings_in(conn, date_from, date_to):
    rows = conn.execute("""SELECT b.*, r.name AS room_name, e.session_id, e.series, e.groups_json
                           FROM exam_bookings b
                           JOIN exam_rooms r ON r.id = b.room_id
                           LEFT JOIN exam_exams e ON e.id = b.exam_id
                           WHERE b.date BETWEEN ? AND ?""", (date_from, date_to))
    return [dict(r) for r in rows]


def _stale_reason(row, room, tt):
    if not row['listed']:
        return f"{room} is no longer in the faculty's list"
    if row['blocked']:
        return f'{room} is blocked'
    if row['capacity'] is None:
        return f'{room} has no capacity filled in'
    if row['capacity'] < row['seats']:
        return f'{room} has {row["capacity"]} seats; the exam needs {row["seats"]}'
    return tt[1] if tt else None


def _confirm_conflict(row, message):
    return {'exam_id': row['exam_id'], 'subject': row['subject'], 'message': message}


def confirm(conn, session, by=None, blocked=None, exam_ids=None):
    """Book planned, not yet booked exams of the session (all, or ``exam_ids``).

    Runs in one IMMEDIATE transaction; a row rejected by the unique index,
    Timetable occupancy, professor conflict, or cross-session student group
    conflict is reported, the rest are booked.
    """
    if exam_ids is not None and not exam_ids:
        return {'booked': 0, 'conflicts': []}
    if conn.in_transaction:
        conn.commit()
    conn.execute('BEGIN IMMEDIATE')
    booked, conflicts = 0, []
    where_ids = ''
    params = [session['faculty_code'], session['id']]
    if exam_ids is not None:
        where_ids = f' AND a.exam_id IN ({",".join("?" * len(exam_ids))})'
        params.extend(exam_ids)
    rows = conn.execute(f"""SELECT a.exam_id, a.date, a.slot, a.room_id, e.professor, e.subject, e.duration,
                                  e.series, e.groups_json, r.name AS room_name,
                                  r.building AS room_building, r.capacity, r.blocked,
                                  e.students * (e.spacing + 1) AS seats,
                                  EXISTS (SELECT 1 FROM exam_faculty_rooms f WHERE f.room_id = a.room_id
                                          AND f.faculty_code = ?) AS listed
                           FROM exam_assignments a JOIN exam_exams e ON e.id = a.exam_id
                           JOIN exam_rooms r ON r.id = a.room_id
                           WHERE e.session_id = ? AND a.exam_id NOT IN (SELECT exam_id FROM exam_bookings){where_ids}""",
                        params).fetchall()
    for row in rows:
        # The draft may be older than a change on the Rooms screen or Timetable.
        room = room_display(row['room_name'], row['room_building'])
        tt = blocked.get((row['room_id'], date.fromisoformat(row['date']), row['slot'])) if blocked else None
        stale = _stale_reason(row, room, tt)
        if stale:
            conflicts.append(_confirm_conflict(row, f'{stale} since the last run. Run again to move this exam.'))
            continue
        prof_norm = norm(row['professor'])
        room_existing = conn.execute(
            """SELECT b.faculty_code, b.subject, b.professor_norm, e.session_id, e.duration
               FROM exam_bookings b LEFT JOIN exam_exams e ON e.id = b.exam_id
               WHERE b.room_id = ? AND b.date = ? AND b.slot = ?""",
            (row['room_id'], row['date'], row['slot'])).fetchall()
        other = next((r for r in room_existing
                      if r['session_id'] != session['id'] or r['professor_norm'] != prof_norm), None)
        if other:
            conflicts.append(_confirm_conflict(
                row,
                f'{room} at {row["slot"]} on {row["date"]} was confirmed meanwhile by '
                f'{other["faculty_code"]} ({other["subject"]}). Run again to move this exam.'))
            continue
        if room_existing:
            used_min = sum(r['duration'] or 0 for r in room_existing)
            if used_min + row['duration'] > slot_minutes(row['slot']):
                conflicts.append(_confirm_conflict(
                    row,
                    f'{room} at {row["slot"]} on {row["date"]} has only '
                    f'{slot_minutes(row["slot"]) - used_min} min left. Run again to move this exam.'))
                continue
        prof_clashes = conn.execute(
            """SELECT b.faculty_code, b.subject, b.room_id, e.session_id FROM exam_bookings b
               LEFT JOIN exam_exams e ON e.id = b.exam_id
               WHERE b.professor_norm = ? AND b.date = ? AND b.slot = ?""",
            (prof_norm, row['date'], row['slot'])).fetchall()
        clash = next((c for c in prof_clashes
                      if c['session_id'] != session['id']
                      or (c['room_id'] != row['room_id'] and norm(c['subject']) != norm(row['subject']))), None)
        if clash:
            who = ('this session' if clash['session_id'] == session['id']
                   else f'faculty {clash["faculty_code"]}' if clash['faculty_code'] != session['faculty_code']
                   else f'another {session["faculty_code"]} session')
            conflicts.append(_confirm_conflict(
                row,
                f'{row["professor"]} already has a confirmed exam ({clash["subject"]}) at {who} '
                f'at {row["slot"]} on {row["date"]}. Run again to move this exam.'))
            continue
        my_groups = set(json.loads(row['groups_json'] or '[]'))
        my_series = norm(row['series'] or '')
        group_peers = conn.execute(
            """SELECT b.subject, e.groups_json, e.series
               FROM exam_bookings b JOIN exam_exams e ON e.id = b.exam_id
               WHERE b.faculty_code = ? AND e.session_id != ? AND b.date = ? AND b.slot = ?""",
            (session['faculty_code'], session['id'], row['date'], row['slot'])).fetchall()
        g_clash = None
        for peer in group_peers:
            peer_groups = set(json.loads(peer['groups_json'] or '[]'))
            peer_series = norm(peer['series'] or '')
            if (my_groups and peer_groups and (my_groups & peer_groups)) or (
                my_series and my_series == peer_series and (not my_groups or not peer_groups)
            ):
                g_clash = peer
                break
        if g_clash:
            conflicts.append(_confirm_conflict(
                row,
                f'Students already have a confirmed exam ({g_clash["subject"]}) in another '
                f'{session["faculty_code"]} session at {row["slot"]} on {row["date"]}. Run again to move this exam.'))
            continue
        conn.execute("""INSERT INTO exam_bookings (room_id, date, slot, faculty_code, exam_id,
                        professor_norm, subject, confirmed_at, confirmed_by)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                     (row['room_id'], row['date'], row['slot'], session['faculty_code'], row['exam_id'],
                      prof_norm, row['subject'], _now(), by))
        booked += 1
    return {'booked': booked, 'conflicts': conflicts}


def retract(conn, session, exam_ids=None):
    """Remove this faculty's bookings for the session (all, or the given exams).

    Each released exam stays in the plan as a draft, in the place it had
    booked, until the planner runs again."""
    where = 'faculty_code = ? AND exam_id IN (SELECT id FROM exam_exams WHERE session_id = ?)'
    params = [session['faculty_code'], session['id']]
    if exam_ids is not None:
        if not exam_ids:
            return 0
        where += f' AND exam_id IN ({",".join("?" * len(exam_ids))})'
        params += list(exam_ids)
    conn.execute(f"""INSERT INTO exam_assignments (exam_id, date, slot, room_id)
                     SELECT exam_id, date, slot, room_id FROM exam_bookings WHERE {where}
                     ON CONFLICT(exam_id) DO UPDATE SET date = excluded.date, slot = excluded.slot,
                     room_id = excluded.room_id""", params)
    return conn.execute(f'DELETE FROM exam_bookings WHERE {where}', params).rowcount

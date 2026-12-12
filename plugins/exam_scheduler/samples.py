"""Synthetic demo data: rooms, their timetable calendars, series files and
a simulated /availability-data.json. Used by demo.py and the tests only."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import store
from .availability import source_key

DATA = Path(__file__).parent / 'demo_files'

# email, name, label, building, capacity (None = not filled in yet), faculties
ROOMS = (
    ('bt40@campus.example', 'Baritiu - Sala 40', '40', 'Baritiu', 80, ('AC', 'IE')),
    ('bt503@campus.example', 'Baritiu - Sala BT 503', 'BT 503', 'Baritiu', 60, ('AC',)),
    ('btp03@campus.example', 'Baritiu - Sala P03', 'P03', 'Baritiu', 40, ('AC',)),
    ('btp04@campus.example', 'Baritiu - Sala P04', 'P04', 'Baritiu', 30, ('AC',)),
    ('daica1@campus.example', 'DAIC - Aula A1', 'A1', 'DAIC', 120, ('AC', 'IE')),
    ('daic205@campus.example', 'DAIC - Sala 205', '205', 'DAIC', 50, ('IE',)),
    ('obs11@campus.example', 'Observatorului - Sala 11', '11', 'Observatorului', 36, ('AC',)),
    ('obs204@campus.example', 'Observatorului - Sala 204', '204', 'Observatorului', None, ('AC',)),
    ('mem101@campus.example', 'Memorandumului - Sala 101', '101', 'Memorandumului', 90, ('IE',)),
    ('mem102@campus.example', 'Memorandumului - Sala 102', '102', 'Memorandumului', 45, ('IE',)),
)
SAMPLE_FILES = (('AC', 'ac-cti2-a.csv'), ('AC', 'ac-cti2-b.csv'), ('AC', 'ac-is3.csv'), ('IE', 'ie-an1.csv'))
SESSION = ('2027-01-25', '2027-01-29')

# Timetable bookings in the session week: (email, title, start, end)
EVENTS = (
    ('daica1@campus.example', 'Dissertation defences', '2027-01-27T08:00:00', '2027-01-27T14:00:00'),
    ('btp03@campus.example', 'Computer graphics (laboratory)', '2027-01-25T08:00:00', '2027-01-25T12:00:00'),
    ('bt40@campus.example', 'Doctoral seminar', '2027-01-28T14:00:00', '2027-01-28T16:00:00'),
)
FAILED = {'daic205@campus.example'}     # its last timetable import failed


def calendar_url(email):
    return f'https://outlook.office365.com/owa/calendar/{email}/demo/calendar.ics'


def inventory():
    """Stand-in for the app's calendars table."""
    return [{'email': email, 'url': calendar_url(email), 'name': f'UTCN - {name}', 'room': label,
             'building': building, 'enabled': 1} for email, name, label, building, *_ in ROOMS]


def simulated_availability(start=None, end=None, now=None):
    """Stand-in for /availability-data.json; imports count as just verified."""
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    calendars = {}
    for email, name, label, building, *_ in ROOMS:
        ok = email not in FAILED
        calendars[source_key(calendar_url(email))] = {
            'name': f'UTCN - {name}', 'room': label, 'building': building, 'enabled': 1,
            'freshness': {'status': 'success' if ok else 'failed', 'checked_at': stamp,
                          'last_success': stamp if ok else None,
                          'window': {'from': '2026-11-01', 'to': '2027-08-31'} if ok else None}}
    events = [{'title': title, 'start': start_at, 'end': end_at,
               'source': source_key(calendar_url(email))} for email, title, start_at, end_at in EVENTS]
    return {'calendars': calendars, 'events': events}


def read_sample(filename):
    if filename not in {name for _, name in SAMPLE_FILES}:
        raise KeyError(filename)
    return (DATA / filename).read_text(encoding='utf-8')


def seed(conn):
    """Rooms with capacities and faculty lists, as a secretariat would enter them.

    Only into an empty database: what was changed since is never overwritten.
    """
    store.ensure_schema(conn)
    if conn.execute('SELECT 1 FROM exam_rooms LIMIT 1').fetchone():
        return
    store.sync_rooms(conn, inventory())
    for email, _, _, _, capacity, faculties in ROOMS:
        room_id = conn.execute('SELECT id FROM exam_rooms WHERE email = ?', (email,)).fetchone()['id']
        store.update_room(conn, room_id, capacity, faculties)


def sqlite_db(path):
    """A db() service for a plain SQLite file (commit on success)."""
    @contextmanager
    def connect():
        conn = sqlite3.connect(str(path), timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    return connect

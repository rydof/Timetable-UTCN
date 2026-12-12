"""Demo data: rooms, their timetable calendars, series files and a simulated
/availability-data.json. Used by demo.py (``DEMO``) and the tests (their own
``SampleSet`` of synthetic files).

``DEMO`` follows real UTCN data (subjects, lecturers, group codes and room
names from the AC, FAU and IE timetables and exam schedules of 2025-2027);
student counts, capacities, dates and the timetable bookings are made up so
that the four demonstration scenarios of demo_files/README.md hold.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import store
from .availability import source_key


def calendar_url(email):
    return f'https://outlook.office365.com/owa/calendar/{email}/demo/calendar.ics'


@dataclass(frozen=True)
class SampleSet:
    directory: Path
    # email, name, label, building, capacity (None = not filled in yet), faculties
    rooms: tuple
    files: tuple                    # (faculty, file name)
    events: tuple = ()              # timetable bookings: (email, title, start, end)
    failed: frozenset = frozenset()  # rooms whose last timetable import failed
    session: tuple = ('2027-01-25', '2027-01-29')   # the tests' week; DEMO: three weeks

    def inventory(self):
        """Stand-in for the app's calendars table."""
        return [{'email': email, 'url': calendar_url(email), 'name': f'UTCN - {name}', 'room': label,
                 'building': building, 'enabled': 1} for email, name, label, building, *_ in self.rooms]

    def simulated_availability(self, start=None, end=None, now=None):
        """Stand-in for /availability-data.json; imports count as just verified."""
        stamp = (now or datetime.now(timezone.utc)).isoformat()
        calendars = {}
        for email, name, label, building, *_ in self.rooms:
            ok = email not in self.failed
            calendars[source_key(calendar_url(email))] = {
                'name': f'UTCN - {name}', 'room': label, 'building': building, 'enabled': 1,
                'freshness': {'status': 'success' if ok else 'failed', 'checked_at': stamp,
                              'last_success': stamp if ok else None,
                              'window': {'from': '2026-11-01', 'to': '2027-08-31'} if ok else None}}
        events = [{'title': title, 'start': start_at, 'end': end_at,
                   'source': source_key(calendar_url(email))} for email, title, start_at, end_at in self.events]
        return {'calendars': calendars, 'events': events}

    def read_sample(self, filename):
        if filename not in {name for _, name in self.files}:
            raise KeyError(filename)
        return (self.directory / filename).read_text(encoding='utf-8')

    def seed(self, conn):
        """Rooms with capacities and faculty lists, as a secretariat would enter them.

        Only into an empty database: what was changed since is never overwritten.
        """
        store.ensure_schema(conn)
        if conn.execute('SELECT 1 FROM exam_rooms LIMIT 1').fetchone():
            return
        store.sync_rooms(conn, self.inventory())
        for email, _, _, _, capacity, faculties in self.rooms:
            room_id = conn.execute('SELECT id FROM exam_rooms WHERE email = ?', (email,)).fetchone()['id']
            store.update_room(conn, room_id, capacity, faculties)


# Eight rooms. Names are real; capacities are not published, so these are
# chosen for the scenarios. P03 and the Instalatii aula serve AC and IE.
DEMO = SampleSet(
    directory=Path(__file__).parent / 'demo_files',
    rooms=(
        ('ac-40@campus.example', 'Baritiu 26-28 - Sala 40', '40', 'Baritiu 26-28', 80, ('AC',)),
        ('ac-d21@campus.example', 'Baritiu 26-28 - Sala D21', 'D21', 'Baritiu 26-28', 60, ('AC',)),
        ('p03@campus.example', 'Baritiu 28 - Sala P03', 'P03', 'Baritiu 28', 100, ('AC', 'IE')),
        ('aula-instalatii@campus.example', 'Instalatii - Aula', 'Aula Instalatii', '21 Decembrie 1989',
         120, ('AC', 'IE')),
        ('ie-h21@campus.example', 'Baritiu 28 - Sala H21', 'H21', 'Baritiu 28', 50, ('IE',)),
        ('ie-bt302@campus.example', 'Baritiu 8 - Sala BT 3.02', 'BT 3.02', 'Baritiu 8', 40, ('IE',)),
        ('fau-a3@campus.example', 'Observatorului - Amfiteatrul A3', 'A3', 'Observatorului', 80, ('FAU',)),
        ('fau-a2@campus.example', 'Observatorului - Amfiteatrul A2', 'A2', 'Observatorului', 60, ('FAU',)),
    ),
    files=(
        ('AC', 'ac-cti-an2-seria-a.csv'),
        ('AC', 'ac-cti-an2-english.csv'),
        ('IE', 'ie-an2-inginerie-electrica.csv'),
        ('FAU', 'arh-an1.csv'),
        ('FAU', 'arh-an2.csv'),
    ),
    # Wednesday 3 February both amphitheatres host studio reviews from 11:00,
    # so the two architecture exams of that day both fit into 08:00-11:00.
    events=(
        ('fau-a3@campus.example', 'Proiectare de arhitectura - corectura', '2027-02-03T11:00:00',
         '2027-02-03T20:00:00'),
        ('fau-a2@campus.example', 'Proiectare de arhitectura - corectura', '2027-02-03T11:00:00',
         '2027-02-03T20:00:00'),
    ),
    # A three-week winter session; each series sits one exam every 4-5 days.
    session=('2027-01-25', '2027-02-14'),
)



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

"""Demo data: rooms, their timetable calendars, series files and a simulated
/availability-data.json. Used by demo.py and the tests (which also have their
own ``SampleSet`` of synthetic files).

Two sets follow real UTCN data (subjects, lecturers, group codes and room
names from the AC, FAU and IE timetables and exam schedules of 2025-2027):

- ``FULL`` (the demo's default, ``DEMO``): every series of AC (Calculatoare
  and CTI), IE and Architecture, so the planner can be watched on a whole
  session (demo_files/full/README.md).
- ``SCENARIOS``: 24 exams built so that the four demonstration scenarios of
  demo_files/README.md hold.

Student counts, capacities and the timetable bookings are made up.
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
SCENARIOS = SampleSet(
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


def _full_files():
    directory = Path(__file__).parent / 'demo_files' / 'full'
    names = sorted(p.name for p in directory.glob('*.csv'))
    faculty = {'ac': 'AC', 'ie': 'IE', 'fau': 'FAU'}
    return tuple((faculty[n.split('-')[0]], n) for n in names)


# Every series of the three faculties: 44 series, about 250 exams. Room names
# are real (AC legend, IE exam schedules, FAU timetable); capacities are not
# published, so they are chosen to be plausible.
FULL = SampleSet(
    directory=Path(__file__).parent / 'demo_files' / 'full',
    rooms=(
        ('ac-40@campus.example', 'Baritiu 26-28 - Sala 40', '40', 'Baritiu 26-28', 150, ('AC',)),
        ('ac-d01@campus.example', 'Dorobantilor 71-73 - Sala D01', 'D01', 'Dorobantilor 71-73', 140, ('AC',)),
        ('ac-d21@campus.example', 'Baritiu 26-28 - Sala D21', 'D21', 'Baritiu 26-28', 60, ('AC', 'IE')),
        ('ac-356@campus.example', 'Baritiu 26-28 - Sala 356', '356', 'Baritiu 26-28', 50, ('AC',)),
        ('ac-26b@campus.example', 'Baritiu 28 - Sala 26B', '26B', 'Baritiu 28', 40, ('AC',)),
        ('p03@campus.example', 'Baritiu 28 - Sala P03', 'P03', 'Baritiu 28', 100, ('AC', 'IE')),
        ('aula-instalatii@campus.example', 'Instalatii - Aula', 'Aula Instalatii', '21 Decembrie 1989',
         160, ('AC', 'IE')),
        ('ie-p02@campus.example', 'Baritiu 28 - Sala P02', 'P02', 'Baritiu 28', 100, ('IE',)),
        ('ie-d22@campus.example', 'Baritiu 26-28 - Sala D22', 'D22', 'Baritiu 26-28', 60, ('IE',)),
        ('ie-h21@campus.example', 'Baritiu 28 - Sala H21', 'H21', 'Baritiu 28', 50, ('IE',)),
        ('ie-318@campus.example', 'Baritiu 26-28 - Sala 318', '318', 'Baritiu 26-28', 40, ('IE',)),
        ('ie-d04@campus.example', 'Dorobantilor 71-73 - Sala D04', 'D04', 'Dorobantilor 71-73', 40, ('IE',)),
        ('ie-bt302@campus.example', 'Baritiu 8 - Sala BT 3.02', 'BT 3.02', 'Baritiu 8', 30, ('IE',)),
        ('ie-bt303@campus.example', 'Baritiu 8 - Sala BT 3.03', 'BT 3.03', 'Baritiu 8', 30, ('IE',)),
        ('ie-bt305@campus.example', 'Baritiu 8 - Sala BT 3.05', 'BT 3.05', 'Baritiu 8', 30, ('IE',)),
        ('fau-a3@campus.example', 'Observatorului - Amfiteatrul A3', 'A3', 'Observatorului', 110, ('FAU',)),
        ('fau-a2@campus.example', 'Observatorului - Amfiteatrul A2', 'A2', 'Observatorului', 70, ('FAU',)),
        ('fau-109@campus.example', 'Observatorului - Atelier an 2 (sala 109)', '109', 'Observatorului', 60, ('FAU',)),
        ('fau-rdm@campus.example', 'Observatorului - RD Mezanin', 'RD Mezanin', 'Observatorului', 45, ('FAU',)),
    ),
    files=_full_files(),
    events=(
        # Studio reviews take the big amphitheatre from 11:00 on two days.
        ('fau-a3@campus.example', 'Proiectare de arhitectura - corectura', '2027-02-03T11:00:00',
         '2027-02-03T20:00:00'),
        ('fau-a3@campus.example', 'Proiectare de arhitectura - corectura', '2027-02-10T11:00:00',
         '2027-02-10T20:00:00'),
        # The only hall for 150 holds a conference the morning IE1 sits Bazele electrotehnicii.
        ('aula-instalatii@campus.example', 'Conferinta studenteasca', '2027-02-01T08:00:00',
         '2027-02-01T14:00:00'),
        ('p03@campus.example', 'Sustinere proiecte de diploma', '2027-02-10T08:00:00', '2027-02-10T20:00:00'),
        ('ac-d01@campus.example', 'Restante - Programarea calculatoarelor', '2027-01-28T14:00:00',
         '2027-01-28T20:00:00'),
    ),
    failed=frozenset({'ie-bt305@campus.example'}),     # its timetable did not import: not offered
    session=('2027-01-25', '2027-02-14'),
)

DEMO = FULL

# The FULL rooms that have a real calendar in the publisher CSV
# (config/Rooms_PUBLISHER_HTML-ICS(in).csv), for the demo's --real mode. The
# others (D21, D04, BT 3.03, BT 3.05 and the four FAU rooms) have none.
REAL_ROOMS = {
    'ac-40@campus.example': 'utcn_room_ac_bar_40@campus.utcluj.ro',
    'ac-d01@campus.example': 'utcn_room_ac_doro_d01@campus.utcluj.ro',
    'ac-356@campus.example': 'utcn_room_ac_bar_356@campus.utcluj.ro',
    'ac-26b@campus.example': 'utcn_room_ac_bar_26b@campus.utcluj.ro',
    'p03@campus.example': 'utcn_room_ac_bar_p03@campus.utcluj.ro',
    'aula-instalatii@campus.example': 'utcn_room_insta_blvd_aula@campus.utcluj.ro',
    'ie-p02@campus.example': 'utcn_room_ie_bar_p02@campus.utcluj.ro',
    'ie-d22@campus.example': 'utcn_room_ie_bar_d22@campus.utcluj.ro',
    'ie-h21@campus.example': 'utcn_room_ie_bar_h21@campus.utcluj.ro',
    'ie-318@campus.example': 'utcn_room_ie_bar_318@campus.utcluj.ro',
    'ie-bt302@campus.example': 'utcn_room_ie_bar_bt-302@campus.utcluj.ro',
}


def seed_real(conn, inventory, sample_set=FULL):
    """The Timetable's real rooms; those in REAL_ROOMS get the sample capacity
    and faculty list, the others are left for the Rooms screen.

    Only into an empty database: what was changed since is never overwritten.
    """
    store.ensure_schema(conn)
    if conn.execute('SELECT 1 FROM exam_rooms LIMIT 1').fetchone():
        return
    store.sync_rooms(conn, inventory)
    for email, _, _, _, capacity, faculties in sample_set.rooms:
        row = conn.execute('SELECT id FROM exam_rooms WHERE email = ?',
                           (REAL_ROOMS.get(email, ''),)).fetchone()
        if row:
            store.update_room(conn, row['id'], capacity, faculties)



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

"""Exam-session domain: booking slots, name normalization and the problem.

No Flask and no database here, so the solver can be tested on plain data.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

# Rooms are booked only on these fixed 3-hour university intervals (starting at 08:00).
DEFAULT_SLOTS = ('08:00-11:00', '11:00-14:00', '14:00-17:00', '17:00-20:00')
MAX_DURATION = 180          # minutes; an exam must fit one booking interval
SPACINGS = (0, 1, 2)        # empty seats between students: seats needed = students x (spacing + 1)
_TIME_RE = re.compile(r'^(\d{1,2}):(\d{2})$')


def norm(text):
    """Comparison key for names: no diacritics, lower case, single spaces."""
    text = unicodedata.normalize('NFKD', str(text or ''))
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return ' '.join(text.casefold().split())


def parse_time(value):
    match = _TIME_RE.match(str(value or '').strip())
    if not match:
        return None
    hours, minutes = int(match.group(1)), int(match.group(2))
    if minutes > 59 or hours > 24 or (hours == 24 and minutes):
        return None
    return hours * 60 + minutes


def format_time(minutes):
    return f'{minutes // 60:02d}:{minutes % 60:02d}'


def parse_slot(label):
    """'08:00-11:00' -> (480, 660); None if malformed."""
    parts = str(label or '').replace('–', '-').split('-')
    if len(parts) != 2:
        return None
    start, end = parse_time(parts[0]), parse_time(parts[1])
    return (start, end) if start is not None and end is not None and end > start else None


def slot_label(start, end):
    return f'{format_time(start)}-{format_time(end)}'


def slot_minutes(label):
    start, end = parse_slot(label)
    return end - start


def sub_slots_for(items):
    """Assign sequential sub-intervals when 2+ exams share (day, slot, room).

    ``items``: iterable of (exam_id, day_key, slot, room_id, duration).
    Returns {exam_id: 'HH:MM-HH:MM'} only for exams in shared slots.
    """
    groups = {}
    for exam_id, day_key, slot, room_id, duration in items:
        if slot and room_id:
            groups.setdefault((day_key, slot, room_id), []).append((exam_id, duration))
    result = {}
    for (_, slot, _), entries in groups.items():
        if len(entries) < 2:
            continue
        parsed = parse_slot(slot)
        if not parsed:
            continue
        cursor = parsed[0]
        for exam_id, duration in sorted(entries, key=lambda item: item[0]):
            result[exam_id] = slot_label(cursor, cursor + duration)
            cursor += duration
    return result


def room_display(name, building=None):
    """How a secretary names a room: 'UTCN - DAIC - Aula A1' -> 'Aula A1 (DAIC)'."""
    short = str(name or '').rsplit(' - ', 1)[-1].strip() or str(name or '')
    return f'{short} ({building})' if building and building.casefold() not in short.casefold() else short


SERIES_PREFIX = 'series '


def series_unit(name):
    """The conflict unit standing for a whole series (see planner.exam_units)."""
    return SERIES_PREFIX + name


def who_label(common):
    """Text for the groups two exams share: the series if they share it, else a group."""
    shared = [u for u in common if u.startswith(SERIES_PREFIX)]
    return shared[0] if shared else f'group {sorted(common)[0]}'


@dataclass(frozen=True)
class Exam:
    id: int
    key: str
    subject: str
    professor: str
    groups: tuple       # conflict units: groups, plus "series X" for a whole-series exam
    students: int
    day: date
    duration: int = MAX_DURATION
    spacing: int = 0
    series: str = ''    # the series name: its exams rotate through the day's intervals

    @property
    def seats(self):
        """Seats the room must have: each student plus the empty seats next to them."""
        return self.students * (self.spacing + 1)

    @property
    def professor_key(self):
        return norm(self.professor)

    @property
    def subject_key(self):
        return norm(self.subject)


@dataclass(frozen=True)
class Room:
    id: int
    name: str
    capacity: int | None
    building: str = ''


@dataclass
class Problem:
    """One faculty's session, ready for the solver.

    ``blocked`` and ``professor_busy`` already merge every outside source:
    timetable bookings, unverified availability and other faculties'
    confirmed bookings, each with a human-readable reason.
    """
    exams: list
    rooms: list                                       # the faculty's rooms
    slots: list                                       # labels, sorted
    # (room_id, day, slot) -> (kind, detail, source); kind: timetable | unverified |
    # faculty, source: who occupies it, e.g. "the Timetable" or "faculty IE".
    blocked: dict = field(default_factory=dict)
    professor_busy: dict = field(default_factory=dict)  # (professor key, day, slot) -> reason
    group_busy: dict = field(default_factory=dict)      # (unit, day, slot) -> reason
    pins: dict = field(default_factory=dict)          # exam_id -> (slot | None, room_id | None)
    locked: dict = field(default_factory=dict)        # exam_id -> (slot, room_id), confirmed
    previous: dict = field(default_factory=dict)      # exam_id -> (slot, room_id)
    favorites: dict = field(default_factory=dict)     # exam_id -> {room_id}
    # room_id -> how many other faculties also list the room (absent = only ours)
    shared: dict = field(default_factory=dict)

    def room(self, room_id):
        return next((r for r in self.rooms if r.id == room_id), None)

    def exam(self, exam_id):
        return next((e for e in self.exams if e.id == exam_id), None)

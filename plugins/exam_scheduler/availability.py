"""Room occupancy from the timetable (/availability-data.json format).

Rooms are identified by e-mail. The timetable identifies calendars by a hash
of their URL; the calendar inventory (the app's ``calendars`` table) links the
two. A room's interval is usable only when every calendar of the room was
imported successfully within the last two hours, the import window covers the
day, and no booking overlaps the interval. Anything else is blocked: unknown
availability never counts as free (fail-closed).
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    _BUCHAREST_TZ = ZoneInfo('Europe/Bucharest')
except Exception:
    _BUCHAREST_TZ = None

from .model import format_time, parse_slot

FRESH_FOR = timedelta(hours=2)
TIMETABLE = 'the Timetable'
UNVERIFIED = 'unverified availability'


def source_key(url):
    """Same calendar key as app.py (sha1 of the URL, 8 hex digits)."""
    return hashlib.sha1(str(url).encode('utf-8')).hexdigest()[:8]


def _local(moment):
    """Naive Europe/Bucharest time, the convention of the timetable data."""
    if moment.tzinfo is None:
        return moment
    if _BUCHAREST_TZ is not None:
        moment = moment.astimezone(_BUCHAREST_TZ)
    else:
        moment = moment.astimezone()
    return moment.replace(tzinfo=None)


def _to_utc(moment):
    """Timezone-aware UTC datetime; naive timestamps are treated as Bucharest local time."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=_BUCHAREST_TZ) if _BUCHAREST_TZ is not None else moment.astimezone()
    return moment.astimezone(timezone.utc)


def _parse_instant(value):
    try:
        return _local(datetime.fromisoformat(str(value).replace('Z', '+00:00')))
    except (TypeError, ValueError):
        return None


def _parse_utc(value):
    try:
        return _to_utc(datetime.fromisoformat(str(value).replace('Z', '+00:00')))
    except (TypeError, ValueError):
        return None


def _norm(value):
    return str(value or '').strip().casefold()


def calendar_problem(calendar, day, now):
    """None if the calendar verifies ``day``; otherwise why it does not."""
    info = calendar.get('freshness') or {}
    if info.get('status') == 'failed':
        return 'last timetable import failed'
    last = _parse_utc(info.get('last_success'))
    if last is None:
        return 'timetable not imported yet'
    if not timedelta(0) <= _to_utc(now) - last <= FRESH_FOR:
        return 'timetable data older than two hours'
    window = info.get('window') or {}
    if not (window.get('from') or '') <= day.isoformat() <= (window.get('to') or ''):
        return 'day not covered by the last timetable import'
    return None


def room_sources(email, inventory):
    """Timetable calendar keys of the enabled calendars with this e-mail."""
    return [source_key(item['url']) for item in inventory or []
            if item.get('url') and _norm(item.get('email')) == _norm(email)
            and item.get('enabled') != 0]


def _event_span_parsed(start, end, day):
    """(start, end) minutes of a pre-parsed event on ``day``, or None if it misses the day.

    Bookings with unreadable times block the whole day.
    """
    if start is None:
        return None
    if end is None or end <= start:
        return (0, 24 * 60) if start.date() == day else None
    midnight = datetime(day.year, day.month, day.day)
    lo, hi = max(start, midnight), min(end, midnight + timedelta(days=1))
    if lo >= hi:
        return None
    return (int((lo - midnight).total_seconds() // 60), -(-int((hi - midnight).total_seconds()) // 60))


def _event_span(event, day):
    """(start, end) minutes of ``event`` on ``day``, or None if it misses the day."""
    return _event_span_parsed(_parse_instant(event.get('start')), _parse_instant(event.get('end')), day)


def blocked_slots(rooms, inventory, payload, days, slots, now=None):
    """{(room_id, day, slot): (kind, detail, source)} for every unusable interval.

    ``rooms``: dicts with id, email, label, building.
    """
    now = now or datetime.now(timezone.utc)
    calendars = (payload or {}).get('calendars') or {}
    events = (payload or {}).get('events') or []
    bounds = {slot: parse_slot(slot) for slot in slots}

    parsed_events = []
    by_source = {}
    by_room_key = {}
    for idx, event in enumerate(events):
        parsed_events.append((
            _parse_instant(event.get('start')),
            _parse_instant(event.get('end')),
            str(event.get('title') or 'booking'),
        ))
        src = event.get('source')
        if src:
            by_source.setdefault(src, []).append(idx)
        r_label = _norm(event.get('room'))
        if r_label:
            by_room_key.setdefault((r_label, _norm(event.get('building'))), []).append(idx)

    blocked = {}
    for room in rooms:
        sources = room_sources(room.get('email'), inventory)
        room_label = _norm(room.get('label'))
        room_building = _norm(room.get('building'))
        matching_indices = []
        seen_idx = set()
        for src in sources:
            for idx in by_source.get(src, ()):
                if idx not in seen_idx:
                    seen_idx.add(idx)
                    matching_indices.append(idx)
        if room_label:
            for idx in by_room_key.get((room_label, room_building), ()):
                if idx not in seen_idx:
                    seen_idx.add(idx)
                    matching_indices.append(idx)
        matching_indices.sort()

        for day in days:
            if not sources:
                has_disabled = any(item.get('url') and _norm(item.get('email')) == _norm(room.get('email'))
                                   and item.get('enabled') == 0 for item in inventory or [])
                problem = ('the room calendar is disabled in the Timetable' if has_disabled
                           else 'the room has no calendar in the Timetable')
            elif any(s not in calendars for s in sources):
                problem = 'the room calendar is missing from the Timetable data'
            else:
                problem = next((p for p in (calendar_problem(calendars[s], day, now) for s in sources) if p), None)
            if problem:
                for slot in slots:
                    blocked[(room['id'], day, slot)] = ('unverified', f'availability unverified ({problem})',
                                                        UNVERIFIED)
                continue
            for idx in matching_indices:
                start, end, title = parsed_events[idx]
                span = _event_span_parsed(start, end, day)
                if span is None:
                    continue
                for slot, (lo, hi) in bounds.items():
                    if span[0] < hi and lo < span[1] and (room['id'], day, slot) not in blocked:
                        blocked[(room['id'], day, slot)] = (
                            'timetable', f'booked in the Timetable ({title}, '
                            f'{format_time(span[0])}–{format_time(span[1])})', TIMETABLE)
    return blocked

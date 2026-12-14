"""CSV export helpers for exam sessions and university-wide overview.

Every CSV file is written for Excel on a Romanian Windows: ';' between
columns, UTF-8 with a BOM (diacritics stay intact), groups as "30221, 30222",
and a leading quote before any text Excel would run as a formula.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import Response

from . import store
from .importer import TEMPLATE
from .model import norm

_BUCHAREST = ZoneInfo('Europe/Bucharest')
MAX_ICS_EXAMS = 30
UNFILTERED_ICS_MAX = 15

CSV_DELIMITER = ';'
_FORMULA_START = ('=', '+', '-', '@', '\t', '\r')

STATUS_TEXT = {
    'confirmed': 'confirmat',
    'planned': 'propus (nerezervat)',
    'unscheduled': 'neplanificat',
    'not_planned': 'neplanificat încă',
}
STATUS_FILE_NAME = {
    'confirmed': 'confirmed',
    'planned': 'draft',
    'unscheduled': 'not scheduled',
    'not_planned': 'not planned',
}
SECTION_FILE_NAME = {'RO': 'Romanian', 'EN': 'English'}


def _cell(value):
    if value is None:
        return ''
    # Leading spaces do not stop every spreadsheet from running a formula.
    if isinstance(value, str) and (value.startswith(_FORMULA_START)
                                   or value.lstrip().startswith(_FORMULA_START)):
        return "'" + value
    return value


def groups_text(groups):
    return ', '.join(groups) if groups else 'toata seria'


def short_room_name(room):
    """'UTCN - Baritiu - Sala 40' -> 'Sala 40' (the building has its own column)."""
    return (room.get('name') or '').rsplit(' - ', 1)[-1].strip()


def csv_response(header, rows, filename):
    out = io.StringIO()
    writer = csv.writer(out, delimiter=CSV_DELIMITER, lineterminator='\r\n')
    writer.writerow(header)
    writer.writerows([_cell(v) for v in row] for row in rows)
    return Response('\ufeff' + out.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': f'attachment; filename="{filename}"'})


def _status(exam, unscheduled):
    """The exam's status in a session, as on the screen."""
    if exam['confirmed']:
        return 'confirmed'
    if exam['assignment']:
        return 'planned'
    return 'unscheduled' if exam['id'] in unscheduled else 'not_planned'


def session_export_csv(session, detail):
    rooms = {r['id']: r for r in detail['rooms']}
    last_run = detail['last_run'] or {}
    reasons = ({u['exam_id']: u['reason'] for u in last_run.get('unscheduled', [])}
               if last_run.get('status') == 'ok' else {})

    def place_of(exam):
        return exam['confirmed'] or exam['assignment']

    rows = []
    for exam in sorted(detail['exams'], key=lambda e: (e['date'],
                                                      (place_of(e) or {}).get('sub_slot') or (place_of(e) or {}).get('slot') or '~',
                                                      norm(e['subject']))):
        place = place_of(exam)
        room = rooms.get(place['room_id'], {}) if place else {}
        status = _status(exam, reasons)
        rows.append([exam['date'], (place.get('sub_slot') or place['slot']) if place else '', short_room_name(room) if room else '',
                     room.get('building') or '', exam['subject'], exam['professor'], exam.get('series') or '',
                     exam.get('section') or '', groups_text(exam['groups']), exam['students'], exam['spacing'], STATUS_TEXT[status],
                     reasons.get(exam['id'], '') if status == 'unscheduled' else ''])
    return csv_response(['data', 'interval', 'sala', 'cladire', 'disciplina', 'profesor', 'serie', 'sectie', 'grupe',
                         'studenti', 'spatiere', 'status', 'motiv'], rows,
                        f'exams-{session["faculty_code"]}-{session["date_from"]}.csv')


def _name_part(text):
    """``text`` made safe for a file name: plain ASCII letters (no accents),
    none of the characters Windows refuses, single spaces."""
    text = unicodedata.normalize('NFKD', str(text or ''))
    text = ''.join(c for c in text if not unicodedata.combining(c)).encode('ascii', 'ignore').decode()
    return ' '.join(re.sub(r'[\\/:*?"<>|]+', ' ', text).split())


def overview_filename(conn, args, start, end, code, ext='.csv'):
    """The export's file name, read like a title: who, which, when."""
    def arg(key):
        return (args.get(key) or '').strip()

    def given(value, text, missing):     # '-' is the token for "none given"
        return missing if value == store.NO_SPECIALIZATION else text

    who = []
    if arg('series'):
        who.append(arg('series'))
    else:
        if arg('spec'):
            who.append(given(arg('spec'), arg('spec'), 'no specialization'))
        if arg('year'):
            who.append(given(arg('year'), f'Year {arg("year")}', 'no year'))
        if arg('section'):
            section = arg('section').upper()
            who.append(given(section, SECTION_FILE_NAME.get(section, section), 'no section'))
    which = []
    if args.get('status') in STATUS_FILE_NAME:
        which.append(STATUS_FILE_NAME[args['status']])
    if arg('q'):
        words = _name_part(arg('q'))
        if len(words) > 30:
            words = words[:30].rsplit(' ', 1)[0]
        which.append(f'matching {words}')

    period_id = args.get('period', type=int)
    period = store.get_period(conn, period_id) if period_id else None
    if period:
        when = period['name'] or f'{period["date_from"]} to {period["date_to"]}'
    elif start and end:
        when = f'{start} to {end}'
    else:
        when = f'from {start}' if start else ''

    head = f'{code} exams' if code else ('Exams' if who or which else 'All exams')
    parts = [head, ', '.join(who)] + which + [when]
    return ' - '.join(p for p in (_name_part(x) for x in parts) if p) + ext


def overview_export_csv(exams, filename):
    rows = [[exam['faculty_code'], exam['series'], exam['section'] or '', exam['specialization'] or '', exam['year'] or '',
             exam['date'], exam.get('sub_slot') or exam['slot'] or '',
             short_room_name({'name': exam['room_name']}) if exam['room_name'] else '',
             exam['building'] or '', exam['subject'], exam['professor'], groups_text(exam['groups']),
             exam['students'], STATUS_TEXT[exam['status']], exam['reason'] or '']
            for exam in exams]
    return csv_response(['facultate', 'serie', 'sectie', 'specializare', 'an', 'data', 'interval', 'sala', 'cladire',
                         'disciplina', 'profesor', 'grupe', 'studenti', 'status', 'motiv'], rows, filename)


def template_csv():
    return Response('\ufeff' + TEMPLATE, mimetype='text/csv',
                    headers={'Content-Disposition': 'attachment; filename="exams-template.csv"'})


def _ics_escape(text):
    text = str(text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = text.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
    return text.replace('\n', '\\n')


def _ics_fold(line):
    """Fold a content line to at most 75 UTF-8 octets without splitting characters."""
    raw = line.encode('utf-8')
    if len(raw) <= 75:
        return line
    parts = []
    current = bytearray()
    limit = 75
    for ch in line:
        ch_bytes = ch.encode('utf-8')
        if len(current) + len(ch_bytes) > limit:
            parts.append(current.decode('utf-8'))
            current = bytearray(ch_bytes)
            limit = 74
        else:
            current.extend(ch_bytes)
    if current:
        parts.append(current.decode('utf-8'))
    return '\r\n '.join(parts)


def _parse_slot_times(day_str, slot_str):
    if not day_str or not slot_str or '-' not in slot_str:
        return None
    try:
        start_s, end_s = [p.strip() for p in slot_str.split('-', 1)]
        start_dt = datetime.strptime(f'{day_str} {start_s}', '%Y-%m-%d %H:%M').replace(tzinfo=_BUCHAREST)
        end_dt = datetime.strptime(f'{day_str} {end_s}', '%Y-%m-%d %H:%M').replace(tzinfo=_BUCHAREST)
    except ValueError:
        return None
    return (
        start_dt.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ'),
        end_dt.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ'),
    )


def overview_export_ics(exams, filename, cal_name='Examene UTCN'):
    dtstamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    lines = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//UTCN Timetable//Exam Scheduler//RO',
        'CALSCALE:GREGORIAN',
        'METHOD:PUBLISH',
        f'X-WR-CALNAME:{_ics_escape(cal_name)}',
        'X-WR-TIMEZONE:Europe/Bucharest',
    ]
    for exam in exams:
        times = _parse_slot_times(exam.get('date'), exam.get('sub_slot') or exam.get('slot'))
        if not times:
            continue
        start_utc, end_utc = times
        room = short_room_name({'name': exam.get('room_name')}) if exam.get('room_name') else (exam.get('room') or '')
        location = ', '.join(p for p in (room, exam.get('building')) if p)
        desc_parts = [
            f'Disciplina: {exam.get("subject") or ""}',
            f'Profesor: {exam.get("professor") or ""}',
            f'Facultate: {exam.get("faculty_code") or ""}',
        ]
        if exam.get('series'):
            desc_parts.append(f'Serie: {exam["series"]}')
        desc_parts.append(f'Grupe: {groups_text(exam.get("groups") or [])}')
        if exam.get('session_name'):
            desc_parts.append(f'Sesiune: {exam["session_name"]}')
        subject = exam.get('subject') or ''
        lines.extend([
            'BEGIN:VEVENT',
            f'UID:exam-{exam["id"]}@timetable.utcluj.ro',
            f'DTSTAMP:{dtstamp}',
            f'DTSTART:{start_utc}',
            f'DTEND:{end_utc}',
            f'SUMMARY:{_ics_escape(f"Examen: {subject}")}',
        ])
        if location:
            lines.append(f'LOCATION:{_ics_escape(location)}')
        lines.extend([
            f'DESCRIPTION:{_ics_escape(chr(10).join(desc_parts))}',
            'STATUS:CONFIRMED',
            'BEGIN:VALARM',
            'TRIGGER:-P1D',
            'ACTION:DISPLAY',
            f'DESCRIPTION:{_ics_escape(f"Examen mâine: {subject}")}',
            'END:VALARM',
            'END:VEVENT',
        ])
    lines.append('END:VCALENDAR')
    body = '\r\n'.join(_ics_fold(line) for line in lines) + '\r\n'
    return Response(body, mimetype='text/calendar',
                    headers={'Content-Disposition': f'attachment; filename="{filename}"',
                             'Cache-Control': 'no-store'})

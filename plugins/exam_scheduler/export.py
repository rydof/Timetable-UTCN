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

from flask import Response

from . import store
from .importer import TEMPLATE
from .model import norm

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


def overview_filename(conn, args, start, end, code):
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
    return ' - '.join(p for p in (_name_part(x) for x in parts) if p) + '.csv'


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

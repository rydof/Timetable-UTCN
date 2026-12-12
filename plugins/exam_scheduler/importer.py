"""Exam files from the heads of series (design §7). No Flask, no database.

CSV with "," or ";" (UTF-8, with or without BOM) or JSON (a list of objects
with the same keys). Every error names the file and row; a file with any
error is rejected as a whole.

An exam is taken by the whole series unless "grupe" lists the groups that sit
it (a series split in halves). The series is the "serie" column, else
"specializare" + "an", else the file name (one file per series).
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime

from .model import MAX_DURATION, SPACINGS, norm

# Accepted headers per field: Romanian first (the template), then English.
COLUMNS = {
    'subject': ('disciplina', 'subject', 'materie'),
    'professor': ('profesor', 'professor'),
    'date': ('data', 'date', 'ziua'),
    'series': ('serie', 'series', 'seria'),
    'groups': ('grupe', 'groups', 'grupa'),
    'students': ('studenti', 'students', 'nr studenti', 'numar studenti'),
    'duration': ('durata', 'duration', 'durata minute'),
    'spacing': ('spatiere', 'spacing'),
    'specialization': ('specializare', 'specialization'),
    'year': ('an', 'year', 'anul'),
    'code': ('cod', 'code'),
}
REQUIRED = ('subject', 'professor', 'date', 'students')
# ';'-separated, like the exports: it opens in columns in a Romanian Excel.
TEMPLATE = (
    'cod;disciplina;profesor;data;serie;grupe;studenti;durata;spatiere;specializare;an\r\n'
    'AC-CTI-2-ALG;Algoritmi;A. Popescu;2027-01-25;CTI2-A;;78;180;0;CTI;2\r\n'
    'AC-CTI-2-POO-1;Programare orientata pe obiecte;M. Ionescu;26.01.2027;CTI2-A;30221, 30222;52;120;1;CTI;2\r\n'
    'AC-CTI-2-POO-2;Programare orientata pe obiecte;M. Ionescu;26.01.2027;CTI2-A;30223;26;120;1;CTI;2\r\n'
)
_GROUP_SPLIT = re.compile(r'[|,;]')


def _header_key(text):
    return norm(str(text).replace('_', ' ').replace('-', ' ').lstrip('﻿'))


def _parse_date(value):
    text = str(value or '').strip()
    for fmt in ('%Y-%m-%d', '%d.%m.%Y'):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def _int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value if value is not None else '').strip()
    return int(text) if re.fullmatch(r'\d+', text) else None


def exam_key(code, subject, professor, groups, series=''):
    """Stable identity across re-imports: the code, else subject+professor+groups
    (or the series, for an exam of the whole series)."""
    if code:
        return 'code:' + norm(code)
    who = ','.join(sorted(groups)) if groups else 'series ' + norm(series)
    return 'auto:' + '|'.join([norm(subject), norm(professor), who])


def series_name(series, specialization, year, filename):
    """The series of a row: the "serie" column, else specialization + year, else the file."""
    if str(series or '').strip():
        return str(series).strip()
    parts = [str(v).strip() for v in (specialization, year) if str(v or '').strip()]
    if parts:
        return ' '.join(parts)
    return re.sub(r'\.(csv|json)$', '', filename, flags=re.I)


def _records(filename, content, errors):
    """Yield (row label, {field: raw value}) from a CSV or JSON file."""
    text = (content or '').lstrip('﻿')
    if not text.strip():
        errors.append({'file': filename, 'row': None, 'message': 'The file is empty.'})
        return []
    if filename.lower().endswith('.json') or text.lstrip()[:1] in '[{':
        try:
            data = json.loads(text)
        except ValueError as exc:
            errors.append({'file': filename, 'row': None, 'message': f'Invalid JSON: {exc}'})
            return []
        items = data.get('exams') if isinstance(data, dict) else data
        if not isinstance(items, list):
            errors.append({'file': filename, 'row': None,
                           'message': 'JSON must be a list of exams (or {"exams": [...]}).'})
            return []
        records = []
        for i, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                errors.append({'file': filename, 'row': f'item {i}', 'message': 'Each exam must be an object.'})
                continue
            records.append((f'item {i}', {_header_key(k): v for k, v in item.items()}))
        return _map_columns(filename, records, errors)

    first = text.splitlines()[0]
    delimiter = ';' if first.count(';') > first.count(',') else ','
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    header = [_header_key(h) for h in next(reader, [])]
    records = []
    for cells in reader:
        if not any(c.strip() for c in cells):
            continue
        records.append((f'row {reader.line_num}', dict(zip(header, cells))))
    return _map_columns(filename, records, errors, header)


def _map_columns(filename, records, errors, header=None):
    present = set(header) if header is not None else {k for _, r in records for k in r}
    columns = {}
    for field, aliases in COLUMNS.items():
        columns[field] = next((a for a in aliases if a in present), None)
    missing = [COLUMNS[f][0] for f in REQUIRED if columns[f] is None]
    if missing and (header is not None or records):
        errors.append({'file': filename, 'row': None,
                       'message': 'Missing column(s): ' + ', '.join(missing) + '.'})
        return []
    return [(label, {f: raw.get(c) if c else None for f, c in columns.items()})
            for label, raw in records]


def parse_file(filename, content, date_from, date_to):
    """Return (rows, errors). ``rows`` is empty whenever ``errors`` is not."""
    errors, rows = [], []
    for label, raw in _records(filename, content, errors):
        def error(message):
            errors.append({'file': filename, 'row': label, 'message': message})

        subject = str(raw['subject'] or '').strip()
        professor = str(raw['professor'] or '').strip()
        groups = [g.strip() for g in _GROUP_SPLIT.split(str(raw['groups'] or '')) if g.strip()]
        if not subject:
            error('Missing "disciplina".')
        if not professor:
            error('Missing "profesor".')
        day = _parse_date(raw['date'])
        if day is None:
            error(f'"data" must be YYYY-MM-DD or DD.MM.YYYY, not "{raw["date"] or ""}".')
        elif not date_from <= day <= date_to:
            error(f'{day.isoformat()} is outside the session ({date_from.isoformat()} – {date_to.isoformat()}).')
        students = _int(raw['students'])
        if students is None or students <= 0:
            error('"studenti" must be a whole number above 0.')
        duration = MAX_DURATION if raw['duration'] in (None, '') else _int(raw['duration'])
        if duration is None or not 1 <= duration <= MAX_DURATION:
            error(f'"durata" must be 1–{MAX_DURATION} minutes (one booking interval).')
        spacing = 0 if raw['spacing'] in (None, '') else _int(raw['spacing'])
        if spacing not in SPACINGS:
            error('"spatiere" is the number of empty seats between students: 0, 1 or 2.')
        if errors:
            continue
        code = str(raw['code'] or '').strip()
        series = series_name(raw['series'], raw['specialization'], raw['year'], filename)
        rows.append({
            'key': exam_key(code, subject, professor, groups, series), 'code': code or None,
            'subject': subject, 'professor': professor, 'series': series, 'groups': groups,
            'students': students, 'duration': duration, 'spacing': spacing,
            'date': day.isoformat(), 'specialization': str(raw['specialization'] or '').strip() or None,
            'year': str(raw['year'] or '').strip() or None, 'source_file': filename, 'row': label,
        })
    return ([] if errors else rows), errors


def parse_files(files, date_from, date_to, existing=()):
    """Parse several files; duplicates across files (or with exams already
    imported from another file) are errors. Returns (rows_by_file, errors).

    ``existing``: [(key, source_file)] of exams already in the session.
    """
    rows_by_file, errors = {}, []
    names = [f.get('filename') or 'file' for f in files]
    for name in {n for n in names if names.count(n) > 1}:
        errors.append({'file': name, 'row': None, 'message': 'The same file name was given twice.'})
    seen = {}
    replaced = set(names)
    for key, source in existing:
        if source not in replaced:
            seen[key] = (source, None)
    for item in files:
        name = item.get('filename') or 'file'
        rows, file_errors = parse_file(name, item.get('content') or '', date_from, date_to)
        for row in rows:
            if row['key'] in seen:
                other_file, other_row = seen[row['key']]
                where = f'{other_file}, {other_row}' if other_row else other_file
                file_errors.append({'file': name, 'row': row['row'],
                                    'message': f'Duplicate of an exam in {where} (same code, or same '
                                               'subject, professor and groups or series).'})
            else:
                seen[row['key']] = (name, row['row'])
        errors.extend(file_errors)
        if not file_errors:
            rows_by_file[name] = rows
    return rows_by_file, errors


def parse_period(value):
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None

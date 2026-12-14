"""Exam files from the heads of series. No Flask, no database.

CSV with "," or ";" (UTF-8, with or without BOM) or JSON (a list of objects
with the same keys). Every error names the file and row; a file with any
error is rejected as a whole.

An exam is taken by the whole series unless "grupe" lists the groups that sit
it (a series split in halves). The series is the "serie" column, else
"specializare" + "an", else the file name (one file per series).

Only "disciplina", "profesor", "data" and "studenti" are needed. What holds
for the whole file (the series, its specialization and year) is written once,
in a small zone above the table, one "name;value" line each:

    serie;CTI2-A
    specializare;CTI
    an;2

    disciplina;profesor;data;studenti;grupe;durata;spatiere
    Algoritmi;A. Popescu;25.01.2027;78;;;

A column of the table with the same name, where filled in, wins for its row.
"durata" (default 180 minutes), "spatiere" (default 0), "grupe" (default:
the whole series) and "cod" may be left out. JSON: {"serie": ..., "exams": [...]}.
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
    'section': ('sectie', 'sectia', 'section', 'linia', 'linie', 'limba', 'language'),
    'code': ('cod', 'code'),
}
REQUIRED = ('subject', 'professor', 'date', 'students')
# ';'-separated, like the exports: it opens in columns in a Romanian Excel.
# The series zone on top (written once), a blank line, then the exams; the
# optional columns stay empty unless an exam differs from the default.
TEMPLATE = (
    'serie;CTI2-A\r\n'
    'specializare;CTI\r\n'
    'an;2\r\n'
    '\r\n'
    'disciplina;profesor;data;studenti;grupe;durata;spatiere\r\n'
    'Algoritmi;A. Popescu;25.01.2027;78;;;\r\n'
    'Programare orientata pe obiecte;M. Ionescu;26.01.2027;52;30221, 30222;120;1\r\n'
    'Programare orientata pe obiecte;M. Ionescu;26.01.2027;26;30223;120;1\r\n'
    'Baze de date;V. Marin;27.01.2027;75;;;\r\n'
)
# What the zone above the table may hold: the same for every exam of the file.
FILE_FIELDS = ('series', 'specialization', 'year', 'section')
# The teaching language of a faculty's section ("linia de studiu"): a faculty
# with Romanian and English lines runs separate series in each.
SECTIONS = {'RO': 'Romanian', 'EN': 'English'}
_SECTION_NAMES = {'ro': 'RO', 'romana': 'RO', 'romanian': 'RO', 'roman': 'RO',
                  'en': 'EN', 'engleza': 'EN', 'english': 'EN', 'eng': 'EN'}


def parse_section(value):
    """'RO', 'EN', None (not given), or False (not a known section)."""
    text = norm(value)
    if not text:
        return None
    return _SECTION_NAMES.get(text, False)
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


def series_name(series, specialization, year, filename, section=None):
    """The series of a row: the "serie" column, else specialization + year
    (+ section, so a Romanian and an English line never merge), else the file."""
    if str(series or '').strip():
        return str(series).strip()
    parts = [str(v).strip() for v in (specialization, year, section) if str(v or '').strip()]
    if parts:
        return ' '.join(parts)
    return re.sub(r'\.(csv|json)$', '', filename, flags=re.I)


def _field_of(text):
    key = _header_key(text)
    return next((f for f, aliases in COLUMNS.items() if key in aliases), None)


def _records(filename, content, errors, info=None):
    """(row label, {field: raw value}) from a CSV or JSON file; ``info``
    receives the values of the zone above the table ({field: value})."""
    info = {} if info is None else info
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
        if isinstance(data, dict):
            for key, value in data.items():
                field = _field_of(key)
                if field in FILE_FIELDS and str(value or '').strip():
                    info[field] = str(value).strip()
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

    sample = [line for line in text.splitlines()[:12] if line.strip()]
    delimiter = None
    for cand in (';', ','):
        for cells in csv.reader(io.StringIO('\n'.join(sample)), delimiter=cand):
            if len(cells) >= 2 and any(_field_of(c) == 'subject' for c in cells):
                delimiter = cand
                break
        if delimiter:
            break
    if delimiter is None:
        head = '\n'.join(sample)
        delimiter = ';' if head.count(';') > head.count(',') else ','
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    lines = [(reader.line_num, cells) for cells in reader]
    # The table starts at the line naming its columns (the one with
    # "disciplina"); the lines above it are the zone written once.
    start = next((i for i, (_, cells) in enumerate(lines)
                  if any(_field_of(c) == 'subject' for c in cells)), 0)
    for number, cells in lines[:start]:
        filled = [c.strip() for c in cells if c.strip()]
        if not filled:
            continue
        field = _field_of(filled[0])
        if field in FILE_FIELDS and len(filled) <= 2:
            if len(filled) == 2:
                info[field] = filled[1]
        else:
            errors.append({'file': filename, 'row': f'row {number}',
                           'message': 'Above the table only "serie", "specializare", "an" and "sectie" may be '
                                      'written, one per line with its value next to it (e.g. serie;CTI2-A).'})
    if errors:
        return []
    header = [_header_key(h) for h in (lines[start][1] if lines else [])]
    records = []
    for number, cells in lines[start + 1:]:
        if not any(c.strip() for c in cells):
            continue
        if len(cells) > len(header) and any(c.strip() for c in cells[len(header):]):
            errors.append({'file': filename, 'row': f'row {number}',
                           'message': 'Too many columns on this row (if listing multiple groups in a '
                                      'comma-separated file, wrap them in quotes or separate them with "|").'})
            continue
        records.append((f'row {number}', dict(zip(header, cells))))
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


# How an error names a field: the column of a file, or the label of the
# "Add an exam" form.
FILE_NAMES = {'subject': '"disciplina"', 'professor': '"profesor"', 'date': '"data"', 'students': '"studenti"',
              'duration': '"durata"', 'section': '"sectie"', 'spacing': '"spatiere"'}
FORM_NAMES = {'subject': 'Subject', 'professor': 'Professor', 'date': 'Date', 'students': 'Students',
              'duration': 'Duration', 'section': 'Section', 'spacing': 'Spacing'}
# source_file of an exam added by hand (no uploaded file has this name).
MANUAL_FILE = '(added by hand)'


def _row(raw, source, label, date_from, date_to, error, names=FILE_NAMES):
    """One exam from {field: raw value}, or None after reporting each problem
    through ``error(message)``."""
    ok = True

    def fail(message):
        nonlocal ok
        ok = False
        error(message)

    subject = str(raw.get('subject') or '').strip()
    professor = str(raw.get('professor') or '').strip()
    groups = [g.strip() for g in _GROUP_SPLIT.split(str(raw.get('groups') or '')) if g.strip()]
    if not subject:
        fail(f'Missing {names["subject"]}.')
    if not professor:
        fail(f'Missing {names["professor"]}.')
    day = _parse_date(raw.get('date'))
    if day is None:
        fail(f'{names["date"]} must be YYYY-MM-DD or DD.MM.YYYY, not "{raw.get("date") or ""}".')
    elif not date_from <= day <= date_to:
        fail(f'{day.isoformat()} is outside the session ({date_from.isoformat()} – {date_to.isoformat()}).')
    students = _int(raw.get('students'))
    if students is None or students <= 0:
        fail(f'{names["students"]} must be a whole number above 0.')
    duration = MAX_DURATION if raw.get('duration') in (None, '') else _int(raw.get('duration'))
    if duration is None or not 1 <= duration <= MAX_DURATION:
        fail(f'{names["duration"]} must be 1–{MAX_DURATION} minutes (one booking interval).')
    section = parse_section(raw.get('section'))
    if section is False:
        fail(f'{names["section"]} is romana (RO) or engleza (EN), or empty for a faculty with one section.')
    spacing = 0 if raw.get('spacing') in (None, '') else _int(raw.get('spacing'))
    if spacing not in SPACINGS:
        fail(f'{names["spacing"]} is the number of empty seats between students: 0, 1 or 2.')
    if not ok:
        return None
    code = str(raw.get('code') or '').strip()
    series = series_name(raw.get('series'), raw.get('specialization'), raw.get('year'), source, section)
    return {
        'key': exam_key(code, subject, professor, groups, series), 'code': code or None,
        'subject': subject, 'professor': professor, 'series': series, 'groups': groups,
        'students': students, 'duration': duration, 'spacing': spacing,
        'date': day.isoformat(), 'specialization': str(raw.get('specialization') or '').strip() or None,
        'year': str(raw.get('year') or '').strip() or None, 'section': section,
        'source_file': source, 'row': label,
    }


def parse_file(filename, content, date_from, date_to):
    """Return (rows, errors). ``rows`` is empty whenever ``errors`` is not."""
    errors, rows, info = [], [], {}
    for label, raw in _records(filename, content, errors, info):
        for field in FILE_FIELDS:          # the zone above the table, unless the row says otherwise
            if not str(raw[field] or '').strip() and field in info:
                raw[field] = info[field]
        row = _row(raw, filename, label, date_from, date_to,
                   lambda message: errors.append({'file': filename, 'row': label, 'message': message}))
        if row:
            rows.append(row)
    return ([] if errors else rows), errors


def manual_exam(fields, date_from, date_to, existing=(), exclude_id=None):
    """An exam typed in the "Add an exam" form: (row, errors). ``existing``:
    the session's exams; the same exam twice, or a series in two sections,
    is refused as on import."""
    errors = []
    raw = {f: (str(fields.get(f)).strip() if fields.get(f) is not None else None) for f in COLUMNS}
    if not raw['series']:
        errors.append('Give the series (e.g. CTI2-A).')
    row = _row(raw, MANUAL_FILE, 'form', date_from, date_to, errors.append, FORM_NAMES)
    if errors or row is None:
        return None, errors
    others = [e for e in existing if exclude_id is None or e.get('id') != exclude_id]
    same = next((e for e in others if e['key'] == row['key']), None)
    if same:
        where = 'added by hand' if same['source_file'] == MANUAL_FILE else f'from {same["source_file"]}'
        return None, [f'This exam is already in the session ({where}): same code, or same subject, '
                      'professor and groups or series.']
    other = next((e for e in others if norm(e['series'] or '') == norm(row['series'])
                  and e.get('section') != row['section']), None)
    if other:
        return None, [f'Series {row["series"]} is in the {_section_text(other.get("section"))}; '
                      f'give this exam the same section, or another series.']
    return row, []


def parse_files(files, date_from, date_to, existing=()):
    """Parse several files; duplicates across files (or with exams already
    imported from another file) are errors. Returns (rows_by_file, errors).

    ``existing``: the session's exams (key, source_file, series, section);
    those of the files given here are replaced, not kept.
    """
    rows_by_file, errors = {}, []
    names = [f.get('filename') or 'file' for f in files]
    for name in {n for n in names if names.count(n) > 1}:
        errors.append({'file': name, 'row': None, 'message': 'The same file name was given twice.'})
    if MANUAL_FILE in names:
        errors.append({'file': MANUAL_FILE, 'row': None, 'message': 'Give the file another name.'})
    seen = {}
    sections = {}                       # series -> (section, file): one series, one section
    replaced = set(names)
    # Exams added by hand are not duplicates: a file listing one takes it over
    # (it keeps its id, fixed place and booking; see store.apply_import).
    kept = [e for e in existing if e['source_file'] not in replaced and e['source_file'] != MANUAL_FILE]
    for exam in existing:
        if exam['source_file'] == MANUAL_FILE:
            sections.setdefault(norm(exam['series'] or ''), (exam.get('section'), 'added by hand'))
    for exam in kept:
        seen[exam['key']] = (exam['source_file'], None)
        sections.setdefault(norm(exam['series'] or ''), (exam.get('section'), exam['source_file']))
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
        for row in rows:
            other = sections.setdefault(norm(row['series']), (row.get('section'), name))
            if other[0] != row.get('section'):
                file_errors.append({'file': name, 'row': row['row'], 'message': (
                    f'Series {row["series"]} is already in the {_section_text(other[0])} ({other[1]}); '
                    f'give the {_section_text(row.get("section"))} series its own name.')})
                break
        errors.extend(file_errors)
        if not file_errors:
            rows_by_file[name] = rows
    return rows_by_file, errors


def _section_text(code):
    return f"{SECTIONS[code]} section" if code else "file without a section"


def parse_period(value):
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


_PROF_TITLES = frozenset({
    'prof', 'conf', 'sl', 'asist', 'dr', 'ing', 'acad', 'lect', 'lector', 'univ', 'habil', 'cs',
})


def _prof_tokens(name):
    cleaned = re.sub(r'[.,;:/()\-]+', ' ', norm(name))
    return [t for t in cleaned.split() if t and t not in _PROF_TITLES]


def _profs_similar(a, b):
    if norm(a) == norm(b):
        return False
    ta, tb = _prof_tokens(a), _prof_tokens(b)
    if not ta or not tb:
        return False
    if set(ta) == set(tb):
        return True
    if len(ta) >= 2 and len(tb) >= 2:
        long_a = {t for t in ta if len(t) >= 3}
        long_b = {t for t in tb if len(t) >= 3}
        shared = long_a & long_b
        if shared:
            rem_a = [t for t in ta if t not in shared]
            rem_b = [t for t in tb if t not in shared]
            if rem_a and rem_b and any(x[0] == y[0] for x in rem_a for y in rem_b):
                return True
    return False


def find_professor_warnings(rows, other_professors):
    """Non-blocking warnings when imported professor names closely resemble
    another faculty's professor in the same period (e.g. 'A. Popescu' vs
    'Popescu Andrei' or 'Conf. dr. A. Popescu')."""
    warnings = []
    seen = set()
    for row in rows:
        prof = row.get('professor') or ''
        for other_name, other_fac in other_professors:
            if _profs_similar(prof, other_name):
                key = (norm(prof), norm(other_name), other_fac)
                if key not in seen:
                    seen.add(key)
                    warnings.append(
                        f'Professor "{prof}" looks similar to "{other_name}" ({other_fac}): '
                        'use the exact same spelling if they are the same person so cross-faculty '
                        'clashes are caught.'
                    )
    return warnings

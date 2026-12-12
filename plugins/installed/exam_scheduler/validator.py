import csv
import io
import json
import re
import unicodedata
from datetime import date, timedelta

from plugins.installed.exam_scheduler.room_catalog import enrich_room

_TIME_RE = re.compile(r'^([01]?\d|2[0-3]):([0-5]\d)$')

_CSV_HEADER_ALIASES = {
    'id': 'id',
    'cod': 'id',
    'exam_id': 'id',
    'subject': 'subject',
    'disciplina': 'subject',
    'materie': 'subject',
    'course': 'subject',
    'date': 'date',
    'day': 'date',
    'exam_date': 'date',
    'data': 'date',
    'zi': 'date',
    'ziua': 'date',
    'groups': 'groups',
    'grupe': 'groups',
    'grupa': 'groups',
    'group': 'groups',
    'professor': 'professor',
    'profesor': 'professor',
    'cadru_didactic': 'professor',
    'faculty': 'faculty',
    'facultate': 'faculty',
    'department': 'faculty',
    'departament': 'faculty',
    'students': 'students',
    'studenti': 'students',
    'nr_studenti': 'students',
    'numar_studenti': 'students',
    'duration': 'duration_minutes',
    'duration_minutes': 'duration_minutes',
    'durata': 'duration_minutes',
    'durata_minute': 'duration_minutes',
    'capacity_multiplier': 'capacity_multiplier',
    'seat_spacing': 'capacity_multiplier',
    'spacing': 'capacity_multiplier',
    'multiplicator': 'capacity_multiplier',
    'free_chairs': 'free_chairs',
    'scaune_libere': 'free_chairs',
    'allow_multi_room': 'allow_multi_room',
    'multi_room': 'allow_multi_room',
    'multi_sala': 'allow_multi_room',
    'max_rooms': 'max_rooms',
    'numar_maxim_sali': 'max_rooms',
    'required_equipment': 'required_equipment',
    'equipment': 'required_equipment',
    'dotari': 'required_equipment',
    'dotari_necesare': 'required_equipment',
}

_TRUTHY = {'true', '1', 'yes', 'y', 'da'}
_FALSY = {'false', '0', 'no', 'n', 'nu', ''}


def _strip_diacritics(text):
    norm = unicodedata.normalize('NFKD', str(text or ''))
    return ''.join(ch for ch in norm if not unicodedata.combining(ch))


def _normalize_header(raw):
    cleaned = _strip_diacritics(raw).strip().lower()
    cleaned = re.sub(r'[\s\-]+', '_', cleaned)
    return _CSV_HEADER_ALIASES.get(cleaned, cleaned)


def _split_multi(raw):
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if raw is None:
        return []
    text = str(raw).strip()
    if not text:
        return []
    return [part.strip() for part in re.split(r'[|,]', text) if part.strip()]


def _parse_hhmm(value):
    if not isinstance(value, str):
        return None
    val = value.strip()
    if val == '24:00':
        return 24 * 60
    match = _TIME_RE.match(val)
    if not match:
        return None
    return int(match.group(1)) * 60 + int(match.group(2))


def _parse_iso_date(value):
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _parse_bool(value, default=False):
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    if isinstance(value, str):
        low = value.strip().lower()
        if low in _TRUTHY:
            return True
        if low in _FALSY:
            return False
    return default


def _err(scope, field, message, index=None, row=None, item_id=None):
    return {
        'scope': scope,
        'index': index,
        'row': row,
        'id': item_id,
        'field': field,
        'message': message,
    }


def parse_exams_csv(text):
    """Parse CSV text (supports UTF-8 BOM, ; or , delimiter, English & Romanian headers)."""
    if not isinstance(text, str):
        return [], [_err('csv', 'file', 'CSV content must be text.')]

    cleaned = text.lstrip('\ufeff').strip()
    if not cleaned:
        return [], [_err('csv', 'file', 'The CSV input is empty.')]

    first_line = cleaned.splitlines()[0]
    delimiter = ';' if first_line.count(';') > first_line.count(',') else ','

    reader = csv.reader(io.StringIO(cleaned), delimiter=delimiter)
    rows = list(reader)
    if len(rows) < 2:
        return [], [_err('csv', 'file', 'CSV must include a header row and at least one exam row.')]

    headers = [_normalize_header(h) for h in rows[0]]
    exams = []
    errors = []

    for row_idx, raw_row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in raw_row):
            continue
        record = {}
        for col_idx, header in enumerate(headers):
            if not header:
                continue
            val = raw_row[col_idx].strip() if col_idx < len(raw_row) else ''
            record[header] = val

        exam_id = record.get('id') or f'EX-{len(exams) + 1:02d}'
        students_raw = record.get('students', '')
        duration_raw = record.get('duration_minutes', '')
        mult_raw = record.get('capacity_multiplier', '')
        max_rooms_raw = record.get('max_rooms', '')

        try:
            students_val = int(students_raw)
        except (ValueError, TypeError):
            students_val = None
            errors.append(_err('csv', 'students', f'Row {row_idx} ({exam_id}): student count "{students_raw}" must be a valid integer.', row=row_idx, item_id=exam_id))

        if duration_raw == '':
            duration_val = 180
        else:
            try:
                duration_val = int(duration_raw)
            except (ValueError, TypeError):
                duration_val = None
                errors.append(_err('csv', 'duration_minutes', f'Row {row_idx} ({exam_id}): duration "{duration_raw}" must be a valid integer.', row=row_idx, item_id=exam_id))

        if mult_raw != '':
            try:
                mult_val = int(mult_raw)
            except (ValueError, TypeError):
                mult_val = None
                errors.append(_err('csv', 'capacity_multiplier', f'Row {row_idx} ({exam_id}): spacing multiplier "{mult_raw}" must be an integer >= 1.', row=row_idx, item_id=exam_id))
        elif _parse_bool(record.get('free_chairs'), default=False):
            mult_val = 2
        else:
            mult_val = 1

        allow_multi = _parse_bool(record.get('allow_multi_room'), default=False)
        if max_rooms_raw != '':
            try:
                max_rooms_val = int(max_rooms_raw)
                if max_rooms_val > 1:
                    allow_multi = True
            except (ValueError, TypeError):
                max_rooms_val = None
                errors.append(_err('csv', 'max_rooms', f'Row {row_idx} ({exam_id}): max_rooms "{max_rooms_raw}" must be an integer >= 1.', row=row_idx, item_id=exam_id))
        else:
            max_rooms_val = 3 if allow_multi else 1

        exams.append({
            'id': exam_id,
            'subject': record.get('subject', ''),
            'date': record.get('date', ''),
            'faculty': record.get('faculty', '').strip().upper(),
            'groups': _split_multi(record.get('groups', '')),
            'professor': record.get('professor', ''),
            'students': students_val if students_val is not None else students_raw,
            'duration_minutes': duration_val if duration_val is not None else duration_raw,
            'capacity_multiplier': mult_val if mult_val is not None else mult_raw,
            'allow_multi_room': allow_multi,
            'max_rooms': max_rooms_val if max_rooms_val is not None else max_rooms_raw,
            'required_equipment': _split_multi(record.get('required_equipment', '')),
        })

    if not exams and not errors:
        errors.append(_err('csv', 'file', 'No exam rows were found in the CSV input.'))

    return exams, errors


def parse_payload_text(text, fmt='auto'):
    """Parse JSON (dict or exam list) or CSV text into a payload dict."""
    if not isinstance(text, str) or not text.strip():
        return None, [_err('input', 'text', 'Input data is empty.')]

    stripped = text.lstrip('\ufeff').strip()
    chosen = (fmt or 'auto').lower()
    if chosen == 'auto':
        chosen = 'json' if stripped.startswith('{') or stripped.startswith('[') else 'csv'

    if chosen == 'json':
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as exc:
            return None, [_err('json', 'text', f'Invalid JSON syntax: {exc.msg}.')]
        if isinstance(data, list):
            return {'exams': data}, []
        if isinstance(data, dict):
            return data, []
        return None, [_err('json', 'text', 'JSON payload must be an object or a list of exams.')]

    if chosen == 'csv':
        exams, errors = parse_exams_csv(stripped)
        if errors and not exams:
            return None, errors
        return {'exams': exams}, errors

    return None, [_err('input', 'format', f'Unsupported format "{fmt}". Use JSON or CSV.')]


def validate_payload(payload):
    """Validate and normalize {exams, rooms, calendar} payload, auto-discovering missing room capacities."""
    errors = []
    warnings = []

    if not isinstance(payload, dict):
        return {
            'valid': False,
            'errors': [_err('payload', 'body', 'Request payload must be a JSON object.')],
            'warnings': [],
            'normalized': None,
        }

    # --- Exams ---
    raw_exams = payload.get('exams')
    norm_exams = []
    seen_exam_ids = set()
    exam_dates_collected = set()

    if not isinstance(raw_exams, list) or len(raw_exams) == 0:
        errors.append(_err('exams', 'exams', 'The exams list is required and cannot be empty.'))
    else:
        for idx, ex in enumerate(raw_exams):
            if not isinstance(ex, dict):
                errors.append(_err('exam', 'item', f'Exam #{idx + 1} must be an object.', index=idx))
                continue
            ex_id = str(ex.get('id') or f'EX-{idx + 1:02d}').strip()
            if ex_id in seen_exam_ids:
                errors.append(_err('exam', 'id', f'Duplicate exam ID "{ex_id}".', index=idx, item_id=ex_id))
            seen_exam_ids.add(ex_id)

            subject = str(ex.get('subject') or '').strip()
            if not subject:
                errors.append(_err('exam', 'subject', f'Exam {ex_id}: subject name is required.', index=idx, item_id=ex_id))

            date_raw = str(ex.get('date') or '').strip()
            parsed_ex_date = _parse_iso_date(date_raw)
            if not date_raw:
                errors.append(_err('exam', 'date', f'Exam {ex_id}: assigned exam date (YYYY-MM-DD) is required.', index=idx, item_id=ex_id))
            elif parsed_ex_date is None:
                errors.append(_err('exam', 'date', f'Exam {ex_id}: invalid date "{date_raw}" (expected YYYY-MM-DD).', index=idx, item_id=ex_id))
            else:
                exam_dates_collected.add(parsed_ex_date.isoformat())

            groups = _split_multi(ex.get('groups'))
            if not groups:
                errors.append(_err('exam', 'groups', f'Exam {ex_id}: specify at least one student group.', index=idx, item_id=ex_id))

            professor = str(ex.get('professor') or '').strip()
            if not professor:
                errors.append(_err('exam', 'professor', f'Exam {ex_id}: professor name is required.', index=idx, item_id=ex_id))

            students = ex.get('students')
            if isinstance(students, bool) or not isinstance(students, int) or students <= 0:
                errors.append(_err('exam', 'students', f'Exam {ex_id}: student count must be a positive integer.', index=idx, item_id=ex_id))

            duration = ex.get('duration_minutes', 180)
            if duration is None or duration == '':
                duration = 180
            if isinstance(duration, bool) or not isinstance(duration, int) or duration <= 0:
                errors.append(_err('exam', 'duration_minutes', f'Exam {ex_id}: duration in minutes must be a positive integer.', index=idx, item_id=ex_id))

            if 'capacity_multiplier' in ex and ex.get('capacity_multiplier') is not None:
                mult = ex.get('capacity_multiplier')
            elif _parse_bool(ex.get('free_chairs'), default=False):
                mult = 2
            else:
                mult = 1
            if isinstance(mult, bool) or not isinstance(mult, int) or mult < 1:
                errors.append(_err('exam', 'capacity_multiplier', f'Exam {ex_id}: capacity multiplier must be an integer >= 1.', index=idx, item_id=ex_id))
                mult = 1

            raw_max_rooms = ex.get('max_rooms')
            allow_multi = _parse_bool(ex.get('allow_multi_room'), default=False)
            if raw_max_rooms is not None and raw_max_rooms != '':
                if isinstance(raw_max_rooms, bool) or not isinstance(raw_max_rooms, int) or raw_max_rooms < 1:
                    errors.append(_err('exam', 'max_rooms', f'Exam {ex_id}: max_rooms must be an integer >= 1.', index=idx, item_id=ex_id))
                    max_rooms = 1
                else:
                    max_rooms = raw_max_rooms
                    if max_rooms > 1:
                        allow_multi = True
            else:
                max_rooms = 3 if allow_multi else 1

            if not allow_multi:
                max_rooms = 1

            norm_exams.append({
                'id': ex_id,
                'subject': subject,
                'date': parsed_ex_date.isoformat() if parsed_ex_date else date_raw,
                'faculty': str(ex.get('faculty') or '').strip().upper(),
                'groups': groups,
                'professor': professor,
                'students': students if isinstance(students, int) else 0,
                'duration_minutes': duration if isinstance(duration, int) else 180,
                'capacity_multiplier': mult,
                'allow_multi_room': allow_multi,
                'max_rooms': max_rooms,
                'required_equipment': _split_multi(ex.get('required_equipment')),
            })

    # --- Rooms ---
    raw_rooms = payload.get('rooms')
    norm_rooms = []
    seen_room_ids = set()
    if not isinstance(raw_rooms, list) or len(raw_rooms) == 0:
        errors.append(_err('rooms', 'rooms', 'The rooms list is required and cannot be empty.'))
    else:
        for idx, rm in enumerate(raw_rooms):
            if not isinstance(rm, dict):
                errors.append(_err('room', 'item', f'Room #{idx + 1} must be an object.', index=idx))
                continue
            rm_id = str(rm.get('id') or '').strip()
            if not rm_id:
                errors.append(_err('room', 'id', f'Room #{idx + 1}: room ID is required.', index=idx))
            elif rm_id in seen_room_ids:
                errors.append(_err('room', 'id', f'Duplicate room ID "{rm_id}".', index=idx, item_id=rm_id))
            seen_room_ids.add(rm_id)

            building = str(rm.get('building') or '').strip()
            if not building:
                errors.append(_err('room', 'building', f'Room {rm_id or idx + 1}: building name is required.', index=idx, item_id=rm_id))

            raw_cap = rm.get('capacity')
            # Explicit non-positive numbers are invalid; omitted / None / "" are auto-discovered!
            if raw_cap not in (None, ''):
                if isinstance(raw_cap, bool) or not isinstance(raw_cap, int) or raw_cap <= 0:
                    errors.append(_err('room', 'capacity', f'Room {rm_id or idx + 1}: capacity must be a positive integer (or omitted for auto-discovery).', index=idx, item_id=rm_id))
                    continue

            raw_facs = [f.upper() for f in _split_multi(rm.get('allowed_faculties')) if f.upper() != 'ALL']
            enriched = enrich_room({
                'id': rm_id,
                'building': building,
                'capacity': raw_cap,
                'capacity_estimated': rm.get('capacity_estimated', False),
                'capacity_source': rm.get('capacity_source'),
                'equipment': _split_multi(rm.get('equipment')),
                'allowed_faculties': raw_facs,
                'closed': _parse_bool(rm.get('closed'), default=False),
            })
            if raw_cap in (None, ''):
                warnings.append({
                    'scope': 'room',
                    'id': rm_id,
                    'field': 'capacity',
                    'message': f'Room {rm_id}: missing capacity inferred as {enriched["capacity"]} seats via {enriched["capacity_source"]}.',
                })
            norm_rooms.append(enriched)

    # --- Calendar ---
    raw_cal = payload.get('calendar') if isinstance(payload.get('calendar'), dict) else {}
    day_start = str(raw_cal.get('day_start') or '08:00').strip()
    day_end = str(raw_cal.get('day_end') or '20:00').strip()
    ds_min = _parse_hhmm(day_start)
    de_min = _parse_hhmm(day_end)
    if ds_min is None:
        errors.append(_err('calendar', 'day_start', f'Invalid day start time "{day_start}" (expected HH:MM).'))
    if de_min is None:
        errors.append(_err('calendar', 'day_end', f'Invalid day end time "{day_end}" (expected HH:MM).'))
    if ds_min is not None and de_min is not None and ds_min >= de_min:
        errors.append(_err('calendar', 'day_end', 'Day end time must be after day start time.'))

    step = raw_cal.get('slot_step_minutes', 180)
    if isinstance(step, bool) or not isinstance(step, int) or step <= 0:
        errors.append(_err('calendar', 'slot_step_minutes', 'Slot increment must be a positive integer (minutes).'))
        step = 180

    explicit_dates = raw_cal.get('dates')
    derived_dates = set(exam_dates_collected)
    if isinstance(explicit_dates, list) and len(explicit_dates) > 0:
        for d_idx, d_str in enumerate(explicit_dates):
            parsed_d = _parse_iso_date(d_str)
            if parsed_d is None:
                errors.append(_err('calendar', 'dates', f'Invalid date "{d_str}" (expected YYYY-MM-DD).', index=d_idx))
            else:
                derived_dates.add(parsed_d.isoformat())
    elif raw_cal.get('start_date') or raw_cal.get('end_date'):
        start_s = str(raw_cal.get('start_date') or '').strip()
        end_s = str(raw_cal.get('end_date') or '').strip()
        sd = _parse_iso_date(start_s)
        ed = _parse_iso_date(end_s)
        if sd is None:
            errors.append(_err('calendar', 'start_date', f'Invalid start date "{start_s}" (expected YYYY-MM-DD).'))
        if ed is None:
            errors.append(_err('calendar', 'end_date', f'Invalid end date "{end_s}" (expected YYYY-MM-DD).'))
        if sd is not None and ed is not None:
            if ed < sd:
                errors.append(_err('calendar', 'end_date', 'End date cannot be earlier than start date.'))
            else:
                cur = sd
                while cur <= ed:
                    derived_dates.add(cur.isoformat())
                    cur += timedelta(days=1)

    sorted_dates = sorted(derived_dates)
    start_s = sorted_dates[0] if sorted_dates else ''
    end_s = sorted_dates[-1] if sorted_dates else ''

    def _validate_intervals(key, require_field):
        items = raw_cal.get(key) or []
        if not isinstance(items, list):
            errors.append(_err('calendar', key, f'Field "{key}" must be a list.'))
            return []
        valid_items = []
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                errors.append(_err('calendar', key, f'{key}[{idx}] must be an object.', index=idx))
                continue
            if require_field and not str(item.get(require_field) or '').strip():
                errors.append(_err('calendar', key, f'{key}[{idx}]: "{require_field}" is required.', index=idx))
            d_ok = _parse_iso_date(item.get('date')) is not None
            s_min = _parse_hhmm(item.get('start'))
            e_min = _parse_hhmm(item.get('end'))
            if not d_ok or s_min is None or e_min is None or e_min <= s_min:
                errors.append(_err('calendar', key, f'{key}[{idx}]: invalid date or time interval.', index=idx))
            else:
                valid_items.append(dict(item))
        return valid_items

    norm_cal = {
        'start_date': start_s,
        'end_date': end_s,
        'dates': sorted_dates,
        'day_start': day_start,
        'day_end': day_end,
        'slot_step_minutes': step,
        'room_reservations': _validate_intervals('room_reservations', 'room_id'),
        'professor_unavailability': _validate_intervals('professor_unavailability', 'professor'),
        'unverified_intervals': _validate_intervals('unverified_intervals', None),
    }

    return {
        'valid': len(errors) == 0,
        'errors': errors,
        'warnings': warnings,
        'normalized': {
            'exams': norm_exams,
            'rooms': norm_rooms,
            'calendar': norm_cal,
        } if len(errors) == 0 else None,
    }

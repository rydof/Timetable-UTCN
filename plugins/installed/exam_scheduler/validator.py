import csv
import io
import json
import re
import unicodedata
from datetime import date, timedelta

_TIME_RE = re.compile(r'^([01]?\d|2[0-3]):([0-5]\d)$')

_CSV_HEADER_ALIASES = {
    'id': 'id',
    'cod': 'id',
    'exam_id': 'id',
    'subject': 'subject',
    'disciplina': 'subject',
    'materie': 'subject',
    'course': 'subject',
    'groups': 'groups',
    'grupe': 'groups',
    'grupa': 'groups',
    'group': 'groups',
    'professor': 'professor',
    'profesor': 'professor',
    'cadru_didactic': 'professor',
    'students': 'students',
    'studenti': 'students',
    'nr_studenti': 'students',
    'numar_studenti': 'students',
    'duration': 'duration_minutes',
    'duration_minutes': 'duration_minutes',
    'durata': 'duration_minutes',
    'durata_minute': 'duration_minutes',
    'required_equipment': 'required_equipment',
    'equipment': 'required_equipment',
    'dotari': 'required_equipment',
    'dotari_necesare': 'required_equipment',
}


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
    """Parse CSV text (with optional UTF-8 BOM, ; or , delimiter, RO/EN headers)."""
    if not isinstance(text, str):
        return [], [_err('csv', 'file', 'Conținutul CSV trebuie să fie text.')]

    cleaned = text.lstrip('\ufeff').strip()
    if not cleaned:
        return [], [_err('csv', 'file', 'Fișierul CSV este gol.')]

    first_line = cleaned.splitlines()[0]
    delimiter = ';' if first_line.count(';') >= first_line.count(',') else ','

    reader = csv.reader(io.StringIO(cleaned), delimiter=delimiter)
    rows = list(reader)
    if len(rows) < 2:
        return [], [_err('csv', 'file', 'Fișierul CSV trebuie să conțină antetul și cel puțin un examen.')]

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

        try:
            students_val = int(students_raw)
        except (ValueError, TypeError):
            students_val = None
            errors.append(_err('csv', 'students', f'Rândul {row_idx}: numărul de studenți "{students_raw}" nu este un întreg valid.', row=row_idx, item_id=exam_id))

        try:
            duration_val = int(duration_raw)
        except (ValueError, TypeError):
            duration_val = None
            errors.append(_err('csv', 'duration_minutes', f'Rândul {row_idx}: durata "{duration_raw}" nu este un întreg valid.', row=row_idx, item_id=exam_id))

        exams.append({
            'id': exam_id,
            'subject': record.get('subject', ''),
            'groups': _split_multi(record.get('groups', '')),
            'professor': record.get('professor', ''),
            'students': students_val if students_val is not None else students_raw,
            'duration_minutes': duration_val if duration_val is not None else duration_raw,
            'required_equipment': _split_multi(record.get('required_equipment', '')),
        })

    if not exams and not errors:
        errors.append(_err('csv', 'file', 'Nu s-a găsit niciun examen în CSV.'))

    return exams, errors


def parse_payload_text(text, fmt='auto'):
    """Parse JSON (dict or exam list) or CSV text into a payload dict."""
    if not isinstance(text, str) or not text.strip():
        return None, [_err('input', 'text', 'Datele de intrare sunt goale.')]

    stripped = text.lstrip('\ufeff').strip()
    chosen = (fmt or 'auto').lower()
    if chosen == 'auto':
        chosen = 'json' if stripped.startswith('{') or stripped.startswith('[') else 'csv'

    if chosen == 'json':
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as exc:
            return None, [_err('json', 'text', f'Format JSON invalid: {exc.msg}.')]
        if isinstance(data, list):
            return {'exams': data}, []
        if isinstance(data, dict):
            return data, []
        return None, [_err('json', 'text', 'JSON-ul trebuie să fie un obiect sau o listă de examene.')]

    if chosen == 'csv':
        exams, errors = parse_exams_csv(stripped)
        if errors and not exams:
            return None, errors
        return {'exams': exams}, errors

    return None, [_err('input', 'format', f'Format necunoscut: {fmt}. Folosiți JSON sau CSV.')]


def validate_payload(payload):
    """Validate and normalize {exams, rooms, calendar} payload. Returns Romanian errors."""
    errors = []
    warnings = []

    if not isinstance(payload, dict):
        return {
            'valid': False,
            'errors': [_err('payload', 'body', 'Datele de intrare trebuie să fie un obiect JSON.')],
            'warnings': [],
            'normalized': None,
        }

    # --- Exams ---
    raw_exams = payload.get('exams')
    norm_exams = []
    seen_exam_ids = set()
    if not isinstance(raw_exams, list) or len(raw_exams) == 0:
        errors.append(_err('exams', 'exams', 'Lista de examene este obligatorie și nu poate fi goală.'))
    else:
        for idx, ex in enumerate(raw_exams):
            if not isinstance(ex, dict):
                errors.append(_err('exam', 'item', f'Examenul #{idx + 1} trebuie să fie un obiect.', index=idx))
                continue
            ex_id = str(ex.get('id') or f'EX-{idx + 1:02d}').strip()
            if ex_id in seen_exam_ids:
                errors.append(_err('exam', 'id', f'ID-ul de examen "{ex_id}" este duplicat.', index=idx, item_id=ex_id))
            seen_exam_ids.add(ex_id)

            subject = str(ex.get('subject') or '').strip()
            if not subject:
                errors.append(_err('exam', 'subject', f'Examenul {ex_id}: disciplina este obligatorie.', index=idx, item_id=ex_id))

            groups = _split_multi(ex.get('groups'))
            if not groups:
                errors.append(_err('exam', 'groups', f'Examenul {ex_id}: specificați cel puțin o grupă.', index=idx, item_id=ex_id))

            professor = str(ex.get('professor') or '').strip()
            if not professor:
                errors.append(_err('exam', 'professor', f'Examenul {ex_id}: profesorul este obligatoriu.', index=idx, item_id=ex_id))

            students = ex.get('students')
            if isinstance(students, bool) or not isinstance(students, int) or students <= 0:
                errors.append(_err('exam', 'students', f'Examenul {ex_id}: numărul de studenți trebuie să fie un întreg pozitiv.', index=idx, item_id=ex_id))

            duration = ex.get('duration_minutes')
            if isinstance(duration, bool) or not isinstance(duration, int) or duration <= 0:
                errors.append(_err('exam', 'duration_minutes', f'Examenul {ex_id}: durata în minute trebuie să fie un întreg pozitiv.', index=idx, item_id=ex_id))

            req_eq = _split_multi(ex.get('required_equipment'))
            norm_exams.append({
                'id': ex_id,
                'subject': subject,
                'groups': groups,
                'professor': professor,
                'students': students if isinstance(students, int) else 0,
                'duration_minutes': duration if isinstance(duration, int) else 0,
                'required_equipment': req_eq,
            })

    # --- Rooms ---
    raw_rooms = payload.get('rooms')
    norm_rooms = []
    seen_room_ids = set()
    if not isinstance(raw_rooms, list) or len(raw_rooms) == 0:
        errors.append(_err('rooms', 'rooms', 'Lista de săli este obligatorie și nu poate fi goală.'))
    else:
        for idx, rm in enumerate(raw_rooms):
            if not isinstance(rm, dict):
                errors.append(_err('room', 'item', f'Sala #{idx + 1} trebuie să fie un obiect.', index=idx))
                continue
            rm_id = str(rm.get('id') or '').strip()
            if not rm_id:
                errors.append(_err('room', 'id', f'Sala #{idx + 1}: identificatorul sălii este obligatoriu.', index=idx))
            elif rm_id in seen_room_ids:
                errors.append(_err('room', 'id', f'ID-ul de sală "{rm_id}" este duplicat.', index=idx, item_id=rm_id))
            seen_room_ids.add(rm_id)

            cap = rm.get('capacity')
            if isinstance(cap, bool) or not isinstance(cap, int) or cap <= 0:
                errors.append(_err('room', 'capacity', f'Sala {rm_id or idx + 1}: capacitatea trebuie să fie un întreg pozitiv.', index=idx, item_id=rm_id))

            norm_rooms.append({
                'id': rm_id,
                'building': str(rm.get('building') or '').strip(),
                'capacity': cap if isinstance(cap, int) else 0,
                'equipment': _split_multi(rm.get('equipment')),
                'closed': bool(rm.get('closed', False)),
            })

    # --- Calendar ---
    raw_cal = payload.get('calendar')
    norm_cal = {
        'start_date': '',
        'end_date': '',
        'dates': [],
        'day_start': '08:00',
        'day_end': '18:00',
        'slot_step_minutes': 60,
        'room_reservations': [],
        'professor_unavailability': [],
        'unverified_intervals': [],
    }
    if not isinstance(raw_cal, dict):
        errors.append(_err('calendar', 'calendar', 'Configurația calendarului este obligatorie.'))
    else:
        day_start = str(raw_cal.get('day_start') or '08:00').strip()
        day_end = str(raw_cal.get('day_end') or '18:00').strip()
        ds_min = _parse_hhmm(day_start)
        de_min = _parse_hhmm(day_end)
        if ds_min is None:
            errors.append(_err('calendar', 'day_start', f'Ora de început "{day_start}" este invalidă (format HH:MM).'))
        if de_min is None:
            errors.append(_err('calendar', 'day_end', f'Ora de sfârșit "{day_end}" este invalidă (format HH:MM).'))
        if ds_min is not None and de_min is not None and ds_min >= de_min:
            errors.append(_err('calendar', 'day_end', 'Ora de sfârșit trebuie să fie după ora de început.'))

        step = raw_cal.get('slot_step_minutes', 60)
        if isinstance(step, bool) or not isinstance(step, int) or step <= 0:
            errors.append(_err('calendar', 'slot_step_minutes', 'Pasul sloturilor trebuie să fie un întreg pozitiv (minute).'))
            step = 60

        explicit_dates = raw_cal.get('dates')
        derived_dates = []
        if isinstance(explicit_dates, list) and len(explicit_dates) > 0:
            for d_idx, d_str in enumerate(explicit_dates):
                parsed_d = _parse_iso_date(d_str)
                if parsed_d is None:
                    errors.append(_err('calendar', 'dates', f'Data "{d_str}" este invalidă (format YYYY-MM-DD).', index=d_idx))
                else:
                    derived_dates.append(parsed_d.isoformat())
            derived_dates = sorted(set(derived_dates))
            start_s = derived_dates[0] if derived_dates else ''
            end_s = derived_dates[-1] if derived_dates else ''
        else:
            start_s = str(raw_cal.get('start_date') or '').strip()
            end_s = str(raw_cal.get('end_date') or '').strip()
            sd = _parse_iso_date(start_s)
            ed = _parse_iso_date(end_s)
            if sd is None:
                errors.append(_err('calendar', 'start_date', f'Data de început "{start_s}" este invalidă (format YYYY-MM-DD).'))
            if ed is None:
                errors.append(_err('calendar', 'end_date', f'Data de sfârșit "{end_s}" este invalidă (format YYYY-MM-DD).'))
            if sd is not None and ed is not None:
                if ed < sd:
                    errors.append(_err('calendar', 'end_date', 'Data de sfârșit nu poate fi înaintea datei de început.'))
                else:
                    cur = sd
                    while cur <= ed:
                        derived_dates.append(cur.isoformat())
                        cur += timedelta(days=1)

        def _validate_intervals(key, require_field):
            items = raw_cal.get(key) or []
            if not isinstance(items, list):
                errors.append(_err('calendar', key, f'Câmpul {key} trebuie să fie o listă.'))
                return []
            valid_items = []
            for idx, item in enumerate(items):
                if not isinstance(item, dict):
                    errors.append(_err('calendar', key, f'{key}[{idx}] trebuie să fie un obiect.', index=idx))
                    continue
                if require_field and not str(item.get(require_field) or '').strip():
                    errors.append(_err('calendar', key, f'{key}[{idx}]: câmpul "{require_field}" este obligatoriu.', index=idx))
                d_ok = _parse_iso_date(item.get('date')) is not None
                s_min = _parse_hhmm(item.get('start'))
                e_min = _parse_hhmm(item.get('end'))
                if not d_ok or s_min is None or e_min is None or e_min <= s_min:
                    errors.append(_err('calendar', key, f'{key}[{idx}]: interval dată/oră invalid.', index=idx))
                else:
                    valid_items.append(dict(item))
            return valid_items

        norm_cal.update({
            'start_date': start_s,
            'end_date': end_s,
            'dates': derived_dates,
            'day_start': day_start,
            'day_end': day_end,
            'slot_step_minutes': step,
            'room_reservations': _validate_intervals('room_reservations', 'room_id'),
            'professor_unavailability': _validate_intervals('professor_unavailability', 'professor'),
            'unverified_intervals': _validate_intervals('unverified_intervals', None),
        })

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

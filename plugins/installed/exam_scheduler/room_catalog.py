import csv
import json
import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_FACULTIES = ['AC', 'ETTI', 'IE', 'CONS', 'INSTA', 'ARMM', 'IMM', 'IIRMP', 'AIRI', 'CUNBM']

# Curated capacities for well-known UTCN amphitheaters, seminar rooms, and labs.
_UTCN_ROOM_CAPACITIES = {
    'p03': 120,
    'p02': 90,
    'p01': 100,
    'd01': 140,
    'd22': 110,
    'h21': 100,
    '40': 110,
    '36': 60,
    '356': 80,
    '16b': 45,
    '26b': 60,
    's41': 45,
    's42': 45,
    'e04': 50,
    'aula': 160,
    'aula centenar': 200,
    'aula domsa': 180,
    'aula magna': 220,
    'aula magna cunbm': 220,
    'aula utcn hub': 160,
    'atrium airi@utcn': 150,
    'collegium': 70,
    'sala senatului': 60,
    '103': 50,
    '105': 50,
    '107': 45,
    '206': 60,
    '479': 55,
    '431': 50,
    'o1': 110,
    'o8': 60,
    'o102': 50,
    'bt 501': 32,
    'bt 502': 32,
    'bt 503': 32,
    'bt 504': 32,
    'bt 505': 36,
    'bt 603': 32,
    'bt 604': 32,
    'bt 605': 36,
    'bt 702': 40,
}

_BUILDING_CANONICAL = [
    ('baritiu', 'Baritiu'),
    ('bt electro', 'Baritiu'),
    ('ac bar', 'Baritiu'),
    ('airi', 'Observator AIRI'),
    ('observator', 'Observator'),
    ('dorobant', 'Dorobantilor'),
    ('daicoviciu', 'Daicoviciu'),
    ('daic', 'Daicoviciu'),
    ('muncii', 'Muncii'),
    ('21 decembrie', '21 Decembrie'),
    ('insta', '21 Decembrie'),
    ('hub', 'UTCN HUB'),
    ('rectorat', 'Rectorat'),
    ('babes', 'Baia Mare'),
    ('victoriei', 'Baia Mare'),
]


def canonical_building_name(raw_building, raw_name=''):
    """Normalize verbose publisher building strings into clean campus building names."""
    combined = f'{raw_building or ""} {raw_name or ""}'.strip().lower()
    for needle, label in _BUILDING_CANONICAL:
        if needle in combined:
            return label
    cleaned = re.sub(r'^UTCN\s*[-–]?\s*', '', str(raw_building or '').strip(), flags=re.I)
    return cleaned or 'Main Campus'


def _normalize_room_key(room_id):
    text = str(room_id or '').strip().lower()
    text = re.sub(r'^(?:utcn\s*-\s*)?(?:sala|room|rm)\s*[:\-]?\s*', '', text)
    text = re.sub(r'[\-_]+', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def parse_room_coordinates(room):
    """Extract (wing, floor, number, sub) for proximity calculations within a building."""
    if isinstance(room, dict):
        rm_id = str(room.get('id') or '').strip()
        exp_floor = room.get('floor')
        exp_num = room.get('room_number')
        exp_wing = room.get('wing')
    else:
        rm_id = str(room or '').strip()
        exp_floor = exp_num = exp_wing = None

    cleaned = re.sub(r'^(?:Sala|Room|Rm)\s+', '', rm_id, flags=re.I).strip()
    # Strip leading building prefix like "Obs-202", "Doro-103", "Bar-40" while keeping wing codes like "BT-502", "A-101"
    b_prefix = re.match(r'^(?:Obs|Observator|Doro|Dorobantilor|Bar|Baritiu|Daic|Muncii)[\-\s_]+(.+)$', cleaned, flags=re.I)
    if b_prefix:
        cleaned = b_prefix.group(1).strip()

    wing = str(exp_wing).upper() if exp_wing is not None else ''
    floor = int(exp_floor) if isinstance(exp_floor, int) else None
    number = int(exp_num) if isinstance(exp_num, int) else None
    sub = 0

    # Pattern 1: Ground floor P01, P03, P23
    m_ground = re.match(r'^([A-Za-z]{0,3})[\-\s]?P0*(\d+)([A-Za-z]?)$', cleaned, flags=re.I)
    if m_ground:
        if not wing and m_ground.group(1):
            wing = m_ground.group(1).upper()
        if floor is None:
            floor = 0
        if number is None:
            number = int(m_ground.group(2))
        if m_ground.group(3):
            sub = ord(m_ground.group(3).upper()) - ord('A') + 1
        return {'wing': wing, 'floor': floor, 'number': number, 'sub': sub}

    # Pattern 2: Floor-hyphen-room like "1-2", "2-6"
    m_hyph = re.match(r'^(\d)\-(\d+)([A-Za-z]?)$', cleaned)
    if m_hyph:
        if floor is None:
            floor = int(m_hyph.group(1))
        if number is None:
            number = int(m_hyph.group(2))
        if m_hyph.group(3):
            sub = ord(m_hyph.group(3).upper()) - ord('A') + 1
        return {'wing': wing, 'floor': floor, 'number': number, 'sub': sub}

    # Pattern 3: Optional wing + 3-digit (floor + 2-digit room) or 1-2 digit room: "BT-502", "A-101", "204", "506B", "40"
    m_std = re.match(r'^([A-Za-z]{0,4})[\-\s_]*(\d{1,4})([A-Za-z]?)$', cleaned)
    if m_std:
        w_raw, digits, sub_ch = m_std.group(1), m_std.group(2), m_std.group(3)
        if not wing and w_raw:
            wing = w_raw.upper()
        if len(digits) >= 3:
            if floor is None:
                floor = int(digits[0])
            if number is None:
                number = int(digits[1:])
        else:
            if floor is None:
                floor = 0
            if number is None:
                number = int(digits)
        if sub_ch:
            sub = ord(sub_ch.upper()) - ord('A') + 1
        return {'wing': wing, 'floor': floor, 'number': number, 'sub': sub}

    return {
        'wing': wing,
        'floor': floor if floor is not None else 0,
        'number': number if number is not None else 50,
        'sub': sub,
    }


def room_distance(r1, r2):
    """Compute physical proximity distance between two rooms in the same building."""
    if (r1.get('id') if isinstance(r1, dict) else r1) == (r2.get('id') if isinstance(r2, dict) else r2):
        return 0
    c1 = parse_room_coordinates(r1)
    c2 = parse_room_coordinates(r2)
    wing_pen = 60 if c1['wing'] != c2['wing'] else 0
    floor_pen = 20 * abs(c1['floor'] - c2['floor'])
    num_pen = 2 * abs(c1['number'] - c2['number'])
    sub_pen = 1 if (c1['number'] == c2['number'] and c1['sub'] != c2['sub']) else 0
    return max(1, wing_pen + floor_pen + num_pen + sub_pen)


def room_set_spread(rooms):
    """Compute total proximity spread (diameter + sum of adjacent hops) for a multi-room group."""
    if len(rooms) <= 1:
        return 0
    coords_sorted = sorted(
        rooms,
        key=lambda r: (
            parse_room_coordinates(r)['wing'],
            parse_room_coordinates(r)['floor'],
            parse_room_coordinates(r)['number'],
            parse_room_coordinates(r)['sub'],
        ),
    )
    max_pair = 0
    chain_sum = 0
    for i in range(len(coords_sorted)):
        if i + 1 < len(coords_sorted):
            chain_sum += room_distance(coords_sorted[i], coords_sorted[i + 1])
        for j in range(i + 1, len(coords_sorted)):
            d = room_distance(coords_sorted[i], coords_sorted[j])
            if d > max_pair:
                max_pair = d
    return max_pair + chain_sum


def _load_default_history():
    for candidate in (
        Path('playwright_captures') / 'schedule_by_room.json',
        _REPO_ROOT / 'playwright_captures' / 'schedule_by_room.json',
    ):
        if candidate.is_file():
            try:
                data = json.loads(candidate.read_text(encoding='utf-8'))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
    return {}


def _infer_from_history(room_id, history_schedule):
    if not isinstance(history_schedule, dict) or not history_schedule:
        return None
    target_norm = _normalize_room_key(room_id)
    matched_days = None
    for k, v in history_schedule.items():
        if _normalize_room_key(k) == target_norm and isinstance(v, dict):
            matched_days = v
            break
    if not matched_days:
        return None

    has_lecture = False
    has_seminar = False
    max_groups = 1
    event_count = 0
    for evs in matched_days.values():
        if not isinstance(evs, list):
            continue
        for ev in evs:
            if not isinstance(ev, dict):
                continue
            event_count += 1
            act = str(ev.get('activity_type') or '').lower()
            title = str(ev.get('title') or '').lower()
            grp = str(ev.get('group') or '')
            if grp:
                parts = [g for g in re.split(r'[,;/|\s]+', grp) if g.strip()]
                if len(parts) > max_groups:
                    max_groups = len(parts)
            if 'lecture' in act or 'curs' in act or 'curs' in title or 'lecture' in title:
                has_lecture = True
            elif 'seminar' in act or 'sem' in act:
                has_seminar = True

    if event_count == 0:
        return None
    if has_lecture or max_groups >= 3:
        return max(90, max_groups * 30)
    if has_seminar or max_groups == 2:
        return 45
    return 32


def _infer_from_heuristic(room_id):
    norm = _normalize_room_key(room_id)
    if any(tok in norm for tok in ('aula', 'amfiteatru', 'amphitheater', 'atrium')):
        return 150
    if any(tok in norm for tok in ('conference', 'conf', 'senat', 'collegium')):
        return 60
    if re.match(r'^(?:[a-z]+\s+)?(?:p0\d|d0\d|d22|h21|o1|a[1-4])$', norm):
        return 90
    if re.match(r'^(?:[a-z]+\s+)?s\d+', norm):
        return 42
    if re.match(r'^(?:bt\s*\d+|l\d+)', norm):
        return 30
    return 36


def enrich_room(room, history_schedule=None):
    """Ensure room has positive integer capacity and proximity metadata, recording capacity_source."""
    rm = dict(room)
    rm_id = str(rm.get('id') or '').strip()
    raw_cap = rm.get('capacity')

    # Accept positive integer (or numeric string) as explicit capacity
    explicit_cap = None
    if not isinstance(raw_cap, bool) and isinstance(raw_cap, int) and raw_cap > 0:
        explicit_cap = raw_cap
    elif isinstance(raw_cap, str) and raw_cap.strip().isdigit() and int(raw_cap.strip()) > 0:
        explicit_cap = int(raw_cap.strip())

    if explicit_cap is not None:
        rm['capacity'] = explicit_cap
        rm['capacity_estimated'] = bool(rm.get('capacity_estimated', False))
        rm['capacity_source'] = rm.get('capacity_source') or 'explicit'
    else:
        norm_key = _normalize_room_key(rm_id)
        # Also try stripping leading building prefix for catalog lookup (e.g. "Bar-P03" -> "p03")
        short_key = re.sub(r'^(?:obs|observator|doro|dorobantilor|bar|baritiu|daic|muncii)\s+', '', norm_key)
        cat_cap = _UTCN_ROOM_CAPACITIES.get(norm_key) or _UTCN_ROOM_CAPACITIES.get(short_key)
        if cat_cap is not None:
            rm['capacity'] = cat_cap
            rm['capacity_estimated'] = True
            rm['capacity_source'] = 'utcn_catalog'
        else:
            hist = history_schedule if history_schedule is not None else _load_default_history()
            hist_cap = _infer_from_history(rm_id, hist)
            if hist_cap is not None:
                rm['capacity'] = hist_cap
                rm['capacity_estimated'] = True
                rm['capacity_source'] = 'timetable_history'
            else:
                rm['capacity'] = _infer_from_heuristic(rm_id)
                rm['capacity_estimated'] = True
                rm['capacity_source'] = 'room_type_heuristic'

    coords = parse_room_coordinates(rm)
    rm.setdefault('floor', coords['floor'])
    rm.setdefault('wing', coords['wing'])
    return rm


def _extract_short_room_id(nume_sala):
    parts = [p.strip() for p in str(nume_sala or '').split(' - ') if p.strip()]
    last = parts[-1] if parts else str(nume_sala or '').strip()
    last = re.sub(r'^(?:Sala|Room|Rm)\s*[:\-]?\s*', '', last, flags=re.I).strip()
    return last


def infer_room_faculties(nume_sala='', email_sala='', cladire=''):
    """Infer allowed faculty codes from publisher CSV metadata; [] means shared / all faculties."""
    combined = f'{nume_sala} {email_sala} {cladire}'.lower()
    if any(tok in combined for tok in ('aula', 'conference', 'atrium', 'hub', 'rectorat', 'senat', 'collegium')):
        return []
    faculties = []
    patterns = [
        ('AC', ('_ac_', ' ac ', '- ac ', 'ac bar', 'ac obs', 'ac doro', 'ac daic')),
        ('ETTI', ('_etti_', ' etti ', '- etti ')),
        ('IE', ('_ie_', ' ie ', '- ie ')),
        ('CONS', ('_cons_', ' cons ', '- cons ', 'constructii')),
        ('INSTA', ('_insta_', ' insta ', '- insta ', 'instalatii')),
        ('ARMM', ('_armm_', ' armm ', '- armm ')),
        ('IMM', ('_imm_', ' imm ', '- imm ')),
        ('IIRMP', ('_iirmp_', ' iirmp ', '- iirmp ')),
        ('CUNBM', ('_cunbm_', 'cunbm')),
        ('AIRI', ('_airi_', ' airi ')),
    ]
    for code, needles in patterns:
        if any(n in combined for n in needles):
            faculties.append(code)
    return faculties


def load_campus_rooms(limit=None):
    """Load real UTCN campus rooms across all buildings and enrich missing capacities & faculty rules."""
    history = _load_default_history()
    csv_candidates = [
        Path('Rooms_PUBLISHER_HTML-ICS(in).csv'),
        Path('config') / 'Rooms_PUBLISHER_HTML-ICS(in).csv',
        _REPO_ROOT / 'Rooms_PUBLISHER_HTML-ICS(in).csv',
        _REPO_ROOT / 'config' / 'Rooms_PUBLISHER_HTML-ICS(in).csv',
    ]
    csv_path = next((p for p in csv_candidates if p.is_file()), None)

    by_building = {}
    seen_ids = set()
    if csv_path is not None:
        try:
            with open(csv_path, newline='', encoding='utf-8-sig') as f:
                raw_rows = list(csv.DictReader(f))
                for row in raw_rows:
                    nume = (row.get('Nume_Sala') or '').strip()
                    email = (row.get('Email_Sala') or '').strip()
                    short_rm = _extract_short_room_id(nume)
                    bld = canonical_building_name(row.get('Cladire'), nume)
                    if not short_rm:
                        continue
                    rm_id = short_rm if short_rm not in seen_ids else f'{bld[:3]}-{short_rm}'
                    if rm_id in seen_ids:
                        continue
                    seen_ids.add(rm_id)
                    eq = ['projector']
                    low = rm_id.lower()
                    if 'aula' in low or 'p0' in low or 'd0' in low or rm_id in ('40', '356'):
                        eq.extend(['microphone', 'audio_system'])
                    if 'bt' in low or rm_id.isdigit():
                        eq.append('whiteboard')
                    enriched = enrich_room(
                        {
                            'id': rm_id,
                            'building': bld,
                            'capacity': None,
                            'equipment': eq,
                            'allowed_faculties': infer_room_faculties(nume, email, row.get('Cladire') or ''),
                            'closed': False,
                        },
                        history_schedule=history,
                    )
                    by_building.setdefault(bld, []).append(enriched)
        except Exception:
            pass

    rooms = []
    if by_building:
        if limit is None:
            for bld in sorted(by_building.keys()):
                rooms.extend(by_building[bld])
        else:
            # Round-robin across buildings so a limited sample always includes all buildings
            queues = [list(by_building[b]) for b in sorted(by_building.keys())]
            while len(rooms) < limit and any(queues):
                for q in queues:
                    if q and len(rooms) < limit:
                        rooms.append(q.pop(0))

    if not rooms:
        for rm_id, bld, facs in [
            ('P03', 'Baritiu', ['AC']),
            ('40', 'Baritiu', ['AC']),
            ('BT 502', 'Baritiu', ['AC']),
            ('D01', 'Dorobantilor', ['AC', 'ETTI']),
        ]:
            rooms.append(enrich_room({
                'id': rm_id,
                'building': bld,
                'equipment': ['projector'],
                'allowed_faculties': facs,
                'closed': False,
            }))

    return rooms

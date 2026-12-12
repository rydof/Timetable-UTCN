import json
import pytest

from plugins.installed.exam_scheduler.room_catalog import (
    enrich_room,
    load_campus_rooms,
    parse_room_coordinates,
    room_distance,
    room_set_spread,
)
from plugins.installed.exam_scheduler.validator import (
    parse_exams_csv,
    parse_payload_text,
    validate_payload,
)


def _base_rooms():
    return [
        {
            'id': 'BT-502',
            'building': 'Baritiu',
            'capacity': 60,
            'equipment': ['projector'],
        }
    ]


def _base_exams():
    return [
        {
            'id': 'EX-01',
            'subject': 'Algorithms and Data Structures',
            'date': '2026-06-15',
            'groups': ['30211', '30212'],
            'professor': 'Prof. Popescu',
            'students': 50,
            'duration_minutes': 180,
            'capacity_multiplier': 2,
            'allow_multi_room': True,
            'max_rooms': 2,
            'required_equipment': ['projector'],
        }
    ]


def test_room_proximity_coordinates_and_distance():
    r202 = {'id': 'Obs-202', 'building': 'Observator'}
    r203 = {'id': 'Obs-203', 'building': 'Observator'}
    r208 = {'id': 'Obs-208', 'building': 'Observator'}
    r515 = {'id': 'Obs-515', 'building': 'Observator'}
    bt502 = {'id': 'BT-502', 'building': 'Baritiu'}
    p03 = {'id': 'P03', 'building': 'Baritiu'}

    assert parse_room_coordinates(r202)['floor'] == 2
    assert parse_room_coordinates(r202)['number'] == 2
    assert parse_room_coordinates(p03)['floor'] == 0

    d_adj = room_distance(r202, r203)
    d_hall = room_distance(r202, r208)
    d_floor = room_distance(r202, r515)
    assert 0 < d_adj < d_hall < d_floor
    assert room_set_spread([r202]) == 0
    assert room_set_spread([r202, r203]) < room_set_spread([r202, r515])
    assert parse_room_coordinates(bt502)['wing'] == 'BT'


def test_missing_room_capacity_discovery_tiers():
    # Tier 1: explicit
    explicit = enrich_room({'id': 'R-1', 'building': 'Baritiu', 'capacity': 72})
    assert explicit['capacity'] == 72
    assert explicit['capacity_estimated'] is False
    assert explicit['capacity_source'] == 'explicit'

    # Tier 2: known UTCN catalog
    cat = enrich_room({'id': 'P03', 'building': 'Baritiu', 'capacity': None})
    assert cat['capacity'] >= 100
    assert cat['capacity_estimated'] is True
    assert cat['capacity_source'] == 'utcn_catalog'

    # Tier 3: historical timetable events inference
    history = {
        'CustomHall-99': {
            '2026-11-17': [
                {'activity_type': 'lecture', 'group': '30211, 30212, 30213', 'title': 'Curs Sisteme'},
            ]
        }
    }
    hist_room = enrich_room({'id': 'CustomHall-99', 'building': 'Observator'}, history_schedule=history)
    assert hist_room['capacity'] >= 80
    assert hist_room['capacity_source'] == 'timetable_history'

    # Tier 4: naming heuristics
    aula = enrich_room({'id': 'Aula Noua', 'building': 'Muncii'})
    sem = enrich_room({'id': 'S49', 'building': 'Baritiu'})
    lab = enrich_room({'id': 'L99', 'building': 'Observator'})
    assert aula['capacity'] >= 120
    assert aula['capacity_source'] == 'room_type_heuristic'
    assert sem['capacity'] > lab['capacity']


def test_load_campus_rooms_returns_enriched_rooms():
    rooms = load_campus_rooms()
    assert isinstance(rooms, list)
    assert len(rooms) > 40
    buildings = {r['building'] for r in rooms}
    assert len(buildings) >= 4
    assert 'Baritiu' in buildings
    for rm in rooms[:20]:
        assert rm['id']
        assert rm['building']
        assert isinstance(rm['capacity'], int) and rm['capacity'] > 0
        assert isinstance(rm['allowed_faculties'], list)
        assert rm['capacity_source'] in (
            'explicit',
            'utcn_catalog',
            'timetable_history',
            'room_type_heuristic',
        )


def test_validate_valid_payload_3h_defaults_and_missing_capacity_enrichment():
    payload = {
        'exams': _base_exams(),
        'rooms': [
            {'id': 'P03', 'building': 'Baritiu', 'equipment': ['projector']},
            {'id': 'Obs-202', 'building': 'Observator', 'capacity': None, 'equipment': ['projector']},
        ],
    }
    res = validate_payload(payload)
    assert res['valid'] is True
    assert res['errors'] == []
    assert len(res['warnings']) == 2
    norm = res['normalized']
    assert norm['calendar']['day_start'] == '08:00'
    assert norm['calendar']['day_end'] == '20:00'
    assert norm['calendar']['slot_step_minutes'] == 180
    assert norm['calendar']['dates'] == ['2026-06-15']
    assert norm['exams'][0]['capacity_multiplier'] == 2
    assert norm['exams'][0]['allow_multi_room'] is True
    assert norm['exams'][0]['max_rooms'] == 2
    assert all(r['capacity'] > 0 and r['capacity_estimated'] is True for r in norm['rooms'])


def test_parse_csv_english_and_romanian_bom_semicolon_headers():
    en_csv = (
        'id,subject,date,groups,professor,students,capacity_multiplier,allow_multi_room,max_rooms,required_equipment\n'
        'E1,Computer Networks,2026-06-16,"30221,30222",Prof. Rus,65,2,true,3,computers\n'
    )
    exams_en, errs_en = parse_exams_csv(en_csv)
    assert errs_en == []
    assert len(exams_en) == 1
    assert exams_en[0]['date'] == '2026-06-16'
    assert exams_en[0]['capacity_multiplier'] == 2
    assert exams_en[0]['allow_multi_room'] is True
    assert exams_en[0]['max_rooms'] == 3
    assert exams_en[0]['duration_minutes'] == 180

    ro_csv = (
        '\ufeffdisciplină;data;grupe;profesor;studenți;multiplicator;multi_sala;dotări\n'
        'Algoritmi;2026-06-15;30211|30212;Prof. Ionescu;55;2;da;projector|audio\n'
    )
    exams_ro, errs_ro = parse_exams_csv(ro_csv)
    assert errs_ro == []
    assert len(exams_ro) == 1
    assert exams_ro[0]['id'] == 'EX-01'
    assert exams_ro[0]['date'] == '2026-06-15'
    assert exams_ro[0]['capacity_multiplier'] == 2
    assert exams_ro[0]['allow_multi_room'] is True
    assert exams_ro[0]['max_rooms'] == 3


def test_validate_invalid_exams_missing_date_and_bad_fields():
    payload = {
        'exams': [
            {
                'id': 'EX-01',
                'subject': '',
                'date': '',
                'groups': [],
                'professor': '',
                'students': 0,
                'capacity_multiplier': 0,
            },
            {
                'id': 'EX-01',
                'subject': 'Duplicate',
                'date': 'not-a-date',
                'groups': ['30211'],
                'professor': 'Prof. X',
                'students': 30,
            },
        ],
        'rooms': [{'id': 'R1', 'building': '', 'capacity': -10}],
    }
    res = validate_payload(payload)
    assert res['valid'] is False
    fields = {e['field'] for e in res['errors']}
    assert {
        'id',
        'subject',
        'date',
        'groups',
        'professor',
        'students',
        'capacity_multiplier',
        'building',
        'capacity',
    } <= fields
    # Verify English messages
    joined = ' '.join(e['message'] for e in res['errors']).lower()
    assert 'required' in joined or 'positive' in joined or 'invalid' in joined


def test_parse_payload_text_malformed_json_and_empty_csv():
    parsed, errors = parse_payload_text('{bad json', fmt='json')
    assert parsed is None
    assert 'json' in errors[0]['message'].lower()

    parsed_csv, errors_csv = parse_payload_text('', fmt='csv')
    assert parsed_csv is None
    assert len(errors_csv) == 1

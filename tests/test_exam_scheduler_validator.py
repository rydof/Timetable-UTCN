import json
import pytest

from plugins.installed.exam_scheduler.validator import (
    parse_exams_csv,
    parse_payload_text,
    validate_payload,
)


def _base_rooms():
    return [
        {
            'id': 'A-101',
            'building': 'Baritiu',
            'capacity': 60,
            'equipment': ['videoproiector'],
        }
    ]


def _base_calendar():
    return {
        'start_date': '2026-06-15',
        'end_date': '2026-06-17',
        'day_start': '08:00',
        'day_end': '18:00',
        'slot_step_minutes': 60,
    }


def _base_exams():
    return [
        {
            'id': 'EX-01',
            'subject': 'Algoritmi',
            'groups': ['30211', '30212'],
            'professor': 'Prof. Popescu',
            'students': 50,
            'duration_minutes': 120,
            'required_equipment': ['videoproiector'],
        }
    ]


def test_validate_valid_json_payload():
    payload = {
        'exams': _base_exams(),
        'rooms': _base_rooms(),
        'calendar': _base_calendar(),
    }
    res = validate_payload(payload)
    assert res['valid'] is True
    assert res['errors'] == []
    assert res['normalized']['calendar']['dates'] == [
        '2026-06-15',
        '2026-06-16',
        '2026-06-17',
    ]
    assert res['normalized']['exams'][0]['groups'] == ['30211', '30212']


def test_parse_payload_text_json_dict_and_raw_list():
    raw_dict = json.dumps({'exams': _base_exams(), 'rooms': _base_rooms(), 'calendar': _base_calendar()})
    parsed, errors = parse_payload_text(raw_dict, fmt='json')
    assert errors == []
    assert len(parsed['exams']) == 1

    raw_list = json.dumps(_base_exams())
    parsed2, errors2 = parse_payload_text(raw_list, fmt='json')
    assert errors2 == []
    assert len(parsed2['exams']) == 1


def test_parse_csv_utf8_bom_semicolon_romanian_headers():
    csv_text = (
        '\ufeffdisciplină;grupe;profesor;studenți;durată;dotări\n'
        'Algoritmi și Structuri;30211|30212;Prof. Ionescu;55;120;videoproiector|tabla_interactiva\n'
        'Baze de Date;"30213, 30214";Prof. Popa;40;90;\n'
    )
    exams, errors = parse_exams_csv(csv_text)
    assert errors == []
    assert len(exams) == 2
    assert exams[0]['id'] == 'EX-01'
    assert exams[0]['subject'] == 'Algoritmi și Structuri'
    assert exams[0]['groups'] == ['30211', '30212']
    assert exams[0]['students'] == 55
    assert exams[0]['duration_minutes'] == 120
    assert exams[0]['required_equipment'] == ['videoproiector', 'tabla_interactiva']
    assert exams[1]['id'] == 'EX-02'
    assert exams[1]['groups'] == ['30213', '30214']
    assert exams[1]['required_equipment'] == []


def test_parse_csv_comma_english_headers():
    csv_text = (
        'id,subject,groups,professor,students,duration_minutes,required_equipment\n'
        'E1,Networks,"30221,30222",Prof. Rus,45,120,calculatoare\n'
    )
    exams, errors = parse_exams_csv(csv_text)
    assert errors == []
    assert len(exams) == 1
    assert exams[0]['id'] == 'E1'
    assert exams[0]['groups'] == ['30221', '30222']
    assert exams[0]['required_equipment'] == ['calculatoare']


def test_parse_payload_text_malformed_json_and_csv():
    parsed, errors = parse_payload_text('{bad json', fmt='json')
    assert parsed is None
    assert len(errors) == 1
    assert 'JSON' in errors[0]['message']

    parsed_csv, errors_csv = parse_payload_text('', fmt='csv')
    assert parsed_csv is None
    assert len(errors_csv) == 1


def test_validate_invalid_exams_and_duplicates():
    payload = {
        'exams': [
            {
                'id': 'EX-01',
                'subject': '',
                'groups': [],
                'professor': '',
                'students': 0,
                'duration_minutes': -30,
            },
            {
                'id': 'EX-01',
                'subject': 'Duplicate',
                'groups': ['30211'],
                'professor': 'Prof. X',
                'students': 30,
                'duration_minutes': 60,
            },
        ],
        'rooms': _base_rooms(),
        'calendar': _base_calendar(),
    }
    res = validate_payload(payload)
    assert res['valid'] is False
    fields = {e['field'] for e in res['errors']}
    assert {'subject', 'groups', 'professor', 'students', 'duration_minutes', 'id'} <= fields


def test_validate_empty_exams_and_invalid_rooms():
    res = validate_payload({
        'exams': [],
        'rooms': [
            {'id': 'R1', 'capacity': 0},
            {'id': 'R1', 'capacity': 40},
        ],
        'calendar': _base_calendar(),
    })
    assert res['valid'] is False
    fields = {e['field'] for e in res['errors']}
    assert 'exams' in fields
    assert 'capacity' in fields
    assert 'id' in fields


def test_validate_invalid_calendar_dates_hours_and_intervals():
    cal = {
        'start_date': '2026-06-20',
        'end_date': '2026-06-15',
        'day_start': '18:00',
        'day_end': '08:00',
        'room_reservations': [
            {'room_id': 'A-101', 'date': 'bad-date', 'start': '10:00', 'end': '09:00'}
        ],
        'professor_unavailability': [
            {'professor': '', 'date': '2026-06-15', 'start': '25:00', 'end': '12:00'}
        ],
    }
    res = validate_payload({
        'exams': _base_exams(),
        'rooms': _base_rooms(),
        'calendar': cal,
    })
    assert res['valid'] is False
    fields = {e['field'] for e in res['errors']}
    assert 'end_date' in fields
    assert 'day_end' in fields
    assert 'room_reservations' in fields
    assert 'professor_unavailability' in fields

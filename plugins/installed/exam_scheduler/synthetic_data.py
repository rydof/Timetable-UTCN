import copy
import csv
import io

BASE_ROOMS = [
    {'id': 'BT-501', 'building': 'Baritiu', 'capacity': 30, 'equipment': ['projector', 'whiteboard'], 'allowed_faculties': ['AC'], 'closed': False},
    {'id': 'BT-502', 'building': 'Baritiu', 'capacity': 35, 'equipment': ['projector', 'whiteboard'], 'allowed_faculties': ['AC'], 'closed': False},
    {'id': 'BT-503', 'building': 'Baritiu', 'capacity': 60, 'equipment': ['projector', 'audio_system'], 'allowed_faculties': ['AC', 'ETTI'], 'closed': False},
    {'id': 'P03', 'building': 'Baritiu', 'capacity': 80, 'equipment': ['projector', 'microphone', 'audio_system'], 'allowed_faculties': [], 'closed': False},
    {'id': 'Obs-202', 'building': 'Observator', 'capacity': 45, 'equipment': ['projector', 'computers'], 'allowed_faculties': ['ETTI', 'AC'], 'closed': False},
    {'id': 'Obs-203', 'building': 'Observator', 'capacity': 45, 'equipment': ['projector', 'computers'], 'allowed_faculties': ['ETTI', 'AC'], 'closed': False},
    {'id': 'Obs-204', 'building': 'Observator', 'capacity': 55, 'equipment': ['projector', 'whiteboard'], 'allowed_faculties': ['ETTI'], 'closed': False},
    {'id': 'Obs-515', 'building': 'Observator', 'capacity': 50, 'equipment': ['projector', 'microphone'], 'allowed_faculties': ['ETTI', 'IE'], 'closed': False},
    {'id': 'Doro-D01', 'building': 'Dorobantilor', 'capacity': 90, 'equipment': ['projector', 'microphone', 'audio_system'], 'allowed_faculties': [], 'closed': False},
    {'id': 'Doro-103', 'building': 'Dorobantilor', 'capacity': 40, 'equipment': ['projector', 'whiteboard'], 'allowed_faculties': ['IE', 'AC'], 'closed': False},
    {'id': 'Doro-105', 'building': 'Dorobantilor', 'capacity': 40, 'equipment': ['projector', 'whiteboard'], 'allowed_faculties': ['IE', 'AC'], 'closed': False},
    {'id': 'Doro-107', 'building': 'Dorobantilor', 'capacity': 35, 'equipment': ['projector'], 'allowed_faculties': ['IE'], 'closed': False},
]

BASE_DATES = [
    '2026-06-15',
    '2026-06-16',
    '2026-06-17',
    '2026-06-18',
    '2026-06-19',
]

BASE_EXAMS = [
    {'id': 'EX-01', 'subject': 'Algorithms and Data Structures', 'date': '2026-06-15', 'groups': ['30211', '30212'], 'professor': 'Prof. Popescu', 'students': 60, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},
    {'id': 'EX-02', 'subject': 'Computer Architecture', 'date': '2026-06-15', 'groups': ['30221', '30222'], 'professor': 'Prof. Ionescu', 'students': 75, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},
    {'id': 'EX-03', 'subject': 'Operating Systems (Multi-Room)', 'date': '2026-06-15', 'groups': ['30213', '30214'], 'professor': 'Prof. Moldovan', 'students': 95, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': True, 'max_rooms': 2, 'required_equipment': ['projector']},
    {'id': 'EX-04', 'subject': 'Computer Networks', 'date': '2026-06-15', 'groups': ['30223'], 'professor': 'Prof. Rus', 'students': 35, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['computers']},
    {'id': 'EX-05', 'subject': 'Cryptography (2x Free Chairs)', 'date': '2026-06-15', 'groups': ['30231'], 'professor': 'Prof. Luca', 'students': 35, 'duration_minutes': 180, 'capacity_multiplier': 2, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},

    {'id': 'EX-06', 'subject': 'Databases', 'date': '2026-06-16', 'groups': ['30211', '30212'], 'professor': 'Prof. Popa', 'students': 52, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},
    {'id': 'EX-07', 'subject': 'Software Engineering', 'date': '2026-06-16', 'groups': ['30221'], 'professor': 'Prof. Stan', 'students': 44, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},
    {'id': 'EX-08', 'subject': 'Artificial Intelligence', 'date': '2026-06-16', 'groups': ['30232', '30233'], 'professor': 'Prof. Vancea', 'students': 78, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': True, 'max_rooms': 2, 'required_equipment': ['projector']},
    {'id': 'EX-09', 'subject': 'Special Mathematics', 'date': '2026-06-16', 'groups': ['30234'], 'professor': 'Prof. Dobre', 'students': 30, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},
    {'id': 'EX-10', 'subject': 'Mathematical Analysis', 'date': '2026-06-16', 'groups': ['30213'], 'professor': 'Prof. Ene', 'students': 32, 'duration_minutes': 180, 'capacity_multiplier': 2, 'allow_multi_room': True, 'max_rooms': 2, 'required_equipment': ['projector']},

    {'id': 'EX-11', 'subject': 'Logic Design', 'date': '2026-06-17', 'groups': ['30214'], 'professor': 'Prof. Lazar', 'students': 28, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},
    {'id': 'EX-12', 'subject': 'Functional Programming', 'date': '2026-06-17', 'groups': ['30222'], 'professor': 'Prof. Radu', 'students': 30, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},
    {'id': 'EX-13', 'subject': 'Computer Graphics', 'date': '2026-06-17', 'groups': ['30223'], 'professor': 'Prof. Nistor', 'students': 38, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['computers']},
    {'id': 'EX-14', 'subject': 'Compilers', 'date': '2026-06-17', 'groups': ['30224'], 'professor': 'Prof. Tudor', 'students': 42, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['computers']},
    {'id': 'EX-15', 'subject': 'Cybersecurity', 'date': '2026-06-17', 'groups': ['30231', '30232'], 'professor': 'Prof. Luca', 'students': 68, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': True, 'max_rooms': 2, 'required_equipment': ['projector']},

    {'id': 'EX-16', 'subject': 'Distributed Systems', 'date': '2026-06-18', 'groups': ['30233'], 'professor': 'Prof. Oprea', 'students': 50, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector', 'microphone']},
    {'id': 'EX-17', 'subject': 'Machine Learning', 'date': '2026-06-18', 'groups': ['30234'], 'professor': 'Prof. Vancea', 'students': 44, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},
    {'id': 'EX-18', 'subject': 'Web Technologies', 'date': '2026-06-18', 'groups': ['30211'], 'professor': 'Prof. Popa', 'students': 36, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['computers']},
    {'id': 'EX-19', 'subject': 'Image Processing', 'date': '2026-06-18', 'groups': ['30212'], 'professor': 'Prof. Rus', 'students': 32, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['computers']},
    {'id': 'EX-20', 'subject': 'Software Testing', 'date': '2026-06-18', 'groups': ['30213'], 'professor': 'Prof. Stan', 'students': 29, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},

    {'id': 'EX-21', 'subject': 'Embedded Systems', 'date': '2026-06-19', 'groups': ['30214'], 'professor': 'Prof. Moldovan', 'students': 34, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},
    {'id': 'EX-22', 'subject': 'Cloud Computing', 'date': '2026-06-19', 'groups': ['30221'], 'professor': 'Prof. Muresan', 'students': 46, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},
    {'id': 'EX-23', 'subject': 'Applied Physics', 'date': '2026-06-19', 'groups': ['30222'], 'professor': 'Prof. Dobre', 'students': 27, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},
    {'id': 'EX-24', 'subject': 'Digital Systems Design', 'date': '2026-06-19', 'groups': ['30224'], 'professor': 'Prof. Ene', 'students': 33, 'duration_minutes': 180, 'capacity_multiplier': 1, 'allow_multi_room': False, 'max_rooms': 1, 'required_equipment': ['projector']},
]


def _base_calendar():
    return {
        'start_date': BASE_DATES[0],
        'end_date': BASE_DATES[-1],
        'dates': list(BASE_DATES),
        'day_start': '08:00',
        'day_end': '20:00',
        'slot_step_minutes': 180,
        'room_reservations': [
            {'room_id': 'BT-501', 'date': '2026-06-15', 'start': '08:00', 'end': '11:00', 'reason': 'Lab maintenance'}
        ],
        'professor_unavailability': [],
        'unverified_intervals': [],
    }


def get_scenario(scenario_id):
    """Return a deep copy of one of the 3 demo scenarios (supports legacy aliases)."""
    aliases = {
        'full_session': 'standard_session',
        'one_exam_too_large': 'missing_capacities',
        'room_closed': 'reshuffle_workflow',
    }
    sid = aliases.get(scenario_id, scenario_id)

    if sid == 'standard_session':
        return {
            'id': 'standard_session',
            'title': 'Standard Session (Multi-Room & Spacing)',
            'description': '24 exams on pre-assigned days in 3-hour blocks (08:00–20:00), including adjacent same-building multi-room splits and 2x spaced seating.',
            'exams': copy.deepcopy(BASE_EXAMS),
            'rooms': copy.deepcopy(BASE_ROOMS),
            'calendar': _base_calendar(),
        }

    if sid == 'missing_capacities':
        rooms = copy.deepcopy(BASE_ROOMS)
        for r in rooms:
            if r['id'] in ('P03', 'Obs-202', 'Doro-D01'):
                r['capacity'] = None
        exams = copy.deepcopy(BASE_EXAMS)
        exams[-1]['students'] = 95
        exams[-1]['capacity_multiplier'] = 2
        exams[-1]['allow_multi_room'] = False
        exams[-1]['max_rooms'] = 1
        return {
            'id': 'missing_capacities',
            'title': 'Auto-Inferred Capacities & Oversized',
            'description': 'Rooms with missing capacities are auto-discovered from UTCN catalog/heuristics; EX-24 (95 students with 2x spacing = 190 seats, single-room only) stays unscheduled with reason.',
            'exams': exams,
            'rooms': rooms,
            'calendar': _base_calendar(),
        }

    if sid == 'reshuffle_workflow':
        return {
            'id': 'reshuffle_workflow',
            'title': 'Pin, Close Room & Professor Feedback',
            'description': 'Generate the schedule, pin an exam, close another room or reject a professor building/hour, then re-run to see minimal-disruption diffs.',
            'exams': copy.deepcopy(BASE_EXAMS),
            'rooms': copy.deepcopy(BASE_ROOMS),
            'calendar': _base_calendar(),
        }

    return None


def list_scenarios():
    """Return all 3 demo scenarios."""
    return [
        get_scenario('standard_session'),
        get_scenario('missing_capacities'),
        get_scenario('reshuffle_workflow'),
    ]


def exams_to_csv(exams):
    """Serialize exams list to UTF-8 CSV with English headers."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=',')
    writer.writerow([
        'id',
        'subject',
        'date',
        'groups',
        'professor',
        'students',
        'duration_minutes',
        'capacity_multiplier',
        'allow_multi_room',
        'max_rooms',
        'required_equipment',
    ])
    for ex in exams:
        writer.writerow([
            ex.get('id', ''),
            ex.get('subject', ''),
            ex.get('date', ''),
            '|'.join(ex.get('groups') or []),
            ex.get('professor', ''),
            ex.get('students', ''),
            ex.get('duration_minutes', 180),
            ex.get('capacity_multiplier', 1),
            'true' if ex.get('allow_multi_room') else 'false',
            ex.get('max_rooms', 1),
            '|'.join(ex.get('required_equipment') or []),
        ])
    return buf.getvalue()

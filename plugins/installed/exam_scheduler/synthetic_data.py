import copy
import csv
import io

BASE_ROOMS = [
    {'id': 'A-101', 'building': 'Baritiu', 'capacity': 30, 'equipment': ['videoproiector']},
    {'id': 'A-102', 'building': 'Baritiu', 'capacity': 35, 'equipment': ['videoproiector', 'tabla_interactiva']},
    {'id': 'B-201', 'building': 'Observator', 'capacity': 40, 'equipment': ['videoproiector', 'calculatoare']},
    {'id': 'B-202', 'building': 'Observator', 'capacity': 45, 'equipment': ['videoproiector', 'calculatoare', 'sistem_audio']},
    {'id': 'C-301', 'building': 'Dorobantilor', 'capacity': 50, 'equipment': ['videoproiector', 'tabla_interactiva']},
    {'id': 'C-302', 'building': 'Dorobantilor', 'capacity': 55, 'equipment': ['videoproiector', 'microfon']},
    {'id': 'D-101', 'building': 'Baritiu', 'capacity': 60, 'equipment': ['videoproiector', 'microfon', 'sistem_audio']},
    {'id': 'D-204', 'building': 'Baritiu', 'capacity': 80, 'equipment': ['videoproiector', 'microfon', 'sistem_audio', 'tabla_interactiva']},
]

BASE_GROUPS = [
    '30211', '30212', '30213', '30214',
    '30221', '30222', '30223', '30224',
    '30231', '30232', '30233', '30234',
]

BASE_DATES = [
    '2026-06-15',
    '2026-06-16',
    '2026-06-17',
    '2026-06-18',
    '2026-06-19',
]

BASE_EXAMS = [
    {'id': 'EX-01', 'subject': 'Algoritmi și Structuri de Date', 'groups': ['30211', '30212'], 'professor': 'Prof. Popescu', 'students': 60, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-02', 'subject': 'Arhitectura Calculatoarelor', 'groups': ['30221', '30222'], 'professor': 'Prof. Ionescu', 'students': 75, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-03', 'subject': 'Baze de Date', 'groups': ['30213'], 'professor': 'Prof. Popa', 'students': 30, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-04', 'subject': 'Rețele de Calculatoare', 'groups': ['30214'], 'professor': 'Prof. Rus', 'students': 35, 'duration_minutes': 120, 'required_equipment': ['calculatoare']},
    {'id': 'EX-05', 'subject': 'Programare Orientată pe Obiecte', 'groups': ['30223'], 'professor': 'Prof. Mureșan', 'students': 40, 'duration_minutes': 120, 'required_equipment': ['calculatoare']},
    {'id': 'EX-06', 'subject': 'Sisteme de Operare', 'groups': ['30224'], 'professor': 'Prof. Moldovan', 'students': 45, 'duration_minutes': 120, 'required_equipment': ['calculatoare']},
    {'id': 'EX-07', 'subject': 'Ingineria Programării', 'groups': ['30231'], 'professor': 'Prof. Stan', 'students': 50, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-08', 'subject': 'Inteligență Artificială', 'groups': ['30232'], 'professor': 'Prof. Vancea', 'students': 55, 'duration_minutes': 120, 'required_equipment': ['videoproiector', 'microfon']},
    {'id': 'EX-09', 'subject': 'Matematici Speciale', 'groups': ['30233'], 'professor': 'Prof. Dobre', 'students': 30, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-10', 'subject': 'Analiză Matematică', 'groups': ['30234'], 'professor': 'Prof. Ene', 'students': 35, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-11', 'subject': 'Proiectare Logică', 'groups': ['30211'], 'professor': 'Prof. Lazar', 'students': 28, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-12', 'subject': 'Programare Funcțională', 'groups': ['30212'], 'professor': 'Prof. Radu', 'students': 30, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-13', 'subject': 'Grafică pe Calculator', 'groups': ['30213'], 'professor': 'Prof. Nistor', 'students': 38, 'duration_minutes': 120, 'required_equipment': ['calculatoare']},
    {'id': 'EX-14', 'subject': 'Compilatoare', 'groups': ['30214'], 'professor': 'Prof. Tudor', 'students': 42, 'duration_minutes': 120, 'required_equipment': ['calculatoare']},
    {'id': 'EX-15', 'subject': 'Securitate Cibernetică', 'groups': ['30221'], 'professor': 'Prof. Luca', 'students': 48, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-16', 'subject': 'Sisteme Distribuite', 'groups': ['30222'], 'professor': 'Prof. Oprea', 'students': 52, 'duration_minutes': 120, 'required_equipment': ['videoproiector', 'microfon']},
    {'id': 'EX-17', 'subject': 'Învățare Automată', 'groups': ['30223'], 'professor': 'Prof. Vancea', 'students': 44, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-18', 'subject': 'Tehnologii Web', 'groups': ['30224'], 'professor': 'Prof. Popa', 'students': 36, 'duration_minutes': 120, 'required_equipment': ['calculatoare']},
    {'id': 'EX-19', 'subject': 'Prelucrarea Imaginilor', 'groups': ['30231'], 'professor': 'Prof. Rus', 'students': 32, 'duration_minutes': 120, 'required_equipment': ['calculatoare']},
    {'id': 'EX-20', 'subject': 'Testarea Sistemelor Software', 'groups': ['30232'], 'professor': 'Prof. Stan', 'students': 29, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-21', 'subject': 'Sisteme Încorporate', 'groups': ['30233'], 'professor': 'Prof. Moldovan', 'students': 34, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-22', 'subject': 'Cloud Computing', 'groups': ['30234'], 'professor': 'Prof. Mureșan', 'students': 46, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-23', 'subject': 'Fizică Aplicată', 'groups': ['30211'], 'professor': 'Prof. Dobre', 'students': 27, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
    {'id': 'EX-24', 'subject': 'Proiectare Sisteme Digitale', 'groups': ['30212'], 'professor': 'Prof. Ene', 'students': 33, 'duration_minutes': 120, 'required_equipment': ['videoproiector']},
]


def _only_slot_unavailability(professor, allowed_date, allowed_start, allowed_end, dates):
    blocks = []
    for d in dates:
        if d != allowed_date:
            blocks.append({'professor': professor, 'date': d, 'start': '08:00', 'end': '18:00', 'reason': 'Indisponibil în această zi'})
        else:
            if allowed_start > '08:00':
                blocks.append({'professor': professor, 'date': d, 'start': '08:00', 'end': allowed_start, 'reason': 'Indisponibil înainte de interval'})
            if allowed_end < '18:00':
                blocks.append({'professor': professor, 'date': d, 'start': allowed_end, 'end': '18:00', 'reason': 'Indisponibil după interval'})
    return blocks


def _base_calendar():
    return {
        'start_date': BASE_DATES[0],
        'end_date': BASE_DATES[-1],
        'dates': list(BASE_DATES),
        'day_start': '08:00',
        'day_end': '18:00',
        'slot_step_minutes': 60,
        'room_reservations': [
            {'room_id': 'A-101', 'date': '2026-06-15', 'start': '08:00', 'end': '10:00', 'reason': 'Rezervare laborator'}
        ],
        'professor_unavailability': [],
        'unverified_intervals': [],
    }


def get_scenario(scenario_id):
    """Return a deep copy of one of the 3 demo scenarios, or None."""
    if scenario_id == 'full_session':
        cal = _base_calendar()
        cal['professor_unavailability'] = (
            _only_slot_unavailability('Prof. Popescu', '2026-06-15', '09:00', '11:00', BASE_DATES)
            + _only_slot_unavailability('Prof. Ionescu', '2026-06-15', '09:00', '11:00', BASE_DATES)
        )
        return {
            'id': 'full_session',
            'title': 'Sesiunea completă',
            'description': '24 examene, 12 grupe, 8 săli, 5 zile. Două examene independente (60 și 75 studenți) permise doar în același interval: cel de 75 primește sala de 80.',
            'exams': copy.deepcopy(BASE_EXAMS),
            'rooms': copy.deepcopy(BASE_ROOMS),
            'calendar': cal,
        }

    if scenario_id == 'one_exam_too_large':
        exams = copy.deepcopy(BASE_EXAMS)
        exams[-1]['students'] = 110
        return {
            'id': 'one_exam_too_large',
            'title': 'Un examen nu încape',
            'description': 'Numai un examen (EX-24, 110 studenți) depășește capacitatea maximă a sălilor (80 locuri). Rămâne neprogramat cu motivul afișat.',
            'exams': exams,
            'rooms': copy.deepcopy(BASE_ROOMS),
            'calendar': _base_calendar(),
        }

    if scenario_id == 'room_closed':
        return {
            'id': 'room_closed',
            'title': 'Se închide o sală',
            'description': 'Fixați un examen, închideți sala unui alt examen nefixat și recalculați: examenul fixat rămâne pe loc, iar celălalt se mută.',
            'exams': copy.deepcopy(BASE_EXAMS),
            'rooms': copy.deepcopy(BASE_ROOMS),
            'calendar': _base_calendar(),
            'demo_actions': {
                'pin_exam_id': 'EX-01',
                'displace_exam_id': 'EX-03',
            },
        }

    return None


def list_scenarios():
    """Return metadata + payloads for all 3 demo scenarios."""
    return [
        get_scenario('full_session'),
        get_scenario('one_exam_too_large'),
        get_scenario('room_closed'),
    ]


def exams_to_csv(exams):
    """Serialize exams list to UTF-8 CSV with Romanian headers."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=';')
    writer.writerow(['id', 'disciplină', 'grupe', 'profesor', 'studenți', 'durată', 'dotări'])
    for ex in exams:
        writer.writerow([
            ex.get('id', ''),
            ex.get('subject', ''),
            '|'.join(ex.get('groups') or []),
            ex.get('professor', ''),
            ex.get('students', ''),
            ex.get('duration_minutes', ''),
            '|'.join(ex.get('required_equipment') or []),
        ])
    return buf.getvalue()

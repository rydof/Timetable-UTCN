"""Synthetic sample set the exam planner tests are written against (the demo
uses real UTCN data instead, see plugins/exam_scheduler/samples.py)."""
from pathlib import Path

from plugins.exam_scheduler.samples import SampleSet

FIXTURE = SampleSet(
    directory=Path(__file__).parent,
    rooms=(
        ('bt40@campus.example', 'Baritiu - Sala 40', '40', 'Baritiu', 80, ('AC', 'IE')),
        ('bt503@campus.example', 'Baritiu - Sala BT 503', 'BT 503', 'Baritiu', 60, ('AC',)),
        ('btp03@campus.example', 'Baritiu - Sala P03', 'P03', 'Baritiu', 40, ('AC',)),
        ('btp04@campus.example', 'Baritiu - Sala P04', 'P04', 'Baritiu', 30, ('AC',)),
        ('daica1@campus.example', 'DAIC - Aula A1', 'A1', 'DAIC', 120, ('AC', 'IE')),
        ('daic205@campus.example', 'DAIC - Sala 205', '205', 'DAIC', 50, ('IE',)),
        ('obs11@campus.example', 'Observatorului - Sala 11', '11', 'Observatorului', 36, ('AC',)),
        ('obs204@campus.example', 'Observatorului - Sala 204', '204', 'Observatorului', None, ('AC',)),
        ('mem101@campus.example', 'Memorandumului - Sala 101', '101', 'Memorandumului', 90, ('IE',)),
        ('mem102@campus.example', 'Memorandumului - Sala 102', '102', 'Memorandumului', 45, ('IE',)),
    ),
    files=(('AC', 'ac-cti2-a.csv'), ('AC', 'ac-cti2-b.csv'), ('AC', 'ac-is3.csv'), ('IE', 'ie-an1.csv')),
    events=(
        ('daica1@campus.example', 'Dissertation defences', '2027-01-27T08:00:00', '2027-01-27T14:00:00'),
        ('btp03@campus.example', 'Computer graphics (laboratory)', '2027-01-25T08:00:00', '2027-01-25T12:00:00'),
        ('bt40@campus.example', 'Doctoral seminar', '2027-01-28T14:00:00', '2027-01-28T16:00:00'),
    ),
    failed=frozenset({'daic205@campus.example'}),
)

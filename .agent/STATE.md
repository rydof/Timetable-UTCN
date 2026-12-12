BASELINE: cad5d20
Branch: feat/exam-scheduler (branched from feat/plugins)
Commands: run=.venv/bin/python app.py | test=.venv/bin/pytest -q && cd frontend && npm test -- --run | build=cd frontend && npm run build
Map:
- plugins/installed/exam_scheduler/: room_catalog, validator, availability, solver, synthetic_data, plugin, README
- frontend/src/plugins/installed/exam_scheduler/: index, api, ExamSchedulerTab, ScheduleView, exam-scheduler.css
- tests/test_exam_scheduler_*.py & frontend/src/__tests__/exam-scheduler.test.jsx: Test suites
Done: Client v2 requirements complete (English UI, fixed exam days, 3h slots 08:00-20:00, 4-tier room capacity discovery, closed rooms, same-building proximal multi-room, spaced seating multiplier, professor building/hour rejections, pinning). pytest 194 passed; vitest 12 passed; vite build ok; zero baseline edits.
In progress: None
Todo: None
Blocked / questions: None
Decisions: English UI across plugin to match Timetable UTCN; 3h slots 08:00-20:00; 4-tier room capacity discovery
Hooks in protected files: (none on feat/exam-scheduler; feat/plugins hooks unchanged)

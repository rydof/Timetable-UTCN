BASELINE: cad5d20
Branch: feat/exam-scheduler (branched from feat/plugins)
Commands: run=.venv/bin/python app.py | test=.venv/bin/pytest -q && cd frontend && npm test -- --run | build=cd frontend && npm run build
Map:
- plugins/installed/exam_scheduler/: Exam Session Scheduler backend plugin (validator, availability, solver, synthetic_data, plugin, README)
- frontend/src/plugins/installed/exam_scheduler/: Exam Session Scheduler frontend plugin (index, api, ExamSchedulerTab, ScheduleView, css)
- tests/test_exam_scheduler_*.py: Backend tests (24 tests)
- frontend/src/__tests__/exam-scheduler.test.jsx: Frontend tests (4 tests)
Done: All 5 steps complete. pytest 196 passed; vitest exam-scheduler+plugins+admin-workspace 12 passed; vite build succeeded; zero baseline edits.
In progress: None
Todo: None
Blocked / questions: None
Decisions: None
Hooks in protected files: (none on feat/exam-scheduler; feat/plugins hooks unchanged)

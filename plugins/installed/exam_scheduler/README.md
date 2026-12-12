# Exam Session Scheduler (`exam_scheduler`)

Self-contained Timetable UTCN plugin for scheduling rooms and 3-hour time slots (`08:00–11:00`, `11:00–14:00`, `14:00–17:00`, `17:00–20:00`) for exams with pre-assigned dates.

## Local Run

```bash
# 1. Backend Flask
.venv/bin/python app.py

# 2. Frontend Vite
cd frontend && npm run dev
```

Open the app and select **Exam Session** in the top navigation bar. The plugin can be toggled at runtime under **Admin → Plugins**.

## Key Capabilities

- **Pre-assigned exam days & 3-hour slots**: Schedules rooms and 3-hour blocks starting at `08:00` on each exam's fixed `date`.
- **Automatic missing room capacity discovery**: Uses a 4-tier resolver (`explicit` → `utcn_catalog` → `timetable_history` from `playwright_captures/schedule_by_room.json` → `room_type_heuristic`) and can load real UTCN campus rooms via `GET /campus-rooms`.
- **Same-building proximal multi-room splits**: Exams with `allow_multi_room: true` can split across up to `max_rooms` in the **same building**, minimizing physical distance (wing, floor, room number).
- **Spaced seating (`capacity_multiplier`)**: Supports `2×` (free chair between students) or `3×` spacing.
- **Professor feedback & pinning**: Reject an assigned building or 3-hour slot (`rejections`) or `pin` an assignment so re-runs keep it fixed.

## API Endpoints (`/api/plugins/exam_scheduler`)

- `GET /scenarios` – returns the 3 built-in demo scenarios.
- `GET /scenarios/<id>/csv` – downloads scenario exams as CSV.
- `GET /campus-rooms` – returns enriched UTCN campus rooms with inferred capacities.
- `POST /validate` – validates JSON or CSV input and enriches missing room capacities.
- `GET /availability?from=YYYY-MM-DD&to=YYYY-MM-DD` – queries `/availability-data.json` in ≤7-day chunks (fail-closed on `503`).
- `POST /solve` – runs the exact Branch-and-Bound solver (`200` with schedule & diffs, `409` for invalid pins, `400` for invalid input).

# Exam Session Scheduler (`exam_scheduler`)

Self-contained Timetable UTCN plugin for scheduling rooms and 3-hour time slots (`08:00–11:00`, `11:00–14:00`, `14:00–17:00`, `17:00–20:00`) for exams with pre-assigned dates, using an exact pure-Python Branch-and-Bound solver (zero external solver dependencies).

## Local Run & Verification

```bash
# 1. Backend Flask
.venv/bin/python app.py

# 2. Frontend Vite (separate terminal)
cd frontend && npm run dev
```

Open `http://localhost:5173` and select **Exam Session** in the top navigation bar. The plugin can be enabled or disabled at runtime under **Admin → Plugins**.

### Running Tests

```bash
# Backend tests (all 196 tests)
.venv/bin/pytest -q

# Frontend tests & production build
cd frontend && npm test -- --run src/__tests__/exam-scheduler.test.jsx src/__tests__/plugins.test.jsx src/__tests__/admin-workspace.test.jsx
cd frontend && npm run build
```

## Key Capabilities & Solver Rules

1. **Pre-assigned exam days & 3-hour slots**: Every exam keeps its fixed `date` (`YYYY-MM-DD`). The solver assigns 3-hour blocks starting at `08:00` (`08:00–11:00`, `11:00–14:00`, `14:00–17:00`, `17:00–20:00`).
2. **Automatic missing room capacity discovery**: When a room's `capacity` is omitted or `null`, `room_catalog.py` resolves it through 4 tiers:
   - `explicit` → positive integer provided by user/config
   - `utcn_catalog` → curated capacities for known UTCN rooms/amphitheaters (`P03`, `D01`, `40`, `BT 501`–`702`, `Aula`, etc.)
   - `timetable_history` → inferred from `playwright_captures/schedule_by_room.json` activity types and group counts
   - `room_type_heuristic` → inferred from room naming conventions
3. **Full UTCN campus room catalog**: `GET /campus-rooms` loads all ~195 rooms across all UTCN buildings (`Baritiu`, `Observator`, `Dorobantilor`, `Daicoviciu`, `Muncii`, `21 Decembrie`, `UTCN HUB`, `Rectorat`, `Baia Mare`, `Observator AIRI`).
4. **Closed rooms**: Any room with `closed: true` is excluded from scheduling (and triggers `409 invalid_pins` if a pinned exam uses it).
5. **Same-building proximal multi-room splits**: Exams with `allow_multi_room: true` can split across up to `max_rooms` in the **exact same building**, minimizing physical distance (`wing` → `floor` → `room number`).
6. **Spaced seating (`capacity_multiplier`)**: Supports `1×` (normal), `2×` (free chair between students), or `3×` (double gap). Effective capacity per room is `floor(room.capacity / capacity_multiplier)`.
7. **Faculty ↔ Room access control**:
   - Exams may specify `faculty` (e.g. `AC`, `ETTI`, `IE`).
   - Rooms may specify `allowed_faculties: [...]` (`[]` means shared / all faculties allowed).
   - Coordinators can edit faculties, add custom rooms, and save rules persistently to SQLite (`plugin_states.settings`) via **Rooms & Faculty Access → Save Room & Faculty Rules**.
8. **Professor feedback (`rejections`)**: Coordinators can click **Reject Hour** or **Reject Building** on any scheduled exam card; re-running moves that exam elsewhere while keeping unaffected exams stable.
9. **Pinning (`pins`)**: Coordinators can click **Pin** / **Unpin** on any single-room or multi-room assignment. Pinned assignments are preserved across re-runs; if a pin becomes invalid (e.g. its room is closed), the API returns `409` (`invalid_pins`) and the UI offers **Unpin Invalid & Re-run**.

## Data Formats

### JSON Payload (`POST /validate` and `POST /solve`)

```json
{
  "exams": [
    {
      "id": "EX-01",
      "subject": "Algorithms and Data Structures",
      "date": "2026-06-15",
      "faculty": "AC",
      "groups": ["30211", "30212"],
      "professor": "Prof. Popescu",
      "students": 60,
      "duration_minutes": 180,
      "capacity_multiplier": 1,
      "allow_multi_room": false,
      "max_rooms": 1,
      "required_equipment": ["projector"]
    }
  ],
  "rooms": [
    {
      "id": "P03",
      "building": "Baritiu",
      "capacity": 80,
      "equipment": ["projector", "microphone"],
      "allowed_faculties": [],
      "closed": false
    }
  ],
  "calendar": {
    "day_start": "08:00",
    "day_end": "20:00",
    "slot_step_minutes": 180,
    "room_reservations": [],
    "professor_unavailability": [],
    "unverified_intervals": []
  },
  "pins": [],
  "rejections": [],
  "availability_mode": "simulated"
}
```

### CSV Format

Supports UTF-8 (with or without BOM), `,` or `;` delimiters, and both English and Romanian headers:
- **English**: `id,subject,date,faculty,groups,professor,students,duration_minutes,capacity_multiplier,allow_multi_room,max_rooms,required_equipment`
- **Romanian aliases**: `cod`, `disciplină`, `data`, `facultate`, `grupe`, `profesor`, `studenți`, `durată`, `multiplicator`, `multi_sala`, `numar_maxim_sali`, `dotări`
- Multi-value fields (`groups`, `required_equipment`) use `|` or `,` (quoted).

## REST API (`/api/plugins/exam_scheduler`)

- `GET /scenarios` – returns the 3 built-in demo scenarios.
- `GET /scenarios/<id>/csv` – downloads scenario exams as CSV.
- `GET /campus-rooms` – returns all enriched UTCN campus rooms merged with saved overrides.
- `GET /rooms-config` – returns persisted `{ faculties, room_overrides, campus_rooms }` from SQLite.
- `PUT /rooms-config` – persists `{ faculties, rooms }` (faculty list, room faculty rules, capacities, closed flags, custom rooms) to SQLite.
- `POST /validate` – validates JSON or CSV input and enriches missing room capacities.
- `GET /availability?from=YYYY-MM-DD&to=YYYY-MM-DD` – queries `/availability-data.json` in ≤7-day chunks (fail-closed on `503`).
- `POST /solve` – runs the exact Branch-and-Bound solver (`200` with schedule & diffs, `409` for invalid pins, `400` for invalid input).

## Demo Scenarios

1. **Standard Session (`standard_session`)**: 24 exams across 5 days in 3-hour blocks (`08:00–20:00`), including adjacent same-building multi-room splits and `2×` spaced seating.
2. **Auto-Inferred Capacities & Oversized (`missing_capacities`)**: Rooms with `capacity: null` are auto-enriched; `EX-24` (`95` students × `2×` spacing = `190` seats, single-room only) remains unscheduled with a concrete capacity explanation.
3. **Pin, Close Room & Professor Feedback (`reshuffle_workflow`)**: Generate the schedule, pin an exam, close another room or click **Reject Hour** / **Reject Building**, and click **Re-run Scheduler** to inspect minimal-disruption diffs.

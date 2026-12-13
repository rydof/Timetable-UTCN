# Exam sessions (plugin)

Secretaries import the exams sent by the heads of series (the professor has
already fixed each exam's **day**); the planner gives every exam a **3-hour
booking interval and a room** of the faculty, keeps what people fixed, explains
what it could not place, and reserves the rooms in a register shared by all
faculties so two faculties never get the same room at the same time.

## How it works

**On the real site.** The Timetable loads the plugin at start
(`register_plugins` at the end of `app.py`). The **Exams** tab
(`/?tab=exams`) is shown in the header to everyone, but every call to its API
(`/api/plugins/exam_scheduler`) needs the Timetable's admin login
(`check_admin_auth`) and every change its CSRF token; signed out, the tab only
shows *Sign in* (to `/admin`). Rooms are the Timetable's room calendars and
their occupancy is the imported timetable; while a full import is running, or
when the timetable cannot be read, *Run* refuses and nothing is changed. The
planner's data lives in the Timetable's database (`data/app.db`, tables
`exam_*`, created on first use).

**The demo.** `python -m plugins.exam_scheduler.demo` (see *Run the demo*) is
a separate small Flask server, not the Timetable: the same plugin and the
same built frontend, but with **no login** (every request counts as admin),
a simulated timetable built from the sample rooms, *Load demo files* to
import the sample series, and its own database under `data/`. The other tabs
are empty. With `--real` it plans on the Timetable's real room calendars
instead. Run it on your own machine only (it listens on `127.0.0.1` and
answers only to `localhost`).

**Changes to the Timetable itself.** Only the hooks: `plugins/__init__.py`
(the backend loader: each subpackage with a Flask `blueprint` is mounted under
`/api/plugins/<name>` and gets the host's services, never `app.py`),
`frontend/src/plugins/index.js` and `PluginBoundary.jsx` (each
`./<name>/plugin.jsx` becomes a tab; a crashing plugin cannot blank the page),
the registration block in `app.py`, the tabs and `?tab=` in `App.jsx`, the
`/api/plugins` dev proxy in `vite.config.js`, `COPY plugins/` in the
`Dockerfile`, and the `ortools` dependency (CP-SAT solver; it brings `numpy`,
`pandas`, `protobuf`, `absl-py` and `immutabledict` into `requirements.lock`).

**Known limitations, to settle before real use.**

- **Any admin can act for any faculty.** The faculty is the one picked in the
  tab, sent as the `X-Faculty` header. Checks such as "only your faculty may
  confirm or release its bookings" are made on the server against
  `current_faculty()`, but today they only follow that choice
  (`TODO(outlook-login)` in `__init__.py`).
- **Any admin can create or delete the shared university sessions**
  (`TODO(admin-only)` in `__init__.py`). Naming or renaming one is reserved
  to the platform administrator (`is_platform_admin`, today the same admin
  login); a secretary creates a session by its days only. Deleting is refused
  while any faculty has exams in the session.
- **Planned: Microsoft 365 login.** Secretaries will sign in with their
  Outlook account and the faculty will come from the account, not the
  selector. The code is ready for it: `current_faculty()` is the only place
  that decides the faculty, no route reads it from the request directly, and
  `exam_bookings.confirmed_by` (empty today) will hold who confirmed. The
  account → faculty mapping will be a new table
  (`exam_secretaries(email, faculty_code)`), not created yet.

## API

Base path `/api/plugins/exam_scheduler`; every route needs the admin login.
`GET /overview?from=&to=&only=&spec=&year=&series=&status=&q=` (JSON) and
`GET /overview.csv` (same arguments) list every faculty's exams for the All
exams screen; `only` is a faculty code, the dates are inclusive, `spec` is a
specialization and `year` a year (`-` = none given), `series` and `spec` ignore case and
accents, `q` needs every word somewhere in the exam; all are optional.
`POST /rooms/<id>/faculty {on}` adds a room to (or takes it out of) the
current faculty's list, one link only; `POST /rooms/faculty {room_ids, on}`
links multiple rooms in one batch (used by *Add all*). The booking intervals
are fixed (08–11, 11–14, 14–17, 17–20), with automatic sequential sub-intervals
(`sub_slot`, e.g. `08:00–09:30` and `09:30–11:00`) when the same professor packs
multiple short exams into one 3-hour room block. Session ranges support up to
62 days (`MAX_SESSION_DAYS`), and file uploads enforce a `100` files / `2 MB`
cap (`413`).

**Sessions are shared.** A session of the university ("Sesiunea de iarnă
2027": a name and its days, table `exam_periods`) is the same for every
faculty; each faculty plans its exams in its own part of it (`exam_sessions`,
one per faculty and session, made when the faculty first opens it). Exams,
fixes, runs and confirmations stay each faculty's own.
`GET /periods` lists the sessions (with the current faculty's part and the
faculties that have exams in each), `POST /periods {name, date_from,
date_to}` creates one (refused when another has exactly these days),
`POST /periods/<id>/rename {name}`, `POST /periods/<id>/delete` (only while
no faculty has exams in it), `POST /periods/<id>/open` gives the current
faculty's part. `POST /sessions {date_from, date_to}` opens the session with
exactly these days (made if none has them); `POST /sessions/<id>/rename`
renames the shared session, `POST /sessions/<id>/delete` removes only the
faculty's exams. Older databases are moved over on start: faculty sessions
with exactly the same days become one shared session, others stay apart.
Only the platform administrator may give a session a name or rename it
(403 for anyone else; `can_name_sessions` in `/config` tells the UI). Today
any signed-in secretary may still create or delete one (`TODO(admin-only)` in
`__init__.py`: the university administration, once there is Microsoft 365
login).

## Screens

Tabs: **Exams**, **Plan**, **All exams**, **Rooms** (the last tab used is
remembered, and opening **Exams** syncs `/?tab=exams` in the URL). The plugin
bundle is lazy-loaded (`plugin.jsx`) inside `PluginBoundary` (with *Try again*
recovery). Until a faculty is chosen only *Choose your faculty* (one button
per faculty, and *Add it* for a faculty not listed yet) and *All exams* are
shown. Every session screen starts with three
steps — *Upload the files → Run the planner → Confirm the rooms* — each with
where it stands; the next one is highlighted. Clicking a step opens its
screen, scrolls to what it leads to (the files box, *Run*, *Confirm*), rings
it briefly and moves the keyboard focus there. *Manage faculties*, under the
Faculty menu, opens the list of faculties: add one, or delete one without
sessions.

1. **Rooms** (set up once): only the rooms of the chosen faculty, with their
   capacity, *Block* and *Remove*. *+ Add
   rooms* lists every other room of the Timetable (search by room or building,
   or pick a building; *Add all* adds what the filter shows).
   Rooms come from the Timetable's room calendars (by e-mail). A room without a
   capacity is highlighted and never used. Capacity and blocking are shared by
   every faculty; blocking a room, or lowering its capacity, while some
   faculty has confirmed exams in it asks first. A room with the faculty's
   confirmed exams cannot be removed until they are retracted; one fixed on
   exams asks, then is unfixed there (a fixed interval stays).
2. **Exams**: the university's sessions (tagged In progress / Upcoming /
   Past), each with how far the faculty is ("AC: 13 exams, 12 confirmed") and
   who else plans in it ("Also planning: ETTI (10), IE (4)"); *Remove AC's
   exams* takes the faculty out (the session stays for the others). Sessions
   themselves are managed with **Manage sessions** in the page header, apart
   from the Faculty menu and available before a faculty is chosen: the list
   with *Rename* (for every faculty) and *Delete* (only while no faculty has
   exams in it), and *New session*, created once for everyone from a calendar
   range up to 62 days (click the first day, then the last, or the first day and *1/2/3
   weeks*, counted from it) and a name (suggested from the days, e.g.
   "Sesiunea de iarnă 2027"). *Rename* on an open session's title works too.
   Then the files: drag and drop (or
   choose) one file per series (UTF-8 with or without BOM, with automatic
   Windows-1250 fallback for Romanian diacritics); errors per file and row, before anything is
   saved; the files already imported are listed with their exam counts. Exam
   table grouped by day, with search (accents and case ignored) and filters
   *Need attention* (not scheduled / not planned yet), *Fixed by me*,
   *Confirmed*: fix the interval, the room or both (*Unfix* clears them);
   ★ favourite rooms per subject + professor, kept for later sessions. Any
   room of the faculty can be a favourite, even a blocked or too small one:
   the planner uses a favourite only while it can hold the exam. Each row
   shows its interval (or exact `sub_slot` when shared) and status (Confirmed /
   Draft, not reserved / Not scheduled with the
   reason / Not planned yet). A session can be deleted (its confirmed rooms
   are released).
   *+ Add an exam* adds one exam by hand (subject, professor, series, day,
   students; groups, specialization, year, section, duration, spacing and code
   optional), checked like a file row (`importer.manual_exam`; same duplicate
   and one-series-one-section rules). It is marked *Added by hand*
   (`source_file` `(added by hand)`), survives re-imports, and a file listing
   it later takes it over, keeping its id, pins and booking. *Delete* on any
   exam removes it with its pin, draft and booking (asked first; an exam from
   a file comes back if that file is uploaded again with it).
   Fixing an interval or room moves the draft at once when the place is free
   (`planner.place_now`, no run): what the fix leaves open comes from the
   current draft, else a free favourite or best-fit room/interval; checked like
   a run (size, length, Timetable, other faculties' bookings, the professor's
   bookings, clashes with the session's exams in their current places). When it
   clashes, the fix is saved, the draft stays and the reasons are shown: run
   the planner to rearrange.
3. **Plan**: Run, Confirm (reserve the rooms), Retract, Export CSV.
   The day grids keep their room names in view: the header row sticks under
   the page header while a long day scrolls past, and follows the grid when it
   scrolls sideways (room columns are at least 120 px wide).
   Confirm and Retract ask first, saying what will happen. A retracted exam
   stays in the plan as a draft in the place it had booked. *Fix* keeps an exam
   where it is on the next runs, only in your plan; *Confirm* books the room in
   the shared register, so no other faculty can take it, until *Retract*. The
   CSV export names rooms without the campus and building prefix ("Sala 40";
   the building has its own column) and outputs exact `sub_slot` intervals when
   shared. Summary (placed, confirmed, moved, in a
   favourite room, last run), a warning when exams were imported after the
   last run, "Not scheduled" with the concrete reason and *Show in the list*
   (jumps to the exam's row) or *Open Rooms* (for room problems, including
   `room_blocked`), day
   shortcuts, a legend, day grids (intervals × rooms, stacking shared-slot
   `ExamCard`s chronologically with `sub_slot` badges), "moved" marks against
   the previous run, "Fix here" on any planned exam, and *Unfix* on partially
   pinned cards.
4. **All exams** (read only, no faculty needed): every faculty's exams grouped
   by **faculty**, then **series** (natural order: CTI2 before CTI10; exams
   without a series last), then by day, interval (`sub_slot`-ordered when shared)
   and subject. Filters: period
   (from today on, all dates, or one of the university's sessions, which
   shows every faculty's exams in it; with a session open, the screen starts
   on it), faculty, specialization, year, series (listed under their faculty;
   switching faculty resets any mismatched series filter;
   each menu offers only what the menus before it leave), search (subject,
   professor, series, group, specialization, room) and status chips with
   counts. Drafts of other faculties read "Draft, not
   reserved" so nobody mistakes them for bookings. Faculties can be collapsed;
   *Open … sessions* switches to that faculty. Export CSV (exactly the exams shown;
   printing the page gives one block per series).

Room names in reasons are short: "Aula A1 (DAIC)" rather than
"UTCN - DAIC - Aula A1".

## Rules and where they live

| Rule | Code |
|---|---|
| Different professors never share a room and interval; the **same professor** may pack multiple short exams (same or different subjects, disjoint groups) sequentially in one room and 3-hour interval whenever $\sum \text{durata} \le 180\text{ min}$ (receiving `HH:MM–HH:MM` sub-intervals). At most one exam per group and interval (empty `grupe` = whole series, clashing with every exam of that series; split halves do not clash) | `solver._solve_day`, `planner.exam_units`, `model.sub_slots_for` |
| Across *different* rooms in the same interval, a professor may only run parallel exams of the same *subject* (a series split by groups) | `solver._solve_day` |
| Room capacity ≥ students × (spacing + 1); spacing = empty seats between students (0, 1 or 2) | `solver.room_problems` |
| Duration ≤ 180 min and fits the interval | `importer.parse_file`, `solver.room_problems` |
| Room in the faculty's list, with a capacity | `planner.build_problem`, `solver.room_problems` |
| Room free: no Timetable booking, occupancy verified (fresh import covering the day), no confirmed booking of another faculty; the professor has no exam at another faculty then | `availability.blocked_slots`, `planner.build_problem` |
| Pins (interval, room or both, including same-slot clashes and shared-room 180-min bounds) and confirmed bookings are kept exactly; an infeasible subset is isolated and stops the run with "Unfix" / "Retract" (confirmed exams cannot be re-pinned, `409`) | `solver.validate_pins`, `__init__.py` |

Objective, strictly in order: most exams scheduled → most exams in a favourite
room (so a favourite ticked after a run moves the exam there) → fewest moves
against the previous run → the parts of a split series (same subject,
professor and day, different groups) one after the other in one room: short
parts in one interval, parts of a whole interval each in consecutive
intervals → each exam at its series' hour: a series rotates through the
intervals across its exams in day order (08:00 → 11:00 → 14:00 → 17:00 →
08:00 → 11:00 → 14:00, then again), so the evening comes up half as often as
a daytime hour and no series always starts at 08:00; each series starts the
cycle at its own point (from its name, so every run agrees, and planning
first gives a faculty no claim on the mornings); the nearer an interval to
that hour the better, the evening one step further → fewest 3-hour room
blocks opened → own rooms before rooms other faculties also list (so whoever
plans first leaves the shared halls free) → fewest wasted seats.
Solved per day with OR-Tools CP-SAT (5 s limit per day).

**Confirmed = locked (`SCHEMA_VERSION` 3 and later).** After Confirm, an exam stays in
its interval and room on every run until its booking is retracted. Confirm runs
in one `BEGIN IMMEDIATE` transaction after re-verifying live Timetable
occupancy (fail-closed `503` if occupancy cannot be verified), blocks any room
taken by another faculty or different professor, blocks cross-faculty professor
double-booking in the same interval, and permits same-session, same-professor
sequential sharing up to 180 minutes (indexed by `(room_id, date, slot)` and
`(professor_norm, date, slot)`).

## Exam file (CSV `;` or `,`, UTF-8 with or without BOM; or JSON list)

A file holds one series. On top, a small zone with what holds for the whole
series, written once (one `name;value` line each, all optional); then a
blank line and the exams, one per row. Four columns are enough:
`disciplina;profesor;data;studenti`; the others may be left out, or left
empty on a row that needs nothing special.

```
serie;CTI2-A
specializare;CTI
an;2

disciplina;profesor;data;studenti;grupe;durata;spatiere
Algoritmi;A. Popescu;25.01.2027;78;;;
Programare orientata pe obiecte;M. Ionescu;26.01.2027;52;30221, 30222;120;1
```

A `serie`, `specializare`, `an` or `sectie` column in the table, where filled in, wins
for its row. Anything else above the table is an error naming the line.
JSON: `{"serie": "CTI2-A", "exams": [...]}`. The template
(`GET /template.csv`), the example files in `demo_files/` and the "What goes
in the file?" guide on the Exams screen all show this layout.

| Column | Required | Notes |
|---|---|---|
| `disciplina` | yes | |
| `profesor` | yes | the same spelling in every file (used across faculties) |
| `data` | yes | `DD.MM.YYYY` or `YYYY-MM-DD`, inside the session |
| `studenti` | yes | whole number > 0 |
| `grupe` | no | **empty = the whole series** (the usual case). Fill it only when the series is split: the groups that sit this half (`30221, 30222`); `;` and `\|` are accepted too |
| `serie` | no | in the zone above the table; default `specializare` + `an`, else the file name |
| `specializare`, `an` | no | in the zone above the table; shown on All exams |
| `sectie` | no | in the zone above the table, only at a faculty with a Romanian and an English line: `romana`/`RO` or `engleza`/`EN`. Each line has its own series (one series name cannot be in both); without `serie` the default name ends with the section (`CTI 2 EN`). Shown next to the series, filtered by on All exams, and exported as `sectie` |
| `durata` | no | minutes, default 180, at most 180 |
| `spatiere` | no | empty seats between students: 0 (side by side, default), 1 or 2. Seats needed = students × (spatiere + 1) |
| `cod` | no | stable id; without it the key is subject + professor + groups (or series, for a whole-series exam); changing them then makes it a new exam |

English headers are accepted too. The importer detects `;` vs `,` from the
header row, rejects rows with extra unquoted columns, and decodes UTF-8
(with or without BOM) with a Windows-1250 fallback. A file with any error is not
imported. The same code (or subject + professor + groups/series) in two files
is an error. Two exams of one series on the same day are allowed (rare, but
it happens); the planner puts them in different intervals. **Re-import** a corrected file: exams with the same key keep their
pins; new ones are added; missing ones are removed (if pinned or confirmed,
the secretary confirms first, and their bookings are released) and pruned from
`last_run`. Surviving bookings sync subject/professor changes; if an updated
exam's **day** changes, or it outgrows its confirmed room's capacity, overflows
a shared 180-minute slot, or switches to an already-booked professor, the
secretary confirms first and the invalidated booking is released (run again,
then confirm, to book the new slot).

## Run the demo (any OS)

```bash
pip install -r requirements.lock
cd frontend && npm ci && npm run build && cd ..
python -m plugins.exam_scheduler.demo                   # http://127.0.0.1:5050/?tab=exams
python -m plugins.exam_scheduler.demo --set scenarios   # the four scenarios only
python -m plugins.exam_scheduler.demo --fresh           # start over from the sample data
python -m plugins.exam_scheduler.demo --real            # the real UTCN room calendars (Linux)
python -m plugins.exam_scheduler.demo --real --import   # ... imported again from Outlook
```

Two sample sets, each with its own database kept between restarts (rooms,
faculties, favourites, sessions); Session → "Load demo files" imports a
faculty's files:

- **full** (default, `data/exam-demo-full.db`): every series of AC (Calculatoare
  and CTI, Romanian and English), IE (all four years and eight
  specialisations, from the real winter-session schedule) and Architecture
  (years 1–5): 44 series, about 250 exams, 19 real rooms, a few Timetable
  bookings and one room whose timetable failed to import.
  `demo_files/full/README.md` says what to look for and where the planner
  falls short.
- **scenarios** (`data/exam-demo-scenarios.db`): 24 exams, 12 groups, 8 rooms,
  5 exam days a series, built for the four demonstration scenarios of
  `demo_files/README.md`: a 75 and a 60 in the same interval; an exam that
  fits no room; closing a room; a series split in two short parts and one in
  two long ones.

**`--real`** (`data/exam-demo-real.db`) replaces the simulated timetable with
the Timetable's own: every room of `config/Rooms_PUBLISHER_HTML-ICS(in).csv`,
and its occupancy read by `app.py` exactly as on the site. The first run (and
every `--import`) runs the Timetable's setup: the CSV into `data/app.db`, then
a full import of every calendar from Outlook into `playwright_captures/` (a few
minutes, in the background; log in `playwright_captures/extract_stdout.txt`;
*Run* refuses until it ends). The 11 rooms of the **full** set that have a real
calendar (`samples.REAL_ROOMS`) start with its capacities and faculties; the
others have none until set on the Rooms screen, so the planner does not use
them. Architecture's sample rooms have no real calendar, so FAU exams stay
unplaced until FAU is given rooms. The Schedule and Live tabs show the real
timetable. Linux only, like the Timetable (file locks).

## Files

`model.py` slots, names, problem · `importer.py` CSV/JSON · `store.py` SQLite
tables and the shared register · `availability.py` Timetable occupancy ·
`solver.py` CP-SAT model · `explain.py` reasons · `planner.py` one run ·
`store.overview` all exams by faculty and series ·
`__init__.py` routes (`current_faculty()` is the single place that decides the
faculty; Microsoft 365 login will replace the selector, see *How it works*) · `samples.py`,
`demo_files/` (example files, one per series), `demo.py` demo. Frontend (`frontend/src/plugins/exams/`):
`ExamsApp` tabs and faculty, `plugin.jsx` lazy loader, `examApi.js` (CSRF
deduplication & 1× retry), `useModal.js` (`inert` background, focus restore,
press+release backdrop dismiss), `PeriodPicker.jsx`, `FavoritesPicker.jsx`,
`FacultiesDialog.jsx`, `SessionsDialog.jsx`, `SessionBar` steps, `SessionView`,
`ResultView` (Plan), `OverviewView` (All exams), `RoomsView`, `examLib` pure
helpers. Tests: `tests/test_exam_scheduler.py`, `tests/test_plugins.py`,
`frontend/src/__tests__/plugins.test.jsx`,
`frontend/src/__tests__/period-picker.test.jsx`.

## Questions and files

Every question before an action (reserve, release, delete, block, remove,
add many rooms) is the planner's own dialog (`ConfirmDialog.jsx`, `ask()`),
not the browser's popup: a title, what will happen, the exams concerned if
any, and buttons named after the action; for what cannot be undone the
button is red and the focus starts on *Cancel*. Esc or a click outside
cancels.

Every CSV file (session export, all exams, template) is written for Excel on
a Romanian Windows: `;` between columns, UTF-8 with a BOM (diacritics stay
intact), groups as "30221, 30222" (never read as a decimal number), and a
`'` before any text starting with `=`, `+`, `-` or `@` so Excel never runs
it as a formula. The importer reads both `;` and `,` files.


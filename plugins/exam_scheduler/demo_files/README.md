# Demo exam files

Example files as a head of series sends them, one file per series, for a
three-week session from 25 January to 14 February 2027. As in a real session,
each series sits one exam a day at most (the import refuses a second one),
about every four or five days; the five exam days are 25 and 29 January and 3, 8 and 12 February. The demo
(`python -m plugins.exam_scheduler.demo`) offers each faculty its files with
*Load demo files*; any of them can also be uploaded by hand on the Exams screen.

| File | Faculty | Series | Exams |
|---|---|---|---|
| `ac-cti-an2-seria-a.csv` | AC | CTI year 2, series A, groups 30221–30224 | 5 |
| `ie-an2-inginerie-electrica.csv` | IE | Electrical Engineering year 2, groups 1121–1125 | 5 |
| `ie-an2-ise.csv` | IE | Power Systems Engineering (ISE) year 2, group 1521 | 5 |
| `arh-an1.csv` | AU | Architecture year 1 (no groups: the year sits together), from 29 January | 4 |
| `arh-an2.csv` | AU | Architecture year 2 | 5 |

## What is real and what is made up

Real, from the faculties' own published pages:
- **AC:** subjects, lecturers and group codes from the AC timetable for semester 1 of 2026/2027 (CTI year 2).
- **IE:** subjects, lecturers and group codes from the IE winter 2026 exam schedule (year 2).
- **Architecture:** subjects and course lecturers from the FAU course sheets for 2026/2027 (years 1 and 2).
- **Rooms:** the room names, such as Sala 40, D21, P03, H21, BT 3.02, the Instalatii aula and amphitheatres A2 and A3.

Made up so that the scenarios below hold:
- **Numbers:** the student counts and room capacities, neither of which is published.
- **Dates:** the real exams spread over three weeks of 2026; the demo keeps the subjects in a similar order across its five exam days.
- **Spacing:** the one free seat between students for the IE measurements exam.
- **Shared rooms:** which rooms each faculty lists.
- **Bookings:** the timetable bookings.

R. Munteanu teaches measurements at both AC and IE and is written the same way in both faculties' files, so the planner sees one person.

## Scenarios

1. **Test set: 24 exams, 12 groups, 8 rooms, 5 exam days.**
   - Load the files for AC, IE and AU, one faculty at a time; together they make 24 exams.
   - The 12 groups are the 10 group codes plus the two architecture years, each of which sits as one group.
2. **Full session.** Switch to AU and run.
   - All 9 exams are placed.
   - On Wednesday 3 February the two amphitheatres host studio reviews from 11:00. That leaves Geometrie descriptiva (75 students, year 1) and Mecanica structurilor (60 students, year 2) only the 08:00–11:00 interval.
   - With rooms of 60 and 80 seats, the 75 gets A3 (80) and the 60 gets A2 (60).
3. **An exam does not fit.** Switch to IE and run.
   - *Masurari electrice si electronice* for groups 1121–1125 needs 140 seats: 70 students with a free seat between them.
   - The largest IE room (the Instalatii aula) has 120 seats, so the exam stays unscheduled with that reason shown.
   - It is the only such exam in the whole set. The real exam was split over three rooms.
4. **A room closes.** Stay on IE, after the run above.
   - On Monday 25 January, *Teoria campului electromagnetic* (IE2) is in P03 and *Metode numerice* (ISE2) is in BT 3.02.
   - Fix *Teoria campului electromagnetic* to its interval and room.
   - On the Rooms screen, block BT 3.02.
   - Run again. *Metode numerice* moves (to H21), and the fixed exam stays in P03 at 08:00.

Also visible:
- AC plans into its own Sala 40 and leaves the shared P03 and aula to IE.
- On 8 February R. Munteanu is planned at both AC and IE at 08:00. Whichever faculty confirms second gets that clash back as a conflict.

The format: "What goes in the file?" on the Exams screen, or `../README.md`
(Exam file). The tests use their own synthetic files (`tests/exam_fixtures`).

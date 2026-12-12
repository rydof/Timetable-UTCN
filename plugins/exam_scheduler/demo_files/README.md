# Demo exam files: the four scenarios

These are the files of the `scenarios` set
(`python -m plugins.exam_scheduler.demo --set scenarios`). The demo's default
set, with every series of AC, IE and Architecture, is in [full/](full/README.md).

Example files as a head of series sends them, one file per series, for a
three-week session from 25 January to 14 February 2027. As in a real session,
each series sits one exam a day at most, about every four to six days, and
the series of one faculty sit on different days (CTI2-A from 25 January,
CTI2-E from 26 January). Only the two architecture years share one day, 3
February, for scenario 2. The planner gives each series its hours in turn
(08:00, 11:00, 14:00, 17:00, 08:00, 11:00, 14:00, ...), so exams do not all
start at 08:00 and the evening comes up now and then. The demo offers each
faculty its files with
*Load demo files*; any of them can also be uploaded by hand on the Exams screen.

| File | Faculty | Series | Exams |
|---|---|---|---|
| `ac-cti-an2-seria-a.csv` | AC | CTI year 2, Romanian line, series A (groups 30221–30224) | 5 |
| `ac-cti-an2-english.csv` | AC | Computer Science year 2, English line, series CTI2-E (groups 30421–30425) | 5 |
| `ie-an2-inginerie-electrica.csv` | IE | Electrical Engineering year 2 (groups 1121–1125) | 5 |
| `arh-an1.csv` | FAU | Architecture year 1 (the year sits together), from 29 January | 4 |
| `arh-an2.csv` | FAU | Architecture year 2 | 5 |

The AC files say `sectie;romana` and `sectie;engleza`: AC runs both lines,
each with its own series. IE and Architecture have one line and leave it out.

Normally the whole series sits an exam at once, so `grupe` is empty. Two
exams are split by groups, as professors do when there are many students and
they want free seats between them:
- **Two shorter parts:** AC *Baze de date* runs two 90-minute parts (30221–30222, then 30223–30224) with a free seat between students. They are planned in one room, one after the other in a single interval (for example 08:00–09:30 and 09:30–11:00).
- **Two longer parts:** IE *Electronica* runs two 3-hour parts (1121–1123 and 1124–1125). They are planned in one room in consecutive intervals (for example 08:00–11:00 and 11:00–14:00), so the professor stays in one place.

The set has 24 exams in 26 rows, because the two split exams take two rows each.

## What is real and what is made up

Real, from the faculties' own published pages:
- **AC:** subjects, lecturers and group codes from the AC timetable for semester 1 of 2026/2027 (CTI year 2, Romanian and English lines).
- **IE:** subjects, lecturers and group codes from the IE winter 2026 exam schedule (year 2).
- **Architecture:** subjects and course lecturers from the FAU course sheets for 2026/2027 (years 1 and 2).
- **Rooms:** the room names, such as Sala 40, D21, P03, H21, BT 3.02, the Instalatii aula and amphitheatres A2 and A3.

Made up so that the scenarios below hold:
- **Numbers:** the student counts and room capacities, neither of which is published.
- **Dates:** the real exams spread over three weeks of 2026; the demo keeps the subjects in a similar order, five exam days a series.
- **Spacing and splits:** the free seats between students, and which exams are split.
- **Shared rooms:** which rooms each faculty lists.
- **Bookings:** the timetable bookings.

## Scenarios

1. **Test set: 24 exams, 12 groups, 8 rooms, 5 exam days a series.**
   - Load the files for AC, IE and FAU, one faculty at a time; together they make 24 exams.
   - A series counts as the groups it lists where it splits, otherwise as one group. That gives 4 (CTI2-A) + 5 (IE2) + 1 (CTI2-E) + 1 + 1 (the two architecture years) = 12.
2. **Full session.** Switch to FAU and run.
   - All 9 exams are placed.
   - On Wednesday 3 February the two amphitheatres host studio reviews from 11:00. That leaves Geometrie descriptiva (75 students, year 1) and Mecanica structurilor (60 students, year 2) only the 08:00–11:00 interval.
   - With rooms of 60 and 80 seats, the 75 gets A3 (80) and the 60 gets A2 (60).
3. **An exam does not fit.** Switch to IE and run.
   - *Masurari electrice si electronice* for groups 1121–1125 needs 140 seats: 70 students with a free seat between them.
   - The largest IE room (the Instalatii aula) has 120 seats, so the exam stays unscheduled with that reason shown.
   - It is the only such exam in the whole set. Splitting it, like *Electronica*, would let it be placed; the real exam was split over three rooms.
4. **A room closes.** Switch to AC and run.
   - *Algoritmi fundamentali* (CTI2-A, Monday 25 January) is in Sala 40, and *Fundamental algorithms* (CTI2-E, Tuesday 26 January) is in D21.
   - Fix *Algoritmi fundamentali* to its interval and room.
   - On the Rooms screen, block D21.
   - Run again. *Fundamental algorithms* moves, and the fixed exam stays in Sala 40 at the same hour.

Also visible: AC plans into its own Sala 40 and D21 and leaves the shared P03
and aula to IE. On All exams, the Section menu narrows to one line.

The format: "What goes in the file?" on the Exams screen, or `../README.md`
(Exam file). The tests use their own synthetic files (`tests/exam_fixtures`).

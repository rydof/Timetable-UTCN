# Full demo set: every series of AC, IE and Architecture

The demo's default set (`python -m plugins.exam_scheduler.demo`). It holds
one file per series, as each head of series would send it, for a three-week
session from 25 January to 14 February 2027. On the Exams screen, *Load demo
files* imports a faculty's files into a session; then *Run*. The aim is to
watch the planner on a whole session and see where it falls short, so the
files keep the irregular parts of real schedules.

| Faculty | Series | Exams | Source |
|---|---|---|---|
| AC: Calculatoare and CTI | 14: years 1–3 Romanian A and B, English EA and EB; year 4 C4, TI4 and CTI4-E | 112 | 2026/2027 timetable (subjects and lecturers of each series) |
| IE | 25: years 1–4, eight specialisations | 115 | 2026 winter-session exam schedule (dates, groups, lecturers) |
| FAU: Architecture | 5: ARH1–ARH5 | 24 | 2026/2027 timetable |

19 rooms: AC 40, D01, D21, 356, 26B; P03 and the Instalatii aula, shared by
AC and IE (D21 too); IE P02, D22, H21, 318, D04 and BT 3.02, 3.03, 3.05; FAU
A3, A2, 109 and RD Mezanin.

## What is real and what is made up

- **Real:** subjects, lecturers, group codes and series boundaries (AC: where
  the lecturers change in the timetable), room names.
- **IE dates:** the real 2026 dates, moved 364 days so each exam keeps its
  weekday. When groups of one series sat at different times (year 1 Analiza
  matematica, year 2 Electronica in 40-minute turns), each sitting is a row
  of its own, with the time to the next sitting as its length. Anatomie si
  fiziologie was held before the session; it is moved to 25 January.
- **AC and FAU dates:** not published. Each series gets its exams spread
  evenly over the session (every 2–4 days, by how many it has), and the
  series of one year sit on different days. A year-4 series sits its
  electives on one day.
- **Made up:** student numbers (22–30 per group), capacities, the Timetable
  bookings, which exam asks for a free seat between students, and some FAU
  lecturers (the timetable gives no name for Istoria arhitecturii -
  Antichitatea and sec. al XIX-lea, Teoria arhitecturii - Introducere, or
  Sinteze de proiectare 1).
- **Not included:** the AC timetable covers Calculatoare and CTI only (no
  Automatica); FAU has years 1–5 of Arhitectura only; the real exam hours
  and rooms are not used, since the planner chooses them.

## What to look for

- **Hours:** each series takes its hours in turn (08:00, 11:00, 14:00, 17:00,
  08:00, 11:00, 14:00, ...), so a faculty's exams spread over the day and
  about one in nine is in the evening.
- **Common exams:** IE year 3 sits Echipamente electrice for seven
  specialisations at once on 12 February, in seven rooms, as the real
  schedule does. The same goes for year 1's Analiza matematica, Bazele
  electrotehnicii and Programarea calculatoarelor.
- **Split exams:** eleven AC series ask for a free seat between students on
  one exam. Five sit it whole; six are too many for one room that way and sit
  it in two parts, packed into one interval (years 1–2, 90 minutes each) or
  in two intervals one after the other in the same room (3 hours each).
- **Room bookings:** the Instalatii aula, the only room for 150, holds a
  conference until 14:00 on 1 February, so IE1's Bazele electrotehnicii (151
  students) goes to 14:00. A3 has studio reviews from 11:00 on 3 and 10
  February, P03 diploma presentations all day on 10 February, D01 a resit
  from 14:00 on 28 January.
- **A room that cannot be used:** BT 3.05's timetable failed to import, so it
  is never offered.
- **One exam left unscheduled on purpose:** ARH1's Geometrie descriptiva asks
  for a free seat between 90 students: 180 seats, more than any amphitheatre.
  The planner says why; the fix is to split it in the file.

## Where the planner falls short

- **Turns shorter than an interval:** IE2's Electronica runs five 40-minute
  turns (3 h 20 min). Four fit into one 3-hour interval; the fifth takes a
  whole interval of its own, because a room is booked in 3-hour blocks.
- **Hours the professor asked for:** the file has no hour column, so year 1's
  Analiza matematica turns (08:00, 10:00 and 14:00 in reality) come out at the
  planner's own hours.
- **Electives:** a year-4 elective is taken by part of the series, but the
  planner does not know who; it treats each as the whole series, so the three
  electives of a day sit one after another.
- **Several rooms for one exam:** the real schedule seats a big series in two
  or three rooms at once ("D.22, P.02, H.21"). The planner gives an exam one
  room, so a series larger than every room must be split in the file.

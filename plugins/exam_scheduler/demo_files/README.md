# Demo exam files

Example files as a head of series sends them, one file per series. The demo
(`python -m plugins.exam_scheduler.demo`) offers them with *Load demo files*;
any of them can also be uploaded by hand on the Exams screen, in a session
from 25 to 29 January 2027.

| File | Faculty | What it shows |
|---|---|---|
| `ac-cti2-a.csv` | AC | the series zone on top (`serie`, `specializare`, `an`), a series split in two 90-minute halves (`grupe`, `durata`) that pack sequentially into one room (`08:00–09:30` and `09:30–11:00`), a shorter exam (`durata`), empty seats between students (`spatiere`) |
| `ac-cti2-b.csv` | AC | the smallest complete file: the zone and the four needed columns |
| `ac-is3.csv` | AC | no `serie`: the series is `specializare` + `an` ("IS 3") |
| `ie-an1.csv` | IE | no zone at all: the file name is the series ("ie-an1") |

The format: "What goes in the file?" on the Exams screen, or `../README.md`
(Exam file).

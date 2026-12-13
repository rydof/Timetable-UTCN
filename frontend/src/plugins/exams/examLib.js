// Pure helpers for the exam planner (no React, no fetch).

export function formatDay(iso) {
  const [y, m, d] = iso.split('-').map(Number)
  const date = new Date(y, m - 1, d)
  const part = (options) => date.toLocaleDateString('en-GB', options)
  return `${part({ weekday: 'short' })} ${d} ${part({ month: 'short' })}`
}

export const slotText = (slot) => (slot || '').replace('-', '–')

export async function readFile(file) {
  if (typeof file?.arrayBuffer === 'function') {
    const buf = await file.arrayBuffer()
    try {
      return new TextDecoder('utf-8', { fatal: true }).decode(buf)
    } catch (e) {
      return new TextDecoder('windows-1250').decode(buf)
    }
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(reader.error)
    reader.readAsText(file)
  })
}

// The exam's place: its confirmed booking, else the draft assignment.
export function placeOf(exam) {
  return exam.confirmed || exam.assignment || null
}

// Days of the session with their exams, for the result grid.
export function examsByDay(exams) {
  const days = new Map()
  for (const exam of exams) {
    if (!days.has(exam.date)) days.set(exam.date, [])
    days.get(exam.date).push(exam)
  }
  return [...days.entries()].sort(([a], [b]) => a.localeCompare(b))
}

export function changeText(change, roomName) {
  if (!change) return ''
  const kinds = change.kinds || []
  if (kinds.includes('new')) return 'New since the last run'
  const was = change.from
    ? `${slotText(change.from.slot)} · ${roomName(change.from.room_id)}`
    : ''
  if (kinds.includes('unscheduled')) return `Was ${was}`
  const what =
    kinds.length === 2 ? 'Moved' : kinds.includes('time') ? 'Time changed' : 'Room changed'
  return `${what} · was ${was}`
}

// Who sits the exam: the listed groups, else the whole series.
export function groupsText(exam) {
  if (exam.groups && exam.groups.length) return exam.groups.join(', ')
  return exam.series ? `Whole series ${exam.series}` : 'Whole series'
}

// Seats an exam needs: "spacing" is the number of empty seats between students.
export const seatsOf = (exam) => exam.students * ((exam.spacing || 0) + 1)

export function spacingText(exam) {
  if (!exam.spacing) return ''
  return exam.spacing === 1 ? '1 free seat between' : `${exam.spacing} free seats between`
}

// Every room an exam could be fixed in or favour, always in the same order:
// usable ones first, then the others with the reason they cannot be used
// (they stay listed so nothing disappears when a room is blocked or unticked).
export function roomChoices(rooms, exam, extraIds = []) {
  const seats = seatsOf(exam)
  const reasonOf = (r) =>
    r.blocked ? 'blocked' : r.capacity == null ? 'no capacity' : r.capacity < seats ? 'too small' : ''
  // A room that left the faculty's list is still named on screen, never offered.
  const choices = rooms.filter((r) => r.in_list !== false).map((r) => ({
    id: r.id,
    name: r.label || r.name,
    capacity: r.capacity,
    reason: reasonOf(r),
  }))
  for (const id of extraIds) {
    if (id && !choices.some((c) => c.id === id)) {
      const room = rooms.find((r) => r.id === id)
      choices.push({
        id,
        name: room ? room.label || room.name : `Room ${id}`,
        capacity: room ? room.capacity : null,
        reason: "not in the faculty's list",
        foreign: true
      })
    }
  }
  const usable = choices.filter((c) => !c.reason)
  const other = choices.filter((c) => c.reason)
  return [...usable, ...other]
}

// Who confirmed this room at this day and interval (another faculty or
// another session), or null. Such a room cannot be fixed there.
export function takenBy(taken, date, slot, roomId) {
  const hit = (taken || []).find((t) => t.date === date && t.slot === slot && t.room_id === roomId)
  return hit ? hit.faculty_code : null
}

// The room is confirmed by others in every interval of the day.
export function takenAllDay(taken, date, slots, roomId) {
  return slots.length > 0 && slots.every((s) => takenBy(taken, date, s, roomId))
}

export function choiceText(choice) {
  const seats = choice.capacity != null ? ` (${choice.capacity})` : ''
  return choice.reason ? `${choice.name}${seats} · ${choice.reason}` : `${choice.name}${seats}`
}

// ── Shared helpers for the newer screens ─────────────────────────────────

export const periodText = (from, to) =>
  `${formatDay(from)} – ${formatDay(to)} ${to.slice(0, 4)}`

export const plural = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`

// A session's title: the name the secretary gave it, or its period.
export const sessionTitle = (session) => session.name || periodText(session.date_from, session.date_to)

// A name to start from when creating a session: "Sesiunea de iarnă 2027".
export function suggestSessionName(from, to) {
  if (!from) return ''
  const month = Number(from.slice(5, 7))
  const kind =
    month === 12 || month <= 2
      ? 'Sesiunea de iarnă'
      : month >= 5 && month <= 7
        ? 'Sesiunea de vară'
        : month === 8 || month === 9
          ? 'Sesiunea de restanțe'
          : 'Sesiunea'
  return `${kind} ${(to || from).slice(0, 4)}`
}

// Today as YYYY-MM-DD in local time.
export function todayIso(now = new Date()) {
  const pad = (n) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

// Where a session stands in time: past, current or upcoming.
export function sessionPhase(session, today = todayIso()) {
  if (session.date_to < today) return 'past'
  if (session.date_from > today) return 'upcoming'
  return 'current'
}

// "5 min ago", "yesterday", or the date: when the planner last ran.
export function agoText(iso, now = Date.now()) {
  const then = Date.parse(iso)
  if (Number.isNaN(then)) return ''
  const minutes = Math.round((now - then) / 60000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return plural(hours, 'hour') + ' ago'
  const days = Math.round(hours / 24)
  return days === 1 ? 'yesterday' : `${days} days ago`
}

// Where the exam stands, from the secretary's point of view.
export function examStatus(exam, run) {
  if (exam.confirmed) return 'confirmed'
  if (exam.assignment) return 'planned'
  if (run?.status === 'ok' && (run.unscheduled || []).some((u) => u.exam_id === exam.id)) return 'unscheduled'
  return 'not_planned'
}

export const STATUS_LABEL = {
  confirmed: 'Confirmed',
  planned: 'Draft, not reserved',
  unscheduled: 'Not scheduled',
  not_planned: 'Not planned yet'
}

// Shorter labels for the filter chips.
export const STATUS_SHORT = { ...STATUS_LABEL, planned: 'Draft' }

export const STATUS_HELP = {
  confirmed: 'The room is reserved for this faculty in the shared register.',
  planned: 'Proposed by the planner; the room is not reserved until it is confirmed.',
  unscheduled: 'The planner could not find a room and interval for it.',
  not_planned: 'Imported after the last run: run the planner to place it.'
}

// The three steps of a session and which one comes next.
export function sessionSteps(detail) {
  const exams = detail?.exams || []
  const run = detail?.last_run
  const statuses = exams.map((e) => examStatus(e, run))
  const count = (s) => statuses.filter((x) => x === s).length
  const imported = exams.length > 0
  // Planned once the last run covers every exam and placed at least one of them.
  const planned =
    imported && run?.status === 'ok' && count('not_planned') === 0 && count('planned') + count('confirmed') > 0
  const confirmed = planned && count('planned') === 0 && count('confirmed') > 0
  const next = !imported ? 'import' : !planned ? 'run' : !confirmed ? 'confirm' : 'done'
  return {
    next,
    imported,
    planned,
    confirmed,
    counts: {
      exams: exams.length,
      confirmed: count('confirmed'),
      planned: count('planned'),
      unscheduled: count('unscheduled'),
      not_planned: count('not_planned')
    }
  }
}

// Case- and accent-insensitive text search.
export function normText(text) {
  return String(text || '')
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
}

export function matches(query, ...fields) {
  const words = normText(query).split(/\s+/).filter(Boolean)
  if (!words.length) return true
  const hay = normText(fields.flat().join(' '))
  return words.every((w) => hay.includes(w))
}

// "Exam files" already imported: file name -> exam count, in name order.
// source_file of an exam added by hand (plugins/exam_scheduler/importer.py).
export const MANUAL_FILE = '(added by hand)'

export function importedFiles(exams) {
  const files = new Map()
  for (const exam of exams || []) {
    if (exam.source_file !== MANUAL_FILE) files.set(exam.source_file, (files.get(exam.source_file) || 0) + 1)
  }
  return [...files.entries()].sort(([a], [b]) => a.localeCompare(b))
}

const natural = (a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' })

// The overview: faculty -> series -> exams (by day, then interval, then subject).
export function groupOverview(exams) {
  const faculties = new Map()
  for (const exam of exams) {
    if (!faculties.has(exam.faculty_code))
      faculties.set(exam.faculty_code, { code: exam.faculty_code, name: exam.faculty_name, series: new Map() })
    const series = faculties.get(exam.faculty_code).series
    if (!series.has(exam.series)) series.set(exam.series, [])
    series.get(exam.series).push(exam)
  }
  const missing = '(no series)'
  const bySeries = ([a], [b]) => (a === missing) - (b === missing) || natural(a, b)
  const byTime = (a, b) =>
    a.date.localeCompare(b.date) ||
    (a.sub_slot || a.slot || '~').localeCompare(b.sub_slot || b.slot || '~') ||
    natural(a.subject, b.subject)
  return [...faculties.values()]
    .sort((a, b) => natural(a.code, b.code))
    .map((f) => ({
      code: f.code,
      name: f.name,
      series: [...f.series.entries()].sort(bySeries).map(([name, list]) => ({
        name,
        exams: [...list].sort(byTime)
      }))
    }))
}

// Counts per status for a list of overview exams.
export function statusCounts(exams) {
  const counts = { total: exams.length, confirmed: 0, planned: 0, unscheduled: 0, not_planned: 0 }
  for (const e of exams) counts[e.status] += 1
  return counts
}

// Values for a filter menu, in natural order (the missing value last).
// A faculty's teaching lines ("sectie" in the file).
export const SECTION_NAMES = { RO: 'Romanian', EN: 'English' }

export function filterOptions(values, missing) {
  const set = new Set(values)
  const list = [...set].filter((v) => v !== missing).sort(natural)
  return set.has(missing) ? [...list, missing] : list
}

// Confirmed exams in a room from today on, as "AC 3, ETTI 1" (or '').
export function bookedText(room, faculty) {
  const entries = Object.entries(room.booked || {}).filter(([code]) => !faculty || code !== faculty)
  return entries.map(([code, n]) => `${code} ${n}`).join(', ')
}

// Answers a click that leads somewhere on the page (a step of the session):
// once the screen has rendered, scroll to the element, ring it briefly and
// move the keyboard focus there (to `focusId` when given).
export function spotlight(id, focusId = id) {
  window.setTimeout(() => {
    const el = document.getElementById(id)
    if (!el) return
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches
    el.scrollIntoView?.({ block: 'center', behavior: reduce ? 'auto' : 'smooth' })
    el.classList.remove('ep-spotlight')
    void el.offsetWidth // restart the animation on a second click
    el.classList.add('ep-spotlight')
    window.setTimeout(() => el.classList.remove('ep-spotlight'), 1800)
    const target = document.getElementById(focusId)
    if (target && !target.disabled) target.focus?.({ preventScroll: true })
  }, 60)
}

// What a fix did to the plan (the server's "placed"): moved at once, or why
// it cannot go there until the planner runs again. null: nothing to say.
export function placedMessage(subject, placed, roomName) {
  if (!placed) return null
  if (placed.unverified)
    return { error: true, text: `${subject}: fixed. The timetable cannot be checked right now; run the planner to place it.` }
  if (placed.conflicts?.length)
    return {
      error: true,
      text: `${subject}: fixed, but it cannot go there yet: ${placed.conflicts.join(' ')} Run the planner to rearrange the others around it.`
    }
  if (placed.moved)
    return { text: `${subject}: moved in the plan to ${slotText(placed.slot)} · ${roomName(placed.room_id)}. No conflicts.` }
  return null
}

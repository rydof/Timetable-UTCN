import React from 'react'
import { render, screen, fireEvent, within } from '@testing-library/react'
import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest'
import { plugins } from '../plugins'
import ExamsApp from '../plugins/exams/ExamsApp'
import ResultView from '../plugins/exams/ResultView'
import FavoritesPicker from '../plugins/exams/FavoritesPicker'
import { resetToken, setFaculty } from '../plugins/exams/examApi'
import { changeText, examStatus, examsByDay, filterOptions, groupOverview, matches, roomChoices, sessionSteps, sessionTitle, suggestSessionName, takenAllDay, takenBy } from '../plugins/exams/examLib'
import { href } from '../plugins/exams/examApi'

const rooms = [
  { id: 1, name: 'Baritiu - Sala 40', label: '40', capacity: 80, faculties: ['AC'] },
  { id: 2, name: 'Baritiu - Sala BT 503', label: 'BT 503', capacity: 60, faculties: ['AC'] }
]
const exam = (id, subject, extra = {}) => ({
  id, subject, professor: 'A. Pop', groups: ['30221'], students: 50, spacing: 0,
  date: '2027-01-25', source_file: 'ac.csv', code: null, pin: null, assignment: null,
  confirmed: null, favorites: [], change: null, ...extra
})
const detail = {
  session: { id: 5, faculty_code: 'AC', date_from: '2027-01-25', date_to: '2027-01-29' },
  rooms,
  slots: ['08:00-11:00', '11:00-14:00'],
  exams: [
    exam(1, 'Algorithms', {
      assignment: { slot: '11:00-14:00', room_id: 2 },
      change: { kinds: ['room'], from: { slot: '11:00-14:00', room_id: 1 } }
    }),
    exam(2, 'Databases', { confirmed: { slot: '08:00-11:00', room_id: 1 }, assignment: { slot: '08:00-11:00', room_id: 1 } }),
    exam(3, 'Electronics', { students: 140 })
  ],
  last_run: {
    status: 'ok', optimal: true,
    stats: { exams: 3, scheduled: 2, moved: 1, favorites: 0, with_favorites: 0 },
    unscheduled: [{ exam_id: 3, subject: 'Electronics', code: 'capacity', reason: 'Needs 140 seats; no faculty room has that many.' }]
  }
}

function respond(status, body) {
  return Promise.resolve({ ok: status < 300, status, json: async () => body })
}

function server(routes = {}, { canName = true } = {}) {
  return vi.fn((url, options = {}) => {
    const path = url.replace('/api/plugins/exam_scheduler', '')
    const key = `${options.method || 'GET'} ${path}`
    if (routes[key]) return routes[key](options)
    if (path === '/session') return respond(200, { csrf_token: 't' })
    if (path === '/config')
      return respond(200, {
        faculties: [{ code: 'AC', name: 'Automation' }, { code: 'IE', name: 'Electrical' }], slots: detail.slots,
        demo: false, can_name_sessions: canName
      })
    if (path === '/sessions/5') return respond(200, detail)
    if (path === '/sessions') return respond(200, { sessions: [] })
    if (path === '/periods') return respond(200, { periods: [] })
    return respond(404, {})
  })
}

describe('Exam sessions plugin', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('utcn-exam-faculty', 'AC')
    localStorage.setItem('utcn-exam-session-AC', '5')
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    setFaculty('')
  })

  it('is a tab on the main page', () => {
    expect(plugins.map((p) => p.id)).toContain('exams')
  })

  it('sends the faculty with every request', async () => {
    const fetch = server()
    vi.stubGlobal('fetch', fetch)
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    const call = fetch.mock.calls.find(([url]) => url.endsWith('/sessions/5'))
    expect(call[1].headers['X-Faculty']).toBe('AC')
  })

  it('shows the plan grid, the moved mark and why an exam is unscheduled', async () => {
    vi.stubGlobal('fetch', server())
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    fireEvent.click(screen.getByRole('button', { name: 'Plan' }))
    expect(await screen.findByText(/Needs 140 seats/)).toBeTruthy()
    expect(screen.getByText('Room changed · was 11:00–14:00 · 40')).toBeTruthy()
    expect(screen.getAllByText('Confirmed').length).toBeGreaterThan(0)
    expect(screen.getByRole('button', { name: 'Confirm (1)' })).toBeTruthy()
  })

  it('adds an exam by hand and shows it', async () => {
    const added = exam(9, 'Networks', { source_file: '(added by hand)', series: 'CTI2-A' })
    const fetch = server({
      'POST /sessions/5/exams': () => respond(200, { exam_id: 9, detail: { ...detail, exams: [...detail.exams, added] } })
    })
    vi.stubGlobal('fetch', fetch)
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    fireEvent.click(screen.getByRole('button', { name: '+ Add an exam' }))
    const dialog = screen.getByRole('dialog', { name: 'Add an exam' })
    const add = within(dialog).getByRole('button', { name: 'Add the exam' })
    expect(add.disabled).toBe(true)
    fireEvent.change(within(dialog).getByLabelText('Subject'), { target: { value: 'Networks' } })
    fireEvent.change(within(dialog).getByLabelText('Professor'), { target: { value: 'D. Pop' } })
    fireEvent.change(within(dialog).getByLabelText('Series'), { target: { value: 'CTI2-A' } })
    fireEvent.change(within(dialog).getByLabelText('Students'), { target: { value: '60' } })
    fireEvent.click(add)
    expect(await screen.findByText('Networks')).toBeTruthy()
    expect(screen.queryByRole('dialog', { name: 'Add an exam' })).toBeNull()
    expect(screen.getByText('Added by hand')).toBeTruthy()
    const [, options] = fetch.mock.calls.find(([url]) => url.endsWith('/sessions/5/exams'))
    expect(JSON.parse(options.body)).toMatchObject({ subject: 'Networks', series: 'CTI2-A', students: '60', date: '2027-01-25' })
    // An exam added by hand is not listed as an imported file.
    expect(screen.queryByText('(added by hand)')).toBeNull()
  })

  it('shows why an exam cannot be added', async () => {
    vi.stubGlobal('fetch', server({
      'POST /sessions/5/exams': () => respond(400, { error: 'Give the series (e.g. CTI2-A).' })
    }))
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    fireEvent.click(screen.getByRole('button', { name: '+ Add an exam' }))
    const dialog = screen.getByRole('dialog', { name: 'Add an exam' })
    for (const [label, value] of [['Subject', 'X'], ['Professor', 'Y'], ['Series', 'Z'], ['Students', '5']])
      fireEvent.change(within(dialog).getByLabelText(label), { target: { value } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Add the exam' }))
    expect(await within(dialog).findByText('Give the series (e.g. CTI2-A).')).toBeTruthy()
  })

  it('deletes an exam after asking', async () => {
    const fetch = server({
      'POST /sessions/5/exams/2/delete': () => respond(200, { detail: { ...detail, exams: detail.exams.filter((e) => e.id !== 2) } })
    })
    vi.stubGlobal('fetch', fetch)
    render(<ExamsApp />)
    await screen.findByText('Databases')
    fireEvent.click(screen.getByRole('button', { name: 'Delete Databases' }))
    const box = await screen.findByRole('alertdialog')
    expect(within(box).getByText(/releases it for the other faculties/)).toBeTruthy()
    expect(within(box).getByText(/comes back if ac.csv is uploaded again/)).toBeTruthy()
    fireEvent.click(within(box).getByRole('button', { name: 'Delete the exam' }))
    await vi.waitFor(() => expect(screen.queryByText('Databases')).toBeNull())
  })

  it('says when a fix moved the exam in the plan, or why it could not', async () => {
    let placed = { moved: true, slot: '08:00-11:00', room_id: 2, conflicts: [] }
    vi.stubGlobal('fetch', server({
      'POST /sessions/5/exams/1/pin': () => respond(200, { ...detail, placed })
    }))
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    fireEvent.change(screen.getByLabelText('Fixed interval for Algorithms'), { target: { value: '08:00-11:00' } })
    expect(await screen.findByText(/Algorithms: moved in the plan to 08:00–11:00 · BT 503\. No conflicts\./)).toBeTruthy()
    placed = { moved: false, conflicts: ['Clashes with "Databases" in 08:00-11:00 (group 30221).'] }
    fireEvent.change(screen.getByLabelText('Fixed room for Algorithms'), { target: { value: '1' } })
    expect(await screen.findByText(/fixed, but it cannot go there yet: Clashes with "Databases"/)).toBeTruthy()
  })

  it('stops on invalid pins and offers to unfix them', async () => {
    vi.stubGlobal('fetch', server({
      'POST /sessions/5/run': () => respond(409, {
        run: { status: 'pinned_invalid', invalid: [{ exam_id: 1, kind: 'pin', subject: 'Algorithms', reasons: ['40 in 08:00-11:00: booked in the Timetable.'] }] },
        detail
      })
    }))
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    fireEvent.click(screen.getByRole('button', { name: 'Plan' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Run again' }))
    const alert = await screen.findByText('Fixed exams that can no longer be kept')
    expect(within(alert.closest('div')).getByRole('button', { name: 'Unfix' })).toBeTruthy()
  })

  it('lists import errors with file and row', async () => {
    vi.stubGlobal('fetch', server({
      'POST /sessions/5/import': () => respond(400, {
        errors: [{ file: 'cti.csv', row: 'row 3', message: '"studenti" must be a whole number above 0.' }]
      })
    }))
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    const input = screen.getByLabelText('Exam files')
    const file = new File(['x'], 'cti.csv', { type: 'text/csv' })
    fireEvent.change(input, { target: { files: [file] } })
    expect(await screen.findByText(/cti.csv, row 3:/)).toBeTruthy()
  })

  it('shows the public exam schedule and Staff sign in link without an admin session', async () => {
    vi.stubGlobal('fetch', server({
      'GET /config': () => respond(401, { error: 'Sign in' }),
      'GET /public/overview?from=2027-01-01': () => respond(200, { exams: [], periods: [], faculties: [], slots: [] })
    }))
    render(<ExamsApp />)
    await screen.findByRole('heading', { name: 'Exam schedule' })
    expect(screen.getByRole('link', { name: 'Staff sign in' }).getAttribute('href')).toBe('/admin')
  })

  it('groups exams by day and describes changes', () => {
    expect(examsByDay(detail.exams).map(([d, e]) => [d, e.length])).toEqual([['2027-01-25', 3]])
    expect(changeText({ kinds: ['time', 'room'], from: { slot: '08:00-11:00', room_id: 1 } }, () => '40'))
      .toBe('Moved · was 08:00–11:00 · 40')
  })
})

describe('favourite rooms picker', () => {
  it('lets any room of the faculty be ticked, blocked or too small included', () => {
    const onToggle = vi.fn()
    const name = (id) => ({ 1: '40', 2: 'BT 503', 3: 'P03', 9: 'Room 9' })[id]
    const choices = [
      { id: 1, name: '40', capacity: 80, reason: '' },
      { id: 2, name: 'BT 503', capacity: 60, reason: '' },
      { id: 3, name: 'P03', capacity: 40, reason: 'blocked' },
      { id: 4, name: 'P04', capacity: 30, reason: 'too small' },
      { id: 9, name: 'Room 9', capacity: null, reason: "not in the faculty's list", foreign: true },
    ]
    const { rerender } = render(
      <FavoritesPicker exam={exam(1, 'Algorithms', { favorites: [2, 3] })} choices={choices}
        roomName={name} onToggle={onToggle} />
    )
    const button = screen.getByRole('button', { name: /Favourite rooms for Algorithms/ })
    expect(button.textContent).toContain('BT 503 +1')
    expect(screen.queryByRole('checkbox')).toBeNull()
    fireEvent.click(button)
    let boxes = screen.getAllByRole('checkbox')
    expect(boxes.map((b) => [b.checked, b.disabled])).toEqual(
      [[false, false], [true, false], [true, false], [false, false], [false, true]])
    // Only names and seats: no reasons, nothing greyed.
    expect(screen.getAllByRole('group')[0].textContent).toBe('40 (80)BT 503 (60)P03 (40)P04 (30)Room 9')
    expect(document.querySelector('.ep-favpick-option.unavailable')).toBeNull()
    fireEvent.click(boxes[3])
    expect(onToggle).toHaveBeenCalledWith(4, true)
    fireEvent.click(boxes[2])
    expect(onToggle).toHaveBeenCalledWith(3, false)
    // After unticking, the blocked room is still listed and can be ticked again.
    rerender(
      <FavoritesPicker exam={exam(1, 'Algorithms', { favorites: [2] })} choices={choices}
        roomName={name} onToggle={onToggle} />
    )
    boxes = screen.getAllByRole('checkbox')
    expect(boxes).toHaveLength(5)
    expect([boxes[2].checked, boxes[2].disabled]).toEqual([false, false])
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('checkbox')).toBeNull()
  })

  it('stays open when a room name is clicked and closes when focus moves elsewhere', () => {
    const onToggle = vi.fn()
    render(
      <>
        <FavoritesPicker exam={exam(1, 'Algorithms')} choices={[{ id: 1, name: '40', capacity: 80 }]}
          roomName={() => '40'} onToggle={onToggle} />
        <button type="button">Elsewhere</button>
      </>
    )
    const button = screen.getByRole('button', { name: /Favourite rooms for Algorithms/ })
    button.focus()
    fireEvent.click(button)
    // Pressing on the label text (not focusable) blurs the button towards nothing.
    fireEvent.blur(button, { relatedTarget: null })
    expect(screen.queryByRole('checkbox')).not.toBeNull()
    fireEvent.click(screen.getByText('40 (80)'))
    expect(onToggle).toHaveBeenCalledWith(1, true)
    // Tabbing to another control still closes the list.
    fireEvent.blur(button, { relatedTarget: screen.getByRole('button', { name: 'Elsewhere' }) })
    expect(screen.queryByRole('checkbox')).toBeNull()
  })

  it('orders usable rooms first and gives the others a reason', () => {
    const list = [
      { id: 1, name: 'P03', label: 'P03', capacity: 40, blocked: true },
      { id: 2, name: 'BT 503', label: 'BT 503', capacity: 60, blocked: false },
      { id: 3, name: 'P04', label: 'P04', capacity: 30, blocked: false },
      { id: 4, name: '204', label: '204', capacity: null, blocked: false },
    ]
    const result = roomChoices(list, exam(1, 'X', { students: 35 }), [9])
    expect(result.map((c) => [c.name, c.reason])).toEqual([
      ['BT 503', ''], ['P03', 'blocked'], ['P04', 'too small'], ['204', 'no capacity'],
      ['Room 9', "not in the faculty's list"]])
  })
})

describe('rooms confirmed by other faculties', () => {
  it('names who confirmed a room at a day and interval', () => {
    const taken = [
      { date: '2027-01-25', slot: '08:00-11:00', room_id: 1, faculty_code: 'AC' },
      { date: '2027-01-25', slot: '11:00-14:00', room_id: 1, faculty_code: 'AC' },
    ]
    expect(takenBy(taken, '2027-01-25', '08:00-11:00', 1)).toBe('AC')
    expect(takenBy(taken, '2027-01-25', '14:00-17:00', 1)).toBeNull()
    expect(takenBy(taken, '2027-01-26', '08:00-11:00', 1)).toBeNull()
    expect(takenAllDay(taken, '2027-01-25', ['08:00-11:00', '11:00-14:00'], 1)).toBe(true)
    expect(takenAllDay(taken, '2027-01-25', ['08:00-11:00', '14:00-17:00'], 1)).toBe(false)
  })
})


const overviewExam = (id, faculty, series, date, slot, extra = {}) => ({
  id, faculty_code: faculty, faculty_name: faculty === 'AC' ? 'Automation' : 'Electrical', session_id: 1,
  series, subject: `Subject ${id}`, professor: 'A. Pop', groups: [], students: 30, spacing: 0, duration: 180,
  date, specialization: null, year: null, status: slot ? 'confirmed' : 'not_planned', slot,
  room_id: slot ? 1 : null, room: slot ? '40' : null, room_name: null, building: slot ? 'Baritiu' : null,
  reason: null, ...extra
})

describe('all exams, by faculty and series', () => {
  const exams = [
    overviewExam(1, 'IE', 'ie-an1', '2027-01-25', '08:00-11:00'),
    overviewExam(2, 'AC', 'CTI10-A', '2027-01-25', '08:00-11:00'),
    overviewExam(3, 'AC', 'CTI2-B', '2027-01-26', null),
    overviewExam(4, 'AC', 'CTI2-B', '2027-01-25', '11:00-14:00'),
    overviewExam(5, 'AC', '(no series)', '2027-01-24', '08:00-11:00'),
    overviewExam(6, 'AC', 'CTI2-B', '2027-01-25', '08:00-11:00', { status: 'planned' })
  ]

  beforeEach(() => {
    localStorage.clear()
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    setFaculty('')
  })

  it('groups by faculty, then series in natural order, then day and interval', () => {
    const groups = groupOverview(exams)
    expect(groups.map((g) => g.code)).toEqual(['AC', 'IE'])
    expect(groups[0].series.map((s) => s.name)).toEqual(['CTI2-B', 'CTI10-A', '(no series)'])
    expect(groups[0].series[0].exams.map((e) => e.id)).toEqual([6, 4, 3])
  })

  it('is shown without choosing a faculty, with drafts told apart from bookings', async () => {
    const fetch = server({
      'GET /overview?from=2026-12-12': () => respond(200, {
        exams, sessions: [{ id: 1, faculty_code: 'AC', date_from: '2027-01-25', date_to: '2027-01-29', exams: 5 }],
        faculties: [{ code: 'AC', name: 'Automation' }, { code: 'IE', name: 'Electrical' }], slots: []
      })
    })
    vi.stubGlobal('fetch', fetch)
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 11, 12, 10))
    render(<ExamsApp />)
    expect(await screen.findByText('Which faculty are you planning for?')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'All exams' }))
    expect(await screen.findByText('Series CTI2-B')).toBeTruthy()
    vi.useRealTimers()
    const ac = screen.getByRole('region', { name: 'Faculty AC' })
    expect(within(ac).getAllByText('Draft, not reserved').length).toBe(1)
    expect(within(ac).getByText('Not planned yet')).toBeTruthy()
    // Search and the status chips narrow the list.
    fireEvent.change(screen.getByLabelText('Search exams'), { target: { value: 'ie-an' } })
    expect(screen.queryByRole('region', { name: 'Faculty AC' })).toBeNull()
    expect(screen.getByRole('region', { name: 'Faculty IE' })).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Search exams'), { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: /^Draft/ }))
    expect(screen.getAllByRole('region', { name: /^Faculty / }).map((r) => r.getAttribute('aria-label'))).toEqual(['Faculty AC'])
    // Collapsing a faculty hides its series.
    fireEvent.click(screen.getByRole('button', { name: 'All 6' }))
    fireEvent.click(within(screen.getByRole('region', { name: 'Faculty IE' })).getByRole('button', { expanded: true }))
    expect(screen.queryByText('Series ie-an1')).toBeNull()
  })

  it('builds download links that already have a query', () => {
    setFaculty('AC')
    expect(href('/overview.csv?from=2027-01-25')).toBe('/api/plugins/exam_scheduler/overview.csv?from=2027-01-25&faculty=AC')
    expect(href('/template.csv')).toBe('/api/plugins/exam_scheduler/template.csv?faculty=AC')
  })
})

describe('session steps and statuses', () => {
  it('names the next step from the exams and the last run', () => {
    expect(sessionSteps({ exams: [], last_run: null }).next).toBe('import')
    expect(sessionSteps({ exams: [exam(1, 'A')], last_run: null }).next).toBe('run')
    expect(sessionSteps(detail).next).toBe('confirm')
    const done = { exams: [exam(1, 'A', { confirmed: { slot: 's', room_id: 1 } })], last_run: { status: 'ok', unscheduled: [] } }
    expect(sessionSteps(done).next).toBe('done')
    // A run that placed nothing sends the secretary back to fix the causes and run again.
    const none = { exams: [exam(1, 'A')], last_run: { status: 'ok', unscheduled: [{ exam_id: 1, reason: 'x' }] } }
    expect(sessionSteps(none).next).toBe('run')
    // An exam imported after the run sends the secretary back to Run.
    expect(sessionSteps({ ...detail, exams: [...detail.exams, exam(9, 'New')] }).next).toBe('run')
    expect(detail.exams.map((e) => examStatus(e, detail.last_run))).toEqual(['planned', 'confirmed', 'unscheduled'])
  })

  it('searches without accents or case', () => {
    expect(matches('programare obiecte', 'Programare orientată pe obiecte')).toBe(true)
    expect(matches('muresan', 'D. Mureșan')).toBe(true)
    expect(matches('xyz', 'Algoritmi')).toBe(false)
  })
})

describe('plan screen safeguards', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('utcn-exam-faculty', 'AC')
    localStorage.setItem('utcn-exam-session-AC', '5')
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    setFaculty('')
  })

  it('asks before reserving rooms and does nothing when cancelled', async () => {
    const confirmRoute = vi.fn(() => respond(200, { booked: 1, conflicts: [], detail }))
    vi.stubGlobal('fetch', server({ 'POST /sessions/5/confirm': confirmRoute }))
    const native = vi.spyOn(window, 'confirm')
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    fireEvent.click(screen.getByRole('button', { name: 'Plan' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Confirm (1)' }))
    // The planner's own dialog, not the browser's popup.
    let dialog = await screen.findByRole('alertdialog', { name: 'Reserve 1 room for AC?' })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    await vi.waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
    expect(confirmRoute).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm (1)' }))
    dialog = await screen.findByRole('alertdialog')
    fireEvent.keyDown(window, { key: 'Escape' })
    await vi.waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
    expect(confirmRoute).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm (1)' }))
    dialog = await screen.findByRole('alertdialog')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Reserve the rooms' }))
    expect(await screen.findByText('Reserved 1 room.')).toBeTruthy()
    expect(native).not.toHaveBeenCalled()
    expect(screen.queryByRole('button', { name: 'Print' })).toBeNull()
  })

  it('jumps from a not scheduled exam to its row in the list', async () => {
    vi.stubGlobal('fetch', server())
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    fireEvent.click(screen.getByRole('button', { name: 'Plan' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Show in the list' }))
    const row = await screen.findByText('Electronics')
    expect(row.closest('tr').className).toContain('ep-flash')
  })

  it('filters the exam list to those that need attention', async () => {
    vi.stubGlobal('fetch', server())
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    fireEvent.click(screen.getByRole('button', { name: /Need attention/ }))
    expect(screen.queryByText('Algorithms')).toBeNull()
    expect(screen.getByText('Electronics')).toBeTruthy()
  })
})

describe('choosing a faculty first', () => {
  beforeEach(() => {
    localStorage.clear()
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    setFaculty('')
  })

  it('hides Session, Plan and Rooms until a faculty is chosen', async () => {
    localStorage.setItem('utcn-exam-view', 'result')
    vi.stubGlobal('fetch', server())
    render(<ExamsApp />)
    expect(await screen.findByText('Which faculty are you planning for?')).toBeTruthy()
    const nav = screen.getByRole('navigation', { name: 'Exam planner' })
    expect(within(nav).getAllByRole('button').map((b) => b.textContent)).toEqual(['Choose your faculty', 'All exams'])
    expect(within(nav).getByRole('button', { name: 'Choose your faculty' }).getAttribute('aria-pressed')).toBe('true')
    fireEvent.click(await screen.findByRole('button', { name: /^AC/ }))
    expect(within(nav).getAllByRole('button').map((b) => b.textContent)).toEqual(['Exams', 'Plan', 'All exams', 'Rooms'])
    expect(await screen.findByRole('heading', { name: 'Exam sessions', level: 3 })).toBeTruthy()
  })
})

describe('rooms of the faculty', () => {
  const allRooms = [
    { id: 1, name: 'UTCN - Baritiu - Sala 40', label: '40', building: 'Baritiu', capacity: 80, blocked: false, faculties: ['AC', 'IE'], booked: {} },
    { id: 2, name: 'UTCN - Baritiu - Sala 41', label: '41', building: 'Baritiu', capacity: 40, blocked: false, faculties: ['IE'], booked: { IE: 2 } },
    { id: 3, name: 'UTCN - Observator - Sala 9', label: '9', building: 'Observator', capacity: null, blocked: false, faculties: [], booked: {} }
  ]
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('utcn-exam-faculty', 'AC')
    localStorage.setItem('utcn-exam-view', 'rooms')
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    setFaculty('')
  })

  it('lists only its own rooms and adds others from the whole list, one link at a time', async () => {
    const link = vi.fn((options) => {
      const body = JSON.parse(options.body)
      return respond(200, { room: { ...allRooms[1], faculties: body.on ? ['AC', 'IE'] : ['IE'] } })
    })
    vi.stubGlobal('fetch', server({ 'GET /rooms': () => respond(200, { rooms: allRooms, slots: [] }), 'POST /rooms/2/faculty': link }))
    render(<ExamsApp />)
    expect(await screen.findByText('Rooms of AC')).toBeTruthy()
    expect(screen.getByText('UTCN - Baritiu - Sala 40')).toBeTruthy()
    expect(screen.queryByText('UTCN - Baritiu - Sala 41')).toBeNull()
    // No checkbox per faculty, no booking intervals.
    expect(screen.queryByRole('checkbox', { name: /may use/ })).toBeNull()
    expect(screen.queryByText('Booking intervals')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '+ Add rooms' }))
    const picker = screen.getByRole('region', { name: 'Add rooms' })
    expect(within(picker).queryByText('40')).toBeNull()
    fireEvent.change(within(picker).getByLabelText('Search all rooms'), { target: { value: '41' } })
    fireEvent.click(within(picker).getByRole('button', { name: 'Add UTCN - Baritiu - Sala 41' }))
    expect(await screen.findByText('UTCN - Baritiu - Sala 41')).toBeTruthy()
    expect(JSON.parse(link.mock.calls[0][0].body)).toEqual({ on: true, force: false })
  })

  it('asks before blocking a room other faculties have confirmed exams in', async () => {
    const mine = allRooms.map((r) => ({ ...r, faculties: [...r.faculties, 'AC'] }))
    const save = vi.fn(() => respond(200, { room: { ...mine[1], blocked: true } }))
    vi.stubGlobal('fetch', server({ 'GET /rooms': () => respond(200, { rooms: mine, slots: [] }), 'POST /rooms/2': save }))
    render(<ExamsApp />)
    await screen.findByText('Rooms of AC')
    const row = screen.getByText('UTCN - Baritiu - Sala 41').closest('tr')
    fireEvent.click(within(row).getByRole('button', { name: 'Block' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Block 41?' })
    expect(within(dialog).getByText(/IE 2/)).toBeTruthy()
    // A destructive question starts on Cancel.
    expect(document.activeElement).toBe(within(dialog).getByRole('button', { name: 'Cancel' }))
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    await vi.waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
    expect(save).not.toHaveBeenCalled()
  })
})

describe('session names', () => {
  it('suggests a name from the period and falls back to the period', () => {
    expect(suggestSessionName('2027-01-25', '2027-02-10')).toBe('Sesiunea de iarnă 2027')
    expect(suggestSessionName('2027-06-10', '2027-07-01')).toBe('Sesiunea de vară 2027')
    expect(suggestSessionName('2027-08-25', '2027-09-10')).toBe('Sesiunea de restanțe 2027')
    expect(suggestSessionName('', '')).toBe('')
    expect(sessionTitle({ name: 'Iarna', date_from: '2027-01-25', date_to: '2027-01-29' })).toBe('Iarna')
    expect(sessionTitle({ name: null, date_from: '2027-01-25', date_to: '2027-01-29' })).toContain('2027')
  })

  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('utcn-exam-faculty', 'AC')
    localStorage.setItem('utcn-exam-session-AC', '5')
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    setFaculty('')
  })

  it('renames the open session in place', async () => {
    const rename = vi.fn(() => respond(200, { session: { ...detail.session, name: 'Sesiune de iarna AC' } }))
    vi.stubGlobal('fetch', server({ 'POST /sessions/5/rename': rename }))
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    fireEvent.click(screen.getByRole('button', { name: 'Rename the session' }))
    fireEvent.change(screen.getByLabelText('Session name'), { target: { value: 'Sesiune de iarna AC' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('Sesiune de iarna AC')).toBeTruthy()
    expect(JSON.parse(rename.mock.calls[0][0].body)).toEqual({ name: 'Sesiune de iarna AC' })
  })

  it('offers no rename to a secretary: only the platform administrator names sessions', async () => {
    vi.stubGlobal('fetch', server({}, { canName: false }))
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    expect(screen.queryByRole('button', { name: 'Rename the session' })).toBeNull()
  })
})

describe('all exams: specialization and series filters', () => {
  beforeEach(() => {
    localStorage.clear()
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    setFaculty('')
  })

  it('offers values in natural order with the missing one last', () => {
    expect(filterOptions(['CTI10-A', '(no series)', 'CTI2-B', 'CTI2-B'], '(no series)')).toEqual(['CTI2-B', 'CTI10-A', '(no series)'])
  })

  it('narrows by section when a faculty has a Romanian and an English line', async () => {
    const list = [
      overviewExam(1, 'AC', 'CTI2-A', '2027-01-25', '08:00-11:00', { section: 'RO' }),
      overviewExam(2, 'AC', 'CTI2-E', '2027-01-26', '08:00-11:00', { section: 'EN' }),
      overviewExam(3, 'IE', 'IE2', '2027-01-25', '08:00-11:00')
    ]
    vi.stubGlobal('fetch', server({
      'GET /overview': () => respond(200, { exams: list, sessions: [], faculties: [{ code: 'AC', name: 'Automation' }, { code: 'IE', name: 'Electrical' }], slots: [] })
    }))
    localStorage.setItem('utcn-exam-view', 'overview')
    render(<ExamsApp />)
    fireEvent.change(await screen.findByLabelText('Period'), { target: { value: 'all' } })
    await screen.findByText('Series CTI2-E')
    expect(screen.getAllByText(/English section/).length).toBeGreaterThan(0)
    const sections = () => [...screen.getByLabelText('Section filter').options].map((o) => o.textContent)
    expect(sections()).toEqual(['All sections', 'English', 'Romanian', 'No section given'])
    fireEvent.change(screen.getByLabelText('Section filter'), { target: { value: 'EN' } })
    expect(screen.queryByText('Series CTI2-A')).toBeNull()
    expect(screen.queryByText('Series IE2')).toBeNull()
    expect(screen.getByRole('link', { name: 'Export CSV' }).getAttribute('href')).toContain('section=EN')
  })

  it('shows no section menu when no faculty has sections', async () => {
    vi.stubGlobal('fetch', server({
      'GET /overview': () => respond(200, { exams: [overviewExam(1, 'IE', 'IE2', '2027-01-25', null)], sessions: [], faculties: [], slots: [] })
    }))
    localStorage.setItem('utcn-exam-view', 'overview')
    render(<ExamsApp />)
    fireEvent.change(await screen.findByLabelText('Period'), { target: { value: 'all' } })
    await screen.findByText('Series IE2')
    expect(screen.queryByLabelText('Section filter')).toBeNull()
  })

  it('narrows by specialization, then series, and exports what is shown', async () => {
    const list = [
      overviewExam(1, 'AC', 'CTI2-A', '2027-01-25', '08:00-11:00', { specialization: 'CTI', year: '2' }),
      overviewExam(2, 'AC', 'CTI2-B', '2027-01-26', '08:00-11:00', { specialization: 'CTI', year: '2' }),
      overviewExam(3, 'AC', 'IS3-A', '2027-01-26', '11:00-14:00', { specialization: 'IS', year: '3' }),
      overviewExam(4, 'IE', 'ie-an1', '2027-01-25', '08:00-11:00'),
      overviewExam(5, 'AC', '(no series)', '2027-01-27', null),
      overviewExam(6, 'IE', '(no series)', '2027-01-27', null)
    ]
    vi.stubGlobal('fetch', server({
      'GET /overview': () => respond(200, { exams: list, sessions: [], faculties: [{ code: 'AC', name: 'Automation' }, { code: 'IE', name: 'Electrical' }], slots: [] })
    }))
    localStorage.setItem('utcn-exam-view', 'overview')
    render(<ExamsApp />)
    fireEvent.change(await screen.findByLabelText('Period'), { target: { value: 'all' } })
    await screen.findByText('Series CTI2-A')
    const series = () => [...screen.getByLabelText('Series filter').options].map((o) => o.value)
    expect(series()).toEqual(['', 'AC|CTI2-A', 'AC|CTI2-B', 'AC|IS3-A', 'AC|(no series)', 'IE|ie-an1', 'IE|(no series)'])
    expect([...screen.getByLabelText('Series filter').querySelectorAll('optgroup')].map((g) => g.label)).toEqual(['AC', 'IE'])
    // "No series given" of IE does not bring AC's along: the faculty narrows too.
    fireEvent.change(screen.getByLabelText('Series filter'), { target: { value: 'IE|(no series)' } })
    expect(screen.getAllByRole('region', { name: /^Faculty / }).map((r) => r.getAttribute('aria-label'))).toEqual(['Faculty IE'])
    expect(screen.getByLabelText('Faculty filter').value).toBe('IE')
    expect(screen.getByRole('link', { name: 'Export CSV' }).getAttribute('href')).toContain('only=IE')
    expect(screen.queryByText('Series ie-an1')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Clear the filters' }))
    fireEvent.change(screen.getByLabelText('Specialization filter'), { target: { value: 'CTI' } })
    expect(series()).toEqual(['', 'CTI2-A', 'CTI2-B'])  // one faculty left: plain names
    expect(screen.queryByText('Series IS3-A')).toBeNull()
    fireEvent.change(screen.getByLabelText('Series filter'), { target: { value: 'CTI2-B' } })
    expect(screen.queryByText('Series CTI2-A')).toBeNull()
    expect(screen.getByText('Series CTI2-B')).toBeTruthy()
    const link = screen.getByRole('link', { name: 'Export CSV' }).getAttribute('href')
    expect(link).toContain('spec=CTI')
    expect(link).toContain('series=CTI2-B')
    fireEvent.click(screen.getByRole('button', { name: 'Clear the filters' }))
    expect(screen.getByText('Series IS3-A')).toBeTruthy()
  })
})

describe('steps and faculties', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('utcn-exam-faculty', 'AC')
    localStorage.setItem('utcn-exam-session-AC', '5')
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    setFaculty('')
  })

  it('takes the secretary to the step clicked, ringing it and moving the focus there', async () => {
    vi.stubGlobal('fetch', server())
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    fireEvent.click(screen.getByRole('button', { name: /Confirm the rooms/ }))
    const confirm = await screen.findByRole('button', { name: 'Confirm (1)' })
    await vi.waitFor(() => expect(confirm.className).toContain('ep-spotlight'))
    expect(document.activeElement).toBe(confirm)
  })

  it('manages the faculties from the Faculty menu, not from Rooms', async () => {
    const add = vi.fn(() =>
      respond(200, { faculties: [{ code: 'AC', name: 'Automation' }, { code: 'ARH', name: 'Architecture' }, { code: 'IE', name: 'Electrical' }] })
    )
    vi.stubGlobal('fetch', server({ 'POST /faculties': add }))
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    fireEvent.click(screen.getByRole('button', { name: 'Manage faculties' }))
    const dialog = screen.getByRole('dialog', { name: 'Faculties' })
    expect(within(dialog).getByRole('button', { name: 'Delete faculty AC' }).disabled).toBe(true)
    fireEvent.change(within(dialog).getByLabelText('Faculty code'), { target: { value: 'arh' } })
    fireEvent.change(within(dialog).getByLabelText('Faculty name'), { target: { value: 'Architecture' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Add faculty' }))
    expect(await within(dialog).findByText('ARH')).toBeTruthy()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect([...screen.getByLabelText('Your faculty').options].map((o) => o.value)).toContain('ARH')
  })
})

describe('all exams: shared sessions', () => {
  beforeEach(() => {
    localStorage.clear()
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    setFaculty('')
  })

  it('lists the shared sessions; choosing one shows every faculty in it', async () => {
    const periods = [
      { id: 7, name: 'Sesiunea de iarnă 2027', date_from: '2027-01-25', date_to: '2027-01-29', faculties: [] }
    ]
    const exams = [
      overviewExam(1, 'AC', 'CTI2-A', '2027-01-25', '08:00-11:00'),
      overviewExam(2, 'IE', 'ie-an1', '2027-01-26', '08:00-11:00')
    ]
    const body = { exams, periods, sessions: [], faculties: [{ code: 'AC', name: 'Automation' }, { code: 'IE', name: 'Electrical' }], slots: [] }
    const bySession = vi.fn(() => respond(200, body))
    vi.stubGlobal('fetch', server({ 'GET /overview': () => respond(200, body), 'GET /overview?period=7': bySession }))
    localStorage.setItem('utcn-exam-view', 'overview')
    render(<ExamsApp />)
    const period = await screen.findByLabelText('Period')
    fireEvent.change(period, { target: { value: 'all' } })
    await vi.waitFor(() =>
      expect([...period.options].map((o) => o.textContent)).toEqual([
        'From today on', 'All dates', 'Sesiunea de iarnă 2027 · Mon 25 Jan – Fri 29 Jan 2027'
      ])
    )
    fireEvent.change(period, { target: { value: 'p:7' } })
    await vi.waitFor(() => expect(bySession).toHaveBeenCalled())
    // A shared session: every faculty stays, the Faculty menu is untouched.
    expect(screen.getByLabelText('Faculty filter').value).toBe('')
    expect(await screen.findByRole('region', { name: 'Faculty IE' })).toBeTruthy()
    expect(screen.getByRole('region', { name: 'Faculty AC' })).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Export CSV' }).getAttribute('href')).toContain('period=7')
  })
})

describe('all exams: year filter', () => {
  beforeEach(() => {
    localStorage.clear()
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    setFaculty('')
  })

  it('narrows by year and exports it', async () => {
    const list = [
      overviewExam(1, 'AC', 'CTI2-A', '2027-01-25', '08:00-11:00', { specialization: 'CTI', year: '2' }),
      overviewExam(2, 'AC', 'CTI3-A', '2027-01-26', '08:00-11:00', { specialization: 'CTI', year: '3' }),
      overviewExam(3, 'IE', 'ie-an1', '2027-01-25', '08:00-11:00')
    ]
    vi.stubGlobal('fetch', server({
      'GET /overview': () => respond(200, { exams: list, sessions: [], faculties: [{ code: 'AC', name: 'Automation' }, { code: 'IE', name: 'Electrical' }], slots: [] })
    }))
    localStorage.setItem('utcn-exam-view', 'overview')
    render(<ExamsApp />)
    fireEvent.change(await screen.findByLabelText('Period'), { target: { value: 'all' } })
    await screen.findByText('Series CTI3-A')
    expect([...screen.getByLabelText('Year filter').options].map((o) => o.textContent)).toEqual(['All years', 'Year 2', 'Year 3', 'No year given'])
    fireEvent.change(screen.getByLabelText('Year filter'), { target: { value: '3' } })
    expect(screen.queryByText('Series CTI2-A')).toBeNull()
    expect(screen.getByText('Series CTI3-A')).toBeTruthy()
    expect([...screen.getByLabelText('Series filter').options].map((o) => o.value)).toEqual(['', 'CTI3-A'])
    expect(screen.getByRole('link', { name: 'Export CSV' }).getAttribute('href')).toContain('year=3')
  })
})

describe('shared sessions', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('utcn-exam-faculty', 'AC')
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    setFaculty('')
  })

  it("lists the university's sessions and opens the faculty's part", async () => {
    const periods = [{
      id: 3, name: 'Sesiunea de iarnă 2027', date_from: '2027-01-25', date_to: '2027-01-29', session_id: null,
      exams: 0, confirmed: 0, faculties: [{ code: 'ETTI', exams: 10, confirmed: 2 }, { code: 'IE', exams: 4, confirmed: 0 }]
    }]
    const open = vi.fn(() => respond(200, { session: { ...detail.session, period_id: 3, name: 'Sesiunea de iarnă 2027' } }))
    vi.stubGlobal('fetch', server({ 'GET /periods': () => respond(200, { periods }), 'POST /periods/3/open': open }))
    render(<ExamsApp />)
    const item = (await screen.findByText('Sesiunea de iarnă 2027')).closest('li')
    expect(within(item).getByText(/AC: no exams yet/)).toBeTruthy()
    expect(within(item).getByText('Also planning: ETTI (10), IE (4)')).toBeTruthy()
    // Other faculties have exams in it: it cannot be deleted from here.
    expect(within(item).queryByRole('button', { name: /Delete/ })).toBeNull()
    fireEvent.click(within(item).getByRole('button', { name: /Sesiunea de iarnă 2027/ }))
    await vi.waitFor(() => expect(open).toHaveBeenCalled())
    expect(await screen.findByText('Algorithms')).toBeTruthy()          // the faculty's part (session 5)
    expect(screen.getByRole('button', { name: '← All sessions' })).toBeTruthy()
  })
})

describe('managing sessions', () => {
  beforeEach(() => {
    localStorage.clear()
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    setFaculty('')
  })

  it('is apart from the faculty: create, rename and delete from the header', async () => {
    let periods = [{
      id: 3, name: 'Sesiunea de iarnă 2027', date_from: '2027-01-25', date_to: '2027-01-29', session_id: null,
      exams: 0, confirmed: 0, faculties: [{ code: 'IE', exams: 4, confirmed: 0 }]
    }]
    const created = { id: 4, name: 'Sesiunea de vară 2027', date_from: '2027-06-14', date_to: '2027-06-18', faculties: [] }
    const create = vi.fn((options) => {
      periods = [created, ...periods]
      return respond(200, { period: created, periods })
    })
    const rename = vi.fn(() => {
      periods = periods.map((p) => (p.id === 4 ? { ...p, name: 'Sesiune Vara' } : p))
      return respond(200, { period: periods[0], periods })
    })
    vi.stubGlobal('fetch', server({
      'GET /periods': () => respond(200, { periods }),
      'POST /periods': create,
      'POST /periods/4/rename': rename
    }))
    render(<ExamsApp />)
    // No faculty chosen: the button is there all the same.
    await screen.findByText('Which faculty are you planning for?')
    fireEvent.click(screen.getByRole('button', { name: 'Manage sessions' }))
    const dialog = screen.getByRole('dialog', { name: 'Exam sessions' })
    await within(dialog).findByText(/Sesiunea de iarnă 2027/)
    // IE has exams in it: it cannot be deleted.
    expect(within(dialog).getByRole('button', { name: 'Delete Sesiunea de iarnă 2027' }).disabled).toBe(true)
    // Create: first day, then the last, the name is suggested.
    fireEvent.click(within(dialog).getByRole('button', { name: 'Next month' }))
    for (let i = 0; i < 5; i++) fireEvent.click(within(dialog).getByRole('button', { name: 'Next month' }))
    fireEvent.click(within(dialog).getByRole('button', { name: /^Mon 14 Jun 2027/ }))
    fireEvent.click(within(dialog).getByRole('button', { name: /^Fri 18 Jun 2027/ }))
    expect(within(dialog).getByLabelText('Session name').value).toBe('Sesiunea de vară 2027')
    fireEvent.click(within(dialog).getByRole('button', { name: /Create the session/ }))
    expect(await within(dialog).findByText(/created\. Every faculty finds it/)).toBeTruthy()
    expect(JSON.parse(create.mock.calls[0][0].body)).toEqual({ date_from: '2027-06-14', date_to: '2027-06-18', name: 'Sesiunea de vară 2027' })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Rename Sesiunea de vară 2027' }))
    fireEvent.change(within(dialog).getByLabelText('New name for Sesiunea de vară 2027'), { target: { value: 'Sesiune Vara' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(await within(dialog).findByText('Renamed to Sesiune Vara for every faculty.')).toBeTruthy()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('hides Manage sessions from secretaries when only the platform administrator manages sessions', async () => {
    vi.stubGlobal('fetch', server({}, { canName: false }))
    render(<ExamsApp />)
    await screen.findByText('Which faculty are you planning for?')
    expect(screen.queryByRole('button', { name: 'Manage sessions' })).toBeNull()
  })
})


describe('audit regression fixes', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('utcn-exam-faculty', 'AC')
    localStorage.setItem('utcn-exam-session-AC', '5')
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    setFaculty('')
  })

  it('prunes deleted unscheduled exams from ResultView and shows live Placed count', async () => {
    const staleDetail = {
      ...detail,
      exams: detail.exams.slice(0, 2),
      last_run: { ...detail.last_run, stats: { ...detail.last_run.stats, exams: 3, scheduled: 2 } }
    }
    vi.stubGlobal('fetch', server({ 'GET /sessions/5': () => respond(200, staleDetail) }))
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    fireEvent.click(screen.getByRole('button', { name: 'Plan', exact: true }))
    expect(await screen.findByText('2/2')).toBeTruthy()
    expect(screen.queryByText('Not scheduled (1)')).toBeNull()
  })

  it('offers Unfix on partially pinned ExamCard and Open Rooms for room_blocked', async () => {
    const partialDetail = {
      ...detail,
      exams: [
        exam(1, 'Algorithms', { pin: { slot: '11:00-14:00', room_id: null }, assignment: { slot: '11:00-14:00', room_id: 2 } }),
        exam(3, 'Electronics', { students: 140 })
      ],
      last_run: {
        ...detail.last_run,
        unscheduled: [{ exam_id: 3, subject: 'Electronics', code: 'room_blocked', reason: 'The suitable rooms (1) are blocked on the Rooms screen.' }]
      }
    }
    vi.stubGlobal('fetch', server({ 'GET /sessions/5': () => respond(200, partialDetail) }))
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    fireEvent.click(screen.getByRole('button', { name: 'Plan', exact: true }))
    const card = (await screen.findByText('Algorithms')).closest('.ep-exam-card')
    expect(within(card).getByRole('button', { name: 'Unfix' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Open Rooms' })).toBeTruthy()
  })

  it('keeps OverviewView Series filter synced after clearing Specialization', async () => {
    const list = [
      overviewExam(1, 'AC', 'CTI2-A', '2027-01-25', '08:00-11:00', { specialization: 'CTI', year: '2' }),
      overviewExam(2, 'AC', 'CTI2-B', '2027-01-26', '08:00-11:00', { specialization: 'CTI', year: '2' }),
      overviewExam(3, 'IE', 'ie-an1', '2027-01-25', '08:00-11:00')
    ]
    vi.stubGlobal('fetch', server({
      'GET /overview': () => respond(200, { exams: list, sessions: [], faculties: [{ code: 'AC', name: 'Automation' }, { code: 'IE', name: 'Electrical' }], slots: [] })
    }))
    localStorage.setItem('utcn-exam-view', 'overview')
    render(<ExamsApp />)
    fireEvent.change(await screen.findByLabelText('Period'), { target: { value: 'all' } })
    await screen.findByText('Series CTI2-A')
    fireEvent.change(screen.getByLabelText('Specialization filter'), { target: { value: 'CTI' } })
    fireEvent.change(screen.getByLabelText('Series filter'), { target: { value: 'CTI2-B' } })
    fireEvent.change(screen.getByLabelText('Specialization filter'), { target: { value: '' } })
    expect(screen.getByLabelText('Series filter').value).toBe('AC|CTI2-B')
    expect(screen.queryByText('Series CTI2-A')).toBeNull()
  })

  it('clears RoomsView capacity error when restoring original value', async () => {
    const allRooms = [
      { id: 1, name: 'UTCN - Baritiu - Sala 40', label: '40', building: 'Baritiu', capacity: 80, blocked: false, faculties: ['AC'], booked: {} }
    ]
    vi.stubGlobal('fetch', server({ 'GET /rooms': () => respond(200, { rooms: allRooms, slots: [] }) }))
    localStorage.setItem('utcn-exam-view', 'rooms')
    render(<ExamsApp />)
    const input = await screen.findByLabelText('Capacity of UTCN - Baritiu - Sala 40')
    fireEvent.change(input, { target: { value: '-5' } })
    fireEvent.blur(input)
    expect(await screen.findByText('Use a whole number')).toBeTruthy()
    fireEvent.change(input, { target: { value: '80' } })
    fireEvent.blur(input)
    expect(screen.queryByText('Use a whole number')).toBeNull()
  })

  it('syncs ?tab=exams in URL on mount', async () => {
    vi.stubGlobal('fetch', server())
    render(<ExamsApp />)
    await screen.findByText('Algorithms')
    expect(new URLSearchParams(window.location.search).get('tab')).toBe('exams')
  })
})


describe('shared sub-slot display', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('utcn-exam-faculty', 'AC')
    localStorage.setItem('utcn-exam-session-AC', '5')
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    setFaculty('')
  })

  it('renders stacked shared-slot ExamCards with exact sub-intervals across Plan, Exams, and All exams', async () => {
    const sharedDetail = {
      ...detail,
      exams: [
        exam(1, 'POO', { groups: ['30221', '30222'], assignment: { slot: '08:00-11:00', sub_slot: '08:00-09:30', room_id: 2 } }),
        exam(2, 'POO', { groups: ['30223'], assignment: { slot: '08:00-11:00', sub_slot: '09:30-11:00', room_id: 2 } }),
        exam(3, 'Databases', { assignment: { slot: '11:00-14:00', sub_slot: null, room_id: 1 } }),
      ],
    }
    const overExams = [
      overviewExam(2, 'AC', 'CTI2-A', '2027-01-26', '08:00-11:00', { subject: 'POO', sub_slot: '09:30-11:00' }),
      overviewExam(1, 'AC', 'CTI2-A', '2027-01-26', '08:00-11:00', { subject: 'POO', sub_slot: '08:00-09:30' }),
    ]
    vi.stubGlobal('fetch', server({
      'GET /sessions/5': () => respond(200, sharedDetail),
      'GET /overview': () => respond(200, { exams: overExams, sessions: [], faculties: [{ code: 'AC', name: 'Automation' }], slots: [] }),
    }))
    render(<ExamsApp />)
    await screen.findByText('08:00–09:30 · BT 503')
    expect(screen.getByText('09:30–11:00 · BT 503')).toBeTruthy()
    expect(screen.getByText('11:00–14:00 · 40')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Plan', exact: true }))
    expect((await screen.findAllByText('POO')).length).toBe(2)
    expect(screen.getByText('08:00–09:30')).toBeTruthy()
    expect(screen.getByText('09:30–11:00')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'All exams', exact: true }))
    fireEvent.change(await screen.findByLabelText('Period'), { target: { value: 'all' } })
    await screen.findByText('08:00–09:30')
    expect(screen.getByText('09:30–11:00')).toBeTruthy()
  })
})


describe('audit regression checks', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('utcn-exam-faculty', 'AC')
    localStorage.setItem('utcn-exam-session-AC', '5')
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    setFaculty('')
  })

  it('reloads OverviewView when sessionsVersion changes', async () => {
    let calls = 0
    vi.stubGlobal('fetch', server({
      'GET /sessions/5': () => respond(200, detail),
      'GET /overview': () => {
        calls += 1
        return respond(200, {
          exams: [],
          sessions: [],
          periods: calls === 1 ? [] : [{ id: 1, name: 'Winter 2027', date_from: '2027-01-25', date_to: '2027-01-29', faculties: [] }],
          faculties: [{ code: 'AC', name: 'Automation' }],
          slots: []
        })
      },
      'GET /periods': () => respond(200, { periods: [] }),
      'POST /periods': () => respond(200, {
        period: { id: 1, name: 'Winter 2027', date_from: '2027-01-25', date_to: '2027-01-29' },
        periods: [{ id: 1, name: 'Winter 2027', date_from: '2027-01-25', date_to: '2027-01-29', faculties: [] }]
      })
    }))
    render(<ExamsApp />)
    fireEvent.click(await screen.findByRole('button', { name: 'All exams', exact: true }))
    fireEvent.change(await screen.findByLabelText('Period'), { target: { value: 'all' } })
    await screen.findByText(/No exams/)
    const callsBefore = calls

    fireEvent.click(screen.getByRole('button', { name: 'Manage sessions' }))
    await screen.findByRole('dialog', { name: 'Exam sessions' })
    fireEvent.click(screen.getByRole('button', { name: /25/ }))
    fireEvent.click(screen.getByRole('button', { name: /29/ }))
    fireEvent.click(screen.getByRole('button', { name: /Create the session/ }))
    await screen.findByText(/created/)
    expect(calls).toBe(callsBefore + 1)
  })
})


describe('demo role switcher', () => {
  beforeEach(() => {
    localStorage.clear()
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    setFaculty('')
  })

  it('switches between Platform admin, Faculty secretary, and Normal user in demo mode', async () => {
    vi.stubGlobal('fetch', (url, opts = {}) => {
      const role = opts.headers?.['X-Demo-Role'] || 'admin'
      if (url.endsWith('/config')) {
        if (role === 'user') return Promise.resolve(respond(401, { error: 'Sign in' }))
        const isAdmin = role === 'admin'
        return Promise.resolve(respond(200, {
          faculties: [{ code: 'AC', name: 'Automation' }],
          slots: [],
          demo: true,
          can_name_sessions: isAdmin,
          can_manage_sessions: isAdmin,
          can_manage_rooms: isAdmin
        }))
      }
      return Promise.resolve(respond(200, {}))
    })

    render(<ExamsApp />)
    await screen.findByRole('region', { name: 'Demo view' })
    expect(screen.getByRole('button', { name: 'Manage sessions' })).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Faculty secretary' }))
    await screen.findByText(/Plans exams and reserves rooms/)
    expect(screen.queryByRole('button', { name: 'Manage sessions' })).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Normal user' }))
    await screen.findByRole('heading', { name: 'Exam schedule' })
    expect(screen.getByRole('link', { name: 'Staff sign in' })).toBeTruthy()
    expect(screen.getByRole('region', { name: 'Demo view' })).toBeTruthy()
  })
})


describe('outlook faculty lock', () => {
  beforeEach(() => {
    localStorage.clear()
    resetToken()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    setFaculty('')
  })

  it('locks secretary to their linked faculty and hides Manage faculties', async () => {
    vi.stubGlobal('fetch', (url) => {
      if (url.endsWith('/config')) {
        return Promise.resolve(respond(200, {
          faculties: [{ code: 'AC', name: 'Automation' }, { code: 'IE', name: 'Electrical' }],
          slots: [],
          demo: false,
          can_name_sessions: false,
          can_manage_faculties: false,
          locked_faculty: 'AC',
          user_email: 'secretariat.ac@utcluj.ro'
        }))
      }
      return Promise.resolve(respond(200, { periods: [] }))
    })
    render(<ExamsApp />)
    await screen.findByText('(secretariat.ac@utcluj.ro)')
    expect(screen.queryByLabelText('Your faculty')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Manage faculties' })).toBeNull()
  })
})


describe('ResultView hook stability', () => {
  it('transitions from detail=null to loaded detail without hook errors', () => {
    const { rerender } = render(
      <ResultView
        call={vi.fn()}
        config={{}}
        detail={null}
        setDetail={vi.fn()}
        sessionId={5}
        goToSession={vi.fn()}
        setSessionId={vi.fn()}
        setView={vi.fn()}
        fixExam={vi.fn()}
      />
    )
    expect(screen.getByText('Loading…')).toBeTruthy()
    rerender(
      <ResultView
        call={vi.fn()}
        config={{}}
        detail={detail}
        setDetail={vi.fn()}
        sessionId={5}
        goToSession={vi.fn()}
        setSessionId={vi.fn()}
        setView={vi.fn()}
        fixExam={vi.fn()}
      />
    )
    expect(screen.getByRole('button', { name: 'Run again' })).toBeTruthy()
  })
})


describe('SessionsDialog hide/show', () => {
  it('loads include_hidden=1 and toggles Hide/Show', async () => {
    let hidden = false
    const makePeriod = () => ({
      id: 3, name: 'Winter 2027', date_from: '2027-01-25', date_to: '2027-01-29',
      hidden, faculties: []
    })
    vi.stubGlobal('fetch', server({
      'GET /periods?include_hidden=1': () => respond(200, { periods: [makePeriod()] }),
      'POST /periods/3/hide': ({ body }) => {
        hidden = JSON.parse(body).hidden
        return respond(200, { period: makePeriod(), periods: [makePeriod()] })
      }
    }))
    render(<ExamsApp />)
    fireEvent.click(await screen.findByRole('button', { name: 'Manage sessions' }))
    const dialog = await screen.findByRole('dialog', { name: 'Exam sessions' })
    fireEvent.click(await within(dialog).findByRole('button', { name: /Hide Winter 2027/ }))
    await within(dialog).findByText('Hidden')
    expect(within(dialog).getByRole('button', { name: /Show Winter 2027/ })).toBeTruthy()
    vi.unstubAllGlobals()
  })
})


describe('CalendarExportDialog in OverviewView', () => {
  const makeExam = (id, series = 'CTI2-A') => ({
    id,
    faculty_code: 'AC',
    faculty_name: 'Automation',
    period_id: 1,
    session_name: 'Winter 2027',
    series,
    section: 'RO',
    specialization: 'CTI',
    year: 2,
    date: '2027-01-25',
    slot: '08:00-11:00',
    sub_slot: null,
    room: 'Sala 40',
    room_name: 'UTCN - Baritiu - Sala 40',
    building: 'Baritiu',
    subject: `Subject ${id}`,
    professor: 'Prof. Pop',
    groups: ['30221'],
    students: 30,
    duration: 120,
    spacing: 0,
    status: 'confirmed'
  })

  it('warns when > 15 unfiltered confirmed exams are shown', async () => {
    const exams = Array.from({ length: 16 }, (_, i) => makeExam(i + 1))
    vi.stubGlobal('fetch', server({
      'GET /public/overview?from=2027-01-01': () => respond(200, {
        exams,
        faculties: [{ code: 'AC', name: 'Automation' }],
        periods: [{ id: 1, name: 'Winter 2027', date_from: '2027-01-25', date_to: '2027-01-29' }],
        slots: ['08:00-11:00']
      })
    }))
    const { default: OverviewView } = await import('../plugins/exams/OverviewView')
    const call = async (path) => {
      const res = await fetch('/api/plugins/exam_scheduler' + path)
      return { ok: res.ok, status: res.status, data: await res.json() }
    }
    render(<OverviewView call={call} publicMode today="2027-01-01" />)
    const btn = await screen.findByRole('button', { name: 'Add to calendar (.ics)' })
    fireEvent.click(btn)
    const dialog = await screen.findByRole('dialog', { name: 'Add to calendar (.ics)' })
    expect(within(dialog).getByText(/confirmed exams shown right now/i)).toBeTruthy()
    expect(within(dialog).queryByRole('link', { name: /Download \.ics/ })).toBeNull()
    vi.unstubAllGlobals()
  })

  it('lets students uncheck exams and updates ids= in download href', async () => {
    const exams = [makeExam(10), makeExam(20)]
    vi.stubGlobal('fetch', server({
      'GET /public/overview?from=2027-01-01': () => respond(200, {
        exams,
        faculties: [{ code: 'AC', name: 'Automation' }],
        periods: [{ id: 1, name: 'Winter 2027', date_from: '2027-01-25', date_to: '2027-01-29' }],
        slots: ['08:00-11:00']
      })
    }))
    const { default: OverviewView } = await import('../plugins/exams/OverviewView')
    const call = async (path) => {
      const res = await fetch('/api/plugins/exam_scheduler' + path)
      return { ok: res.ok, status: res.status, data: await res.json() }
    }
    render(<OverviewView call={call} publicMode today="2027-01-01" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Add to calendar (.ics)' }))
    const dialog = await screen.findByRole('dialog', { name: 'Add to calendar (.ics)' })
    expect(within(dialog).getByText('2 of 2 confirmed exams selected')).toBeTruthy()
    const checkboxes = within(dialog).getAllByRole('checkbox')
    fireEvent.click(checkboxes[0])
    expect(within(dialog).getByText('1 of 2 confirmed exams selected')).toBeTruthy()
    const link = within(dialog).getByRole('link', { name: 'Download .ics (1)' })
    expect(link.getAttribute('href')).toContain('/public/overview.ics?')
    expect(link.getAttribute('href')).toContain('ids=20')
    vi.unstubAllGlobals()
  })
})

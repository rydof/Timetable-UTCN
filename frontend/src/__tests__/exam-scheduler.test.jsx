import React from 'react'
import {
  render,
  screen,
  fireEvent,
  waitFor,
  cleanup
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ExamSchedulerTab from '../plugins/installed/exam_scheduler/ExamSchedulerTab'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const BASE_SCENARIO = {
  id: 'standard_session',
  title: 'Standard Session (Multi-Room & Spacing)',
  exams: [
    {
      id: 'EX-01',
      subject: 'Algorithms',
      date: '2026-06-15',
      groups: ['30211'],
      professor: 'Prof. Popescu',
      students: 40,
      duration_minutes: 180,
      capacity_multiplier: 1,
      allow_multi_room: false,
      max_rooms: 1,
      required_equipment: []
    },
    {
      id: 'EX-02',
      subject: 'Operating Systems',
      date: '2026-06-15',
      groups: ['30221'],
      professor: 'Prof. Ionescu',
      students: 75,
      duration_minutes: 180,
      capacity_multiplier: 2,
      allow_multi_room: true,
      max_rooms: 2,
      required_equipment: []
    }
  ],
  rooms: [
    { id: 'Obs-202', building: 'Observator', capacity: 45, capacity_source: 'explicit', equipment: [], closed: false },
    { id: 'Obs-203', building: 'Observator', capacity: 45, capacity_source: 'explicit', equipment: [], closed: false },
    { id: 'P03', building: 'Baritiu', capacity: 80, capacity_source: 'utcn_catalog', equipment: [], closed: false }
  ],
  calendar: {
    start_date: '2026-06-15',
    end_date: '2026-06-15',
    dates: ['2026-06-15'],
    day_start: '08:00',
    day_end: '20:00',
    slot_step_minutes: 180
  }
}

describe('ExamSchedulerTab (English v2 UI)', () => {
  it('displays English validation errors before calling /solve', async () => {
    const fetchMock = vi.fn(async (url) => {
      if (String(url).endsWith('/scenarios')) {
        return { ok: true, status: 200, json: async () => ({ scenarios: [BASE_SCENARIO] }) }
      }
      if (String(url).endsWith('/validate')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            valid: false,
            errors: [{ message: 'Exam EX-01: student count must be a positive integer.' }]
          })
        }
      }
      return { ok: false, status: 500, json: async () => ({}) }
    })
    global.fetch = fetchMock

    render(<ExamSchedulerTab />)
    await screen.findByText('Standard Session (Multi-Room & Spacing)')

    fireEvent.click(screen.getByRole('tab', { name: 'Import & Availability' }))
    fireEvent.click(screen.getByRole('button', { name: 'Validate Data' }))

    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('student count must be a positive integer')
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith('/solve'))).toBe(false)
  })

  it('renders 3-hour slot board with multi-room & spaced badges and unscheduled reasons', async () => {
    global.fetch = vi.fn(async (url) => {
      if (String(url).endsWith('/scenarios')) {
        return { ok: true, status: 200, json: async () => ({ scenarios: [BASE_SCENARIO] }) }
      }
      if (String(url).endsWith('/solve')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            status: 'ok',
            optimal: true,
            scheduled: [
              {
                exam_id: 'EX-02',
                subject: 'Operating Systems',
                groups: ['30221'],
                professor: 'Prof. Ionescu',
                students: 75,
                capacity_multiplier: 2,
                effective_seats: 76,
                date: '2026-06-15',
                start: '08:00',
                end: '11:00',
                room_ids: ['Obs-202', 'Obs-203'],
                room_id: 'Obs-202 + Obs-203',
                building: 'Observator',
                pinned: false,
                diff: 'unchanged',
                previous: null
              }
            ],
            unscheduled: [
              {
                exam_id: 'EX-24',
                subject: 'Large Exam',
                date: '2026-06-15',
                groups: ['30212'],
                students: 110,
                capacity_multiplier: 2,
                reasons: ['No single open room fits 220 required seats.']
              }
            ],
            stats: {
              total_exams: 2,
              scheduled_count: 1,
              unscheduled_count: 1,
              multi_room_count: 1,
              spaced_count: 1,
              changes_count: 0
            }
          })
        }
      }
      return { ok: false, status: 500, json: async () => ({}) }
    })

    render(<ExamSchedulerTab />)
    await screen.findByText('Standard Session (Multi-Room & Spacing)')

    fireEvent.click(screen.getByRole('button', { name: 'Generate Schedule' }))
    await screen.findByText('Obs-202 + Obs-203')
    expect(screen.getByText('2× spacing')).toBeTruthy()
    expect(screen.getByText('2 rooms')).toBeTruthy()
    expect(screen.getByText('08:00 – 11:00')).toBeTruthy()
    expect(screen.getByText(/No single open room fits 220 required seats/)).toBeTruthy()
  })

  it('supports pin, reject hour/building, and re-run with diff highlights', async () => {
    let solveBody2 = null
    let solveCall = 0
    global.fetch = vi.fn(async (url, init) => {
      if (String(url).endsWith('/scenarios')) {
        return { ok: true, status: 200, json: async () => ({ scenarios: [BASE_SCENARIO] }) }
      }
      if (String(url).endsWith('/solve')) {
        solveCall += 1
        if (solveCall === 1) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              status: 'ok',
              optimal: true,
              scheduled: [
                {
                  exam_id: 'EX-01',
                  subject: 'Algorithms',
                  groups: ['30211'],
                  professor: 'Prof. Popescu',
                  students: 40,
                  capacity_multiplier: 1,
                  date: '2026-06-15',
                  start: '08:00',
                  end: '11:00',
                  room_ids: ['P03'],
                  room_id: 'P03',
                  building: 'Baritiu',
                  pinned: false,
                  diff: 'unchanged',
                  previous: null
                }
              ],
              unscheduled: [],
              stats: { total_exams: 1, scheduled_count: 1, unscheduled_count: 0, multi_room_count: 0, spaced_count: 0, changes_count: 0 }
            })
          }
        }
        solveBody2 = JSON.parse(init.body)
        return {
          ok: true,
          status: 200,
          json: async () => ({
            status: 'ok',
            optimal: true,
            scheduled: [
              {
                exam_id: 'EX-01',
                subject: 'Algorithms',
                groups: ['30211'],
                professor: 'Prof. Popescu',
                students: 40,
                capacity_multiplier: 1,
                date: '2026-06-15',
                start: '11:00',
                end: '14:00',
                room_ids: ['Obs-202'],
                room_id: 'Obs-202',
                building: 'Observator',
                pinned: false,
                diff: 'both_changed',
                previous: { date: '2026-06-15', start: '08:00', end: '11:00', room_id: 'P03', building: 'Baritiu' }
              }
            ],
            unscheduled: [],
            stats: { total_exams: 1, scheduled_count: 1, unscheduled_count: 0, multi_room_count: 0, spaced_count: 0, changes_count: 1 }
          })
        }
      }
      return { ok: false, status: 500, json: async () => ({}) }
    })

    render(<ExamSchedulerTab />)
    await screen.findByText('Standard Session (Multi-Room & Spacing)')

    fireEvent.click(screen.getByRole('button', { name: 'Generate Schedule' }))
    await screen.findByText('Algorithms')

    fireEvent.click(screen.getByRole('button', { name: 'Reject Hour' }))
    fireEvent.click(screen.getByRole('button', { name: 'Reject Building' }))
    fireEvent.click(screen.getByRole('button', { name: /Re-run Scheduler/ }))

    await screen.findByText('Time & room changed')
    expect(screen.getByText(/Was: 08:00–11:00, Baritiu P03/)).toBeTruthy()
    expect(solveBody2.rejections).toEqual([
      { exam_id: 'EX-01', start: '08:00' },
      { exam_id: 'EX-01', building: 'Baritiu' }
    ])
  })

  it('handles 409 invalid_pins and recovers via Unpin Invalid & Re-run', async () => {
    let solveCall = 0
    global.fetch = vi.fn(async (url) => {
      if (String(url).endsWith('/scenarios')) {
        return { ok: true, status: 200, json: async () => ({ scenarios: [BASE_SCENARIO] }) }
      }
      if (String(url).endsWith('/solve')) {
        solveCall += 1
        if (solveCall === 1) {
          return {
            ok: false,
            status: 409,
            json: async () => ({
              status: 'invalid_pins',
              invalid_pins: [{ exam_id: 'EX-01', reasons: ['Room P03 is closed.'] }]
            })
          }
        }
        return {
          ok: true,
          status: 200,
          json: async () => ({
            status: 'ok',
            optimal: true,
            scheduled: [],
            unscheduled: [],
            stats: { total_exams: 2, scheduled_count: 0, unscheduled_count: 2, multi_room_count: 0, spaced_count: 0, changes_count: 0 }
          })
        }
      }
      return { ok: false, status: 500, json: async () => ({}) }
    })

    render(<ExamSchedulerTab />)
    await screen.findByText('Standard Session (Multi-Room & Spacing)')

    fireEvent.click(screen.getByRole('button', { name: 'Generate Schedule' }))
    await screen.findByText(/Room P03 is closed/)

    fireEvent.click(screen.getByRole('button', { name: 'Unpin Invalid & Re-run' }))
    await waitFor(() => {
      expect(screen.queryByText(/Room P03 is closed/)).toBeNull()
    })
  })

  it('edits room faculty access, adds a room, and saves via PUT /rooms-config', async () => {
    let savedPayload = null
    global.fetch = vi.fn(async (url, init) => {
      if (String(url).endsWith('/scenarios')) {
        return { ok: true, status: 200, json: async () => ({ scenarios: [BASE_SCENARIO] }) }
      }
      if (String(url).endsWith('/rooms-config') && init?.method === 'PUT') {
        savedPayload = JSON.parse(init.body)
        return { ok: true, status: 200, json: async () => ({ ok: true }) }
      }
      if (String(url).endsWith('/rooms-config')) {
        return { ok: true, status: 200, json: async () => ({ faculties: ['AC', 'ETTI'], room_overrides: {} }) }
      }
      return { ok: false, status: 500, json: async () => ({}) }
    })

    render(<ExamSchedulerTab />)
    await screen.findByText('Standard Session (Multi-Room & Spacing)')

    fireEvent.click(screen.getByRole('tab', { name: 'Rooms & Faculty Access' }))
    fireEvent.change(screen.getByLabelText('New room ID'), { target: { value: 'B-999' } })
    fireEvent.click(screen.getByRole('button', { name: '+ Add Room' }))
    await screen.findByText('B-999')

    fireEvent.click(screen.getByRole('button', { name: /Save Room & Faculty Rules/ }))
    await screen.findByText(/Room & faculty rules saved to database/)
    expect(savedPayload.rooms.some((r) => r.id === 'B-999')).toBe(true)
  })
})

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
  id: 'full_session',
  title: 'Sesiunea completă',
  exams: [
    {
      id: 'EX-01',
      subject: 'Algoritmi',
      groups: ['30211'],
      professor: 'Prof. Popescu',
      students: 40,
      duration_minutes: 120,
      required_equipment: []
    },
    {
      id: 'EX-02',
      subject: 'Baze de Date',
      groups: ['30221'],
      professor: 'Prof. Ionescu',
      students: 35,
      duration_minutes: 120,
      required_equipment: []
    }
  ],
  rooms: [
    { id: 'D-101', building: 'Baritiu', capacity: 60, equipment: [] },
    { id: 'D-204', building: 'Baritiu', capacity: 80, equipment: [] }
  ],
  calendar: {
    start_date: '2026-06-15',
    end_date: '2026-06-19',
    dates: ['2026-06-15', '2026-06-16'],
    day_start: '08:00',
    day_end: '18:00',
    slot_step_minutes: 60
  }
}

describe('ExamSchedulerTab', () => {
  it('displays Romanian validation errors before calling /solve', async () => {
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
            errors: [{ message: 'Examenul EX-01: numărul de studenți trebuie să fie un întreg pozitiv.' }]
          })
        }
      }
      return { ok: false, status: 500, json: async () => ({}) }
    })
    global.fetch = fetchMock

    render(<ExamSchedulerTab />)
    await screen.findByText('Sesiunea completă')

    fireEvent.click(screen.getByRole('button', { name: 'Validează datele' }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('numărul de studenți trebuie să fie un întreg pozitiv')
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith('/solve'))).toBe(false)
  })

  it('renders day-by-day schedule and separate unscheduled panel with Romanian reason', async () => {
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
                exam_id: 'EX-01',
                subject: 'Algoritmi',
                groups: ['30211'],
                professor: 'Prof. Popescu',
                students: 40,
                date: '2026-06-15',
                start: '08:00',
                end: '10:00',
                room_id: 'D-101',
                building: 'Baritiu',
                pinned: false,
                diff: 'unchanged',
                previous: null
              }
            ],
            unscheduled: [
              {
                exam_id: 'EX-24',
                subject: 'Sisteme Mari',
                groups: ['30212'],
                students: 110,
                reasons: ['Nicio sală deschisă nu are capacitate suficientă (110 studenți > maxim 80 locuri).']
              }
            ],
            stats: {
              total_exams: 2,
              scheduled_count: 1,
              unscheduled_count: 1,
              same_day_penalty: 0,
              changes_count: 0
            }
          })
        }
      }
      return { ok: false, status: 500, json: async () => ({}) }
    })

    render(<ExamSchedulerTab />)
    await screen.findByText('Sesiunea completă')

    fireEvent.click(screen.getByRole('button', { name: 'Generează orarul' }))
    await screen.findByText('Orar propus pe zile')
    expect(screen.getByText('2026-06-15')).toBeTruthy()
    expect(screen.getByText(/Nicio sală deschisă nu are capacitate suficientă/)).toBeTruthy()
  })

  it('supports pin, close room, and recalculate with diff highlights', async () => {
    let solveCall = 0
    global.fetch = vi.fn(async (url) => {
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
                  subject: 'Algoritmi',
                  groups: ['30211'],
                  professor: 'Prof. Popescu',
                  students: 40,
                  date: '2026-06-15',
                  start: '08:00',
                  end: '10:00',
                  room_id: 'D-101',
                  pinned: false,
                  diff: 'unchanged',
                  previous: null
                },
                {
                  exam_id: 'EX-02',
                  subject: 'Baze de Date',
                  groups: ['30221'],
                  professor: 'Prof. Ionescu',
                  students: 35,
                  date: '2026-06-15',
                  start: '08:00',
                  end: '10:00',
                  room_id: 'D-204',
                  pinned: false,
                  diff: 'unchanged',
                  previous: null
                }
              ],
              unscheduled: [],
              stats: { total_exams: 2, scheduled_count: 2, unscheduled_count: 0, same_day_penalty: 0, changes_count: 0 }
            })
          }
        }
        return {
          ok: true,
          status: 200,
          json: async () => ({
            status: 'ok',
            optimal: true,
            scheduled: [
              {
                exam_id: 'EX-01',
                subject: 'Algoritmi',
                groups: ['30211'],
                professor: 'Prof. Popescu',
                students: 40,
                date: '2026-06-15',
                start: '08:00',
                end: '10:00',
                room_id: 'D-101',
                pinned: true,
                diff: 'unchanged',
                previous: { date: '2026-06-15', start: '08:00', end: '10:00', room_id: 'D-101' }
              },
              {
                exam_id: 'EX-02',
                subject: 'Baze de Date',
                groups: ['30221'],
                professor: 'Prof. Ionescu',
                students: 35,
                date: '2026-06-16',
                start: '10:00',
                end: '12:00',
                room_id: 'D-101',
                pinned: false,
                diff: 'both_changed',
                previous: { date: '2026-06-15', start: '08:00', end: '10:00', room_id: 'D-204' }
              }
            ],
            unscheduled: [],
            stats: { total_exams: 2, scheduled_count: 2, unscheduled_count: 0, same_day_penalty: 0, changes_count: 1 }
          })
        }
      }
      return { ok: false, status: 500, json: async () => ({}) }
    })

    render(<ExamSchedulerTab />)
    await screen.findByText('Sesiunea completă')

    fireEvent.click(screen.getByRole('button', { name: 'Generează orarul' }))
    await screen.findByText('Algoritmi (EX-01)')

    // Pin EX-01
    const pinButtons = screen.getAllByRole('button', { name: 'Fixează' })
    fireEvent.click(pinButtons[0])

    // Close D-204
    const closeButtons = screen.getAllByRole('button', { name: 'Închide sala' })
    fireEvent.click(closeButtons[1])

    // Recalculate
    fireEvent.click(screen.getByRole('button', { name: 'Recalculează orarul' }))
    await screen.findByText('Oră și sală schimbate')
    expect(screen.getByText(/Anterior: 2026-06-15 08:00–10:00, sala D-204/)).toBeTruthy()
  })

  it('handles 409 invalid_pins and unlocks on click', async () => {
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
              invalid_pins: [{ exam_id: 'EX-01', reasons: ['Sala D-101 este închisă.'] }]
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
            stats: { total_exams: 2, scheduled_count: 0, unscheduled_count: 2, same_day_penalty: 0, changes_count: 0 }
          })
        }
      }
      return { ok: false, status: 500, json: async () => ({}) }
    })

    render(<ExamSchedulerTab />)
    await screen.findByText('Sesiunea completă')

    fireEvent.click(screen.getByRole('button', { name: 'Generează orarul' }))
    await screen.findByText(/Sala D-101 este închisă/)

    fireEvent.click(screen.getByRole('button', { name: 'Deblochează și recalculează' }))
    await waitFor(() => {
      expect(screen.queryByText(/Sala D-101 este închisă/)).toBeNull()
    })
  })
})

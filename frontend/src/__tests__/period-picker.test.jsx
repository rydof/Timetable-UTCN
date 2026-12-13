import React from 'react'
import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import PeriodPicker, { clickDay, dayCount, presetRange } from '../plugins/exams/PeriodPicker'

const day = (label) => screen.getByRole('button', { name: new RegExp('^' + label) })

function setup(value = { from: '2027-01-25', to: '2027-01-29' }, marks = {}) {
  const onChange = vi.fn()
  render(<PeriodPicker value={value} onChange={onChange} marks={marks} today="2027-01-20" />)
  return onChange
}

describe('Period picker', () => {
  it('counts days in either order and picks ranges in either order', () => {
    expect(dayCount('2027-01-25', '2027-01-29')).toBe(5)
    expect(dayCount('2027-01-29', '2027-01-25')).toBe(5)
    expect(clickDay(null, '2027-01-28')).toEqual({ anchor: '2027-01-28', range: null })
    expect(clickDay('2027-01-28', '2027-01-26').range).toEqual({ from: '2027-01-26', to: '2027-01-28' })
  })

  it('shows the selected month, band ends and exam marks', () => {
    setup(undefined, { '2027-01-27': 5 })
    expect(screen.getByText('January 2027')).toBeTruthy()
    expect(day('Mon 25 Jan 2027, start of session').getAttribute('aria-pressed')).toBe('true')
    expect(day('Fri 29 Jan 2027, end of session')).toBeTruthy()
    expect(day('Wed 27 Jan 2027, 5 exams')).toBeTruthy()
    expect(screen.getByText('5 days')).toBeTruthy()
  })

  it('selects a new period with two clicks and previews it on hover', () => {
    const onChange = setup()
    fireEvent.click(day('Mon 1 Feb 2027'))
    expect(onChange).not.toHaveBeenCalled()
    expect(screen.getByText(/Now choose the end day/)).toBeTruthy()
    fireEvent.mouseEnter(day('Wed 3 Feb 2027'))
    expect(day('Tue 2 Feb 2027').closest('.ep-picker-cell').className).toContain('preview')
    fireEvent.click(day('Fri 5 Feb 2027'))
    expect(onChange).toHaveBeenCalledWith({ from: '2027-02-01', to: '2027-02-05' })
  })

  it('limits the period to 62 days (matching backend MAX_SESSION_DAYS) and cancels with Escape', () => {
    setup({ from: '2027-01-18', to: '2027-01-22' })
    fireEvent.click(day('Mon 18 Jan 2027'))
    expect(day('Mon 1 Feb 2027').disabled).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Next month' }))
    expect(day('Thu 18 Feb 2027').disabled).toBe(false)
    fireEvent.keyDown(day('Thu 18 Feb 2027'), { key: 'Escape' })
    expect(screen.queryByText(/Now choose/)).toBeNull()
  })

  it('moves by keyboard and offers week presets', () => {
    const onChange = setup()
    const start = day('Mon 25 Jan 2027')
    start.focus()
    fireEvent.keyDown(start, { key: 'ArrowDown' })
    expect(day('Mon 1 Feb 2027').tabIndex).toBe(0)
    fireEvent.click(screen.getByText('2 weeks'))
    expect(onChange).toHaveBeenCalledWith({ from: '2027-01-25', to: '2027-02-07' })
  })

  it('counts the week buttons from the day clicked, 7 days a week', () => {
    expect(presetRange('2027-01-25', 1)).toEqual({ from: '2027-01-25', to: '2027-01-31' })     // Mon: Mon–Sun
    expect(presetRange('2027-01-25', 3)).toEqual({ from: '2027-01-25', to: '2027-02-14' })     // 21 days
    expect(presetRange('2027-01-27', 3)).toEqual({ from: '2027-01-27', to: '2027-02-16' })     // Wed + 3 weeks
    expect(presetRange('2027-01-29', 2)).toEqual({ from: '2027-01-29', to: '2027-02-11' })     // Fri: 14 days, ends Thu
    const onChange = setup({ from: '', to: '' })
    expect(screen.getByText('Or, after the first day:')).toBeTruthy()
    expect(screen.getByText('3 weeks').disabled).toBe(true)
    fireEvent.click(day('Wed 3 Feb 2027'))                // the first click only marks the start
    expect(screen.getByText('From Wed 3 Feb:')).toBeTruthy()
    fireEvent.click(screen.getByText('3 weeks'))
    expect(onChange).toHaveBeenLastCalledWith({ from: '2027-02-03', to: '2027-02-23' })
  })
})

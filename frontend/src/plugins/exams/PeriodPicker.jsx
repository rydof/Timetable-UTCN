import React, { useEffect, useMemo, useRef, useState } from 'react'
import Icon from '../../Icon'
import { addLocalDays, localDateStr } from '../../lib'

export const MAX_DAYS = 31
const WEEKDAYS = ['M', 'T', 'W', 'T', 'F', 'S', 'S']

// Noon avoids skipping or repeating dates on daylight-saving changes.
export function toDate(iso) {
  return new Date(iso + 'T12:00:00')
}

/** Days from `a` to `b`, both included, in either order. */
export function dayCount(a, b) {
  return Math.abs(Math.round((toDate(b) - toDate(a)) / 86400000)) + 1
}

function shiftMonth(month, n) {
  const d = toDate(month + '-01')
  d.setMonth(d.getMonth() + n)
  return localDateStr(d).slice(0, 7)
}

function mondayOf(iso) {
  const d = toDate(iso)
  return localDateStr(addLocalDays(d, -((d.getDay() + 6) % 7)))
}

/**
 * Range selection like Google Calendar: the first click picks the start, the
 * second the end (either order). Returns { anchor, range } where `range` is
 * set only once both ends are chosen.
 */
export function clickDay(anchor, day) {
  if (!anchor) return { anchor: day, range: null }
  const [from, to] = anchor <= day ? [anchor, day] : [day, anchor]
  return { anchor: null, range: { from, to } }
}

// Built by hand: browsers disagree on commas in "Mon 25 Jan 2027".
// "N weeks" from the chosen day: N × 7 days counted from it, ending on the
// Friday before when that lands on a weekend (no exams on Saturday/Sunday).
export function presetRange(start, weeks) {
  const end = addLocalDays(toDate(start), Math.min(7 * weeks, MAX_DAYS) - 1)
  const back = { 6: 1, 0: 2 }[end.getDay()] || 0
  const last = localDateStr(addLocalDays(end, -back))
  return { from: start, to: last < start ? start : last }
}

function formatShort(iso, withYear) {
  const d = toDate(iso)
  const part = (options) => d.toLocaleDateString('en-GB', options)
  return [part({ weekday: 'short' }), d.getDate(), part({ month: 'short' }),
    withYear ? d.getFullYear() : ''].join(' ').trim()
}

export default function PeriodPicker({ value, onChange, marks = {}, today }) {
  const todayIso = today || localDateStr(new Date())
  const from = value?.from || ''
  const to = value?.to || ''
  const [month, setMonth] = useState(() => (from || todayIso).slice(0, 7))
  const [anchor, setAnchor] = useState(null)
  const [hover, setHover] = useState(null)
  const [focus, setFocus] = useState(from || todayIso)
  const gridRef = useRef(null)

  // Follow period changes made elsewhere (loading another dataset).
  useEffect(() => {
    if (from) {
      setMonth(from.slice(0, 7))
      setFocus(from)
    }
  }, [from])

  // Keep keyboard focus on the focused day when it moves.
  useEffect(() => {
    const grid = gridRef.current
    if (!grid || !grid.contains(document.activeElement)) return
    grid.querySelector(`[data-day="${focus}"]`)?.focus()
  }, [focus, month])

  const days = useMemo(() => {
    const start = mondayOf(month + '-01')
    return Array.from({ length: 42 }, (_, i) => localDateStr(addLocalDays(toDate(start), i)))
  }, [month])

  // The band shown: the preview while choosing, otherwise the saved period.
  let lo = from
  let hi = to
  if (anchor) {
    const other = hover || anchor
    ;[lo, hi] = anchor <= other ? [anchor, other] : [other, anchor]
  }
  const tooFar = (day) => Boolean(anchor) && dayCount(anchor, day) > MAX_DAYS
  const outOfOrder = from && to && to < from

  function choose(day) {
    if (tooFar(day)) return
    const next = clickDay(anchor, day)
    setAnchor(next.anchor)
    setHover(null)
    setFocus(day)
    if (next.range) onChange(next.range)
  }

  function moveFocus(day) {
    setFocus(day)
    if (day.slice(0, 7) !== month) setMonth(day.slice(0, 7))
    if (anchor) setHover(day)
  }

  function onKeyDown(event) {
    const steps = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }
    if (event.key in steps) {
      event.preventDefault()
      moveFocus(localDateStr(addLocalDays(toDate(focus), steps[event.key])))
    } else if (event.key === 'PageUp' || event.key === 'PageDown') {
      event.preventDefault()
      const d = toDate(focus)
      d.setMonth(d.getMonth() + (event.key === 'PageUp' ? -1 : 1))
      moveFocus(localDateStr(d))
    } else if (event.key === 'Home' || event.key === 'End') {
      event.preventDefault()
      const monday = mondayOf(focus)
      moveFocus(event.key === 'Home' ? monday : localDateStr(addLocalDays(toDate(monday), 6)))
    } else if (event.key === 'Escape' && anchor) {
      event.preventDefault()
      setAnchor(null)
      setHover(null)
    }
  }

  // From the day just clicked, or the start already chosen.
  const presetStart = anchor || from

  function preset(weeks) {
    setAnchor(null)
    setHover(null)
    onChange(presetRange(presetStart, weeks))
  }

  const title = toDate(month + '-01').toLocaleDateString('en-GB', {
    month: 'long',
    year: 'numeric'
  })
  const count = from && to && !outOfOrder ? dayCount(from, to) : 0
  const sameYear = from.slice(0, 4) === to.slice(0, 4)

  return (
    <section className="ep-picker" aria-label="Session period">
      <div className="ep-picker-head">
        <strong aria-live="polite">{title}</strong>
        <div className="ep-picker-nav">
          <button
            type="button"
            className="ep-today"
            onClick={() => moveFocus(todayIso)}
          >
            Today
          </button>
          <button
            type="button"
            className="icon-control"
            aria-label="Previous month"
            onClick={() => setMonth((m) => shiftMonth(m, -1))}
          >
            <Icon name="chevron" className="flip" size={14} />
          </button>
          <button
            type="button"
            className="icon-control"
            aria-label="Next month"
            onClick={() => setMonth((m) => shiftMonth(m, 1))}
          >
            <Icon name="chevron" size={14} />
          </button>
        </div>
      </div>

      <div
        className={'ep-picker-grid' + (anchor ? ' choosing' : '')}
        ref={gridRef}
        onKeyDown={onKeyDown}
        onMouseLeave={() => setHover(null)}
      >
        {WEEKDAYS.map((d, i) => (
          <span key={i} className="ep-picker-weekday" aria-hidden="true">
            {d}
          </span>
        ))}
        {days.map((day, i) => {
          const inRange = lo && hi && day >= lo && day <= hi
          const isStart = inRange && day === lo
          const isEnd = inRange && day === hi
          const outside = day.slice(0, 7) !== month
          const weekend = i % 7 >= 5
          const disabled = tooFar(day)
          const exams = marks[day] || 0
          const cell =
            'ep-picker-cell' +
            (inRange ? ' in-range' : '') +
            (isStart ? ' start' : '') +
            (isEnd ? ' end' : '') +
            (anchor ? ' preview' : '') +
            (i % 7 === 0 ? ' row-start' : '') +
            (i % 7 === 6 ? ' row-end' : '')
          const label =
            formatShort(day, true) +
            (isStart ? ', start of session' : '') +
            (isEnd ? ', end of session' : '') +
            (exams ? `, ${exams} exam${exams === 1 ? '' : 's'}` : '')
          return (
            <div key={day} className={cell}>
              <button
                type="button"
                data-day={day}
                tabIndex={day === focus ? 0 : -1}
                aria-label={label}
                aria-pressed={Boolean(inRange)}
                aria-current={day === todayIso ? 'date' : undefined}
                disabled={disabled}
                title={exams ? `${exams} exam${exams === 1 ? '' : 's'} planned` : undefined}
                className={
                  (outside ? 'outside ' : '') +
                  (weekend ? 'weekend ' : '') +
                  (day === todayIso ? 'today' : '')
                }
                onClick={() => choose(day)}
                onMouseEnter={() => anchor && setHover(day)}
                onFocus={() => anchor && setHover(day)}
              >
                {toDate(day).getDate()}
                {exams > 0 && (
                  <span className="ep-picker-dots" aria-hidden="true">
                    {Array.from({ length: Math.min(exams, 3) }, (_, k) => (
                      <i key={k} />
                    ))}
                  </span>
                )}
              </button>
            </div>
          )
        })}
      </div>

      <div className="ep-picker-foot">
        {anchor ? (
          <p className="ep-picker-hint" role="status">
            Now choose the {hover && hover < anchor ? 'start' : 'end'} day (at most{' '}
            {MAX_DAYS} days). <kbd>Esc</kbd> cancels.
          </p>
        ) : count ? (
          <p className="ep-picker-range">
            <strong>
              {formatShort(from, !sameYear)} – {formatShort(to, true)}
            </strong>
            <span>
              {count} day{count === 1 ? '' : 's'}
            </span>
          </p>
        ) : (
          <p className="ep-picker-hint">Click the first day of the session, then the last.</p>
        )}
        <div className="ep-picker-presets">
          <span className="ep-picker-presets-label">
            {presetStart ? `From ${formatShort(presetStart, false)}:` : 'Click the first day, then:'}
          </span>
          {[1, 2, 3].map((weeks) => (
            <button
              key={weeks}
              type="button"
              className="ep-chip"
              onClick={() => preset(weeks)}
              disabled={!presetStart}
              title={presetStart ? `${weeks} week${weeks === 1 ? '' : 's'} from ${formatShort(presetStart, true)}` : undefined}
            >
              {weeks} week{weeks === 1 ? '' : 's'}
            </button>
          ))}
        </div>
      </div>
    </section>
  )
}

import React, { useEffect, useMemo, useState } from 'react'
import AddExamDialog from './AddExamDialog'
import { ask } from './ConfirmDialog'
import FavoritesPicker from './FavoritesPicker'
import ImportBox from './ImportBox'
import SessionBar from './SessionBar'
import SessionPicker from './SessionPicker'
import StatusBadge from './StatusBadge'
import {
  MANUAL_FILE,
  SECTION_NAMES,
  choiceText,
  examStatus,
  examsByDay,
  formatDay,
  groupsText,
  matches,
  placeOf,
  placedMessage,
  plural,
  roomChoices,
  seatsOf,
  slotText,
  spacingText,
  takenAllDay,
  takenBy
} from './examLib'

const FILTERS = [
  ['all', 'All'],
  ['attention', 'Need attention'],
  ['fixed', 'Fixed by me'],
  ['confirmed', 'Confirmed']
]

function filterExam(filter, exam, run) {
  const status = examStatus(exam, run)
  if (filter === 'attention') return status === 'unscheduled' || status === 'not_planned'
  if (filter === 'fixed') return Boolean(exam.pin) && !exam.confirmed
  if (filter === 'confirmed') return status === 'confirmed'
  return true
}

function ExamTable({ call, detail, setDetail, focusExam, clearFocus }) {
  const { session, exams, rooms, slots, last_run: run } = detail
  const taken = detail.taken || []
  const roomById = useMemo(() => new Map(rooms.map((r) => [r.id, r])), [rooms])
  const roomOrder = useMemo(() => new Map(rooms.map((r, i) => [r.id, i])), [rooms])
  const roomName = (id) => {
    const room = roomById.get(id)
    return room ? room.label || room.name : '?'
  }
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(null)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [flash, setFlash] = useState(null)
  const [adding, setAdding] = useState(false)
  const [editingExam, setEditingExam] = useState(null)
  const [notice, setNotice] = useState('')
  const ttBusy = detail.timetable_busy || []
  const ttBusyAt = (date, slot, roomId) =>
    ttBusy.find((b) => b.date === date && b.slot === slot && b.room_id === roomId)

  // "Fix it" on the Plan screen: show that exam, scroll to it and highlight it.
  useEffect(() => {
    if (!focusExam) return undefined
    setQuery('')
    setFilter('all')
    setFlash(focusExam)
    clearFocus?.()
    const frame = window.requestAnimationFrame(() =>
      document.getElementById(`ep-exam-${focusExam}`)?.scrollIntoView?.({ block: 'center' })
    )
    const timer = window.setTimeout(() => setFlash(null), 4000)
    return () => {
      window.cancelAnimationFrame(frame)
      window.clearTimeout(timer)
    }
  }, [focusExam]) // eslint-disable-line react-hooks/exhaustive-deps

  async function post(exam, path, body) {
    setSaving(exam.id)
    const res = await call(`/sessions/${session.id}${path}`, body)
    setSaving(null)
    if (res.ok) {
      setDetail(res.data.detail || res.data)
      const said = placedMessage(exam.subject, res.data.placed, roomName)
      setError(said?.error ? said.text : '')
      setNotice(said && !said.error ? said.text : '')
    } else setError(`${exam.subject}: ${res.data?.error || 'not saved.'}`)
  }
  const pin = (exam, change) =>
    post(exam, `/exams/${exam.id}/pin`, {
      slot: exam.pin?.slot || null,
      room_id: exam.pin?.room_id || null,
      ...change
    })
  const favorite = (exam, roomId, on) => post(exam, `/exams/${exam.id}/favorite`, { room_id: roomId, on })

  async function remove(exam) {
    const body = [
      exam.confirmed
        ? 'Its room is reserved: deleting the exam releases it for the other faculties.'
        : 'What you fixed for it and its place in the plan go with it.'
    ]
    if (exam.source_file !== MANUAL_FILE)
      body.push(`It comes back if ${exam.source_file} is uploaded again with this exam in it.`)
    const ok = await ask({
      title: `Delete ${exam.subject} (${groupsText(exam)}, ${formatDay(exam.date)})?`,
      body,
      confirm: 'Delete the exam',
      tone: 'danger'
    })
    if (ok) await post(exam, `/exams/${exam.id}/delete`, {})
  }

  // A new exam: show it, scroll to it and highlight it.
  function added(examId) {
    setQuery('')
    setFilter('all')
    setFlash(examId)
    window.requestAnimationFrame(() =>
      document.getElementById(`ep-exam-${examId}`)?.scrollIntoView?.({ block: 'center' })
    )
    window.setTimeout(() => setFlash(null), 4000)
  }

  const addButton = (
    <button type="button" className="btn ep-add-exam-btn" onClick={() => setAdding(true)}>
      + Add an exam
    </button>
  )
  const dialog = (adding || editingExam) && (
    <AddExamDialog
      call={call}
      session={session}
      exams={exams}
      professors={detail.professors || []}
      exam={editingExam}
      setDetail={setDetail}
      onClose={() => {
        setAdding(false)
        setEditingExam(null)
      }}
      onAdded={added}
    />
  )

  if (!exams.length) {
    return (
      <div className="ep-empty">
        <p>
          <strong>No exams yet.</strong>
        </p>
        <p className="ep-hint">
          Upload the files from the heads of series above; their exams will be listed here. Or add them one by
          one.
        </p>
        {addButton}
        {dialog}
      </div>
    )
  }

  const counts = Object.fromEntries(FILTERS.map(([id]) => [id, exams.filter((e) => filterExam(id, e, run)).length]))
  const shown = exams.filter(
    (e) =>
      filterExam(filter, e, run) &&
      matches(query, e.subject, e.professor, e.series || '', e.groups, e.specialization || '', e.source_file)
  )
  const days = examsByDay(shown)

  return (
    <div className="ep-card">
      <div className="ep-card-head">
        <h3>Exams ({exams.length})</h3>
        {addButton}
      </div>
      {dialog}
      <p className="ep-hint">
        The planner chooses the interval and room. To decide yourself, <strong>fix</strong> an interval,
        a room or both: they are kept on every run. ★ Favourite rooms are tried first for this subject
        and professor, in every session.
      </p>
      <div className="ep-toolbar">
        <input
          type="search"
          value={query}
          placeholder="Search subject, professor, series or group"
          onChange={(e) => setQuery(e.target.value)}
          aria-label="Search exams"
        />
        <div className="ep-chips" role="group" aria-label="Show">
          {FILTERS.map(([id, label]) => (
            <button
              key={id}
              type="button"
              className={'ep-chip' + (filter === id ? ' on' : '') + (id === 'attention' && counts[id] ? ' warn' : '')}
              aria-pressed={filter === id}
              onClick={() => setFilter(id)}
            >
              {label} <span className="ep-chip-count">{counts[id]}</span>
            </button>
          ))}
        </div>
      </div>
      {detail.broken_bookings?.length > 0 && (
        <div className="ep-issues error" role="alert">
          <strong>Some confirmed rooms are no longer valid:</strong>
          <ul>
            {detail.broken_bookings.map((b) => (
              <li key={b.exam_id}>
                <span className="ep-where">{b.subject}:</span> {b.reason}. Retract on Plan and run again.
              </li>
            ))}
          </ul>
        </div>
      )}
      {error && (
        <p className="ep-banner error" role="alert">
          {error}
          <button type="button" className="ep-dismiss" aria-label="Dismiss" onClick={() => setError('')}>
            ×
          </button>
        </p>
      )}
      {notice && (
        <p className="ep-banner" role="status">
          {notice}
          <button type="button" className="ep-dismiss" aria-label="Dismiss" onClick={() => setNotice('')}>
            ×
          </button>
        </p>
      )}
      {shown.length === 0 ? (
        <div className="ep-empty ep-empty-inline">
          <p>No exam matches.</p>
          <button
            type="button"
            className="btn"
            onClick={() => {
              setQuery('')
              setFilter('all')
            }}
          >
            Show all exams
          </button>
        </div>
      ) : (
        <div className="ep-table-wrap">
          <table className="ep-table ep-exam-table">
            <thead>
              <tr>
                <th>Exam</th>
                <th>Who sits it</th>
                <th>Seats</th>
                <th>Fixed interval</th>
                <th>Fixed room</th>
                <th>Favourite rooms</th>
                <th>Plan</th>
              </tr>
            </thead>
            {days.map(([date, dayExams]) => (
              <tbody key={date}>
                <tr className="ep-day-row">
                  <th colSpan={7} scope="rowgroup">
                    {formatDay(date)} <span className="ep-hint">· {plural(dayExams.length, 'exam')}</span>
                  </th>
                </tr>
                {dayExams.map((exam) => {
                  const place = placeOf(exam)
                  const status = examStatus(exam, run)
                  const reason = run?.unscheduled?.find((u) => u.exam_id === exam.id)?.reason
                  const locked = Boolean(exam.confirmed)
                  // All faculty rooms; those that cannot hold this exam are listed but disabled.
                  const choices = roomChoices(rooms, exam, [exam.pin?.room_id, ...exam.favorites])
                  // Favourites: the same room order for every exam (as on the Rooms screen).
                  const order = (c) => roomOrder.get(c.id) ?? rooms.length
                  const favChoices = [...choices].sort((a, b) => order(a) - order(b))
                  const lockText = 'Confirmed: retract it on the Plan screen to change it'
                  return (
                    <tr
                      key={exam.id}
                      id={`ep-exam-${exam.id}`}
                      className={
                        (exam.pin ? 'pinned' : '') +
                        (flash === exam.id ? ' ep-flash' : '') +
                        (saving === exam.id ? ' ep-saving' : '')
                      }
                    >
                      <td>
                        <strong>{exam.subject}</strong>
                        <span className="ep-sub">
                          {exam.professor}
                          {exam.section ? ` · ${SECTION_NAMES[exam.section] || exam.section} section` : ''}
                          {exam.specialization ? ` · ${exam.specialization}` : ''}
                          {exam.year ? ` · year ${exam.year}` : ''}
                        </span>
                        <span className="ep-sub ep-exam-actions">
                          {exam.source_file === MANUAL_FILE && <span className="ep-badge">Added by hand</span>}
                          <button
                            type="button"
                            className="ep-link"
                            disabled={saving === exam.id}
                            onClick={() => setEditingExam(exam)}
                            aria-label={`Edit ${exam.subject}`}
                          >
                            Edit
                          </button>
                          <button
                            type="button"
                            className="ep-link ep-danger-link"
                            disabled={saving === exam.id}
                            onClick={() => remove(exam)}
                            aria-label={`Delete ${exam.subject}`}
                          >
                            Delete
                          </button>
                        </span>
                      </td>
                      <td>
                        {groupsText(exam)}
                        {exam.groups.length > 0 && exam.series && <span className="ep-sub">series {exam.series}</span>}
                      </td>
                      <td
                        className="ep-nowrap"
                        title={exam.spacing > 0 ? `${exam.students} students, ${spacingText(exam)}` : undefined}
                      >
                        {seatsOf(exam)}
                        {exam.spacing > 0 && (
                          <span className="ep-sub">
                            {exam.students} st. · {spacingText(exam)}
                          </span>
                        )}
                      </td>
                      <td>
                        <select
                          value={exam.pin?.slot || ''}
                          disabled={locked || saving === exam.id}
                          title={locked ? lockText : undefined}
                          aria-label={`Fixed interval for ${exam.subject}`}
                          className={'ep-pick ep-pick-slot' + (exam.pin?.slot ? ' ep-set' : '')}
                          onChange={(e) => pin(exam, { slot: e.target.value || null })}
                        >
                          <option value="">Any</option>
                          {slots.map((s) => {
                            // With a fixed room: intervals where others confirmed it or Timetable booked it are off.
                            const by = exam.pin?.room_id ? takenBy(taken, exam.date, s, exam.pin.room_id) : null
                            const tt = exam.pin?.room_id ? ttBusyAt(exam.date, s, exam.pin.room_id) : null
                            return (
                              <option key={s} value={s} disabled={Boolean(by || tt) && exam.pin?.slot !== s}>
                                {slotText(s)}
                                {by ? ` · confirmed by ${by}` : tt ? ' · booked in Timetable' : ''}
                              </option>
                            )
                          })}
                        </select>
                      </td>
                      <td>
                        <select
                          value={exam.pin?.room_id || ''}
                          disabled={locked || saving === exam.id}
                          title={locked ? lockText : undefined}
                          aria-label={`Fixed room for ${exam.subject}`}
                          className={'ep-pick ep-pick-room' + (exam.pin?.room_id ? ' ep-set' : '')}
                          onChange={(e) => pin(exam, { room_id: Number(e.target.value) || null })}
                        >
                          <option value="">Any</option>
                          {choices.map((c) => {
                            // Confirmed by others or booked in Timetable at the fixed interval (or all day).
                            const by = exam.pin?.slot
                              ? takenBy(taken, exam.date, exam.pin.slot, c.id)
                              : takenAllDay(taken, exam.date, slots, c.id)
                                ? 'others all day'
                                : null
                            const tt = exam.pin?.slot ? ttBusyAt(exam.date, exam.pin.slot, c.id) : null
                            const why = c.reason || (by ? `confirmed by ${by}` : tt ? 'booked in Timetable' : '')
                            return (
                              <option key={c.id} value={c.id} disabled={Boolean(why) && exam.pin?.room_id !== c.id}>
                                {choiceText({ ...c, reason: why })}
                              </option>
                            )
                          })}
                        </select>
                        {exam.pin && !locked && (
                          <button
                            type="button"
                            className="ep-link ep-clear"
                            onClick={() => pin(exam, { slot: null, room_id: null })}
                            aria-label={`Unfix ${exam.subject}`}
                          >
                            Unfix
                          </button>
                        )}
                      </td>
                      <td>
                        <FavoritesPicker
                          exam={exam}
                          choices={favChoices}
                          roomName={roomName}
                          onToggle={(roomId, on) => favorite(exam, roomId, on)}
                        />
                      </td>
                      <td className="ep-plan-cell">
                        <StatusBadge status={status} reason={reason} />
                        {place && (
                          <span className="ep-sub ep-nowrap">
                            {slotText(place.sub_slot || place.slot)} · {roomName(place.room_id)}
                          </span>
                        )}
                        {reason && <span className="ep-sub ep-reason">{reason}</span>}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            ))}
          </table>
        </div>
      )}
    </div>
  )
}

export default function SessionView(props) {
  const { detail, setSessionId, goToResult, setView } = props
  if (!props.sessionId) return <SessionPicker {...props} />
  if (!detail)
    return (
      <div className="ep-empty">
        <p>Loading the session…</p>
      </div>
    )
  return (
    <div className="ep-stack">
      <SessionBar
        detail={detail}
        setSessionId={setSessionId}
        setView={setView}
        call={props.call}
        setDetail={props.setDetail}
        canRename={Boolean(props.config?.can_name_sessions)}
        actions={
          detail.exams.length > 0 && (
            <button type="button" className="btn primary" onClick={goToResult}>
              Go to the plan →
            </button>
          )
        }
      />
      <ImportBox key={detail.session.id} {...props} />
      <ExamTable key={detail.session.id} {...props} />
    </div>
  )
}

import React, { useEffect, useMemo, useRef, useState } from 'react'
import { ask } from './ConfirmDialog'
import SessionBar from './SessionBar'
import { href } from './examApi'
import {
  agoText,
  changeText,
  examsByDay,
  formatDay,
  groupsText,
  periodText,
  placeOf,
  placedMessage,
  plural,
  seatsOf,
  sessionSteps,
  slotText,
  spacingText
} from './examLib'

const ExamCard = React.memo(function ExamCard({ exam, room, roomName, actions, busy }) {
  const confirmed = Boolean(exam.confirmed)
  const fullPin = exam.pin && exam.pin.slot && exam.pin.room_id
  const partialPin = exam.pin && !fullPin
  const pinLabel = fullPin ? 'Fixed' : exam.pin?.slot ? 'Time fixed' : 'Room fixed'
  return (
    <div
      className={
        'ep-exam-card' +
        (confirmed ? ' confirmed' : '') +
        (exam.pin ? ' pinned' : '') +
        (exam.change ? ' changed' : '')
      }
    >
      <div className="ep-card-title">
        <strong>{exam.subject}</strong>
        {placeOf(exam)?.sub_slot && (
          <span className="ep-sub-slot">{slotText(placeOf(exam).sub_slot)}</span>
        )}
      </div>
      <span className="ep-sub">
        {exam.professor} · {groupsText(exam)}
      </span>
      <span className="ep-sub">
        {seatsOf(exam)}/{room.capacity} seats
        {exam.spacing > 0 ? ` · ${spacingText(exam)}` : ''}
      </span>
      {exam.change && <span className="ep-change">{changeText(exam.change, roomName)}</span>}
      <div className="ep-card-actions">
        {confirmed && <span className="ep-badge confirmed">Confirmed</span>}
        {!confirmed && exam.pin && <span className="ep-badge pinned">{pinLabel}</span>}
        {!confirmed && !exam.pin && <span className="ep-legend-draft">Draft</span>}
        {confirmed ? (
          <button
            type="button"
            className="ep-link"
            disabled={busy}
            title="Release this room so the exam can be moved"
            onClick={() => actions.retract([exam.id], exam.subject)}
          >
            Retract
          </button>
        ) : fullPin ? (
          <button
            type="button"
            className="ep-link"
            disabled={busy}
            title="Let the planner move this exam again"
            onClick={() => actions.pin(exam, null, null)}
          >
            Unfix
          </button>
        ) : (
          <>
            {partialPin && (
              <button
                type="button"
                className="ep-link"
                disabled={busy}
                title="Let the planner move this exam again"
                onClick={() => actions.pin(exam, null, null)}
              >
                Unfix
              </button>
            )}
            <button
              type="button"
              className="ep-link"
              disabled={busy}
              title="Reserve this room for your faculty"
              onClick={() => actions.confirm([exam.id], exam.subject)}
            >
              Confirm
            </button>
            <button
              type="button"
              className="ep-link"
              disabled={busy}
              title="Keep this exam in this interval and room on the next runs"
              onClick={() => actions.pin(exam, placeOf(exam).slot, room.id)}
            >
              Fix here
            </button>
          </>
        )}
      </div>
    </div>
  )
})

const INTERVAL_COLUMN = 104 // px, as .ep-slot
const MIN_ROOM_COLUMN = 120

function RoomHeads({ rooms }) {
  return (
    <tr>
      <th>Interval</th>
      {rooms.map((r) => (
        <th key={r.id}>
          {r.label || r.name}
          <span className="ep-sub">{r.capacity} seats</span>
        </th>
      ))}
    </tr>
  )
}

function DayGrid({ date, exams, rooms, slots, roomName, actions, busy }) {
  const head = useRef(null)
  const placed = exams.filter(placeOf)
  const dayDrafts = exams.filter((e) => e.assignment && !e.confirmed)
  const used = rooms.filter((r) => placed.some((e) => placeOf(e).room_id === r.id))
  if (!used.length)
    return (
      <section className="ep-day-grid" id={`ep-day-${date}`} aria-label={formatDay(date)}>
        <h4>
          {formatDay(date)}
          <span>0 of {exams.length} exams placed</span>
        </h4>
      </section>
    )
  const at = (slot, roomId) =>
    placed
      .filter((e) => placeOf(e).slot === slot && placeOf(e).room_id === roomId)
      .sort((a, b) => (placeOf(a).sub_slot || '').localeCompare(placeOf(b).sub_slot || '') || a.id - b.id)
  // Room columns never narrower than a card; past that the grid (and its
  // header with it) scrolls sideways.
  const width = { minWidth: `${INTERVAL_COLUMN + used.length * MIN_ROOM_COLUMN}px` }
  return (
    <section className="ep-day-grid" id={`ep-day-${date}`} aria-label={formatDay(date)}>
      <h4>
        {formatDay(date)}
        <span>
          {placed.length} of {exams.length} exams placed
          {dayDrafts.length > 0 && (
            <>
              {' · '}
              <button
                type="button"
                className="ep-link ep-no-print"
                disabled={busy}
                onClick={() => actions.confirm(dayDrafts.map((e) => e.id), formatDay(date))}
              >
                Confirm day ({dayDrafts.length})
              </button>
            </>
          )}
        </span>
      </h4>
      {/* The rooms stay in view while the day scrolls past: a copy of the
          header row sticks under the page header, and follows the grid when
          it scrolls sideways (the grid's own header is there for readers). */}
      <div className="ep-grid-head" ref={head} aria-hidden="true">
        <table className="ep-grid-table" style={width}>
          <thead>
            <RoomHeads rooms={used} />
          </thead>
        </table>
      </div>
      <div
        className="ep-table-wrap ep-grid-wrap"
        onScroll={(e) => {
          if (head.current) head.current.scrollLeft = e.currentTarget.scrollLeft
        }}
      >
        <table className="ep-grid-table" style={width}>
          <thead className="ep-grid-head-hidden">
            <RoomHeads rooms={used} />
          </thead>
          <tbody>
            {slots.map((slot) => (
              <tr key={slot}>
                <th scope="row" className="ep-slot">
                  {slotText(slot)}
                </th>
                {used.map((room) => {
                  const cellExams = at(slot, room.id)
                  return (
                    <td key={room.id}>
                      {cellExams.length > 0 && (
                        <div className="ep-cell-stack">
                          {cellExams.map((exam) => (
                            <ExamCard key={exam.id} exam={exam} room={room} roomName={roomName} actions={actions} busy={busy} />
                          ))}
                        </div>
                      )}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

// How far down the page's own sticky header reaches: the room headers of the
// plan stick just below it (0 when the page has none).
function usePageHeaderHeight() {
  const [height, setHeight] = useState(0)
  useEffect(() => {
    const header = document.querySelector('.header')
    if (!header) return undefined
    const measure = () => {
      const pos = window.getComputedStyle(header).position
      setHeight(pos === 'sticky' || pos === 'fixed' ? header.getBoundingClientRect().height : 0)
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return undefined
    const observer = new ResizeObserver(measure)
    observer.observe(header)
    return () => observer.disconnect()
  }, [])
  return height
}

export default function ResultView({ call, config, detail, setDetail, sessionId, goToSession, setSessionId, setView, fixExam }) {
  const [busy, setBusy] = useState('')
  const [message, setMessage] = useState(null)
  const [invalid, setInvalid] = useState([])
  const headerHeight = usePageHeaderHeight()
  const [conflicts, setConflicts] = useState([])
  const roomById = useMemo(() => new Map((detail?.rooms || []).map((r) => [r.id, r])), [detail?.rooms])

  useEffect(() => {
    setMessage(null)
    setInvalid([])
    setConflicts([])
  }, [sessionId])

  if (!sessionId) {
    return (
      <div className="ep-empty">
        <p>
          <strong>No session open.</strong>
        </p>
        <p className="ep-hint">Choose a session (or create one) on the Exams screen first.</p>
        <button type="button" className="btn primary" onClick={goToSession}>
          Choose a session
        </button>
      </div>
    )
  }
  if (!detail) return <div className="ep-empty"><p>Loading…</p></div>

  const { session, exams, rooms, slots, last_run: run } = detail
  const roomName = (id) => {
    const room = roomById.get(id)
    return room ? room.label || room.name : 'a room no longer in the list'
  }
  const planned = exams.filter((e) => e.assignment && !e.confirmed).length
  const confirmedCount = exams.filter((e) => e.confirmed).length
  const placedCount = exams.filter(placeOf).length
  const withFavorites = exams.filter((e) => (e.favorites || []).length > 0).length
  const inFavorites = exams.filter((e) => {
    const p = placeOf(e)
    return p && (e.favorites || []).includes(p.room_id)
  }).length
  const examById = new Map(exams.map((e) => [e.id, e]))
  const unscheduled = (run?.status === 'ok' ? run.unscheduled : []).filter((u) => {
    const ex = examById.get(u.exam_id)
    return ex && !placeOf(ex)
  })
  const steps = sessionSteps(detail)
  const notPlanned = steps.counts.not_planned

  async function act(path, body, name) {
    setBusy(name)
    const res = await call(`/sessions/${session.id}${path}`, body)
    setBusy('')
    if (res.data?.detail) setDetail(res.data.detail)
    return res
  }

  const actions = {
    pin: async (exam, slot, roomId) => {
      const res = await act(`/exams/${exam.id}/pin`, { slot, room_id: roomId }, 'pin')
      if (res.ok) {
        setDetail(res.data)
        const said = placedMessage(exam.subject, res.data.placed, roomName)
        if (said) setMessage(said)
      } else setMessage({ error: true, text: res.data?.error || 'The exam could not be fixed.' })
    },
    confirm: (examIds, label) => confirmPlan(examIds, label),
    retract: async (examIds, subject) => {
      const ok = await ask(
        examIds
          ? {
              title: `Release the room of ${subject || 'this exam'}?`,
              body: 'Other faculties can then take it. The exam stays in the plan as a draft until you run the planner again.',
              confirm: 'Release the room',
              tone: 'danger'
            }
          : {
              title: `Release all ${plural(confirmedCount, 'confirmed room')}?`,
              body: 'Other faculties can then take them. The exams stay in the plan as drafts until you run the planner again.',
              confirm: 'Release all',
              tone: 'danger'
            }
      )
      if (!ok) return
      const res = await act('/retract', examIds ? { exam_ids: examIds } : {}, 'retract')
      if (res.ok) {
        setMessage({ text: `Released ${plural(res.data.retracted, 'room')}. Run the planner again to update the plan.` })
        setInvalid((list) => (examIds ? list.filter((i) => !examIds.includes(i.exam_id)) : []))
      } else setMessage({ error: true, text: res.data?.error || 'The rooms could not be released.' })
    }
  }

  async function runPlan() {
    setMessage(null)
    setConflicts([])
    const res = await act('/run', {}, 'run')
    if (res.status === 409) {
      setInvalid(res.data.run.invalid)
      setMessage({ error: true, text: 'Some fixed exams can no longer be kept. Nothing was moved; unfix or retract them, then run again.' })
    } else if (!res.ok) {
      setMessage({ error: true, text: res.data?.error || 'The plan could not be computed.' })
    } else {
      setInvalid([])
      const r = res.data.run
      const left = r.status === 'ok' ? r.stats.exams - r.stats.scheduled : 0
      setMessage({
        text:
          r.status === 'empty'
            ? 'This session has no exams yet.'
            : `Plan updated: ${r.stats.scheduled} of ${r.stats.exams} exams placed` +
              (r.stats.moved ? `, ${r.stats.moved} moved since the last run` : '') +
              (left ? `. ${plural(left, 'exam')} could not be placed: see why below.` : '. Check it, then confirm to reserve the rooms.')
      })
    }
  }

  async function confirmPlan(examIds = null, label = null) {
    const count = examIds ? examIds.length : planned
    const ok = await ask({
      title: label
        ? `Reserve ${plural(count, 'room')} for ${label}?`
        : `Reserve ${plural(count, 'room')} for ${session.faculty_code}?`,
      body: [
        'No other faculty can take them until you retract them.',
        ...(!examIds && notPlanned
          ? [`${plural(notPlanned, 'exam')} added since the last run will not be included: run the planner again first to place them.`]
          : [])
      ],
      confirm: 'Reserve the rooms'
    })
    if (!ok) return
    const res = await act('/confirm', examIds ? { exam_ids: examIds } : {}, 'confirm')
    if (res.ok) {
      setConflicts(res.data.conflicts)
      setMessage({
        error: res.data.conflicts.length > 0,
        text:
          `Reserved ${plural(res.data.booked, 'room')}` +
          (res.data.conflicts.length ? `; ${res.data.conflicts.length} could not be reserved (see below).` : '.')
      })
    } else setMessage({ error: true, text: res.data?.error || 'The rooms could not be reserved.' })
  }

  const invalidById = Object.fromEntries(invalid.map((i) => [i.exam_id, i]))
  const days = examsByDay(exams)
  const actionsBar = (
    <>
      <button
        id="ep-run"
        type="button"
        className={'btn' + (steps.next === 'run' || !run ? ' primary' : '')}
        disabled={!!busy || !exams.length}
        onClick={runPlan}
        title="Give every exam an interval and a room. Fixed and confirmed exams stay where they are."
      >
        {busy === 'run' ? 'Planning…' : run ? 'Run again' : 'Run the planner'}
      </button>
      <button
        id="ep-confirm"
        type="button"
        className={'btn' + (steps.next === 'confirm' ? ' primary' : '')}
        disabled={!!busy || !planned}
        onClick={() => confirmPlan()}
        title="Reserve the planned rooms for your faculty"
      >
        {busy === 'confirm' ? 'Confirming…' : `Confirm${planned ? ` (${planned})` : ''}`}
      </button>
      <button
        type="button"
        className="btn ghost"
        disabled={!!busy || !confirmedCount}
        onClick={() => actions.retract(null)}
        title="Release all of this session's room bookings"
      >
        Retract all{confirmedCount ? ` (${confirmedCount})` : ''}
      </button>
      <a className="btn ghost" href={href(`/sessions/${session.id}/export.csv`)}>
        Export CSV
      </a>
    </>
  )

  return (
    <div className="ep-stack ep-result" style={{ '--ep-sticky-top': `${headerHeight}px` }}>
      <SessionBar
        detail={detail}
        setSessionId={setSessionId}
        setView={setView}
        actions={actionsBar}
        call={call}
        setDetail={setDetail}
        canRename={Boolean(config?.can_name_sessions)}
      />
      <p className="ep-print-only ep-print-title">
        {session.name ? `${session.name} · ` : `Exams ${session.faculty_code} · `}
        {periodText(session.date_from, session.date_to)}
      </p>

      {run?.status === 'ok' && (
        <dl className="ep-stats" aria-label="Plan summary">
          <div>
            <dt>Placed</dt>
            <dd>
              {placedCount}/{exams.length}
            </dd>
          </div>
          <div>
            <dt>Confirmed</dt>
            <dd>
              {confirmedCount}/{exams.length}
            </dd>
          </div>
          <div>
            <dt>Moved since last run</dt>
            <dd>{run.stats.moved}</dd>
          </div>
          <div>
            <dt>In a favourite room</dt>
            <dd>
              {inFavorites}/{withFavorites}
            </dd>
          </div>
          <div className="ep-stats-note">
            <dt>Last run</dt>
            <dd title={run.ran_at}>{agoText(run.ran_at)}</dd>
          </div>
        </dl>
      )}

      {detail.broken_bookings?.length > 0 && (
        <div className="ep-issues error" role="alert">
          <strong>Some confirmed rooms are no longer valid:</strong>
          <ul>
            {detail.broken_bookings.map((b) => (
              <li key={b.exam_id}>
                <span className="ep-where">{b.subject}:</span> {b.reason}. Retract and run again to move it.
              </li>
            ))}
          </ul>
        </div>
      )}

      {message && (
        <p className={'ep-banner' + (message.error ? ' error' : '')} role={message.error ? 'alert' : 'status'}>
          {message.text}
          <button type="button" className="ep-dismiss" aria-label="Dismiss" onClick={() => setMessage(null)}>
            ×
          </button>
        </p>
      )}

      {run && notPlanned > 0 && (
        <p className="ep-banner warning" role="status">
          {plural(notPlanned, 'exam')} {notPlanned === 1 ? 'was' : 'were'} imported after the last run and{' '}
          {notPlanned === 1 ? 'is' : 'are'} not in the plan yet.{' '}
          <button type="button" className="ep-link" disabled={!!busy} onClick={runPlan}>
            Run again
          </button>
        </p>
      )}

      {conflicts.length > 0 && (
        <div className="ep-issues error" role="alert">
          <strong>Taken by another faculty in the meantime:</strong>
          <ul>
            {conflicts.map((c) => (
              <li key={c.exam_id}>
                <span className="ep-where">{c.subject}:</span> {c.message}
              </li>
            ))}
          </ul>
        </div>
      )}

      {invalid.length > 0 && (
        <div className="ep-issues error" role="alert">
          <strong>Fixed exams that can no longer be kept</strong>
          <p className="ep-hint">Nothing was moved. Unfix or retract each of them, then run again.</p>
          <ul>
            {invalid.map((item) => {
              const exam = exams.find((e) => e.id === item.exam_id)
              return (
                <li key={item.exam_id}>
                  <span className="ep-where">{item.subject}:</span> {item.reasons.join(' ')}{' '}
                  {item.kind === 'confirmed' ? (
                    <button
                      type="button"
                      className="btn"
                      onClick={() => actions.retract([item.exam_id], item.subject)}
                    >
                      Retract booking
                    </button>
                  ) : (
                    exam && (
                      <button
                        type="button"
                        className="btn"
                        onClick={async () => {
                          await actions.pin(exam, null, null)
                          setInvalid((list) => list.filter((i) => i.exam_id !== item.exam_id))
                        }}
                      >
                        Unfix
                      </button>
                    )
                  )}
                </li>
              )
            })}
          </ul>
        </div>
      )}

      {!run ? (
        <div className="ep-empty">
          {exams.length ? (
            <>
              <p>
                <strong>Ready to plan {plural(exams.length, 'exam')}.</strong>
              </p>
              <p className="ep-hint">
                The planner gives each exam an interval and a free room that is big enough, keeps
                what you fixed and avoids rooms other faculties confirmed. Nothing is reserved until
                you confirm.
              </p>
              <button type="button" className="btn primary" disabled={!!busy} onClick={runPlan}>
                {busy === 'run' ? 'Planning…' : 'Run the planner'}
              </button>
            </>
          ) : (
            <>
              <p>
                <strong>No exams to plan yet.</strong>
              </p>
              <button type="button" className="btn primary" onClick={goToSession}>
                Upload the files
              </button>
            </>
          )}
        </div>
      ) : (
        <>
          {unscheduled.length > 0 && (
            <div className="ep-card ep-unscheduled">
              <h4>Not scheduled ({unscheduled.length})</h4>
              <p className="ep-hint">
                These exams have no room yet. Fix the cause (for example a bigger room on the Rooms
                screen, or another fixed interval), then run again.
              </p>
              <ul>
                {unscheduled.map((u) => {
                  const exam = exams.find((e) => e.id === u.exam_id)
                  return (
                    <li key={u.exam_id}>
                      <div>
                        <strong>{u.subject}</strong>
                        {exam && (
                          <span className="ep-sub">
                            {formatDay(exam.date)} · {exam.professor} · {groupsText(exam)} · {seatsOf(exam)} seats
                          </span>
                        )}
                        <p>{u.reason}</p>
                      </div>
                      {['no_rooms', 'no_capacity', 'capacity', 'room_blocked'].includes(u.code) && setView && (
                        <button type="button" className="btn ep-no-print" onClick={() => setView('rooms')}>
                          Open Rooms
                        </button>
                      )}
                      {exam && fixExam && (
                        <button type="button" className="btn ep-no-print" onClick={() => fixExam(exam.id)}>
                          Show in the list
                        </button>
                      )}
                    </li>
                  )
                })}
              </ul>
            </div>
          )}
          {days.length > 1 && (
            <nav className="ep-day-nav ep-no-print" aria-label="Jump to a day">
              {days.map(([date, dayExams]) => {
                const placedCount = dayExams.filter(placeOf).length
                return (
                  <a key={date} href={`#ep-day-${date}`} className={'ep-chip' + (placedCount < dayExams.length ? ' warn' : '')}>
                    {formatDay(date)}{' '}
                    <span className="ep-chip-count">
                      {placedCount}/{dayExams.length}
                    </span>
                  </a>
                )
              })}
            </nav>
          )}
          <p className="ep-legend ep-no-print">
            <span className="ep-badge confirmed">Confirmed</span> room reserved ·{' '}
            <span className="ep-badge pinned">Fixed</span> kept on every run · <span className="ep-legend-draft">Draft</span>{' '}
            proposed, not reserved · <span className="ep-change">Moved</span> changed since the last run
          </p>
          {days.map(([date, dayExams]) => (
            <DayGrid
              key={date}
              date={date}
              exams={dayExams.filter((e) => !invalidById[e.id] || placeOf(e))}
              rooms={rooms}
              slots={slots}
              roomName={roomName}
              actions={actions}
              busy={!!busy}
            />
          ))}
        </>
      )}
    </div>
  )
}

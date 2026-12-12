import React, { useMemo, useState } from 'react'

const SLOT_WINDOWS = [
  { start: '08:00', end: '11:00', label: '08:00 – 11:00' },
  { start: '11:00', end: '14:00', label: '11:00 – 14:00' },
  { start: '14:00', end: '17:00', label: '14:00 – 17:00' },
  { start: '17:00', end: '20:00', label: '17:00 – 20:00' }
]

const DIFF_LABELS = {
  time_changed: 'Time changed',
  room_changed: 'Room changed',
  both_changed: 'Time & room changed',
  newly_scheduled: 'Newly scheduled'
}

export default function ScheduleView({
  scheduled = [],
  unscheduled = [],
  pinnedIds = new Set(),
  onTogglePin,
  onRejectHour,
  onRejectBuilding
}) {
  const [selectedDay, setSelectedDay] = useState('ALL')

  const dates = useMemo(() => {
    const set = new Set(scheduled.map((s) => s.date).filter(Boolean))
    return Array.from(set).sort()
  }, [scheduled])

  const visibleDates =
    selectedDay === 'ALL' || !dates.includes(selectedDay) ? dates : [selectedDay]

  return (
    <div className="es-board-wrap">
      {dates.length > 0 && (
        <div className="es-day-filter" role="group" aria-label="Filter by exam day">
          <button
            type="button"
            className={'es-pill ' + (selectedDay === 'ALL' ? 'is-active' : '')}
            aria-pressed={selectedDay === 'ALL'}
            onClick={() => setSelectedDay('ALL')}
          >
            All Days ({dates.length})
          </button>
          {dates.map((d) => (
            <button
              key={d}
              type="button"
              className={'es-pill ' + (selectedDay === d ? 'is-active' : '')}
              aria-pressed={selectedDay === d}
              onClick={() => setSelectedDay(d)}
            >
              {d}
            </button>
          ))}
        </div>
      )}

      {visibleDates.map((d) => {
        const dayItems = scheduled.filter((s) => s.date === d)
        return (
          <section key={d} className="es-day-section" aria-label={`Schedule for ${d}`}>
            <header className="es-day-header">
              <h3 className="mono">{d}</h3>
              <span className="es-day-count">{dayItems.length} exams</span>
            </header>
            <div className="es-slot-grid">
              {SLOT_WINDOWS.map((slot) => {
                const slotItems = dayItems.filter((s) => s.start === slot.start)
                return (
                  <div key={slot.start} className="es-slot-col">
                    <div className="es-slot-head mono">{slot.label}</div>
                    <div className="es-slot-cards">
                      {slotItems.length === 0 ? (
                        <div className="es-slot-empty">No exams</div>
                      ) : (
                        slotItems.map((item) => {
                          const isPinned = pinnedIds.has(item.exam_id) || item.pinned
                          const diffLabel = DIFF_LABELS[item.diff]
                          const roomList = item.room_ids && item.room_ids.length
                            ? item.room_ids
                            : [item.room_id]
                          return (
                            <article
                              key={item.exam_id}
                              className={
                                'es-exam-card ' +
                                (isPinned ? 'is-pinned ' : '') +
                                (diffLabel ? 'is-changed' : '')
                              }
                            >
                              <div className="es-card-top">
                                <span className="es-exam-id mono">
                                  {item.exam_id}
                                  {item.faculty ? ` · ${item.faculty}` : ''}
                                </span>
                                <div className="es-badges">
                                  {isPinned && (
                                    <span className="es-badge es-badge-pin">Pinned</span>
                                  )}
                                  {item.capacity_multiplier > 1 && (
                                    <span className="es-badge es-badge-space">
                                      {item.capacity_multiplier}× spacing
                                    </span>
                                  )}
                                  {roomList.length > 1 && (
                                    <span className="es-badge es-badge-multi">
                                      {roomList.length} rooms
                                    </span>
                                  )}
                                  {diffLabel && (
                                    <span className="es-badge es-badge-diff">
                                      {diffLabel}
                                    </span>
                                  )}
                                </div>
                              </div>

                              <h4 className="es-card-title">{item.subject}</h4>

                              <div className="es-card-loc">
                                <span className="es-building-tag">{item.building}</span>
                                <span className="es-rooms-tag mono">
                                  {roomList.join(' + ')}
                                </span>
                              </div>

                              <div className="es-card-meta">
                                <span>Groups: {(item.groups || []).join(', ')}</span>
                                <span>{item.professor}</span>
                                <span>
                                  {item.students} students
                                  {item.effective_seats
                                    ? ` (${item.effective_seats} eff. seats)`
                                    : ''}
                                </span>
                              </div>

                              {diffLabel && item.previous && (
                                <div className="es-prev-note">
                                  Was: {item.previous.start}–{item.previous.end},{' '}
                                  {item.previous.building ? `${item.previous.building} ` : ''}
                                  {item.previous.room_id ||
                                    (item.previous.room_ids || []).join(' + ')}
                                </div>
                              )}

                              <div className="es-card-actions">
                                <button
                                  type="button"
                                  className={'es-mini-btn ' + (isPinned ? 'is-active' : '')}
                                  onClick={() => onTogglePin(item)}
                                >
                                  {isPinned ? 'Unpin' : 'Pin'}
                                </button>
                                <button
                                  type="button"
                                  className="es-mini-btn"
                                  title="Professor cannot take this 3h slot"
                                  onClick={() => onRejectHour(item)}
                                >
                                  Reject Hour
                                </button>
                                <button
                                  type="button"
                                  className="es-mini-btn"
                                  title="Professor prefers a different building"
                                  onClick={() => onRejectBuilding(item)}
                                >
                                  Reject Building
                                </button>
                              </div>
                            </article>
                          )
                        })
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </section>
        )
      })}

      {unscheduled.length > 0 && (
        <section className="es-unscheduled" aria-label="Unscheduled exams">
          <h3>Unscheduled Exams ({unscheduled.length})</h3>
          <ul className="es-unscheduled-list">
            {unscheduled.map((u) => (
              <li key={u.exam_id} className="es-unscheduled-item">
                <div className="es-unscheduled-head">
                  <strong>
                    {u.subject} ({u.exam_id})
                  </strong>
                  <span className="mono">{u.date}</span>
                  <span>
                    Groups: {(u.groups || []).join(', ')} · {u.students} students
                    {u.capacity_multiplier > 1 ? ` (${u.capacity_multiplier}× spacing)` : ''}
                  </span>
                </div>
                <ul className="es-reasons-list">
                  {(u.reasons || []).map((r, idx) => (
                    <li key={idx}>{r}</li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

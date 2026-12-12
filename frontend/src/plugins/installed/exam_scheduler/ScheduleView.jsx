import React from 'react'

const DIFF_LABELS = {
  time_changed: 'Oră schimbată',
  room_changed: 'Sală schimbată',
  both_changed: 'Oră și sală schimbate',
  newly_scheduled: 'Nou programat'
}

export default function ScheduleView({
  scheduled = [],
  unscheduled = [],
  pinnedIds = new Set(),
  onTogglePin
}) {
  const byDate = scheduled.reduce((acc, item) => {
    const key = item.date || 'Necunoscut'
    if (!acc[key]) acc[key] = []
    acc[key].push(item)
    return acc
  }, {})
  const sortedDates = Object.keys(byDate).sort()

  return (
    <div className="es-results">
      {sortedDates.length > 0 && (
        <section className="es-days-section" aria-label="Orar pe zile">
          <h3>Orar propus pe zile</h3>
          <div className="es-days-grid">
            {sortedDates.map((d) => (
              <div key={d} className="es-day-card">
                <h4 className="es-day-title">{d}</h4>
                <ul className="es-exam-list">
                  {byDate[d].map((item) => {
                    const isPinned = pinnedIds.has(item.exam_id) || item.pinned
                    const diffLabel = DIFF_LABELS[item.diff]
                    return (
                      <li
                        key={item.exam_id}
                        className={
                          'es-exam-item ' +
                          (isPinned ? 'es-pinned ' : '') +
                          (diffLabel ? 'es-changed' : '')
                        }
                      >
                        <div className="es-exam-main">
                          <div className="es-exam-header">
                            <strong>
                              {item.subject} ({item.exam_id})
                            </strong>
                            <div className="es-badges">
                              {isPinned && (
                                <span className="es-badge es-badge-pin">
                                  Fixat
                                </span>
                              )}
                              {diffLabel && (
                                <span className="es-badge es-badge-diff">
                                  {diffLabel}
                                </span>
                              )}
                            </div>
                          </div>
                          <div className="es-exam-meta">
                            <span>
                              Interval: <strong>{item.start}–{item.end}</strong>
                            </span>
                            <span>
                              Sală: <strong>{item.room_id}</strong>
                              {item.building ? ` (${item.building})` : ''}
                            </span>
                            <span>
                              Grupe: <strong>{(item.groups || []).join(', ')}</strong>
                            </span>
                            <span>
                              Profesor: {item.professor} ({item.students} studenți)
                            </span>
                          </div>
                          {diffLabel && item.previous && (
                            <div className="es-prev-info">
                              Anterior: {item.previous.date} {item.previous.start}–{item.previous.end}, sala {item.previous.room_id}
                            </div>
                          )}
                        </div>
                        <button
                          type="button"
                          className="nav-btn es-pin-btn"
                          onClick={() => onTogglePin(item)}
                        >
                          {isPinned ? 'Deblochează' : 'Fixează'}
                        </button>
                      </li>
                    )
                  })}
                </ul>
              </div>
            ))}
          </div>
        </section>
      )}

      {unscheduled.length > 0 && (
        <section
          className="es-unscheduled-section"
          aria-label="Examene neprogramate"
        >
          <h3>Examene neprogramate ({unscheduled.length})</h3>
          <ul className="es-unscheduled-list">
            {unscheduled.map((u) => (
              <li key={u.exam_id} className="es-unscheduled-item">
                <strong>
                  {u.subject} ({u.exam_id})
                </strong>{' '}
                — Grupe: {(u.groups || []).join(', ')} | {u.students} studenți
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

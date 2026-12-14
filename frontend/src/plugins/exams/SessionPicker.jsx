import React, { useEffect, useState } from 'react'
import { ask } from './ConfirmDialog'
import { periodText, plural, sessionPhase, sessionTitle } from './examLib'

const PHASE_LABEL = { past: 'Past', current: 'In progress', upcoming: 'Upcoming' }

// The university's exam sessions ("Sesiunea de iarnă 2027"): the same name
// and days for every faculty; the faculty opens one to plan its own exams.
// Sessions are created, renamed and deleted with "Manage sessions" (header).
export default function SessionPicker({ call, config, faculty, setSessionId, sessionsVersion, openSessions }) {
  const canManageSessions = Boolean(config?.can_manage_sessions ?? config?.can_name_sessions)
  const [list, setList] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let current = true
    call('/periods').then((res) => current && res.ok && setList(res.data.periods))
    return () => {
      current = false
    }
  }, [call, faculty, sessionsVersion])

  async function open(p) {
    setBusy(true)
    const res = await call(`/periods/${p.id}/open`, {})
    setBusy(false)
    if (res.ok) setSessionId(res.data.session.id)
    else setError(res.data?.error || 'The session could not be opened.')
  }

  async function removeMine(p) {
    const ok = await ask({
      title: `Remove ${faculty}'s exams from ${sessionTitle(p)}?`,
      body: [
        `${faculty}'s ${plural(p.exams, 'exam')} are deleted, with what was fixed for them.`,
        ...(p.confirmed ? [`${faculty}'s ${plural(p.confirmed, 'confirmed room')} will be released for the other faculties.`] : []),
        'The session stays for the other faculties. This cannot be undone.'
      ],
      confirm: `Remove ${faculty}'s exams`,
      tone: 'danger'
    })
    if (!ok) return
    const res = await call(`/sessions/${p.session_id}/delete`, {})
    if (res.ok) {
      setList(res.data.periods)
      setError('')
    } else setError(res.data?.error || 'The exams could not be removed.')
  }

  return (
    <div className="ep-card ep-session-picker">
      <div>
        <h3>Exam sessions</h3>
        <p className="ep-hint">Choose the session to plan the exams of {faculty} in.</p>
      </div>
      {error && (
        <p className="ep-banner error" role="alert">
          {error}
        </p>
      )}
      {!list ? (
        <p className="ep-hint">Loading…</p>
      ) : list.length === 0 ? (
        <div className="ep-empty ep-empty-inline">
          <p>
            <strong>No sessions yet.</strong>
          </p>
          <p className="ep-hint">
            A session is an exam period of the whole university, for example the winter session. It is created
            once by the platform administrator; every faculty then finds it here.
          </p>
          {canManageSessions ? (
            <button type="button" className="btn primary" onClick={openSessions}>
              Manage sessions
            </button>
          ) : (
            <p className="ep-hint">Ask the platform administrator to create a session.</p>
          )}
        </div>
      ) : (
        <ul className="ep-session-list">
          {list.map((p) => {
            const phase = sessionPhase(p)
            const others = p.faculties.filter((f) => f.code !== faculty)
            return (
              <li key={p.id} className={`ep-session-item ${phase}`}>
                <button type="button" className="ep-session-open" disabled={busy} onClick={() => open(p)}>
                  <span className="ep-session-period">
                    {sessionTitle(p)}
                    <span className={`ep-phase ${phase}`}>{PHASE_LABEL[phase]}</span>
                  </span>
                  <span className="ep-hint">
                    {p.name ? `${periodText(p.date_from, p.date_to)} · ` : ''}
                    {p.exams
                      ? `${faculty}: ${plural(p.exams, 'exam')}${p.confirmed ? `, ${p.confirmed} confirmed` : ''}`
                      : `${faculty}: no exams yet`}
                  </span>
                  {others.length > 0 && (
                    <span className="ep-hint ep-session-others">
                      Also planning: {others.map((f) => `${f.code} (${f.exams})`).join(', ')}
                    </span>
                  )}
                </button>
                {p.exams > 0 && (
                  <button
                    type="button"
                    className="ep-link ep-danger-link"
                    onClick={() => removeMine(p)}
                    aria-label={`Remove ${faculty}'s exams from ${sessionTitle(p)}`}
                  >
                    Remove {faculty}'s exams
                  </button>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

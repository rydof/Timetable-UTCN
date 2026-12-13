import React, { useState } from 'react'
import { agoText, importedFiles, periodText, plural, sessionPhase, sessionSteps, spotlight } from './examLib'

// The session's name ("Sesiunea de iarnă AC 2027"), editable in place by the
// platform administrator only (canRename), never by a faculty's secretary.
function SessionName({ session, call, setDetail, canRename }) {
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const period = periodText(session.date_from, session.date_to)

  function start() {
    setText(session.name || '')
    setError('')
    setEditing(true)
  }

  async function save() {
    if ((text.trim() || null) === (session.name || null)) {
      setEditing(false)
      return
    }
    setBusy(true)
    const res = await call(`/sessions/${session.id}/rename`, { name: text })
    setBusy(false)
    if (res.ok) {
      setDetail((d) => (d && d.session.id === session.id ? { ...d, session: { ...d.session, ...res.data.session } } : d))
      setEditing(false)
    } else setError(res.data?.error || 'The name was not saved.')
  }

  if (editing)
    return (
      <form
        className="ep-rename"
        onSubmit={(e) => {
          e.preventDefault()
          save()
        }}
      >
        <input
          value={text}
          maxLength={80}
          autoFocus
          disabled={busy}
          placeholder={period}
          aria-label="Session name"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => e.key === 'Escape' && setEditing(false)}
        />
        <button type="submit" className="btn primary" disabled={busy}>
          {busy ? 'Saving…' : 'Save'}
        </button>
        <button type="button" className="btn ghost" onClick={() => setEditing(false)}>
          Cancel
        </button>
        {error && (
          <span className="ep-danger-text" role="alert">
            {error}
          </span>
        )}
        <span className="ep-hint ep-rename-hint">
          The same name for every faculty. Leave it empty to show the days.
        </span>
      </form>
    )
  return (
    <>
      <strong className="ep-session-name-text">{session.name || period}</strong>
      {session.name && <span className="ep-hint">{period}</span>}
      {call && canRename && (
        <button type="button" className="ep-link" onClick={start} aria-label="Rename the session">
          Rename
        </button>
      )}
    </>
  )
}

const PHASE_LABEL = { past: 'Past', current: 'In progress', upcoming: 'Upcoming' }

// The open session (faculty, period) and the three steps of planning it,
// each with where it stands; the next step is highlighted and clickable.
export default function SessionBar({ detail, setSessionId, setView, actions, call, setDetail, canRename }) {
  const { session, exams, last_run: run } = detail
  const steps = sessionSteps(detail)
  const { counts } = steps
  const files = importedFiles(exams).length
  const phase = sessionPhase(session)

  const items = [
    {
      id: 'import',
      title: 'Upload the files',
      done: steps.imported,
      text: steps.imported
        ? `${plural(counts.exams, 'exam')} from ${plural(files, 'file')}`
        : 'One file per series, from the heads of series',
      target: 'session',
      spot: ['ep-import', 'ep-choose-files'],
      go: 'Upload'
    },
    {
      id: 'run',
      title: 'Run the planner',
      done: steps.planned,
      text: !steps.imported
        ? 'After the files are uploaded'
        : !run || run.status !== 'ok'
          ? 'Gives every exam an interval and a room'
          : counts.not_planned
            ? `${plural(counts.not_planned, 'exam')} added since the last run`
            : !steps.planned
              ? 'No exam could be placed: see "Not scheduled" for why'
            : `${counts.exams - counts.unscheduled} of ${counts.exams} placed · ${agoText(run.ran_at)}`,
      target: 'result',
      spot: ['ep-run'],
      go: 'Run'
    },
    {
      id: 'confirm',
      title: 'Confirm the rooms',
      done: steps.confirmed,
      text: steps.confirmed
        ? `${plural(counts.confirmed, 'room')} reserved`
        : counts.planned
          ? `${plural(counts.planned, 'draft')} to confirm${counts.confirmed ? ` · ${counts.confirmed} reserved` : ''}`
          : 'Reserves the rooms for your faculty',
      target: 'result',
      spot: ['ep-confirm'],
      go: 'Confirm'
    }
  ]

  return (
    <div className="ep-session-head">
      <div className="ep-session-bar">
        <div className="ep-session-title">
          <span className="ep-overline">Exams of {session.faculty_code} in the session</span>
          <SessionName key={session.id} session={session} call={call} setDetail={setDetail} canRename={canRename} />
          <span className={`ep-phase ${phase}`}>{PHASE_LABEL[phase]}</span>
          <button type="button" className="ep-link" onClick={() => setSessionId(null)}>
            ← All sessions
          </button>
        </div>
        {actions && <div className="ep-actions">{actions}</div>}
      </div>
      <ol className="ep-steps" aria-label="Steps">
        {items.map((item, i) => {
          const current = steps.next === item.id
          return (
            <li key={item.id} className={'ep-step' + (item.done ? ' done' : '') + (current ? ' current' : '')}>
              <button
                type="button"
                onClick={() => {
                  setView(item.target)
                  spotlight(...item.spot)
                }}
                title={`${item.title}: take me there`}
                aria-current={current ? 'step' : undefined}
              >
                <span className="ep-step-num" aria-hidden="true">
                  {item.done ? '✓' : i + 1}
                </span>
                <span className="ep-step-body">
                  <strong>
                    {item.title}
                    <span className="ep-visually-hidden">
                      {item.done ? ' (done)' : current ? ' (next step)' : ''}
                    </span>
                  </strong>
                  <span>{item.text}</span>
                </span>
                <span className="ep-step-go" aria-hidden="true">
                  {item.go}
                </span>
              </button>
            </li>
          )
        })}
      </ol>
    </div>
  )
}

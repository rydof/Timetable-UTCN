import React, { useEffect, useRef, useState } from 'react'
import PeriodPicker from './PeriodPicker'
import { ask } from './ConfirmDialog'
import { useBackdropDismiss, useModal } from './useModal'
import { periodText, plural, sessionPhase, sessionTitle, suggestSessionName } from './examLib'

const PHASE_LABEL = { past: 'Past', current: 'In progress', upcoming: 'Upcoming' }

// The university's exam sessions, managed apart from any faculty: create one
// once for everyone, rename it, delete one nobody uses. Each faculty then
// opens a session on its Exams tab and plans its own exams in it. Only the
// platform administrator (canName) gives sessions names.
export default function SessionsDialog({ call, onClose, onChanged, canName }) {
  const [list, setList] = useState(null)
  const [period, setPeriod] = useState({ from: '', to: '' })
  const [name, setName] = useState('')
  const [nameTouched, setNameTouched] = useState(false)
  const [editing, setEditing] = useState(null) // {id, text}
  const [editingDates, setEditingDates] = useState(null) // {id, from, to}
  const [message, setMessage] = useState(null)
  const [busy, setBusy] = useState(false)
  const box = useRef(null)
  const backdrop = useBackdropDismiss(onClose)
  const suggested = suggestSessionName(period.from, period.to)
  const nameValue = nameTouched ? name : suggested

  useModal(box, onClose, { initialFocusSelector: 'h3 + button, button' })

  useEffect(() => {
    let current = true
    call('/periods?include_hidden=1').then((res) => {
      if (!current) return
      if (res.ok) setList(res.data.periods)
      else setMessage({ error: true, text: res.data?.error || 'The sessions could not be loaded.' })
    })
    return () => {
      current = false
    }
  }, [call])

  function changed(periods, text) {
    setList(periods)
    setMessage(text ? { text } : null)
    onChanged?.()
  }

  async function create(event) {
    event.preventDefault()
    setBusy(true)
    const body = { date_from: period.from, date_to: period.to }
    if (canName) body.name = nameValue
    const res = await call('/periods', body)
    setBusy(false)
    if (!res.ok) {
      setMessage({ error: true, text: res.data?.error || 'The session could not be created.' })
      return
    }
    changed(res.data.periods, `${sessionTitle(res.data.period)} created. Every faculty finds it on its Exams tab.`)
    setPeriod({ from: '', to: '' })
    setName('')
    setNameTouched(false)
  }

  async function rename(p) {
    setBusy(true)
    const res = await call(`/periods/${p.id}/rename`, { name: editing.text })
    setBusy(false)
    if (!res.ok) {
      setMessage({ error: true, text: res.data?.error || 'The name was not saved.' })
      return
    }
    setEditing(null)
    changed(res.data.periods, `Renamed to ${sessionTitle(res.data.period)} for every faculty.`)
  }

  async function saveDates(p) {
    setBusy(true)
    const res = await call(`/periods/${p.id}/dates`, {
      date_from: editingDates.from,
      date_to: editingDates.to
    })
    setBusy(false)
    if (!res.ok) {
      setMessage({ error: true, text: res.data?.error || 'The dates were not saved.' })
      return
    }
    setEditingDates(null)
    changed(res.data.periods, `Updated dates for ${sessionTitle(res.data.period)}.`)
  }

  async function toggleHidden(p) {
    setBusy(true)
    const res = await call(`/periods/${p.id}/hide`, { hidden: !p.hidden })
    setBusy(false)
    if (res.ok) {
      changed(
        res.data.periods,
        !p.hidden
          ? `${sessionTitle(p)} hidden from secretaries and students.`
          : `${sessionTitle(p)} is visible again.`
      )
    } else setMessage({ error: true, text: res.data?.error || 'Could not update session visibility.' })
  }

  async function remove(p) {
    const ok = await ask({
      title: `Delete ${sessionTitle(p)}?`,
      body: 'No faculty has exams in it. It disappears from every faculty’s list.',
      confirm: 'Delete the session',
      tone: 'danger'
    })
    if (!ok) return
    const res = await call(`/periods/${p.id}/delete`, {})
    if (res.ok) changed(res.data.periods, `${sessionTitle(p)} deleted.`)
    else setMessage({ error: true, text: res.data?.error || 'The session could not be deleted.' })
  }

  return (
    <div className="ep-overlay" {...backdrop}>
      <div
        ref={box}
        className="ep-dialog ep-dialog-wide"
        role="dialog"
        aria-modal="true"
        aria-labelledby="ep-sessions-title"
      >
        <div className="ep-dialog-head">
          <h3 id="ep-sessions-title">Exam sessions</h3>
          <button type="button" className="ep-dismiss" aria-label="Close" onClick={onClose}>
            ×
          </button>
        </div>
        <p className="ep-hint">
          The university's exam periods, the same for every faculty. Each faculty opens a session on its Exams
          tab and plans its own exams in it.
        </p>

        {message && (
          <p className={'ep-banner' + (message.error ? ' error' : '')} role={message.error ? 'alert' : 'status'}>
            {message.text}
          </p>
        )}

        {!list ? (
          <p className="ep-hint">Loading…</p>
        ) : list.length === 0 ? (
          <p className="ep-hint">No sessions yet: create the first one below.</p>
        ) : (
          <ul className="ep-list ep-manage-list">
            {list.map((p) => {
              const phase = sessionPhase(p)
              const used = p.faculties.length > 0
              const exams = p.faculties.reduce((n, f) => n + f.exams, 0)
              return (
                <li key={p.id}>
                  {editing?.id === p.id ? (
                    <form
                      className="ep-rename"
                      onSubmit={(e) => {
                        e.preventDefault()
                        rename(p)
                      }}
                    >
                      <input
                        value={editing.text}
                        maxLength={80}
                        autoFocus
                        disabled={busy}
                        placeholder={periodText(p.date_from, p.date_to)}
                        aria-label={`New name for ${sessionTitle(p)}`}
                        onChange={(e) => setEditing({ id: p.id, text: e.target.value })}
                        onKeyDown={(e) => {
                          if (e.key === 'Escape') {
                            e.preventDefault()
                            setEditing(null)
                          }
                        }}
                      />
                      <button type="submit" className="btn primary" disabled={busy}>
                        Save
                      </button>
                      <button type="button" className="btn ghost" onClick={() => setEditing(null)}>
                        Cancel
                      </button>
                    </form>
                  ) : editingDates?.id === p.id ? (
                    <form
                      className="ep-dialog-form"
                      onSubmit={(e) => {
                        e.preventDefault()
                        saveDates(p)
                      }}
                    >
                      <strong>Edit dates for {sessionTitle(p)}</strong>
                      <PeriodPicker
                        value={{ from: editingDates.from, to: editingDates.to }}
                        onChange={(r) => setEditingDates({ id: p.id, from: r.from, to: r.to })}
                      />
                      <div className="ep-row">
                        <button type="submit" className="btn primary" disabled={busy || !editingDates.from || !editingDates.to}>
                          {busy ? 'Saving…' : 'Save dates'}
                        </button>
                        <button type="button" className="btn ghost" onClick={() => setEditingDates(null)}>
                          Cancel
                        </button>
                      </div>
                    </form>
                  ) : (
                    <>
                      <span className="ep-manage-item">
                        <strong>
                          {sessionTitle(p)} <span className={`ep-phase ${phase}`}>{PHASE_LABEL[phase]}</span>
                          {p.hidden && <span className="ep-badge">Hidden</span>}
                        </strong>
                        <span className="ep-hint">
                          {p.name ? `${periodText(p.date_from, p.date_to)} · ` : ''}
                          {used
                            ? `${plural(exams, 'exam')}: ${p.faculties.map((f) => `${f.code} ${f.exams}`).join(', ')}`
                            : 'No exams yet'}
                        </span>
                      </span>
                      <span className="ep-manage-actions">
                        {canName && (
                          <>
                            <button
                              type="button"
                              className="ep-link"
                              onClick={() => setEditing({ id: p.id, text: p.name || '' })}
                              aria-label={`Rename ${sessionTitle(p)}`}
                            >
                              Rename
                            </button>
                            <button
                              type="button"
                              className="ep-link"
                              onClick={() => setEditingDates({ id: p.id, from: p.date_from, to: p.date_to })}
                              aria-label={`Edit dates for ${sessionTitle(p)}`}
                            >
                              Edit dates
                            </button>
                            <button
                              type="button"
                              className="ep-link"
                              disabled={busy}
                              onClick={() => toggleHidden(p)}
                              aria-label={`${p.hidden ? 'Show' : 'Hide'} ${sessionTitle(p)}`}
                            >
                              {p.hidden ? 'Show' : 'Hide'}
                            </button>
                          </>
                        )}
                        <button
                          type="button"
                          className="ep-link ep-danger-link"
                          disabled={used}
                          title={used ? 'Faculties have exams in it: each removes its own exams first' : undefined}
                          onClick={() => remove(p)}
                          aria-label={`Delete ${sessionTitle(p)}`}
                        >
                          Delete
                        </button>
                      </span>
                    </>
                  )}
                </li>
              )
            })}
          </ul>
        )}

        <form className="ep-dialog-form" onSubmit={create}>
          <strong>New session</strong>
          <PeriodPicker value={period} onChange={setPeriod} />
          {canName && (
            <label className="ep-field ep-session-name">
              <span>Name</span>
              <input
                value={nameValue}
                maxLength={80}
                placeholder="e.g. Sesiunea de iarnă 2027"
                onChange={(e) => {
                  setNameTouched(true)
                  setName(e.target.value)
                }}
                aria-label="Session name"
              />
            </label>
          )}
          <button type="submit" className="btn primary" disabled={!period.from || !period.to || busy}>
            {busy
              ? 'Creating…'
              : period.from && period.to
                ? `Create the session ${periodText(period.from, period.to)}`
                : 'Choose the first and last day'}
          </button>
        </form>
      </div>
    </div>
  )
}

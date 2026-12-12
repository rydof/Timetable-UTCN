import React, { useEffect, useRef, useState } from 'react'
import PeriodPicker from './PeriodPicker'
import { ask } from './ConfirmDialog'
import { periodText, plural, sessionPhase, sessionTitle, suggestSessionName } from './examLib'

const PHASE_LABEL = { past: 'Past', current: 'In progress', upcoming: 'Upcoming' }

// The university's exam sessions, managed apart from any faculty: create one
// once for everyone, rename it, delete one nobody uses. Each faculty then
// opens a session on its Exams tab and plans its own exams in it.
export default function SessionsDialog({ call, onClose, onChanged }) {
  const [list, setList] = useState(null)
  const [period, setPeriod] = useState({ from: '', to: '' })
  const [name, setName] = useState('')
  const [nameTouched, setNameTouched] = useState(false)
  const [editing, setEditing] = useState(null) // {id, text}
  const [message, setMessage] = useState(null)
  const [busy, setBusy] = useState(false)
  const box = useRef(null)
  const close = useRef(onClose)
  close.current = onClose
  const suggested = suggestSessionName(period.from, period.to)
  const nameValue = nameTouched ? name : suggested

  useEffect(() => {
    call('/periods').then((res) => {
      if (res.ok) setList(res.data.periods)
      else setMessage({ error: true, text: res.data?.error || 'The sessions could not be loaded.' })
    })
  }, [call])

  // Esc closes (unless a part of the dialog used it), Tab stays inside, and
  // the focus goes back to the button that opened it.
  useEffect(() => {
    const opener = document.activeElement
    box.current?.querySelector('h3 + button, button')?.focus()
    const onKey = (e) => {
      if (e.key === 'Escape' && !e.defaultPrevented) close.current()
      if (e.key !== 'Tab' || !box.current) return
      const items = [...box.current.querySelectorAll('button:not(:disabled), input, [tabindex="0"]')]
      if (!items.length) return
      const [first, last] = [items[0], items[items.length - 1]]
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault()
        last.focus()
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault()
        first.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      opener?.focus?.()
    }
  }, [])

  function changed(periods, text) {
    setList(periods)
    setMessage(text ? { text } : null)
    onChanged?.()
  }

  async function create(event) {
    event.preventDefault()
    setBusy(true)
    const res = await call('/periods', { date_from: period.from, date_to: period.to, name: nameValue })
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
    <div className="ep-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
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
                  ) : (
                    <>
                      <span className="ep-manage-item">
                        <strong>
                          {sessionTitle(p)} <span className={`ep-phase ${phase}`}>{PHASE_LABEL[phase]}</span>
                        </strong>
                        <span className="ep-hint">
                          {p.name ? `${periodText(p.date_from, p.date_to)} · ` : ''}
                          {used
                            ? `${plural(exams, 'exam')}: ${p.faculties.map((f) => `${f.code} ${f.exams}`).join(', ')}`
                            : 'No exams yet'}
                        </span>
                      </span>
                      <span className="ep-manage-actions">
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

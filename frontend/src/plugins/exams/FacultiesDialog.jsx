import React, { useRef, useState } from 'react'
import { ask } from './ConfirmDialog'
import { useModal } from './useModal'

// The university's faculties: opened from "Manage faculties" next to the
// Faculty menu, because that is where a secretary looks for them.
export default function FacultiesDialog({ call, faculties, faculty, setConfig, onClose }) {
  const [form, setForm] = useState({ code: '', name: '' })
  const [message, setMessage] = useState(null)
  const [busy, setBusy] = useState(false)
  const box = useRef(null)
  const codeInput = useRef(null)
  const pressedOutside = useRef(false)

  useModal(box, onClose, { initialFocusRef: codeInput })

  async function remove(f) {
    const ok = await ask({
      title: `Delete the faculty ${f.code}?`,
      body: `${f.name}: its list of rooms and its favourite rooms are deleted too.`,
      confirm: 'Delete the faculty',
      tone: 'danger'
    })
    if (!ok) return
    setBusy(true)
    const res = await call(`/faculties/${encodeURIComponent(f.code)}/delete`, {})
    setBusy(false)
    if (res.ok) {
      setConfig((c) => ({ ...c, faculties: res.data.faculties }))
      setMessage({ text: `${f.code} deleted.` })
    } else setMessage({ error: true, text: res.data?.error || 'The faculty could not be deleted.' })
  }

  async function add(event) {
    event.preventDefault()
    setBusy(true)
    const res = await call('/faculties', form)
    setBusy(false)
    if (res.ok) {
      setConfig((c) => ({ ...c, faculties: res.data.faculties }))
      setMessage({ text: `${form.code.trim().toUpperCase()} added. Its secretaries can now choose it in the Faculty menu.` })
      setForm({ code: '', name: '' })
      codeInput.current?.focus()
    } else setMessage({ error: true, text: res.data?.error || 'The faculty could not be added.' })
  }

  return (
    <div
      className="ep-overlay"
      onMouseDown={(e) => {
        pressedOutside.current = e.target === e.currentTarget
      }}
      onMouseUp={(e) => {
        if (pressedOutside.current && e.target === e.currentTarget) onClose()
        pressedOutside.current = false
      }}
    >
      <div ref={box} className="ep-dialog" role="dialog" aria-modal="true" aria-labelledby="ep-faculties-title">
        <div className="ep-dialog-head">
          <h3 id="ep-faculties-title">Faculties</h3>
          <button type="button" className="ep-dismiss" aria-label="Close" onClick={onClose}>
            ×
          </button>
        </div>
        <p className="ep-hint">
          Every faculty that plans exams here. A faculty can be deleted once it has no sessions.
        </p>
        <ul className="ep-list ep-faculty-list">
          {faculties.map((f) => (
            <li key={f.code}>
              <span>
                <strong>{f.code}</strong> <span className="ep-hint">{f.name}</span>
                {f.code === faculty && <span className="ep-badge">Yours</span>}
              </span>
              <button
                type="button"
                className="ep-link ep-danger-link"
                disabled={busy || faculties.length <= 1 || f.code === faculty}
                title={f.code === faculty ? 'This is the faculty you are working for' : undefined}
                onClick={() => remove(f)}
                aria-label={`Delete faculty ${f.code}`}
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
        <form className="ep-dialog-form" onSubmit={add}>
          <strong>Add a faculty</strong>
          <div className="ep-row">
            <input
              ref={codeInput}
              placeholder="Code"
              value={form.code}
              maxLength={12}
              onChange={(e) => setForm((f) => ({ ...f, code: e.target.value }))}
              aria-label="Faculty code"
              className="ep-short"
            />
            <input
              placeholder="Name, e.g. Architecture"
              value={form.name}
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
              aria-label="Faculty name"
            />
            <button type="submit" className="btn primary" disabled={busy || !form.code.trim() || !form.name.trim()}>
              Add faculty
            </button>
          </div>
        </form>
        {message && (
          <p className={'ep-banner' + (message.error ? ' error' : '')} role={message.error ? 'alert' : 'status'}>
            {message.text}
          </p>
        )}
      </div>
    </div>
  )
}

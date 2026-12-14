import React, { useRef, useState } from 'react'
import { ask } from './ConfirmDialog'
import { useBackdropDismiss, useModal } from './useModal'

// The university's faculties: opened from "Manage faculties" next to the
// Faculty menu, because that is where a secretary looks for them.
export default function FacultiesDialog({ call, faculties, secretaries = [], faculty, setConfig, onClose }) {
  const [form, setForm] = useState({ code: '', name: '' })
  const [emailInputs, setEmailInputs] = useState({})
  const [message, setMessage] = useState(null)
  const [busy, setBusy] = useState(false)
  const box = useRef(null)
  const codeInput = useRef(null)
  const backdrop = useBackdropDismiss(onClose)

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
      setConfig((c) => ({ ...c, faculties: res.data.faculties, secretaries: res.data.secretaries || c.secretaries }))
      setMessage({ text: `${f.code} deleted.` })
    } else setMessage({ error: true, text: res.data?.error || 'The faculty could not be deleted.' })
  }

  async function linkEmail(code) {
    const email = (emailInputs[code] || '').trim()
    if (!email) return
    setBusy(true)
    const res = await call(`/faculties/${encodeURIComponent(code)}/secretaries`, { email })
    setBusy(false)
    if (res.ok) {
      setConfig((c) => ({ ...c, secretaries: res.data.secretaries }))
      setEmailInputs((prev) => ({ ...prev, [code]: '' }))
      setMessage({ text: `Linked ${email} to ${code}.` })
    } else setMessage({ error: true, text: res.data?.error || 'Could not link email.' })
  }

  async function unlinkEmail(code, email) {
    setBusy(true)
    const res = await call(`/faculties/${encodeURIComponent(code)}/secretaries/delete`, { email })
    setBusy(false)
    if (res.ok) {
      setConfig((c) => ({ ...c, secretaries: res.data.secretaries }))
      setMessage({ text: `Unlinked ${email} from ${code}.` })
    } else setMessage({ error: true, text: res.data?.error || 'Could not unlink email.' })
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
    <div className="ep-overlay" {...backdrop}>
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
          {faculties.map((f) => {
            const linked = secretaries.filter((s) => s.faculty_code === f.code)
            return (
              <li key={f.code}>
                <div className="ep-manage-item">
                  <span>
                    <strong>{f.code}</strong> <span className="ep-hint">{f.name}</span>
                    {f.code === faculty && <span className="ep-badge">Yours</span>}
                  </span>
                  <div className="ep-row">
                    {linked.map((s) => (
                      <span key={s.email} className="ep-file-chip">
                        {s.email}
                        <button
                          type="button"
                          className="ep-dismiss"
                          disabled={busy}
                          aria-label={`Unlink ${s.email} from ${f.code}`}
                          onClick={() => unlinkEmail(f.code, s.email)}
                        >
                          ×
                        </button>
                      </span>
                    ))}
                    <input
                      type="email"
                      placeholder="Outlook email"
                      aria-label={`Link Outlook email to ${f.code}`}
                      value={emailInputs[f.code] || ''}
                      onChange={(e) => setEmailInputs((prev) => ({ ...prev, [f.code]: e.target.value }))}
                    />
                    <button
                      type="button"
                      className="btn ghost"
                      disabled={busy || !(emailInputs[f.code] || '').trim()}
                      onClick={() => linkEmail(f.code)}
                    >
                      Link
                    </button>
                  </div>
                </div>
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
            )
          })}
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

import React, { useEffect, useRef } from 'react'
import { createRoot } from 'react-dom/client'

// The planner's own confirmation dialog, in place of the browser's popup.
//
//   if (!(await ask({ title: 'Delete the session?', body: '…', confirm: 'Delete', tone: 'danger' }))) return
//
// title    the question, short ("Reserve 12 rooms for AC?")
// body     a sentence or a list of sentences: what will happen
// items    optional list shown under the text (the exams concerned)
// confirm  the action's name on the button ("Reserve the rooms")
// cancel   the other button (default "Cancel")
// tone     'primary' (default) or 'danger' for what cannot be undone
//
// Resolves true when confirmed; false on Cancel, Esc or a click outside.

function ConfirmDialog({ title, body, items, confirm, cancel, tone, done }) {
  const box = useRef(null)
  const safe = useRef(null)
  const go = useRef(null)
  const paragraphs = [].concat(body || [])

  useEffect(() => {
    const opener = document.activeElement
    // A destructive action starts on Cancel, so Enter never deletes by accident.
    ;(tone === 'danger' ? safe : go).current?.focus()
    // Capture phase: a dialog underneath (Faculties) must not see these keys.
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        e.stopPropagation()
        done(false)
      } else if (e.key === 'Tab') {
        e.preventDefault()
        e.stopPropagation()
        const buttons = [...box.current.querySelectorAll('button')]
        const i = buttons.indexOf(document.activeElement)
        buttons[(i + (e.shiftKey ? -1 : 1) + buttons.length) % buttons.length].focus()
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => {
      window.removeEventListener('keydown', onKey, true)
      opener?.focus?.()
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="ep-overlay ep-confirm-overlay" onMouseDown={(e) => e.target === e.currentTarget && done(false)}>
      <div
        ref={box}
        className={`ep-dialog ep-confirm ${tone}`}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="ep-confirm-title"
        aria-describedby="ep-confirm-body"
      >
        <span className="ep-confirm-mark" aria-hidden="true">
          {tone === 'danger' ? '!' : '?'}
        </span>
        <div className="ep-confirm-content">
          <h3 id="ep-confirm-title">{title}</h3>
          <div id="ep-confirm-body">
            {paragraphs.map((text, i) => (
              <p key={i}>{text}</p>
            ))}
            {items?.length > 0 && (
              <ul className="ep-confirm-items">
                {items.map((item, i) => (
                  <li key={i}>{item}</li>
                ))}
              </ul>
            )}
          </div>
          <div className="ep-confirm-actions">
            <button ref={safe} type="button" className="btn ghost" onClick={() => done(false)}>
              {cancel}
            </button>
            <button
              ref={go}
              type="button"
              className={'btn primary' + (tone === 'danger' ? ' ep-btn-danger' : '')}
              onClick={() => done(true)}
            >
              {confirm}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

export function ask({ title, body, items, confirm = 'Continue', cancel = 'Cancel', tone = 'primary' }) {
  return new Promise((resolve) => {
    const host = document.createElement('div')
    host.className = 'exam-planner ep-confirm-host'
    document.body.appendChild(host)
    const root = createRoot(host)
    let closed = false
    const done = (answer) => {
      if (closed) return // a double click answers once
      closed = true
      resolve(answer)
      // After the click that answered has finished rendering.
      window.setTimeout(() => {
        root.unmount()
        host.remove()
      }, 0)
    }
    root.render(
      <ConfirmDialog title={title} body={body} items={items} confirm={confirm} cancel={cancel} tone={tone} done={done} />
    )
  })
}

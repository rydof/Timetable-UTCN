import React, { useMemo, useRef, useState } from 'react'
import { href } from './examApi'
import { formatDay, slotText } from './examLib'
import { useBackdropDismiss, useModal } from './useModal'

const MAX_ICS_EXAMS = 30
const UNFILTERED_ICS_MAX = 15

export default function CalendarExportDialog({ exams, hasNarrowFilter, exportQs, publicMode, onClose }) {
  const box = useRef(null)
  const backdrop = useBackdropDismiss(onClose)
  useModal(box, onClose, { initialFocusSelector: 'button, input, a[href]' })

  const tooMany = exams.length > MAX_ICS_EXAMS || (!hasNarrowFilter && exams.length > UNFILTERED_ICS_MAX)
  const [selected, setSelected] = useState(() => new Set(exams.map((e) => e.id)))

  const selectedIds = useMemo(
    () => exams.filter((e) => selected.has(e.id)).map((e) => e.id).sort((a, b) => a - b),
    [exams, selected]
  )
  const selectedCount = selectedIds.length

  const toggle = (id) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const downloadUrl = useMemo(() => {
    if (!selectedCount) return ''
    const qs = new URLSearchParams(exportQs)
    qs.set('ids', selectedIds.join(','))
    return href((publicMode ? '/public/overview.ics' : '/overview.ics') + '?' + qs.toString())
  }, [exportQs, publicMode, selectedCount, selectedIds])

  return (
    <div className="ep-overlay" onPointerDown={backdrop.onPointerDown} onClick={backdrop.onClick}>
      <div className="ep-dialog" role="dialog" aria-modal="true" aria-labelledby="ep-ics-title" ref={box}>
        <header className="ep-dialog-head">
          <h3 id="ep-ics-title">Add to calendar (.ics)</h3>
          <button type="button" className="ep-close" aria-label="Close" onClick={onClose}>
            ×
          </button>
        </header>

        {tooMany ? (
          <div className="ep-dialog-body">
            <p className="ep-banner warn">
              There are <strong>{exams.length}</strong> confirmed exams shown right now. To avoid adding too many
              unrelated exams to your calendar, please select your <strong>Series</strong> or search for your{' '}
              <strong>group / professor</strong> first (max {MAX_ICS_EXAMS} exams per calendar file).
            </p>
          </div>
        ) : (
          <div className="ep-dialog-body">
            <div className="ep-ics-bar">
              <span className="ep-hint">
                {selectedCount} of {exams.length} confirmed exams selected
              </span>
              <span className="ep-ics-actions">
                <button
                  type="button"
                  className="ep-link"
                  onClick={() => setSelected(new Set(exams.map((e) => e.id)))}
                >
                  Select all
                </button>
                <button type="button" className="ep-link" onClick={() => setSelected(new Set())}>
                  Select none
                </button>
              </span>
            </div>

            <div className="ep-ics-list">
              {exams.map((exam) => {
                const checked = selected.has(exam.id)
                const who = exam.groups.length ? exam.groups.join(', ') : 'Whole series'
                return (
                  <label key={exam.id} className="ep-ics-row">
                    <input type="checkbox" checked={checked} onChange={() => toggle(exam.id)} />
                    <span className="ep-ics-info">
                      <strong>{exam.subject}</strong>
                      <span className="ep-sub">
                        {formatDay(exam.date)} · {slotText(exam.sub_slot || exam.slot)}
                        {exam.room ? ` · ${exam.room}` : ''} · {who}
                      </span>
                    </span>
                  </label>
                )
              })}
            </div>

            <p className="ep-hint">
              Re-importing an updated .ics file updates your existing calendar events instead of duplicating them.
            </p>
          </div>
        )}

        <footer className="ep-dialog-foot">
          <button type="button" className="btn ghost" onClick={onClose}>
            {tooMany ? 'Close' : 'Cancel'}
          </button>
          {!tooMany &&
            (selectedCount > 0 ? (
              <a className="btn primary" href={downloadUrl} onClick={onClose}>
                Download .ics ({selectedCount})
              </a>
            ) : (
              <button type="button" className="btn primary" disabled>
                Download .ics (0)
              </button>
            ))}
        </footer>
      </div>
    </div>
  )
}

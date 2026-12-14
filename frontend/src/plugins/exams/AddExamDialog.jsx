import React, { useRef, useState } from 'react'
import { ask } from './ConfirmDialog'
import { useBackdropDismiss, useModal } from './useModal'
import { SECTION_NAMES } from './examLib'

// "Add an exam": one exam typed by hand (missing from a file, or sent later).
// It is checked like a row of a file; a file that lists it later takes it over.
const EMPTY = {
  subject: '',
  professor: '',
  series: '',
  specialization: '',
  year: '',
  section: '',
  date: '',
  students: '',
  groups: '',
  duration: '',
  spacing: '0',
  code: ''
}

function initialForm(session, exam) {
  if (!exam) return { ...EMPTY, date: session.date_from }
  return {
    subject: exam.subject || '',
    professor: exam.professor || '',
    series: exam.series || '',
    specialization: exam.specialization || '',
    year: exam.year || '',
    section: exam.section || '',
    date: exam.date || session.date_from,
    students: String(exam.students ?? ''),
    groups: (exam.groups || []).join(', '),
    duration: exam.duration && exam.duration !== 180 ? String(exam.duration) : '',
    spacing: String(exam.spacing ?? 0),
    code: exam.code || ''
  }
}

export default function AddExamDialog({ call, session, exams, professors = [], exam = null, setDetail, onClose, onAdded }) {
  const editing = Boolean(exam)
  const [form, setForm] = useState(() => initialForm(session, exam))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const box = useRef(null)
  const first = useRef(null)
  const backdrop = useBackdropDismiss(onClose)

  useModal(box, onClose, { initialFocusRef: first })

  const seriesList = [...new Set(exams.map((e) => e.series).filter(Boolean))].sort()
  const set = (field) => (e) => setForm((f) => ({ ...f, [field]: e.target.value }))

  // A known series fills in its specialization, year and section.
  function chooseSeries(e) {
    const series = e.target.value
    const known = exams.find((x) => (x.series || '').toLowerCase() === series.trim().toLowerCase())
    setForm((f) =>
      known
        ? {
            ...f,
            series,
            specialization: known.specialization || '',
            year: known.year || '',
            section: known.section || ''
          }
        : { ...f, series }
    )
  }

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    const path = editing ? `/sessions/${session.id}/exams/${exam.id}` : `/sessions/${session.id}/exams`
    let res = await call(path, form)
    if (res.status === 409 && res.data?.needs_confirmation) {
      setBusy(false)
      const ok = await ask({
        title: `Update ${form.subject}?`,
        body: res.data.reason,
        confirm: 'Update and release room',
        tone: 'danger'
      })
      if (!ok) return
      setBusy(true)
      res = await call(path, { ...form, force: true })
    }
    setBusy(false)
    if (res.ok) {
      setDetail(res.data.detail)
      onAdded?.(res.data.exam_id, res.data.placed)
      onClose()
    } else setError(res.data?.error || (editing ? 'The exam could not be updated.' : 'The exam could not be added.'))
  }

  const ready = form.subject.trim() && form.professor.trim() && form.series.trim() && form.date && form.students

  return (
    <div className="ep-overlay" {...backdrop}>
      <div ref={box} className="ep-dialog ep-add-exam" role="dialog" aria-modal="true" aria-labelledby="ep-add-exam-title">
        <div className="ep-dialog-head">
          <h3 id="ep-add-exam-title">{editing ? 'Edit exam' : 'Add an exam'}</h3>
          <button type="button" className="ep-dismiss" aria-label="Close" onClick={onClose}>
            ×
          </button>
        </div>
        <p className="ep-hint">
          {editing
            ? 'Changes keep the exam’s room and interval whenever it still fits.'
            : 'For an exam missing from the files. If a file sent later lists it, the file takes it over and what you fixed for it stays.'}
        </p>
        <form className="ep-add-exam-form" onSubmit={submit}>
          <label className="ep-field ep-span-2">
            Subject
            <input ref={first} value={form.subject} onChange={set('subject')} required />
          </label>
          <label className="ep-field ep-span-2">
            Professor
            <input value={form.professor} onChange={set('professor')} list="ep-professor-list" required />
            <datalist id="ep-professor-list">
              {professors.map((p) => (
                <option key={p} value={p} />
              ))}
            </datalist>
          </label>
          <label className="ep-field">
            Series
            <input value={form.series} onChange={chooseSeries} list="ep-series-list" placeholder="e.g. CTI2-A" required />
            <datalist id="ep-series-list">
              {seriesList.map((s) => (
                <option key={s} value={s} />
              ))}
            </datalist>
          </label>
          <label className="ep-field">
            Groups
            <input value={form.groups} onChange={set('groups')} placeholder="Empty: the whole series" />
          </label>
          <label className="ep-field">
            Specialization
            <input value={form.specialization} onChange={set('specialization')} placeholder="Optional" />
          </label>
          <label className="ep-field">
            Year
            <input value={form.year} onChange={set('year')} placeholder="Optional" inputMode="numeric" />
          </label>
          <label className="ep-field">
            Section
            <select value={form.section} onChange={set('section')}>
              <option value="">None given</option>
              {Object.entries(SECTION_NAMES).map(([code, name]) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <label className="ep-field">
            Day
            <input
              type="date"
              value={form.date}
              min={session.date_from}
              max={session.date_to}
              onChange={set('date')}
              required
            />
          </label>
          <label className="ep-field">
            Students
            <input type="number" min="1" value={form.students} onChange={set('students')} required />
          </label>
          <label className="ep-field">
            Duration (minutes)
            <input type="number" min="1" max="180" value={form.duration} onChange={set('duration')} placeholder="180" />
          </label>
          <label className="ep-field">
            Empty seats between students
            <select value={form.spacing} onChange={set('spacing')}>
              <option value="0">None</option>
              <option value="1">1</option>
              <option value="2">2</option>
            </select>
          </label>
          <label className="ep-field">
            Code
            <input value={form.code} onChange={set('code')} placeholder="Optional" />
          </label>
          {error && (
            <p className="ep-banner error ep-span-2" role="alert">
              {error}
            </p>
          )}
          <div className="ep-row ep-span-2 ep-dialog-actions">
            <button type="button" className="btn ghost" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn primary" disabled={busy || !ready}>
              {busy ? (editing ? 'Saving…' : 'Adding…') : editing ? 'Save changes' : 'Add the exam'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

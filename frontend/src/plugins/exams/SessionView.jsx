import React, { useEffect, useRef, useState } from 'react'
import { ask } from './ConfirmDialog'
import FavoritesPicker from './FavoritesPicker'
import PeriodPicker from './PeriodPicker'
import SessionBar from './SessionBar'
import StatusBadge from './StatusBadge'
import { href } from './examApi'
import {
  choiceText,
  examStatus,
  examsByDay,
  formatDay,
  groupsText,
  importedFiles,
  matches,
  periodText,
  placeOf,
  plural,
  readFile,
  roomChoices,
  seatsOf,
  sessionPhase,
  sessionTitle,
  slotText,
  suggestSessionName,
  spacingText,
  takenAllDay,
  takenBy
} from './examLib'

const PHASE_LABEL = { past: 'Past', current: 'In progress', upcoming: 'Upcoming' }

// The university's exam sessions ("Sesiunea de iarnă 2027"): the same name
// and days for every faculty. Each faculty plans its own exams in them.
function SessionPicker({ call, faculty, setSessionId }) {
  const [list, setList] = useState(null)
  const [period, setPeriod] = useState({ from: '', to: '' })
  const [name, setName] = useState('')
  const [nameTouched, setNameTouched] = useState(false)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const suggested = suggestSessionName(period.from, period.to)
  const nameValue = nameTouched ? name : suggested

  useEffect(() => {
    setList(null)
    call('/periods').then((res) => res.ok && setList(res.data.periods))
  }, [call, faculty])

  async function open(p) {
    setBusy(true)
    const res = await call(`/periods/${p.id}/open`, {})
    setBusy(false)
    if (res.ok) setSessionId(res.data.session.id)
    else setError({ text: res.data?.error || 'The session could not be opened.' })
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
      setError(null)
    } else setError({ text: res.data?.error || 'The exams could not be removed.' })
  }

  async function removeSession(p) {
    const ok = await ask({
      title: `Delete ${sessionTitle(p)}?`,
      body: 'No faculty has exams in it yet. It disappears for every faculty.',
      confirm: 'Delete the session',
      tone: 'danger'
    })
    if (!ok) return
    const res = await call(`/periods/${p.id}/delete`, {})
    if (res.ok) {
      setList(res.data.periods)
      setError(null)
    } else setError({ text: res.data?.error || 'The session could not be deleted.' })
  }

  async function create() {
    setBusy(true)
    const res = await call('/periods', { date_from: period.from, date_to: period.to, name: nameValue })
    if (res.ok) {
      const opened = await call(`/periods/${res.data.period.id}/open`, {})
      setBusy(false)
      if (opened.ok) setSessionId(opened.data.session.id)
      else setList(res.data.periods)
      return
    }
    setBusy(false)
    const same = res.status === 409 && (list || []).find((p) => p.id === res.data?.period_id)
    setError({ text: res.data?.error || 'The session could not be created.', open: same || null })
  }

  return (
    <div className="ep-grid-2">
      <div className="ep-card">
        <div>
          <h3>Exam sessions</h3>
          <p className="ep-hint">The same for every faculty: open one to plan the exams of {faculty}.</p>
        </div>
        {!list ? (
          <p className="ep-hint">Loading…</p>
        ) : list.length === 0 ? (
          <div className="ep-empty ep-empty-inline">
            <p>
              <strong>No sessions yet.</strong>
            </p>
            <p className="ep-hint">
              A session is one exam period of the university, for example the winter session. Create it
              once on the right; every faculty then finds it here.
            </p>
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
                  {p.exams > 0 ? (
                    <button
                      type="button"
                      className="ep-link ep-danger-link"
                      onClick={() => removeMine(p)}
                      aria-label={`Remove ${faculty}'s exams from ${sessionTitle(p)}`}
                    >
                      Remove {faculty}'s exams
                    </button>
                  ) : (
                    p.faculties.length === 0 && (
                      <button
                        type="button"
                        className="ep-link ep-danger-link"
                        onClick={() => removeSession(p)}
                        aria-label={`Delete the session ${sessionTitle(p)}`}
                      >
                        Delete
                      </button>
                    )
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </div>
      <div className="ep-card">
        <h3>New session</h3>
        <p className="ep-hint">Created once for the whole university: every faculty finds it in its list.</p>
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
          <span className="ep-hint">The same name for every faculty; it can be renamed later.</span>
        </label>
        {error && (
          <p className="ep-banner error" role="alert">
            {error.text}
            {error.open && (
              <button type="button" className="ep-link" onClick={() => open(error.open)}>
                Open it
              </button>
            )}
          </p>
        )}
        <button
          type="button"
          className="btn primary ep-wide"
          disabled={!period.from || !period.to || busy}
          onClick={create}
        >
          {busy
            ? 'Creating…'
            : period.from && period.to
              ? `Create the session ${periodText(period.from, period.to)}`
              : 'Choose the first and last day'}
        </button>
      </div>
    </div>
  )
}

// What a head of series writes in the file: four columns are enough.
const GUIDE = [
  ['disciplina', true, 'The subject.'],
  ['profesor', true, 'The same spelling in every file.'],
  ['data', true, 'The day chosen by the professor, e.g. 25.01.2027.'],
  ['studenti', true, 'How many students sit the exam.'],
  ['grupe', false, 'Empty when the whole series sits it; "30221, 30222" when only some groups do.'],
  ['serie, specializare, an', false, 'Once, above the table (see the example). Without "serie", the file name is the series.'],
  ['durata', false, 'Minutes; empty means 180 (one interval).'],
  ['spatiere', false, 'Empty seats between students: empty or 0, 1 or 2.']
]

function FileGuide() {
  return (
    <details className="ep-guide">
      <summary>What goes in the file?</summary>
      <p className="ep-hint">
        On top, what holds for the whole series, written once. Below it, one row per exam: four columns are
        enough, the others stay empty when an exam needs nothing special. The template looks like this and
        opens in Excel.
      </p>
      <div className="ep-sheet" role="img" aria-label="Example file: the series on top, then one row per exam">
        <div className="ep-sheet-zone">
          <span className="ep-sheet-tag">For the whole series, once</span>
          <table>
            <tbody>
              <tr><th>serie</th><td>CTI2-A</td></tr>
              <tr><th>specializare</th><td>CTI</td></tr>
              <tr><th>an</th><td>2</td></tr>
            </tbody>
          </table>
        </div>
        <div className="ep-sheet-exams">
          <span className="ep-sheet-tag">One row per exam</span>
          <table>
            <thead>
              <tr>
                <th>disciplina</th><th>profesor</th><th>data</th><th>studenti</th>
                <th className="ep-sheet-opt">grupe</th><th className="ep-sheet-opt">durata</th>
                <th className="ep-sheet-opt">spatiere</th>
              </tr>
            </thead>
            <tbody>
              <tr><td>Algoritmi</td><td>A. Popescu</td><td>25.01.2027</td><td>78</td><td /><td /><td /></tr>
              <tr><td>Programare orientata pe obiecte</td><td>M. Ionescu</td><td>26.01.2027</td><td>52</td><td>30221, 30222</td><td>120</td><td>1</td></tr>
              <tr><td>Baze de date</td><td>V. Marin</td><td>27.01.2027</td><td>75</td><td /><td /><td /></tr>
            </tbody>
          </table>
        </div>
      </div>
      <table className="ep-guide-table">
        <thead>
          <tr>
            <th>Column</th>
            <th>Needed</th>
            <th>What to write</th>
          </tr>
        </thead>
        <tbody>
          {GUIDE.map(([column, needed, text]) => (
            <tr key={column}>
              <td>
                <code>{column}</code>
              </td>
              <td>{needed ? 'Yes' : 'No'}</td>
              <td>{text}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  )
}

function ImportBox({ call, faculty, detail, setDetail, config }) {
  const fileRef = useRef(null)
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)
  const [report, setReport] = useState(null)
  const [pending, setPending] = useState(null) // files waiting for removal confirmation
  const [samples, setSamples] = useState([])
  const files = importedFiles(detail.exams)

  useEffect(() => {
    if (!config?.demo) return
    call('/samples').then((res) => res.ok && setSamples(res.data.filter((s) => s.faculty === faculty)))
  }, [call, config, faculty])

  async function send(list, confirmRemovals = false) {
    setBusy(true)
    setReport(null)
    const res = await call(`/sessions/${detail.session.id}/import`, {
      files: list,
      confirm_removals: confirmRemovals
    })
    setBusy(false)
    if (res.status === 409 && res.data?.needs_confirmation) {
      setPending({ files: list, removed: res.data.removed })
      return
    }
    setPending(null)
    if (!res.ok) {
      setReport({ errors: res.data?.errors || [{ message: res.data?.error || 'The import failed.' }] })
      return
    }
    const { added, updated, removed } = res.data
    const parts = [`${added} new`, `${updated} updated`]
    if (removed) parts.push(`${removed} removed`)
    setReport({ ok: `Imported ${list.map((f) => f.filename).join(', ')}: ${parts.join(', ')}.` })
    setDetail(res.data.detail)
  }

  async function upload(list) {
    const usable = list.filter((f) => /\.(csv|json)$/i.test(f.name))
    if (!usable.length) {
      setReport({ errors: [{ message: 'Choose CSV or JSON files (one per series).' }] })
      return
    }
    send(await Promise.all(usable.map(async (file) => ({ filename: file.name, content: await readFile(file) }))))
  }

  async function onFiles(event) {
    const list = [...(event.target.files || [])]
    event.target.value = ''
    if (list.length) upload(list)
  }

  function onDrop(event) {
    event.preventDefault()
    setDrag(false)
    if (!busy) upload([...(event.dataTransfer?.files || [])])
  }

  async function loadSamples() {
    const list = []
    for (const s of samples) {
      const res = await call('/samples/' + encodeURIComponent(s.filename))
      if (res.ok) list.push(res.data)
    }
    send(list)
  }

  return (
    <div className="ep-card" id="ep-import">
      <div className="ep-card-head">
        <h3>Files from the heads of series</h3>
        <a className="ep-link" href={href('/template.csv')}>
          Download the CSV template
        </a>
      </div>
      <div
        className={'ep-drop' + (drag ? ' over' : '') + (busy ? ' busy' : '')}
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={onDrop}
      >
        <p>
          <strong>{busy ? 'Importing…' : 'Drop the files here'}</strong>
          {!busy && <span> or </span>}
          {!busy && (
            <button id="ep-choose-files" type="button" className="btn" onClick={() => fileRef.current?.click()}>
              Choose files
            </button>
          )}
        </p>
        <p className="ep-hint">
          One CSV file per series. Uploading a file again replaces that file's exams and keeps what you
          fixed.
        </p>
        <input
          ref={fileRef}
          type="file"
          multiple
          hidden
          accept=".csv,.json,text/csv,application/json"
          onChange={onFiles}
          aria-label="Exam files"
        />
        {samples.length > 0 && (
          <button type="button" className="btn ghost" disabled={busy} onClick={loadSamples}>
            Load demo files ({samples.length})
          </button>
        )}
      </div>
      <FileGuide />
      {files.length > 0 && (
        <div className="ep-files">
          <span className="ep-hint">Already imported:</span>
          <ul>
            {files.map(([name, count]) => (
              <li key={name} className="ep-file-chip">
                {name} <span className="ep-hint">· {plural(count, 'exam')}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {pending && (
        <div className="ep-issues warning" role="alert">
          <strong>Before importing, check these exams you fixed or confirmed:</strong>
          <ul>
            {pending.removed.map((r) => (
              <li key={r.id}>
                {r.subject} ({r.professor}) —{' '}
                {r.date_changed
                  ? `moved from ${formatDay(r.from)} to ${formatDay(r.to)}: its confirmed room on ${formatDay(r.from)} will be released`
                  : r.confirmed
                    ? 'no longer in the files: it will be removed and its room released'
                    : 'no longer in the files: it will be removed'}
              </li>
            ))}
          </ul>
          <div className="ep-row">
            <button type="button" className="btn primary" onClick={() => send(pending.files, true)}>
              Continue the import
            </button>
            <button type="button" className="btn ghost" onClick={() => setPending(null)}>
              Cancel
            </button>
          </div>
        </div>
      )}
      {report?.ok && (
        <p className="ep-banner" role="status">
          {report.ok}
        </p>
      )}
      {report?.errors && (
        <div className="ep-issues error" role="alert">
          <strong>Nothing was imported. Correct the file(s) below and upload them again.</strong>
          <ul>
            {report.errors.map((e, i) => (
              <li key={i}>
                {e.file && (
                  <span className="ep-where">
                    {e.file}
                    {e.row ? `, ${e.row}` : ''}:
                  </span>
                )}{' '}
                {e.message}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

const FILTERS = [
  ['all', 'All'],
  ['attention', 'Need attention'],
  ['fixed', 'Fixed by me'],
  ['confirmed', 'Confirmed']
]

function filterExam(filter, exam, run) {
  const status = examStatus(exam, run)
  if (filter === 'attention') return status === 'unscheduled' || status === 'not_planned'
  if (filter === 'fixed') return Boolean(exam.pin) && !exam.confirmed
  if (filter === 'confirmed') return status === 'confirmed'
  return true
}

function ExamTable({ call, detail, setDetail, focusExam, clearFocus }) {
  const { session, exams, rooms, slots, last_run: run } = detail
  const taken = detail.taken || []
  const roomName = (id) => {
    const room = rooms.find((r) => r.id === id)
    return room ? room.label || room.name : '?'
  }
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(null)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [flash, setFlash] = useState(null)

  // "Fix it" on the Plan screen: show that exam, scroll to it and highlight it.
  useEffect(() => {
    if (!focusExam) return undefined
    setQuery('')
    setFilter('all')
    setFlash(focusExam)
    clearFocus?.()
    const frame = window.requestAnimationFrame(() =>
      document.getElementById(`ep-exam-${focusExam}`)?.scrollIntoView?.({ block: 'center' })
    )
    const timer = window.setTimeout(() => setFlash(null), 4000)
    return () => {
      window.cancelAnimationFrame(frame)
      window.clearTimeout(timer)
    }
  }, [focusExam]) // eslint-disable-line react-hooks/exhaustive-deps

  async function post(exam, path, body) {
    setSaving(exam.id)
    const res = await call(`/sessions/${session.id}${path}`, body)
    setSaving(null)
    if (res.ok) {
      setDetail(res.data)
      setError('')
    } else setError(`${exam.subject}: ${res.data?.error || 'not saved.'}`)
  }
  const pin = (exam, change) =>
    post(exam, `/exams/${exam.id}/pin`, {
      slot: exam.pin?.slot || null,
      room_id: exam.pin?.room_id || null,
      ...change
    })
  const favorite = (exam, roomId, on) => post(exam, `/exams/${exam.id}/favorite`, { room_id: roomId, on })

  if (!exams.length) {
    return (
      <div className="ep-empty">
        <p>
          <strong>No exams yet.</strong>
        </p>
        <p className="ep-hint">Upload the files from the heads of series above; their exams will be listed here.</p>
      </div>
    )
  }

  const counts = Object.fromEntries(FILTERS.map(([id]) => [id, exams.filter((e) => filterExam(id, e, run)).length]))
  const shown = exams.filter(
    (e) =>
      filterExam(filter, e, run) &&
      matches(query, e.subject, e.professor, e.series || '', e.groups, e.specialization || '', e.source_file)
  )
  const days = examsByDay(shown)

  return (
    <div className="ep-card">
      <div className="ep-card-head">
        <h3>Exams ({exams.length})</h3>
      </div>
      <p className="ep-hint">
        The planner chooses the interval and room. To decide yourself, <strong>fix</strong> an interval,
        a room or both: they are kept on every run. ★ Favourite rooms are tried first for this subject
        and professor, in every session.
      </p>
      <div className="ep-toolbar">
        <input
          type="search"
          value={query}
          placeholder="Search subject, professor, series or group"
          onChange={(e) => setQuery(e.target.value)}
          aria-label="Search exams"
        />
        <div className="ep-chips" role="group" aria-label="Show">
          {FILTERS.map(([id, label]) => (
            <button
              key={id}
              type="button"
              className={'ep-chip' + (filter === id ? ' on' : '') + (id === 'attention' && counts[id] ? ' warn' : '')}
              aria-pressed={filter === id}
              onClick={() => setFilter(id)}
            >
              {label} <span className="ep-chip-count">{counts[id]}</span>
            </button>
          ))}
        </div>
      </div>
      {error && (
        <p className="ep-banner error" role="alert">
          {error}
          <button type="button" className="ep-dismiss" aria-label="Dismiss" onClick={() => setError('')}>
            ×
          </button>
        </p>
      )}
      {shown.length === 0 ? (
        <div className="ep-empty ep-empty-inline">
          <p>No exam matches.</p>
          <button
            type="button"
            className="btn"
            onClick={() => {
              setQuery('')
              setFilter('all')
            }}
          >
            Show all exams
          </button>
        </div>
      ) : (
        <div className="ep-table-wrap">
          <table className="ep-table ep-exam-table">
            <thead>
              <tr>
                <th>Exam</th>
                <th>Who sits it</th>
                <th>Seats</th>
                <th>Fixed interval</th>
                <th>Fixed room</th>
                <th>Favourite rooms</th>
                <th>Plan</th>
              </tr>
            </thead>
            {days.map(([date, dayExams]) => (
              <tbody key={date}>
                <tr className="ep-day-row">
                  <th colSpan={7} scope="rowgroup">
                    {formatDay(date)} <span className="ep-hint">· {plural(dayExams.length, 'exam')}</span>
                  </th>
                </tr>
                {dayExams.map((exam) => {
                  const place = placeOf(exam)
                  const status = examStatus(exam, run)
                  const reason = run?.unscheduled?.find((u) => u.exam_id === exam.id)?.reason
                  const locked = Boolean(exam.confirmed)
                  // All faculty rooms; those that cannot hold this exam are listed but disabled.
                  const choices = roomChoices(rooms, exam, [exam.pin?.room_id, ...exam.favorites])
                  // Favourites: the same room order for every exam (as on the Rooms screen).
                  const order = (c) => {
                    const i = rooms.findIndex((r) => r.id === c.id)
                    return i < 0 ? rooms.length : i
                  }
                  const favChoices = [...choices].sort((a, b) => order(a) - order(b))
                  const lockText = 'Confirmed: retract it on the Plan screen to change it'
                  return (
                    <tr
                      key={exam.id}
                      id={`ep-exam-${exam.id}`}
                      className={
                        (exam.pin ? 'pinned' : '') +
                        (flash === exam.id ? ' ep-flash' : '') +
                        (saving === exam.id ? ' ep-saving' : '')
                      }
                    >
                      <td>
                        <strong>{exam.subject}</strong>
                        <span className="ep-sub">
                          {exam.professor}
                          {exam.specialization ? ` · ${exam.specialization}` : ''}
                          {exam.year ? ` · year ${exam.year}` : ''}
                        </span>
                      </td>
                      <td>
                        {groupsText(exam)}
                        {exam.groups.length > 0 && exam.series && <span className="ep-sub">series {exam.series}</span>}
                      </td>
                      <td
                        className="ep-nowrap"
                        title={exam.spacing > 0 ? `${exam.students} students, ${spacingText(exam)}` : undefined}
                      >
                        {seatsOf(exam)}
                        {exam.spacing > 0 && (
                          <span className="ep-sub">
                            {exam.students} st. · {spacingText(exam)}
                          </span>
                        )}
                      </td>
                      <td>
                        <select
                          value={exam.pin?.slot || ''}
                          disabled={locked || saving === exam.id}
                          title={locked ? lockText : undefined}
                          aria-label={`Fixed interval for ${exam.subject}`}
                          className={'ep-pick ep-pick-slot' + (exam.pin?.slot ? ' ep-set' : '')}
                          onChange={(e) => pin(exam, { slot: e.target.value || null })}
                        >
                          <option value="">Any</option>
                          {slots.map((s) => {
                            // With a fixed room: intervals where others confirmed it are off.
                            const by = exam.pin?.room_id ? takenBy(taken, exam.date, s, exam.pin.room_id) : null
                            return (
                              <option key={s} value={s} disabled={Boolean(by) && exam.pin?.slot !== s}>
                                {slotText(s)}
                                {by ? ` · confirmed by ${by}` : ''}
                              </option>
                            )
                          })}
                        </select>
                      </td>
                      <td>
                        <select
                          value={exam.pin?.room_id || ''}
                          disabled={locked || saving === exam.id}
                          title={locked ? lockText : undefined}
                          aria-label={`Fixed room for ${exam.subject}`}
                          className={'ep-pick ep-pick-room' + (exam.pin?.room_id ? ' ep-set' : '')}
                          onChange={(e) => pin(exam, { room_id: Number(e.target.value) || null })}
                        >
                          <option value="">Any</option>
                          {choices.map((c) => {
                            // Confirmed by others at the fixed interval (or all day).
                            const by = exam.pin?.slot
                              ? takenBy(taken, exam.date, exam.pin.slot, c.id)
                              : takenAllDay(taken, exam.date, slots, c.id)
                                ? 'others all day'
                                : null
                            const why = c.reason || (by ? `confirmed by ${by}` : '')
                            return (
                              <option key={c.id} value={c.id} disabled={Boolean(why) && exam.pin?.room_id !== c.id}>
                                {choiceText({ ...c, reason: why })}
                              </option>
                            )
                          })}
                        </select>
                        {exam.pin && !locked && (
                          <button
                            type="button"
                            className="ep-link ep-clear"
                            onClick={() => pin(exam, { slot: null, room_id: null })}
                            aria-label={`Unfix ${exam.subject}`}
                          >
                            Unfix
                          </button>
                        )}
                      </td>
                      <td>
                        <FavoritesPicker
                          exam={exam}
                          choices={favChoices}
                          roomName={roomName}
                          onToggle={(roomId, on) => favorite(exam, roomId, on)}
                        />
                      </td>
                      <td className="ep-plan-cell">
                        <StatusBadge status={status} reason={reason} />
                        {place && (
                          <span className="ep-sub ep-nowrap">
                            {slotText(place.slot)} · {roomName(place.room_id)}
                          </span>
                        )}
                        {reason && <span className="ep-sub ep-reason">{reason}</span>}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            ))}
          </table>
        </div>
      )}
    </div>
  )
}

export default function SessionView(props) {
  const { detail, setSessionId, goToResult, setView } = props
  if (!props.sessionId) return <SessionPicker {...props} />
  if (!detail)
    return (
      <div className="ep-empty">
        <p>Loading the session…</p>
      </div>
    )
  return (
    <div className="ep-stack">
      <SessionBar
        detail={detail}
        setSessionId={setSessionId}
        setView={setView}
        call={props.call}
        setDetail={props.setDetail}
        actions={
          detail.exams.length > 0 && (
            <button type="button" className="btn primary" onClick={goToResult}>
              Go to the plan →
            </button>
          )
        }
      />
      <ImportBox {...props} />
      <ExamTable {...props} />
    </div>
  )
}

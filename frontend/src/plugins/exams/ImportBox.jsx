import React, { useEffect, useRef, useState } from 'react'
import { ask } from './ConfirmDialog'
import { href } from './examApi'
import { formatDay, importedFiles, plural, readFile } from './examLib'

// What a head of series writes in the file: four columns are enough.
const GUIDE = [
  ['disciplina', true, 'The subject.'],
  ['profesor', true, 'The same spelling in every file.'],
  ['data', true, 'The day chosen by the professor, e.g. 25.01.2027.'],
  ['studenti', true, 'How many students sit the exam.'],
  ['grupe', false, 'Empty when the whole series sits it; "30221, 30222" when only some groups do.'],
  ['serie, specializare, an', false, 'Once, above the table (see the example). Without "serie", the file name is the series.'],
  ['sectie', false, 'Above the table too, only at a faculty with a Romanian and an English line: romana or engleza. Each line has its own series.'],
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

export default function ImportBox({ call, faculty, detail, setDetail, config }) {
  const fileRef = useRef(null)
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)
  const [report, setReport] = useState(null)
  const [pending, setPending] = useState(null) // files waiting for removal confirmation
  const [samples, setSamples] = useState([])
  const files = importedFiles(detail.exams)

  useEffect(() => {
    if (!config?.demo) return undefined
    let current = true
    call('/samples').then((res) => current && res.ok && setSamples(res.data.filter((s) => s.faculty === faculty)))
    return () => {
      current = false
    }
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
    const { added, updated, removed, warnings } = res.data
    const parts = [`${added} new`, `${updated} updated`]
    if (removed) parts.push(`${removed} removed`)
    setReport({
      ok: `Imported ${list.map((f) => f.filename).join(', ')}: ${parts.join(', ')}.`,
      warnings: warnings || []
    })
    setDetail(res.data.detail)
  }

  async function removeFile(filename, count) {
    const ok = await ask({
      title: `Remove ${filename}?`,
      body: `All ${plural(count, 'exam')} imported from ${filename} will be deleted, along with their pins and any confirmed rooms.`,
      confirm: 'Remove file',
      tone: 'danger'
    })
    if (!ok) return
    setBusy(true)
    setReport(null)
    const res = await call(`/sessions/${detail.session.id}/files/delete`, { filename, force: true })
    setBusy(false)
    if (res.ok) {
      setReport({ ok: `Removed ${filename} (${plural(res.data.removed, 'exam')}).` })
      setDetail(res.data.detail)
    } else {
      setReport({ errors: [{ message: res.data?.error || 'The file could not be removed.' }] })
    }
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
                <button
                  type="button"
                  className="ep-dismiss"
                  disabled={busy}
                  aria-label={`Remove ${name}`}
                  title={`Remove all exams from ${name}`}
                  onClick={() => removeFile(name, count)}
                >
                  ×
                </button>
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
                  : r.duration_exceeded
                    ? `duration no longer fits its confirmed interval (${r.combined_minutes ?? r.duration} min > ${r.slot_minutes} min): its confirmed room will be released`
                  : r.outgrown
                    ? `now needs ${r.seats} seats (room has ${r.capacity ?? 'no'} seats): its confirmed room will be released`
                    : r.professor_conflict
                      ? `${r.professor} already has another confirmed exam in that interval: its confirmed room will be released`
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
      {report?.warnings?.length > 0 && (
        <div className="ep-issues warning" role="status">
          <strong>Check professor names across faculties:</strong>
          <ul>
            {report.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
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

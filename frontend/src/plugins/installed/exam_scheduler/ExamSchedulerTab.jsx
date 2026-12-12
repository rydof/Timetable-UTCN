import React, { useEffect, useState } from 'react'
import {
  fetchScenarios,
  getScenarioCsvUrl,
  solveSchedule,
  validateData
} from './api'
import ScheduleView from './ScheduleView'
import './exam-scheduler.css'

export default function ExamSchedulerTab() {
  const [scenarios, setScenarios] = useState([])
  const [activeScenarioId, setActiveScenarioId] = useState('full_session')
  const [exams, setExams] = useState([])
  const [rooms, setRooms] = useState([])
  const [calendar, setCalendar] = useState({
    start_date: '2026-06-15',
    end_date: '2026-06-19',
    day_start: '08:00',
    day_end: '18:00',
    slot_step_minutes: 60,
    room_reservations: [],
    professor_unavailability: [],
    unverified_intervals: []
  })
  const [availabilityMode, setAvailabilityMode] = useState('simulated')
  const [rawText, setRawText] = useState('')
  const [validationErrors, setValidationErrors] = useState([])
  const [validationOkMsg, setValidationOkMsg] = useState('')
  const [pins, setPins] = useState([])
  const [result, setResult] = useState(null)
  const [invalidPins, setInvalidPins] = useState([])
  const [loading, setLoading] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  const applyScenario = (sc) => {
    if (!sc) return
    setActiveScenarioId(sc.id)
    setExams(sc.exams || [])
    setRooms(sc.rooms || [])
    setCalendar(sc.calendar || {})
    setPins([])
    setResult(null)
    setInvalidPins([])
    setValidationErrors([])
    setValidationOkMsg('')
    setErrorMsg('')
  }

  useEffect(() => {
    let mounted = true
    fetchScenarios()
      .then(({ ok, data }) => {
        if (!mounted || !ok || !Array.isArray(data?.scenarios)) return
        setScenarios(data.scenarios)
        if (data.scenarios.length > 0) {
          applyScenario(data.scenarios[0])
        }
      })
      .catch(() => {})
    return () => {
      mounted = false
    }
  }, [])

  const handleFileUpload = async (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    const text = await file.text()
    setRawText(text)
    setValidationErrors([])
    setValidationOkMsg('')
  }

  const handleValidate = async () => {
    setValidationErrors([])
    setValidationOkMsg('')
    setErrorMsg('')
    const payload = rawText.trim()
      ? { text: rawText, rooms, calendar }
      : { exams, rooms, calendar }
    try {
      const { data } = await validateData(payload)
      if (!data.valid) {
        setValidationErrors(data.errors || [])
        return false
      }
      if (data.normalized) {
        setExams(data.normalized.exams)
        setRooms(data.normalized.rooms)
        setCalendar(data.normalized.calendar)
      }
      setValidationOkMsg('Datele sunt valide și pregătite pentru planificare.')
      return true
    } catch {
      setErrorMsg('Eroare la validarea datelor.')
      return false
    }
  }

  const runSolve = async (pinsOverride = pins) => {
    setLoading(true)
    setErrorMsg('')
    setInvalidPins([])
    setValidationErrors([])
    try {
      const payload = {
        exams,
        rooms,
        calendar,
        pins: pinsOverride,
        previous_schedule: result?.scheduled || null,
        availability_mode: availabilityMode
      }
      const { status, data } = await solveSchedule(payload)
      if (status === 409 && data?.status === 'invalid_pins') {
        setInvalidPins(data.invalid_pins || [])
        return
      }
      if (status === 400) {
        setValidationErrors(data?.errors || [])
        return
      }
      if (data?.status === 'ok') {
        setResult(data)
      } else {
        setErrorMsg('Nu s-a putut genera orarul.')
      }
    } catch {
      setErrorMsg('Eroare de rețea la comunicarea cu planificatorul.')
    } finally {
      setLoading(false)
    }
  }

  const handleToggleRoomClosed = (roomId) => {
    setRooms((prev) =>
      prev.map((r) => (r.id === roomId ? { ...r, closed: !r.closed } : r))
    )
  }

  const handleTogglePin = (item) => {
    setPins((prev) => {
      const exists = prev.some((p) => p.exam_id === item.exam_id)
      if (exists) {
        return prev.filter((p) => p.exam_id !== item.exam_id)
      }
      return [
        ...prev,
        {
          exam_id: item.exam_id,
          date: item.date,
          start: item.start,
          end: item.end,
          room_id: item.room_id
        }
      ]
    })
  }

  const handleUnlockInvalidAndRecalc = () => {
    const badIds = new Set(invalidPins.map((p) => p.exam_id))
    const nextPins = pins.filter((p) => !badIds.has(p.exam_id))
    setPins(nextPins)
    setInvalidPins([])
    runSolve(nextPins)
  }

  const pinnedIds = new Set(pins.map((p) => p.exam_id))

  return (
    <section className="es-container" aria-label="Planificator Sesiune Examene">
      <header className="es-header">
        <div>
          <h2>Planificator Sesiune Examene</h2>
          <p>
            Programare exactă (Branch-and-Bound) cu respectarea capacității,
            dotărilor, disponibilității și fixărilor.
          </p>
        </div>
        <div className="es-scenarios">
          {scenarios.map((sc) => (
            <button
              key={sc.id}
              type="button"
              className={
                'nav-btn ' + (activeScenarioId === sc.id ? 'active' : '')
              }
              onClick={() => applyScenario(sc)}
            >
              {sc.title}
            </button>
          ))}
          <a
            className="nav-btn"
            href={getScenarioCsvUrl(activeScenarioId)}
            download
          >
            Descarcă CSV exemplu
          </a>
        </div>
      </header>

      <div className="es-controls-grid">
        <div className="es-panel">
          <h3>Perioadă și disponibilitate</h3>
          <div className="es-form-row">
            <label>
              De la:
              <input
                type="date"
                value={calendar.start_date || ''}
                onChange={(e) =>
                  setCalendar({ ...calendar, start_date: e.target.value, dates: undefined })
                }
              />
            </label>
            <label>
              Până la:
              <input
                type="date"
                value={calendar.end_date || ''}
                onChange={(e) =>
                  setCalendar({ ...calendar, end_date: e.target.value, dates: undefined })
                }
              />
            </label>
            <label>
              Ora început:
              <input
                type="time"
                value={calendar.day_start || '08:00'}
                onChange={(e) =>
                  setCalendar({ ...calendar, day_start: e.target.value })
                }
              />
            </label>
            <label>
              Ora sfârșit:
              <input
                type="time"
                value={calendar.day_end || '18:00'}
                onChange={(e) =>
                  setCalendar({ ...calendar, day_end: e.target.value })
                }
              />
            </label>
          </div>
          <div className="es-form-row">
            <label>
              Disponibilitate săli:
              <select
                value={availabilityMode}
                onChange={(e) => setAvailabilityMode(e.target.value)}
              >
                <option value="simulated">Simulată (date scenariu)</option>
                <option value="live">Live (/availability-data.json)</option>
              </select>
            </label>
          </div>
        </div>

        <div className="es-panel">
          <h3>Încărcare date (JSON sau CSV)</h3>
          <input
            type="file"
            accept=".json,.csv,text/csv,application/json"
            onChange={handleFileUpload}
            aria-label="Încarcă fișier JSON sau CSV"
          />
          <textarea
            rows={4}
            placeholder="Opțional: lipiți aici conținut JSON sau CSV..."
            value={rawText}
            onChange={(e) => setRawText(e.target.value)}
          />
          <div className="es-actions-row">
            <button type="button" className="nav-btn" onClick={handleValidate}>
              Validează datele
            </button>
            <button
              type="button"
              className="nav-btn active"
              disabled={loading}
              onClick={() => runSolve()}
            >
              {loading
                ? 'Se calculează...'
                : result
                  ? 'Recalculează orarul'
                  : 'Generează orarul'}
            </button>
          </div>
        </div>
      </div>

      {validationErrors.length > 0 && (
        <div className="es-alert es-alert-error" role="alert">
          <strong>Date invalide ({validationErrors.length}):</strong>
          <ul>
            {validationErrors.map((err, i) => (
              <li key={i}>{err.message}</li>
            ))}
          </ul>
        </div>
      )}

      {validationOkMsg && (
        <div className="es-alert es-alert-ok" role="status">
          {validationOkMsg}
        </div>
      )}

      {errorMsg && (
        <div className="es-alert es-alert-error" role="alert">
          {errorMsg}
        </div>
      )}

      {invalidPins.length > 0 && (
        <div className="es-alert es-alert-error" role="alert">
          <strong>Programări fixate invalide:</strong>
          <ul>
            {invalidPins.map((ip) => (
              <li key={ip.exam_id}>
                <strong>{ip.exam_id}:</strong> {(ip.reasons || []).join(' ')}
              </li>
            ))}
          </ul>
          <button
            type="button"
            className="nav-btn active"
            onClick={handleUnlockInvalidAndRecalc}
          >
            Deblochează și recalculează
          </button>
        </div>
      )}

      {rooms.length > 0 && (
        <section className="es-rooms-panel" aria-label="Săli disponibile">
          <h3>Săli ({rooms.length})</h3>
          <div className="es-rooms-list">
            {rooms.map((rm) => (
              <div
                key={rm.id}
                className={'es-room-chip ' + (rm.closed ? 'es-room-closed' : '')}
              >
                <span>
                  <strong>{rm.id}</strong> ({rm.capacity} locuri)
                </span>
                <button
                  type="button"
                  className="nav-btn"
                  onClick={() => handleToggleRoomClosed(rm.id)}
                >
                  {rm.closed ? 'Redeschide sala' : 'Închide sala'}
                </button>
              </div>
            ))}
          </div>
        </section>
      )}

      {result && (
        <>
          <div className="es-stats-bar" role="status">
            <span>
              Programate: <strong>{result.stats.scheduled_count}</strong> /{' '}
              {result.stats.total_exams}
            </span>
            <span>
              Neprogramate: <strong>{result.stats.unscheduled_count}</strong>
            </span>
            <span>
              Penalizare aceeași zi: <strong>{result.stats.same_day_penalty}</strong>
            </span>
            <span>
              Modificări: <strong>{result.stats.changes_count}</strong>
            </span>
            <span>
              Optim: <strong>{result.optimal ? 'Da' : 'Limită timp'}</strong>
            </span>
          </div>
          <ScheduleView
            scheduled={result.scheduled}
            unscheduled={result.unscheduled}
            pinnedIds={pinnedIds}
            onTogglePin={handleTogglePin}
          />
        </>
      )}
    </section>
  )
}

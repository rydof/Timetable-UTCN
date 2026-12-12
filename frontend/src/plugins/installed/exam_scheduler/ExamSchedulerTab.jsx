import React, { useEffect, useId, useMemo, useState } from 'react'
import {
  fetchCampusRooms,
  fetchRoomsConfig,
  fetchScenarios,
  getScenarioCsvUrl,
  saveRoomsConfig,
  solveSchedule,
  validateData
} from './api'
import ScheduleView from './ScheduleView'
import './exam-scheduler.css'

const WORKSPACE_TABS = [
  { id: 'board', label: 'Schedule Board' },
  { id: 'exams', label: 'Exams & Rules' },
  { id: 'rooms', label: 'Rooms & Faculty Access' },
  { id: 'import', label: 'Import & Availability' }
]

const SOURCE_LABELS = {
  explicit: 'Explicit',
  utcn_catalog: 'UTCN Catalog',
  timetable_history: 'Timetable History',
  room_type_heuristic: 'Heuristic'
}

export default function ExamSchedulerTab() {
  const baseId = useId()
  const [workspaceTab, setWorkspaceTab] = useState('board')
  const [scenarios, setScenarios] = useState([])
  const [activeScenarioId, setActiveScenarioId] = useState('standard_session')
  const [exams, setExams] = useState([])
  const [rooms, setRooms] = useState([])
  const [calendar, setCalendar] = useState({
    start_date: '2026-06-15',
    end_date: '2026-06-19',
    day_start: '08:00',
    day_end: '20:00',
    slot_step_minutes: 180,
    room_reservations: [],
    professor_unavailability: [],
    unverified_intervals: []
  })
  const [availabilityMode, setAvailabilityMode] = useState('simulated')
  const [rawText, setRawText] = useState('')
  const [validationErrors, setValidationErrors] = useState([])
  const [validationWarnings, setValidationWarnings] = useState([])
  const [validationOkMsg, setValidationOkMsg] = useState('')
  const [pins, setPins] = useState([])
  const [rejections, setRejections] = useState([])
  const [faculties, setFaculties] = useState(['AC', 'ETTI', 'IE', 'CONS', 'INSTA', 'ARMM', 'IMM', 'IIRMP', 'AIRI', 'CUNBM'])
  const [buildingFilter, setBuildingFilter] = useState('ALL')
  const [facultyFilter, setFacultyFilter] = useState('ALL')
  const [newFaculty, setNewFaculty] = useState('')
  const [newRoom, setNewRoom] = useState({ id: '', building: 'Baritiu', capacity: 40 })
  const [rulesDirty, setRulesDirty] = useState(false)
  const [rulesSavedMsg, setRulesSavedMsg] = useState('')
  const [result, setResult] = useState(null)
  const [invalidPins, setInvalidPins] = useState([])
  const [dirty, setDirty] = useState(false)
  const [loading, setLoading] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  const applyScenario = (sc) => {
    if (!sc) return
    setActiveScenarioId(sc.id)
    setExams(sc.exams || [])
    setRooms(sc.rooms || [])
    setCalendar(sc.calendar || {})
    setPins([])
    setRejections([])
    setResult(null)
    setInvalidPins([])
    setValidationErrors([])
    setValidationWarnings([])
    setValidationOkMsg('')
    setErrorMsg('')
    setDirty(false)
  }

  useEffect(() => {
    let mounted = true
    Promise.all([
      fetchScenarios().catch(() => ({ ok: false })),
      fetchRoomsConfig().catch(() => ({ ok: false }))
    ]).then(([scRes, cfgRes]) => {
      if (!mounted) return
      if (cfgRes?.ok && cfgRes.data) {
        if (Array.isArray(cfgRes.data.faculties) && cfgRes.data.faculties.length) {
          setFaculties(cfgRes.data.faculties)
        }
      }
      if (scRes?.ok && Array.isArray(scRes.data?.scenarios)) {
        setScenarios(scRes.data.scenarios)
        if (scRes.data.scenarios.length > 0) {
          const first = scRes.data.scenarios[0]
          const overrides = cfgRes?.ok ? cfgRes.data?.room_overrides || {} : {}
          const mergedRooms = (first.rooms || []).map((rm) =>
            overrides[rm.id] ? { ...rm, ...overrides[rm.id] } : rm
          )
          applyScenario({ ...first, rooms: mergedRooms })
        }
      }
    })
    return () => {
      mounted = false
    }
  }, [])

  const handleLoadCampusRooms = async () => {
    setErrorMsg('')
    try {
      const { ok, data } = await fetchCampusRooms()
      if (ok && Array.isArray(data?.rooms)) {
        setRooms(data.rooms)
        setBuildingFilter('ALL')
        setDirty(true)
        setValidationOkMsg(`Loaded ${data.rooms.length} UTCN campus rooms across all buildings.`)
      }
    } catch {
      setErrorMsg('Failed to load campus rooms.')
    }
  }

  const handleSaveRoomsConfig = async () => {
    setErrorMsg('')
    setRulesSavedMsg('')
    try {
      const { ok } = await saveRoomsConfig({ faculties, rooms })
      if (ok) {
        setRulesDirty(false)
        setRulesSavedMsg('Room & faculty rules saved to database.')
      } else {
        setErrorMsg('Failed to save room & faculty rules.')
      }
    } catch {
      setErrorMsg('Network error while saving room & faculty rules.')
    }
  }

  const handleAddFaculty = (e) => {
    e.preventDefault()
    const code = newFaculty.trim().toUpperCase()
    if (!code || faculties.includes(code)) return
    setFaculties((prev) => [...prev, code])
    setNewFaculty('')
    setRulesDirty(true)
  }

  const handleAddRoom = (e) => {
    e.preventDefault()
    const rid = newRoom.id.trim()
    const bld = newRoom.building.trim() || 'Baritiu'
    const cap = Math.max(1, parseInt(newRoom.capacity, 10) || 40)
    if (!rid || rooms.some((r) => r.id === rid)) return
    setRooms((prev) => [
      {
        id: rid,
        building: bld,
        capacity: cap,
        capacity_source: 'explicit',
        capacity_estimated: false,
        equipment: ['projector'],
        allowed_faculties: [],
        closed: false,
        custom: true
      },
      ...prev
    ])
    setNewRoom({ id: '', building: bld, capacity: 40 })
    setDirty(true)
    setRulesDirty(true)
  }

  const handleToggleRoomFaculty = (roomId, facCode) => {
    setRooms((prev) =>
      prev.map((r) => {
        if (r.id !== roomId) return r
        if (facCode === 'ALL') {
          return { ...r, allowed_faculties: [] }
        }
        const cur = Array.isArray(r.allowed_faculties) ? r.allowed_faculties : []
        const next = cur.includes(facCode)
          ? cur.filter((f) => f !== facCode)
          : [...cur, facCode]
        return { ...r, allowed_faculties: next }
      })
    )
    setDirty(true)
    setRulesDirty(true)
  }

  const handleFileUpload = async (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    const text = await file.text()
    setRawText(text)
    setValidationErrors([])
    setValidationWarnings([])
    setValidationOkMsg('')
  }

  const handleValidate = async () => {
    setValidationErrors([])
    setValidationWarnings([])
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
      setValidationWarnings(data.warnings || [])
      setValidationOkMsg('Data is valid and ready for scheduling.')
      return true
    } catch {
      setErrorMsg('Validation request failed.')
      return false
    }
  }

  const runSolve = async (pinsOverride = pins, rejectionsOverride = rejections) => {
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
        rejections: rejectionsOverride,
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
        setDirty(false)
        setWorkspaceTab('board')
      } else {
        setErrorMsg('Could not generate schedule.')
      }
    } catch {
      setErrorMsg('Network error while communicating with the scheduler.')
    } finally {
      setLoading(false)
    }
  }

  const handleToggleRoomClosed = (roomId) => {
    setRooms((prev) =>
      prev.map((r) => (r.id === roomId ? { ...r, closed: !r.closed } : r))
    )
    setDirty(true)
  }

  const handleRoomCapacityChange = (roomId, val) => {
    const parsed = parseInt(val, 10)
    setRooms((prev) =>
      prev.map((r) =>
        r.id === roomId
          ? {
              ...r,
              capacity: Number.isFinite(parsed) && parsed > 0 ? parsed : r.capacity,
              capacity_estimated: false,
              capacity_source: 'explicit'
            }
          : r
      )
    )
    setDirty(true)
  }

  const handleExamChange = (examId, patch) => {
    setExams((prev) =>
      prev.map((ex) => (ex.id === examId ? { ...ex, ...patch } : ex))
    )
    setDirty(true)
  }

  const handleTogglePin = (item) => {
    const roomIds =
      item.room_ids && item.room_ids.length ? item.room_ids : [item.room_id]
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
          room_ids: roomIds
        }
      ]
    })
    setDirty(true)
  }

  const handleRejectHour = (item) => {
    setRejections((prev) => {
      const exists = prev.some(
        (r) => r.exam_id === item.exam_id && r.start === item.start && !r.building
      )
      if (exists) return prev
      return [...prev, { exam_id: item.exam_id, start: item.start }]
    })
    setDirty(true)
  }

  const handleRejectBuilding = (item) => {
    setRejections((prev) => {
      const exists = prev.some(
        (r) => r.exam_id === item.exam_id && r.building === item.building && !r.start
      )
      if (exists) return prev
      return [...prev, { exam_id: item.exam_id, building: item.building }]
    })
    setDirty(true)
  }

  const handleRemoveRejection = (index) => {
    setRejections((prev) => prev.filter((_, i) => i !== index))
    setDirty(true)
  }

  const handleUnlockInvalidAndRecalc = () => {
    const badIds = new Set(invalidPins.map((p) => p.exam_id))
    const nextPins = pins.filter((p) => !badIds.has(p.exam_id))
    setPins(nextPins)
    setInvalidPins([])
    runSolve(nextPins, rejections)
  }

  const pinnedIds = useMemo(() => new Set(pins.map((p) => p.exam_id)), [pins])
  const buildings = useMemo(
    () => Array.from(new Set(rooms.map((r) => r.building).filter(Boolean))).sort(),
    [rooms]
  )
  const visibleRooms = useMemo(
    () =>
      rooms.filter((r) => {
        if (buildingFilter !== 'ALL' && r.building !== buildingFilter) return false
        if (facultyFilter === 'SHARED') return !(r.allowed_faculties && r.allowed_faculties.length)
        if (facultyFilter !== 'ALL') {
          const facs = r.allowed_faculties || []
          return facs.length === 0 || facs.includes(facultyFilter)
        }
        return true
      }),
    [rooms, buildingFilter, facultyFilter]
  )
  const closedRooms = useMemo(() => rooms.filter((r) => r.closed), [rooms])

  return (
    <section className="es-shell" aria-label="Exam Session Scheduler">
      <header className="es-topbar">
        <div className="es-title-block">
          <h2>Exam Session Scheduler</h2>
          <p>
            Assigns rooms and 3-hour blocks (08:00–20:00) for pre-assigned exam
            days, with same-building multi-room splits, spaced seating, and
            professor feedback.
          </p>
        </div>

        <div className="es-toolbar-actions">
          <div className="es-scenario-pills" role="group" aria-label="Demo scenarios">
            {scenarios.map((sc) => (
              <button
                key={sc.id}
                type="button"
                className={
                  'btn ' + (activeScenarioId === sc.id ? 'primary' : '')
                }
                onClick={() => applyScenario(sc)}
              >
                {sc.title}
              </button>
            ))}
          </div>
          <div className="es-primary-cta">
            <button
              type="button"
              className="btn"
              onClick={handleLoadCampusRooms}
            >
              Load Campus Rooms
            </button>
            <a
              className="btn"
              href={getScenarioCsvUrl(activeScenarioId)}
              download
            >
              Sample CSV
            </a>
            <button
              type="button"
              className="btn primary"
              disabled={loading}
              onClick={() => runSolve()}
            >
              {loading
                ? 'Scheduling...'
                : result
                  ? dirty
                    ? 'Re-run Scheduler •'
                    : 'Re-run Scheduler'
                  : 'Generate Schedule'}
            </button>
          </div>
        </div>
      </header>

      {result && (
        <div className="es-kpi-strip" role="status">
          <div className="es-kpi">
            <span className="es-kpi-label">Scheduled</span>
            <strong className="es-kpi-val mono">
              {result.stats.scheduled_count}/{result.stats.total_exams}
            </strong>
          </div>
          <div className="es-kpi">
            <span className="es-kpi-label">Multi-Room</span>
            <strong className="es-kpi-val mono">
              {result.stats.multi_room_count}
            </strong>
          </div>
          <div className="es-kpi">
            <span className="es-kpi-label">Spaced Seating</span>
            <strong className="es-kpi-val mono">
              {result.stats.spaced_count}
            </strong>
          </div>
          <div className="es-kpi">
            <span className="es-kpi-label">Pinned</span>
            <strong className="es-kpi-val mono">{pins.length}</strong>
          </div>
          <div className="es-kpi">
            <span className="es-kpi-label">Rejections</span>
            <strong className="es-kpi-val mono">{rejections.length}</strong>
          </div>
          <div className="es-kpi">
            <span className="es-kpi-label">Changes</span>
            <strong className="es-kpi-val mono">
              {result.stats.changes_count}
            </strong>
          </div>
        </div>
      )}

      {(pins.length > 0 || rejections.length > 0 || closedRooms.length > 0) && (
        <div className="es-constraints-bar" aria-label="Active constraints">
          <span className="es-constraints-label">Active constraints:</span>
          {pins.map((p) => (
            <button
              key={`pin-${p.exam_id}`}
              type="button"
              className="es-chip es-chip-pin"
              onClick={() => handleTogglePin(p)}
              title="Click to unpin"
            >
              Pin: {p.exam_id} ({p.start}) ×
            </button>
          ))}
          {rejections.map((r, idx) => (
            <button
              key={`rej-${idx}`}
              type="button"
              className="es-chip es-chip-rej"
              onClick={() => handleRemoveRejection(idx)}
              title="Click to remove rejection"
            >
              Exclude {r.exam_id}: {r.building || r.start} ×
            </button>
          ))}
          {closedRooms.map((rm) => (
            <button
              key={`cls-${rm.id}`}
              type="button"
              className="es-chip es-chip-closed"
              onClick={() => handleToggleRoomClosed(rm.id)}
              title="Click to reopen room"
            >
              Closed: {rm.id} ×
            </button>
          ))}
        </div>
      )}

      {validationErrors.length > 0 && (
        <div className="es-alert es-alert-error" role="alert">
          <strong>Validation errors ({validationErrors.length}):</strong>
          <ul>
            {validationErrors.map((err, i) => (
              <li key={i}>{err.message}</li>
            ))}
          </ul>
        </div>
      )}

      {validationWarnings.length > 0 && (
        <div className="es-alert es-alert-warn" role="status">
          <strong>Capacity auto-discovery ({validationWarnings.length}):</strong>
          <ul>
            {validationWarnings.slice(0, 5).map((w, i) => (
              <li key={i}>{w.message}</li>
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
          <strong>Invalid pinned assignments:</strong>
          <ul>
            {invalidPins.map((ip) => (
              <li key={ip.exam_id}>
                <strong>{ip.exam_id}:</strong> {(ip.reasons || []).join(' ')}
              </li>
            ))}
          </ul>
          <button
            type="button"
            className="btn primary"
            onClick={handleUnlockInvalidAndRecalc}
          >
            Unpin Invalid & Re-run
          </button>
        </div>
      )}

      <div className="es-tablist" role="tablist" aria-label="Scheduler workspace">
        {WORKSPACE_TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`${baseId}-tab-${t.id}`}
            aria-selected={workspaceTab === t.id}
            className="es-tab-btn"
            onClick={() => setWorkspaceTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {workspaceTab === 'board' && (
        <div role="tabpanel" aria-labelledby={`${baseId}-tab-board`}>
          {result ? (
            <ScheduleView
              scheduled={result.scheduled}
              unscheduled={result.unscheduled}
              pinnedIds={pinnedIds}
              onTogglePin={handleTogglePin}
              onRejectHour={handleRejectHour}
              onRejectBuilding={handleRejectBuilding}
            />
          ) : (
            <div className="es-empty-state">
              <p>
                Click <strong>Generate Schedule</strong> to assign rooms and
                3-hour slots for all {exams.length} exams.
              </p>
            </div>
          )}
        </div>
      )}

      {workspaceTab === 'exams' && (
        <div
          role="tabpanel"
          aria-labelledby={`${baseId}-tab-exams`}
          className="es-panel"
        >
          <div
            className="es-table-wrap"
            tabIndex={0}
            role="region"
            aria-label="Exams and scheduling rules"
          >
            <table className="es-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Subject</th>
                  <th>Faculty</th>
                  <th>Date</th>
                  <th>Professor</th>
                  <th>Students</th>
                  <th>Seat Spacing</th>
                  <th>Multi-Room</th>
                  <th>Max Rooms</th>
                </tr>
              </thead>
              <tbody>
                {exams.map((ex) => (
                  <tr key={ex.id}>
                    <th className="mono">{ex.id}</th>
                    <td>{ex.subject}</td>
                    <td>
                      <select
                        aria-label={`Faculty for ${ex.id}`}
                        value={ex.faculty || ''}
                        onChange={(e) =>
                          handleExamChange(ex.id, { faculty: e.target.value })
                        }
                      >
                        <option value="">Any</option>
                        {faculties.map((f) => (
                          <option key={f} value={f}>
                            {f}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>
                      <input
                        type="date"
                        aria-label={`Date for ${ex.id}`}
                        value={ex.date || ''}
                        onChange={(e) =>
                          handleExamChange(ex.id, { date: e.target.value })
                        }
                      />
                    </td>
                    <td>{ex.professor}</td>
                    <td className="mono">{ex.students}</td>
                    <td>
                      <select
                        aria-label={`Seat spacing for ${ex.id}`}
                        value={ex.capacity_multiplier || 1}
                        onChange={(e) =>
                          handleExamChange(ex.id, {
                            capacity_multiplier: Number(e.target.value)
                          })
                        }
                      >
                        <option value={1}>1× Normal</option>
                        <option value={2}>2× Free chair</option>
                        <option value={3}>3× Double gap</option>
                      </select>
                    </td>
                    <td>
                      <input
                        type="checkbox"
                        aria-label={`Allow multi-room for ${ex.id}`}
                        checked={Boolean(ex.allow_multi_room)}
                        onChange={(e) =>
                          handleExamChange(ex.id, {
                            allow_multi_room: e.target.checked,
                            max_rooms: e.target.checked
                              ? Math.max(2, ex.max_rooms || 2)
                              : 1
                          })
                        }
                      />
                    </td>
                    <td>
                      <input
                        type="number"
                        min={1}
                        max={4}
                        disabled={!ex.allow_multi_room}
                        aria-label={`Max rooms for ${ex.id}`}
                        value={ex.max_rooms || 1}
                        onChange={(e) =>
                          handleExamChange(ex.id, {
                            max_rooms: Math.max(1, Number(e.target.value) || 1)
                          })
                        }
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {workspaceTab === 'rooms' && (
        <div
          role="tabpanel"
          aria-labelledby={`${baseId}-tab-rooms`}
          className="es-panel"
        >
          <div className="es-rooms-toolbar">
            <label htmlFor={`${baseId}-bld-filter`}>Building:</label>
            <select
              id={`${baseId}-bld-filter`}
              value={buildingFilter}
              onChange={(e) => setBuildingFilter(e.target.value)}
            >
              <option value="ALL">All Buildings ({rooms.length})</option>
              {buildings.map((b) => (
                <option key={b} value={b}>
                  {b} ({rooms.filter((r) => r.building === b).length})
                </option>
              ))}
            </select>

            <label htmlFor={`${baseId}-fac-filter`}>Faculty:</label>
            <select
              id={`${baseId}-fac-filter`}
              value={facultyFilter}
              onChange={(e) => setFacultyFilter(e.target.value)}
            >
              <option value="ALL">All Faculties</option>
              <option value="SHARED">Shared Only</option>
              {faculties.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </select>

            <button
              type="button"
              className="btn primary"
              onClick={handleSaveRoomsConfig}
            >
              {rulesDirty ? 'Save Room & Faculty Rules •' : 'Save Room & Faculty Rules'}
            </button>
          </div>

          {rulesSavedMsg && (
            <div className="es-alert es-alert-ok" role="status">
              {rulesSavedMsg}
            </div>
          )}

          <div className="es-inline-forms">
            <form className="es-inline-form" onSubmit={handleAddFaculty}>
              <input
                type="text"
                placeholder="New faculty (e.g. MECH)"
                aria-label="New faculty code"
                value={newFaculty}
                onChange={(e) => setNewFaculty(e.target.value)}
              />
              <button type="submit" className="btn">
                + Add Faculty
              </button>
            </form>

            <form className="es-inline-form" onSubmit={handleAddRoom}>
              <input
                type="text"
                placeholder="Room ID (e.g. B-105)"
                aria-label="New room ID"
                value={newRoom.id}
                onChange={(e) => setNewRoom({ ...newRoom, id: e.target.value })}
              />
              <input
                type="text"
                placeholder="Building"
                aria-label="New room building"
                value={newRoom.building}
                onChange={(e) => setNewRoom({ ...newRoom, building: e.target.value })}
              />
              <input
                type="number"
                min={1}
                aria-label="New room capacity"
                value={newRoom.capacity}
                onChange={(e) => setNewRoom({ ...newRoom, capacity: e.target.value })}
              />
              <button type="submit" className="btn">
                + Add Room
              </button>
            </form>
          </div>

          <div
            className="es-table-wrap"
            tabIndex={0}
            role="region"
            aria-label="Rooms and faculty access"
          >
            <table className="es-table">
              <thead>
                <tr>
                  <th>Room</th>
                  <th>Building</th>
                  <th>Capacity</th>
                  <th>Source</th>
                  <th>Allowed Faculties</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {visibleRooms.map((rm) => {
                  const rmFacs = rm.allowed_faculties || []
                  return (
                    <tr key={rm.id} className={rm.closed ? 'es-row-closed' : ''}>
                      <th className="mono">{rm.id}</th>
                      <td>{rm.building}</td>
                      <td>
                        <input
                          type="number"
                          min={1}
                          aria-label={`Capacity for ${rm.id}`}
                          value={rm.capacity ?? ''}
                          onChange={(e) =>
                            handleRoomCapacityChange(rm.id, e.target.value)
                          }
                        />
                      </td>
                      <td>
                        <span className="es-badge">
                          {SOURCE_LABELS[rm.capacity_source] || 'Explicit'}
                        </span>
                      </td>
                      <td>
                        <div className="es-fac-chips">
                          <button
                            type="button"
                            className={'es-mini-btn ' + (rmFacs.length === 0 ? 'is-active' : '')}
                            onClick={() => handleToggleRoomFaculty(rm.id, 'ALL')}
                          >
                            All
                          </button>
                          {faculties.map((f) => {
                            const active = rmFacs.includes(f)
                            return (
                              <button
                                key={f}
                                type="button"
                                className={'es-mini-btn ' + (active ? 'is-active' : '')}
                                onClick={() => handleToggleRoomFaculty(rm.id, f)}
                              >
                                {f}
                              </button>
                            )
                          })}
                        </div>
                      </td>
                      <td>{rm.closed ? 'Closed' : 'Open'}</td>
                      <td>
                        <button
                          type="button"
                          className="btn"
                          onClick={() => handleToggleRoomClosed(rm.id)}
                        >
                          {rm.closed ? 'Reopen Room' : 'Close Room'}
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {workspaceTab === 'import' && (
        <div
          role="tabpanel"
          aria-labelledby={`${baseId}-tab-import`}
          className="es-import-grid"
        >
          <div className="es-panel">
            <h3>3-Hour Window & Availability</h3>
            <div className="es-form-grid">
              <label htmlFor={`${baseId}-day-start`}>
                Day start
                <input
                  id={`${baseId}-day-start`}
                  type="time"
                  value={calendar.day_start || '08:00'}
                  onChange={(e) =>
                    setCalendar({ ...calendar, day_start: e.target.value })
                  }
                />
              </label>
              <label htmlFor={`${baseId}-day-end`}>
                Day end
                <input
                  id={`${baseId}-day-end`}
                  type="time"
                  value={calendar.day_end || '20:00'}
                  onChange={(e) =>
                    setCalendar({ ...calendar, day_end: e.target.value })
                  }
                />
              </label>
              <label htmlFor={`${baseId}-avail-mode`}>
                Room availability source
                <select
                  id={`${baseId}-avail-mode`}
                  value={availabilityMode}
                  onChange={(e) => setAvailabilityMode(e.target.value)}
                >
                  <option value="simulated">Simulated (scenario data)</option>
                  <option value="live">Live (/availability-data.json)</option>
                </select>
              </label>
            </div>
          </div>

          <div className="es-panel">
            <h3>Import JSON or CSV</h3>
            <label htmlFor={`${baseId}-file-input`}>
              Upload file
              <input
                id={`${baseId}-file-input`}
                type="file"
                accept=".json,.csv,text/csv,application/json"
                onChange={handleFileUpload}
              />
            </label>
            <label htmlFor={`${baseId}-raw-text`}>
              Or paste JSON / CSV content
              <textarea
                id={`${baseId}-raw-text`}
                rows={5}
                placeholder="Paste JSON or CSV exams here..."
                value={rawText}
                onChange={(e) => setRawText(e.target.value)}
              />
            </label>
            <div className="es-actions-row">
              <button type="button" className="btn" onClick={handleValidate}>
                Validate Data
              </button>
              <button
                type="button"
                className="btn primary"
                disabled={loading}
                onClick={() => runSolve()}
              >
                Generate Schedule
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}

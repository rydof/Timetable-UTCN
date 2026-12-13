import React, { useCallback, useEffect, useState } from 'react'
import { api, resetToken, setFaculty } from './examApi'
import RoomsView from './RoomsView'
import SessionView from './SessionView'
import ResultView from './ResultView'
import OverviewView from './OverviewView'
import FacultiesDialog from './FacultiesDialog'
import SessionsDialog from './SessionsDialog'
import './exams.css'

const FACULTY_KEY = 'utcn-exam-faculty'
const VIEW_KEY = 'utcn-exam-view'
const sessionKey = (faculty) => `utcn-exam-session-${faculty}`

function readLocal(key) {
  try {
    return localStorage.getItem(key) || ''
  } catch (e) {
    return ''
  }
}

function writeLocal(key, value) {
  try {
    if (value) localStorage.setItem(key, value)
    else localStorage.removeItem(key)
  } catch (e) {}
}

const VIEWS = [
  ['session', 'Exams', "Choose the session, upload the files and fix the faculty's exams"],
  ['result', 'Plan', 'Run the planner and confirm the rooms'],
  ['overview', 'All exams', 'Every faculty, by faculty and series'],
  ['rooms', 'Rooms', "The rooms your faculty may use, and their capacity"]
]
// Until a faculty is chosen only these two: planning needs a faculty.
const WELCOME_VIEWS = [
  ['welcome', 'Choose your faculty', 'Which faculty are you planning for?'],
  ['overview', 'All exams', 'Every faculty, by faculty and series']
]

function AddFaculty({ call, setConfig, choose }) {
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState({ code: '', name: '' })
  const [error, setError] = useState('')
  async function submit(event) {
    event.preventDefault()
    const res = await call('/faculties', form)
    if (!res.ok) {
      setError(res.data?.error || 'The faculty could not be added.')
      return
    }
    setConfig((c) => ({ ...c, faculties: res.data.faculties }))
    choose(form.code.trim().toUpperCase())
  }
  if (!open)
    return (
      <p className="ep-hint">
        Your faculty is not listed?{' '}
        <button type="button" className="ep-link" onClick={() => setOpen(true)}>
          Add it
        </button>
      </p>
    )
  return (
    <form className="ep-add-faculty" onSubmit={submit}>
      <div className="ep-row">
        <input
          placeholder="Code, e.g. ARH"
          value={form.code}
          onChange={(e) => setForm((f) => ({ ...f, code: e.target.value }))}
          aria-label="Faculty code"
          className="ep-short"
          autoFocus
        />
        <input
          placeholder="Name, e.g. Architecture and Urban Planning"
          value={form.name}
          onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
          aria-label="Faculty name"
        />
        <button type="submit" className="btn primary" disabled={!form.code.trim() || !form.name.trim()}>
          Add and choose
        </button>
        <button type="button" className="btn ghost" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
      {error && (
        <p className="ep-banner error" role="alert">
          {error}
        </p>
      )}
    </form>
  )
}

// Shown until a faculty is chosen: one big button per faculty.
function FacultyWelcome({ faculties, choose, openOverview, call, setConfig }) {
  return (
    <div className="ep-card ep-welcome">
      <h3>Which faculty are you planning for?</h3>
      <p className="ep-hint">
        You can switch at any time with the Faculty menu above. Your choice is remembered on this computer.
      </p>
      {!faculties ? (
        <p className="ep-hint">Loading…</p>
      ) : (
        <div className="ep-faculty-grid">
          {faculties.map((f) => (
            <button key={f.code} type="button" className="ep-faculty-card" onClick={() => choose(f.code)}>
              <strong>{f.code}</strong>
              <span>{f.name}</span>
            </button>
          ))}
        </div>
      )}
      {faculties && <AddFaculty call={call} setConfig={setConfig} choose={choose} />}
      <p className="ep-hint">
        Just looking?{' '}
        <button type="button" className="ep-link" onClick={openOverview}>
          See all exams of every faculty
        </button>
      </p>
    </div>
  )
}

export default function ExamsApp() {
  const [faculty, setFacultyState] = useState(() => {
    const code = readLocal(FACULTY_KEY)
    setFaculty(code) // every request carries it from the first one
    return code
  })
  const [sessionId, setSessionId] = useState(() =>
    faculty ? Number(readLocal(sessionKey(faculty))) || null : null
  )
  const [config, setConfig] = useState(null)
  const [view, setViewState] = useState(() => {
    const saved = readLocal(VIEW_KEY)
    return VIEWS.some(([id]) => id === saved) ? saved : 'session'
  })
  // An exam to scroll to and highlight on the Exams screen ("Fix it").
  const [focusExam, setFocusExam] = useState(null)
  const [detail, setDetail] = useState(null)
  // Bumped when leaving the Rooms screen: blocks and capacities changed there
  // must show up in the session without a page refresh.
  const [roomsVersion, setRoomsVersion] = useState(0)
  const [signIn, setSignIn] = useState(false)
  const [managing, setManaging] = useState(false)
  const [managingSessions, setManagingSessions] = useState(false)
  // Bumped when sessions change in the dialog: the lists reload.
  const [sessionsVersion, setSessionsVersion] = useState(0)
  const [error, setError] = useState('')

  const call = useCallback(async (path, body) => {
    const res = await api(path, body)
    if (res.status === 401) {
      resetToken()
      setSignIn(true)
    }
    return res
  }, [])

  useEffect(() => {
    try {
      const url = new URL(window.location.href)
      if (url.searchParams.get('tab') !== 'exams') {
        url.searchParams.set('tab', 'exams')
        window.history.replaceState({}, '', url.pathname + url.search + url.hash)
      }
    } catch (e) {}
    return () => {
      try {
        const url = new URL(window.location.href)
        if (url.searchParams.get('tab') === 'exams') {
          url.searchParams.delete('tab')
          window.history.replaceState({}, '', url.pathname + url.search + url.hash)
        }
      } catch (e) {}
    }
  }, [])

  useEffect(() => {
    let current = true
    call('/config').then((res) => {
      if (!current) return
      if (res.ok) setConfig(res.data)
      else if (res.status !== 401) setError(res.data?.error || 'Could not load the planner.')
    })
    return () => {
      current = false
    }
  }, [call])

  useEffect(() => {
    if (faculty) writeLocal(sessionKey(faculty), sessionId ? String(sessionId) : '')
    if (!sessionId) {
      setDetail(null)
      return
    }
    let current = true
    call('/sessions/' + sessionId).then((res) => {
      if (!current) return
      if (res.ok) setDetail(res.data)
      else {
        setDetail(null)
        if (res.status === 403 || res.status === 404) setSessionId(null)
      }
    })
    return () => {
      current = false
    }
  }, [sessionId, faculty, call, roomsVersion])

  // A faculty deleted on the Rooms screen cannot stay selected.
  useEffect(() => {
    if (config && faculty && !config.faculties.some((f) => f.code === faculty)) chooseFaculty('')
  }, [config]) // eslint-disable-line react-hooks/exhaustive-deps

  function setView(id) {
    if (view === 'rooms' && id !== 'rooms') setRoomsVersion((v) => v + 1)
    writeLocal(VIEW_KEY, id)
    setViewState(id)
  }

  function chooseFaculty(code) {
    setFaculty(code)
    writeLocal(FACULTY_KEY, code)
    setFacultyState(code)
    setDetail(null)
    setSessionId(code ? Number(readLocal(sessionKey(code))) || null : null)
  }

  if (signIn) {
    return (
      <section className="exam-planner">
        <div className="ep-card ep-signin">
          <h2>Exam sessions</h2>
          <p>Only secretaries with an administrator account can plan exam sessions.</p>
          <a className="btn primary" href="/admin">
            Sign in
          </a>
          <p className="ep-hint">Then come back to this tab.</p>
        </div>
      </section>
    )
  }

  const shared = {
    call, config, setConfig, faculty, sessionId, setSessionId, detail, setDetail, setView,
    sessionsVersion, openSessions: () => setManagingSessions(true)
  }
  const facultyName = config?.faculties.find((f) => f.code === faculty)?.name
  // Without a faculty only the welcome screen and All exams can be shown.
  const tabs = faculty ? VIEWS : WELCOME_VIEWS
  const shown = faculty ? view : view === 'overview' ? 'overview' : 'welcome'
  const openTab = (id) => setView(id === 'welcome' ? 'session' : id)

  return (
    <section className="exam-planner" aria-labelledby="ep-title">
      <header className="ep-head">
        <div>
          <h2 id="ep-title">Exam sessions</h2>
          <p>
            Upload the exams sent by the heads of series, let the planner give each one an
            interval and a room, then confirm to reserve the rooms for your faculty.
          </p>
        </div>
        <div className="ep-head-tools">
        {config && (
          <button type="button" className="btn ghost ep-manage-sessions" onClick={() => setManagingSessions(true)}>
            Manage sessions
          </button>
        )}
        <div className="ep-faculty-box">
        <label className="ep-faculty">
          Faculty
          <select
            value={faculty}
            onChange={(e) => chooseFaculty(e.target.value)}
            aria-label="Your faculty"
          >
            <option value="">Choose…</option>
            {(config?.faculties || []).map((f) => (
              <option key={f.code} value={f.code}>
                {f.code}
              </option>
            ))}
          </select>
          {facultyName && <span>{facultyName}</span>}
        </label>
        {config && (
          <button type="button" className="ep-link ep-manage" onClick={() => setManaging(true)}>
            Manage faculties
          </button>
        )}
        </div>
        </div>
      </header>

      <nav className="ep-tabs" aria-label="Exam planner">
        {tabs.map(([id, label, help]) => (
          <button
            key={id}
            type="button"
            className={
              'ep-tab' + (shown === id ? ' active' : '') + (faculty && id === 'overview' ? ' ep-tab-split' : '')
            }
            aria-pressed={shown === id}
            title={help}
            onClick={() => openTab(id)}
          >
            {label}
          </button>
        ))}
      </nav>

      {error && (
        <p className="ep-banner error" role="alert">
          {error}
        </p>
      )}

      {managingSessions && (
        <SessionsDialog
          call={call}
          canName={Boolean(config?.can_name_sessions)}
          onClose={() => setManagingSessions(false)}
          onChanged={() => {
            setSessionsVersion((v) => v + 1)
            setRoomsVersion((v) => v + 1) // the open session's name may have changed
          }}
        />
      )}

      {managing && (
        <FacultiesDialog
          call={call}
          faculties={config?.faculties || []}
          faculty={faculty}
          setConfig={setConfig}
          onClose={() => setManaging(false)}
        />
      )}

      {shown === 'overview' ? (
        <OverviewView
          {...shared}
          onOpenFaculty={(code) => {
            if (code !== faculty) chooseFaculty(code)
            setView('session')
          }}
        />
      ) : shown === 'welcome' ? (
        <FacultyWelcome
          faculties={config?.faculties}
          choose={(code) => {
            chooseFaculty(code)
            setView('session')
          }}
          openOverview={() => setView('overview')}
          call={call}
          setConfig={setConfig}
        />
      ) : shown === 'rooms' ? (
        <RoomsView {...shared} />
      ) : shown === 'session' ? (
        <SessionView
          {...shared}
          focusExam={focusExam}
          clearFocus={() => setFocusExam(null)}
          goToResult={() => setView('result')}
        />
      ) : (
        <ResultView
          {...shared}
          goToSession={() => setView('session')}
          fixExam={(id) => {
            setFocusExam(id)
            setView('session')
          }}
        />
      )}
    </section>
  )
}

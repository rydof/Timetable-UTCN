import React, { useEffect, useMemo, useState } from 'react'
import { href } from './examApi'
import CalendarExportDialog from './CalendarExportDialog'
import StatusBadge from './StatusBadge'
import {
  SECTION_NAMES,
  STATUS_HELP,
  STATUS_SHORT,
  filterOptions,
  formatDay,
  groupOverview,
  matches,
  periodText,
  plural,
  slotText,
  spacingText,
  statusCounts,
  todayIso
} from './examLib'

// Every faculty's exams, grouped by faculty and then by series. Read only:
// any secretary can see where the others' exams are, but plans only their own.

const STATUS_ORDER = ['confirmed', 'planned', 'unscheduled', 'not_planned']
const UPCOMING = 'upcoming'
const ALL = 'all'
const NO_SERIES = '(no series)'
const NO_SPEC = '-' // the server's token for "no specialization given"
const specOf = (exam) => exam.specialization || NO_SPEC
const specText = (value) => (value === NO_SPEC ? 'No specialization given' : value)
const NO_YEAR = '-' // the server's token for "no year given"
const yearOf = (exam) => (exam.year ? String(exam.year).trim() : '') || NO_YEAR
const yearText = (value) => (value === NO_YEAR ? 'No year given' : `Year ${value}`)
const NO_SECTION = '-' // the server's token for "no section given"
const sectionOf = (exam) => exam.section || NO_SECTION
const sectionText = (value) => (value === NO_SECTION ? 'No section given' : SECTION_NAMES[value] || value)

// The period menu: from today on, all dates, or a session of the university
// ("p:3", shared by every faculty: choosing it shows every faculty's exams
// in it, unless the Faculty menu narrows them).
const SESSION = 'p:'

function periodRange(key, today, session) {
  if (key === ALL) return {}
  if (key === UPCOMING || !session) return { from: today }
  return { from: session.date_from, to: session.date_to }
}

// "Sesiunea de iarnă AC 2027 · Mon 25 Jan – Fri 29 Jan 2027", or the dates alone.
function sessionLabel(s) {
  const when = periodText(s.date_from, s.date_to)
  return s.name ? `${s.name} · ${when}` : when
}

function countsText(counts) {
  const parts = [plural(counts.total, 'exam')]
  if (counts.confirmed) parts.push(`${counts.confirmed} confirmed`)
  if (counts.planned) parts.push(`${plural(counts.planned, 'draft')}`)
  if (counts.unscheduled) parts.push(`${counts.unscheduled} not scheduled`)
  if (counts.not_planned) parts.push(`${counts.not_planned} not planned yet`)
  return parts.join(' · ')
}

function SeriesTable({ series }) {
  // A series may mix specializations or years: list each one once.
  const specs = [...new Set(series.exams.map((e) => e.specialization).filter(Boolean))]
  const years = [...new Set(series.exams.map((e) => e.year).filter(Boolean))]
  const sections = [...new Set(series.exams.map((e) => e.section).filter(Boolean))]
  const meta = [
    sections.map((s) => `${SECTION_NAMES[s] || s} section`).join(', '),
    specs.join(', '),
    years.length ? `year ${years.join(', ')}` : ''
  ]
    .filter(Boolean)
    .join(' · ')
  return (
    <div className="ep-series">
      <h4>
        <span className="ep-series-name">
          {series.name === '(no series)' ? 'No series given' : `Series ${series.name}`}
        </span>
        <span className="ep-hint">
          {meta ? `${meta} · ` : ''}
          {plural(series.exams.length, 'exam')}
        </span>
      </h4>
      <div className="ep-table-wrap">
        <table className="ep-table ep-overview-table">
          <colgroup>
            <col className="ep-col-day" />
            <col className="ep-col-slot" />
            <col className="ep-col-room" />
            <col />
            <col className="ep-col-groups" />
            <col className="ep-col-seats" />
            <col className="ep-col-state" />
          </colgroup>
          <thead>
            <tr>
              <th>Day</th>
              <th>Interval</th>
              <th>Room</th>
              <th>Exam</th>
              <th>Who sits it</th>
              <th>Students</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {series.exams.map((exam) => (
              <tr key={exam.id} className={`ep-row-${exam.status}`}>
                <td className="ep-nowrap">{formatDay(exam.date)}</td>
                <td className="ep-nowrap">{exam.slot ? slotText(exam.sub_slot || exam.slot) : '—'}</td>
                <td>
                  {exam.room ? (
                    <>
                      {exam.room}
                      {exam.building && <span className="ep-sub">{exam.building}</span>}
                    </>
                  ) : (
                    '—'
                  )}
                </td>
                <td>
                  <strong>{exam.subject}</strong>
                  <span className="ep-sub">{exam.professor}</span>
                </td>
                <td>{exam.groups.length ? exam.groups.join(', ') : 'Whole series'}</td>
                <td>
                  {exam.students}
                  {exam.spacing > 0 && <span className="ep-sub">{spacingText(exam)}</span>}
                </td>
                <td>
                  <StatusBadge status={exam.status} reason={exam.reason} />
                  {exam.reason && <span className="ep-sub ep-reason">{exam.reason}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export default function OverviewView({ call, detail, faculty, lockedFaculty, onOpenFaculty, sessionsVersion, publicMode = false, today: todayProp }) {
  const today = todayProp || todayIso()
  const openSession = detail?.session
  // With a session open, start on it.
  const [period, setPeriod] = useState(() =>
    openSession?.period_id ? SESSION + openSession.period_id : UPCOMING
  )
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [onlyFaculty, setOnlyFaculty] = useState('')
  const [section, setSection] = useState('')
  const [spec, setSpec] = useState('')
  const [year, setYear] = useState('')
  const [seriesFilter, setSeriesFilter] = useState('')
  const [seriesFaculty, setSeriesFaculty] = useState('')
  const [status, setStatus] = useState('')
  const [query, setQuery] = useState('')
  const [collapsed, setCollapsed] = useState({})
  const [icsOpen, setIcsOpen] = useState(false)

  // Every session of the university, the open one included before the list loads.
  const allSessions = useMemo(() => {
    const list = [...(data?.periods || [])]
    if (openSession?.period_id && !list.some((x) => x.id === openSession.period_id))
      list.push({ ...openSession, id: openSession.period_id })
    return list.sort((x, y) => y.date_from.localeCompare(x.date_from))
  }, [data, openSession])
  const chosenSession = period.startsWith(SESSION)
    ? allSessions.find((x) => SESSION + x.id === period) || null
    : null
  const range = periodRange(period, today, chosenSession)
  const qs = new URLSearchParams()
  if (chosenSession) qs.set('period', String(chosenSession.id))
  else if (range.from) qs.set('from', range.from)
  const queryString = qs.toString()

  useEffect(() => {
    let current = true
    setError('')
    const endpoint = publicMode ? '/public/overview' : '/overview'
    call(endpoint + (queryString ? `?${queryString}` : '')).then((res) => {
      if (!current) return
      if (res.ok) setData(res.data)
      else if (res.status !== 401) setError(res.data?.error || 'The exams could not be loaded.')
    })
    return () => {
      current = false
    }
  }, [call, queryString, sessionsVersion, publicMode])

  const exams = data?.exams || []
  // Each menu offers what the menus before it leave: faculty, then
  // specialization, then series. A choice no longer offered counts as "all".
  const inFacultyAll = exams.filter((e) => !onlyFaculty || e.faculty_code === onlyFaculty)
  // Only faculties with a Romanian and an English line give their series a section.
  const sectionOptions = inFacultyAll.some((e) => e.section) ? filterOptions(inFacultyAll.map(sectionOf), NO_SECTION) : []
  const sectionValue = sectionOptions.includes(section) ? section : ''
  const inFaculty = inFacultyAll.filter((e) => !sectionValue || sectionOf(e) === sectionValue)
  const specOptions = filterOptions(inFaculty.map(specOf), NO_SPEC)
  const specValue = specOptions.includes(spec) ? spec : ''
  const inSpecOnly = inFaculty.filter((e) => !specValue || specOf(e) === specValue)
  const yearOptions = filterOptions(inSpecOnly.map(yearOf), NO_YEAR)
  const yearValue = yearOptions.includes(year) ? year : ''
  const inSpec = inSpecOnly.filter((e) => !yearValue || yearOf(e) === yearValue)
  const seriesOptions = filterOptions(inSpec.map((e) => e.series), NO_SERIES)
  // With every faculty shown, the series are listed under their faculty.
  const seriesGroups = [...new Set(inSpec.map((e) => e.faculty_code))].sort().map((code) => [
    code,
    filterOptions(inSpec.filter((e) => e.faculty_code === code).map((e) => e.series), NO_SERIES)
  ])
  const seriesValue = seriesOptions.includes(seriesFilter) ? seriesFilter : ''
  const effectiveSeriesFaculty =
    seriesValue && seriesGroups.length > 1
      ? seriesFaculty || (seriesGroups.find(([, vals]) => vals.includes(seriesValue))?.[0] || '')
      : ''
  const seriesSelectValue =
    seriesGroups.length > 1 && seriesValue && effectiveSeriesFaculty
      ? `${effectiveSeriesFaculty}|${seriesValue}`
      : seriesValue
  const inSeries = inSpec.filter(
    (e) =>
      (!seriesValue || e.series === seriesValue) &&
      (!effectiveSeriesFaculty || e.faculty_code === effectiveSeriesFaculty)
  )
  const searched = inSeries.filter((e) =>
    matches(query, e.subject, e.professor, e.series, e.groups, e.specialization || '', e.room || '', e.building || '')
  )
  const shown = searched.filter((e) => !status || e.status === status)
  const confirmedShown = shown.filter((e) => e.status === 'confirmed' && e.slot)
  const hasNarrowFilter = Boolean(seriesValue || query.trim())
  const counts = statusCounts(searched)
  const groups = groupOverview(shown)
  // The file holds exactly what the screen shows.
  const exportQs = new URLSearchParams(qs)
  if (onlyFaculty) exportQs.set('only', onlyFaculty)
  if (sectionValue) exportQs.set('section', sectionValue)
  if (specValue) exportQs.set('spec', specValue)
  if (yearValue) exportQs.set('year', yearValue)
  if (seriesValue) exportQs.set('series', seriesValue)
  if (status) exportQs.set('status', status)
  if (query.trim()) exportQs.set('q', query.trim())
  const filtered = Boolean(onlyFaculty || sectionValue || specValue || yearValue || seriesValue || status || query.trim())
  const clearFilters = () => {
    setQuery('')
    setStatus('')
    setOnlyFaculty('')
    setSection('')
    setSpec('')
    setYear('')
    setSeriesFilter('')
    setSeriesFaculty('')
  }

  const allCollapsed = groups.length > 0 && groups.every((g) => collapsed[g.code])
  const setAll = (value) => setCollapsed(Object.fromEntries(groups.map((g) => [g.code, value])))
  const periodName =
    period === ALL
      ? 'All dates'
      : period === UPCOMING
        ? `From ${formatDay(today)} ${today.slice(0, 4)} on`
        : chosenSession
          ? sessionLabel(chosenSession)
          : periodText(range.from, range.to)

  return (
    <div className="ep-stack ep-overview">
      <div className="ep-card ep-filters" role="search" aria-label="Filter all exams">
        <div className="ep-filter-row">
          <label className="ep-field">
            <span>Faculty</span>
            <select
              value={onlyFaculty}
              onChange={(e) => {
                const code = e.target.value
                setOnlyFaculty(code)
                setSeriesFilter('') // series names belong to one faculty
                setSeriesFaculty('')
              }}
              aria-label="Faculty filter"
            >
              <option value="">All faculties</option>
              {(data?.faculties || []).map((f) => (
                <option key={f.code} value={f.code}>
                  {f.code} · {f.name}
                </option>
              ))}
            </select>
          </label>
          <label className="ep-field">
            <span>Period</span>
            <select value={period} onChange={(e) => setPeriod(e.target.value)} aria-label="Period">
              <option value={UPCOMING}>From today on</option>
              <option value={ALL}>All dates</option>
              {allSessions.length > 0 && (
                <optgroup label="Sessions">
                  {allSessions.map((x) => (
                    <option key={x.id} value={SESSION + x.id}>
                      {sessionLabel(x)}
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
          </label>
          {sectionOptions.length > 0 && (
            <label className="ep-field">
              <span>Section</span>
              <select value={sectionValue} onChange={(e) => setSection(e.target.value)} aria-label="Section filter">
                <option value="">All sections</option>
                {sectionOptions.map((v) => (
                  <option key={v} value={v}>
                    {sectionText(v)}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="ep-field">
            <span>Specialization</span>
            <select
              value={specValue}
              onChange={(e) => setSpec(e.target.value)}
              aria-label="Specialization filter"
              disabled={specOptions.length === 0}
            >
              <option value="">All specializations</option>
              {specOptions.map((v) => (
                <option key={v} value={v}>
                  {specText(v)}
                </option>
              ))}
            </select>
          </label>
          <label className="ep-field">
            <span>Year</span>
            <select
              value={yearValue}
              onChange={(e) => setYear(e.target.value)}
              aria-label="Year filter"
              disabled={yearOptions.length === 0}
            >
              <option value="">All years</option>
              {yearOptions.map((v) => (
                <option key={v} value={v}>
                  {yearText(v)}
                </option>
              ))}
            </select>
          </label>
          <label className="ep-field">
            <span>Series</span>
            <select
              value={seriesSelectValue}
              onChange={(e) => {
                const value = e.target.value
                const cut = value.indexOf('|')
                if (cut > 0) {
                  const fac = value.slice(0, cut)
                  setOnlyFaculty(fac)
                  setSeriesFaculty(fac)
                  setSeriesFilter(value.slice(cut + 1))
                } else {
                  setSeriesFaculty('')
                  setSeriesFilter(value)
                }
              }}
              aria-label="Series filter"
              disabled={seriesOptions.length === 0}
            >
              <option value="">All series</option>
              {/* With every faculty shown a choice names its faculty too
                  ("AC|CTI2-A"): picking it narrows the faculty as well. */}
              {seriesGroups.length > 1
                ? seriesGroups.map(([code, values]) => (
                    <optgroup key={code} label={code}>
                      {values.map((v) => (
                        <option key={v} value={`${code}|${v}`}>
                          {v === NO_SERIES ? 'No series given' : v}
                        </option>
                      ))}
                    </optgroup>
                  ))
                : seriesOptions.map((v) => (
                    <option key={v} value={v}>
                      {v === NO_SERIES ? 'No series given' : v}
                    </option>
                  ))}
            </select>
          </label>
          <label className="ep-field ep-field-grow">
            <span>Search</span>
            <input
              type="search"
              value={query}
              placeholder="Subject, professor, series, group or room"
              onChange={(e) => setQuery(e.target.value)}
              aria-label="Search exams"
            />
          </label>
        </div>
        <div className="ep-chips" role="group" aria-label={publicMode ? 'Actions' : 'Show exams by status'}>
          {!publicMode && (
            <>
              <button
                type="button"
                className={'ep-chip' + (!status ? ' on' : '')}
                aria-pressed={!status}
                onClick={() => setStatus('')}
              >
                All <span className="ep-chip-count">{counts.total}</span>
              </button>
              {STATUS_ORDER.map((s) => (
                <button
                  key={s}
                  type="button"
                  className={`ep-chip ep-chip-${s}` + (status === s ? ' on' : '')}
                  aria-pressed={status === s}
                  disabled={!counts[s] && status !== s}
                  title={STATUS_HELP[s]}
                  onClick={() => setStatus(status === s ? '' : s)}
                >
                  {STATUS_SHORT[s]} <span className="ep-chip-count">{counts[s]}</span>
                </button>
              ))}
            </>
          )}
          <span className="ep-chips-end">
            {filtered && (
              <button type="button" className="ep-link" onClick={clearFilters}>
                Clear the filters
              </button>
            )}
            <a
              className="btn ghost"
              title={filtered ? 'Exports the exams shown, with these filters' : 'Exports every exam of the period'}
              href={href((publicMode ? '/public/overview.csv' : '/overview.csv') + (exportQs.toString() ? `?${exportQs}` : ''))}
            >
              Export CSV
            </a>
            <button
              type="button"
              className="btn ghost"
              disabled={confirmedShown.length === 0}
              title={confirmedShown.length ? 'Export confirmed exams to your calendar (.ics)' : 'No confirmed exams to export'}
              onClick={() => setIcsOpen(true)}
            >
              Add to calendar (.ics)
            </button>
          </span>
        </div>
      </div>

      <p className="ep-print-only ep-print-title">
        All exams · {periodName}
        {onlyFaculty ? ` · ${onlyFaculty}` : ''}
        {sectionValue ? ` · ${sectionText(sectionValue)}` : ''}
        {specValue ? ` · ${specText(specValue)}` : ''}
        {yearValue ? ` · ${yearText(yearValue)}` : ''}
        {seriesValue ? ` · ${seriesValue === NO_SERIES ? 'no series' : `series ${seriesValue}`}` : ''}
        {status ? ` · ${STATUS_SHORT[status]}` : ''}
      </p>

      {error && (
        <p className="ep-banner error" role="alert">
          {error}
        </p>
      )}

      {!data ? (
        <div className="ep-empty">
          <p>Loading the exams…</p>
        </div>
      ) : shown.length === 0 ? (
        <div className="ep-empty">
          {exams.length === 0 ? (
            <>
              <p>
                <strong>No exams {period === ALL ? 'yet' : 'in this period'}.</strong>
              </p>
              <p className="ep-hint">
                {publicMode
                  ? 'Confirmed exams appear here once a faculty publishes its schedule.'
                  : 'Exams appear here as soon as a faculty imports its files, for every faculty.'}
              </p>
              {period !== ALL && (
                <button type="button" className="btn" onClick={() => setPeriod(ALL)}>
                  Show all dates
                </button>
              )}
            </>
          ) : (
            <>
              <p>
                <strong>No exam matches the filters.</strong>
              </p>
              <button type="button" className="btn" onClick={clearFilters}>
                Clear the filters
              </button>
            </>
          )}
        </div>
      ) : (
        <>
          <div className="ep-overview-bar">
            <p className="ep-hint" aria-live="polite">
              {plural(shown.length, 'exam')} in {plural(groups.length, 'faculty', 'faculties')},{' '}
              sorted by faculty and series, then by day and interval.
            </p>
            {groups.length > 1 && (
              <button type="button" className="ep-link" onClick={() => setAll(!allCollapsed)}>
                {allCollapsed ? 'Expand all' : 'Collapse all'}
              </button>
            )}
          </div>
          {groups.map((group) => {
            const list = group.series.flatMap((s) => s.exams)
            const open = !collapsed[group.code]
            const own = group.code === faculty
            return (
              <section key={group.code} className="ep-card ep-faculty-section" aria-label={`Faculty ${group.code}`}>
                <header className="ep-faculty-head">
                  <button
                    type="button"
                    className="ep-collapse"
                    aria-expanded={open}
                    onClick={() => setCollapsed((c) => ({ ...c, [group.code]: open }))}
                  >
                    <span className="ep-caret" aria-hidden="true">
                      {open ? '▾' : '▸'}
                    </span>
                    <span className="ep-faculty-code">{group.code}</span>
                    <span className="ep-faculty-name">{group.name}</span>
                  </button>
                  <span className="ep-hint">
                    {plural(group.series.length, 'series', 'series')} ·{' '}
                    {publicMode ? plural(list.length, 'exam') : countsText(statusCounts(list))}
                  </span>
                  {!publicMode && onOpenFaculty && (!lockedFaculty || own) && (
                    <button type="button" className="ep-link ep-no-print" onClick={() => onOpenFaculty(group.code)}>
                      {own ? 'Open my sessions' : `Open ${group.code} sessions`}
                    </button>
                  )}
                </header>
                {open && group.series.map((series) => <SeriesTable key={series.name} series={series} />)}
              </section>
            )
          })}
        </>
      )}

      {icsOpen && (
        <CalendarExportDialog
          exams={confirmedShown}
          hasNarrowFilter={hasNarrowFilter}
          exportQs={exportQs}
          publicMode={publicMode}
          onClose={() => setIcsOpen(false)}
        />
      )}
    </div>
  )
}

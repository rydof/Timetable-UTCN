import React, { useEffect, useMemo, useState } from 'react'
import { href } from './examApi'
import StatusBadge from './StatusBadge'
import {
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

function periodRange(key, today) {
  if (key === ALL) return {}
  if (key === UPCOMING) return { from: today }
  const [from, to] = key.split('|')
  return { from, to }
}

// One option per distinct session period, with the faculties that use it.
function periodOptions(sessions) {
  const periods = new Map()
  for (const s of sessions || []) {
    const key = `${s.date_from}|${s.date_to}`
    if (!periods.has(key))
      periods.set(key, { key, from: s.date_from, to: s.date_to, faculties: new Set(), names: [] })
    periods.get(key).faculties.add(s.faculty_code)
    if (s.name) periods.get(key).names.push(s.name)
  }
  return [...periods.values()].sort((a, b) => b.from.localeCompare(a.from))
}

// "Sesiunea de iarnă AC · 25 – 29 Jan 2027" for one named session, else the
// period and the faculties that use it.
function periodLabel(p) {
  const when = periodText(p.from, p.to)
  const codes = [...p.faculties].sort()
  if (codes.length === 1 && p.names.length === 1) return `${p.names[0]} · ${when}`
  return `${when} · ${codes.join(', ')}`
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
  const meta = [specs.join(', '), years.length ? `year ${years.join(', ')}` : ''].filter(Boolean).join(' · ')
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
                <td className="ep-nowrap">{exam.slot ? slotText(exam.slot) : '—'}</td>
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

export default function OverviewView({ call, detail, faculty, onOpenFaculty, today: todayProp }) {
  const today = todayProp || todayIso()
  const openSession = detail?.session
  const [period, setPeriod] = useState(() =>
    openSession ? `${openSession.date_from}|${openSession.date_to}` : UPCOMING
  )
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [onlyFaculty, setOnlyFaculty] = useState('')
  const [spec, setSpec] = useState('')
  const [year, setYear] = useState('')
  const [seriesFilter, setSeriesFilter] = useState('')
  const [status, setStatus] = useState('')
  const [query, setQuery] = useState('')
  const [collapsed, setCollapsed] = useState({})

  const range = periodRange(period, today)
  const qs = new URLSearchParams()
  if (range.from) qs.set('from', range.from)
  if (range.to) qs.set('to', range.to)
  const queryString = qs.toString()

  useEffect(() => {
    let current = true
    setError('')
    call('/overview' + (queryString ? `?${queryString}` : '')).then((res) => {
      if (!current) return
      if (res.ok) setData(res.data)
      else if (res.status !== 401) setError(res.data?.error || 'The exams could not be loaded.')
    })
    return () => {
      current = false
    }
  }, [call, queryString])

  const exams = data?.exams || []
  // The sessions of the faculty shown (every faculty's when none is chosen):
  // looking at AC's exams never offers ETTI's session dates.
  const sessionsShown = (data?.sessions || []).filter((s) => !onlyFaculty || s.faculty_code === onlyFaculty)
  const periods = useMemo(() => periodOptions(sessionsShown), [data, onlyFaculty]) // eslint-disable-line react-hooks/exhaustive-deps
  // Each menu offers what the menus before it leave: faculty, then
  // specialization, then series. A choice no longer offered counts as "all".
  const inFaculty = exams.filter((e) => !onlyFaculty || e.faculty_code === onlyFaculty)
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
  const inSeries = inSpec.filter((e) => !seriesValue || e.series === seriesValue)
  const searched = inSeries.filter((e) =>
    matches(query, e.subject, e.professor, e.series, e.groups, e.specialization || '', e.room || '', e.building || '')
  )
  const shown = searched.filter((e) => !status || e.status === status)
  const counts = statusCounts(searched)
  const groups = groupOverview(shown)
  // The file holds exactly what the screen shows.
  const exportQs = new URLSearchParams(qs)
  if (onlyFaculty) exportQs.set('only', onlyFaculty)
  if (specValue) exportQs.set('spec', specValue)
  if (yearValue) exportQs.set('year', yearValue)
  if (seriesValue) exportQs.set('series', seriesValue)
  if (status) exportQs.set('status', status)
  if (query.trim()) exportQs.set('q', query.trim())
  const filtered = Boolean(onlyFaculty || specValue || yearValue || seriesValue || status || query.trim())
  const clearFilters = () => {
    setQuery('')
    setStatus('')
    setOnlyFaculty('')
    setSpec('')
    setYear('')
    setSeriesFilter('')
  }

  const allCollapsed = groups.length > 0 && groups.every((g) => collapsed[g.code])
  const setAll = (value) => setCollapsed(Object.fromEntries(groups.map((g) => [g.code, value])))
  const periodName =
    period === ALL
      ? 'All dates'
      : period === UPCOMING
        ? `From ${formatDay(today)} ${today.slice(0, 4)} on`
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
                // A session period of another faculty does not follow.
                const own = (data?.sessions || []).some(
                  (s) => (!code || s.faculty_code === code) && `${s.date_from}|${s.date_to}` === period
                )
                if (period !== UPCOMING && period !== ALL && !own && !(openSession && openSession.faculty_code === code))
                  setPeriod(UPCOMING)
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
            <span>{onlyFaculty ? `Session of ${onlyFaculty}` : 'Period'}</span>
            <select value={period} onChange={(e) => setPeriod(e.target.value)} aria-label="Period">
              <option value={UPCOMING}>From today on</option>
              {periods.map((p) => (
                <option key={p.key} value={p.key}>
                  {periodLabel(p)}
                </option>
              ))}
              {/* An open session's period stays selectable even before anything is imported. */}
              {period !== UPCOMING && period !== ALL && !periods.some((p) => p.key === period) &&
                (!onlyFaculty || openSession?.faculty_code === onlyFaculty) && (
                <option value={period}>{periodText(range.from, range.to)}</option>
              )}
              <option value={ALL}>All dates</option>
            </select>
          </label>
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
              value={seriesValue}
              onChange={(e) => {
                const value = e.target.value
                const cut = value.indexOf('|')
                if (cut > 0) {
                  setOnlyFaculty(value.slice(0, cut))
                  setSeriesFilter(value.slice(cut + 1))
                } else setSeriesFilter(value)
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
        <div className="ep-chips" role="group" aria-label="Show exams by status">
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
          <span className="ep-chips-end">
            {filtered && (
              <button type="button" className="ep-link" onClick={clearFilters}>
                Clear the filters
              </button>
            )}
            <a
              className="btn ghost"
              title={filtered ? 'Exports the exams shown, with these filters' : 'Exports every exam of the period'}
              href={href('/overview.csv' + (exportQs.toString() ? `?${exportQs}` : ''))}
            >
              Export CSV
            </a>
          </span>
        </div>
      </div>

      <p className="ep-print-only ep-print-title">
        All exams · {periodName}
        {onlyFaculty ? ` · ${onlyFaculty}` : ''}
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
                Exams appear here as soon as a faculty imports its files, for every faculty.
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
                    {plural(group.series.length, 'series', 'series')} · {countsText(statusCounts(list))}
                  </span>
                  {onOpenFaculty && (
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
    </div>
  )
}

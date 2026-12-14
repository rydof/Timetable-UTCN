import React, { useEffect, useMemo, useState } from 'react'
import { ask } from './ConfirmDialog'
import { bookedText, matches, plural } from './examLib'

const ADD_LIMIT = 60 // rows listed at once in "Add rooms"; the search narrows the rest

// The faculty's own rooms: the ones the planner may use for its exams, with
// their capacity. Rooms are added from the university's list (every room in
// the Timetable), so a secretary only ever sees the rooms of their faculty.
// Capacity and blocking are shared: every faculty sees the same values.
export default function RoomsView({ call, faculty, config }) {
  const canManageRooms = Boolean(config?.can_manage_rooms ?? config?.can_name_sessions)
  const [rooms, setRooms] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [building, setBuilding] = useState('')
  const [query, setQuery] = useState('')
  const [missingOnly, setMissingOnly] = useState(false)
  const [adding, setAdding] = useState(false)
  const [saving, setSaving] = useState({})
  const [message, setMessage] = useState(null)

  useEffect(() => {
    setMessage(null)
    setBuilding('')
  }, [faculty])

  useEffect(() => {
    let current = true
    call('/rooms').then((res) => {
      if (!current) return
      if (res.ok) setRooms(res.data.rooms)
      else if (res.status !== 401) setLoadError(res.data?.error || 'The rooms could not be loaded.')
    })
    return () => {
      current = false
    }
  }, [call])

  const all = rooms || []
  const mine = all.filter((r) => r.faculties.includes(faculty))
  const buildings = useMemo(
    () => [...new Set((rooms || []).map((r) => r.building).filter(Boolean))].sort(),
    [rooms]
  )
  const missing = mine.filter((r) => r.capacity == null).length
  const blockedCount = mine.filter((r) => r.blocked).length
  const shown = mine.filter(
    (r) =>
      (!building || r.building === building) &&
      (!missingOnly || r.capacity == null) &&
      matches(query, r.name, r.label || '', r.building || '')
  )

  function replaceRoom(room) {
    setRooms((list) => list.map((r) => (r.id === room.id ? room : r)))
  }

  async function save(room, change) {
    setSaving((s) => ({ ...s, [room.id]: 'saving' }))
    const res = await call(`/rooms/${room.id}`, change)
    if (res.ok) {
      replaceRoom(res.data.room)
      setSaving((s) => ({ ...s, [room.id]: 'saved' }))
    } else {
      setSaving((s) => ({ ...s, [room.id]: res.data?.error || 'Not saved' }))
    }
    return res.ok
  }

  async function saveCapacity(room, input) {
    const text = input.value
    const value = text.trim() === '' ? null : Number(text)
    if (value === room.capacity) {
      setSaving((s) => (s[room.id] ? { ...s, [room.id]: '' } : s))
      return
    }
    if (value !== null && (!Number.isInteger(value) || value <= 0 || value > 2000)) {
      setSaving((s) => ({ ...s, [room.id]: value > 2000 ? 'Max 2000 seats' : 'Use a whole number' }))
      return
    }
    const others = bookedText(room)
    if (others && (value === null || (room.capacity != null && value < room.capacity))) {
      const ok = await ask({
        title: `Lower the capacity of ${room.label || room.name}?`,
        body: [
          `The room already has confirmed exams (${others}).`,
          'With fewer seats some of them may no longer fit, and those faculties will have to move them.'
        ],
        confirm: 'Change the capacity'
      })
      if (!ok) {
        input.value = room.capacity ?? ''
        return
      }
    }
    if (!(await save(room, { capacity: value }))) input.value = room.capacity ?? ''
  }

  async function toggleBlock(room) {
    const others = bookedText(room)
    if (
      !room.blocked &&
      !(await ask({
        title: `Block ${room.label || room.name}?`,
        body: [
          'No faculty can plan an exam in it until it is unblocked.',
          ...(others ? [`It already has confirmed exams (${others}): those faculties will have to move them.`] : [])
        ],
        confirm: 'Block the room',
        tone: 'danger'
      }))
    )
      return
    save(room, { blocked: !room.blocked })
  }

  async function setMine(room, on, force = false) {
    setSaving((s) => ({ ...s, [room.id]: 'saving' }))
    const res = await call(`/rooms/${room.id}/faculty`, { on, force })
    if (res.status === 409 && res.data?.needs_confirmation) {
      setSaving((s) => ({ ...s, [room.id]: '' }))
      const ok = await ask({
        title: `Remove ${room.label || room.name} from your rooms?`,
        body: `It is fixed on ${plural(res.data.pinned.length, 'exam')}; it will be unfixed there. A fixed interval stays fixed.`,
        items: res.data.pinned,
        confirm: 'Remove and unfix',
        tone: 'danger'
      })
      return ok ? setMine(room, on, true) : false
    }
    if (!res.ok) {
      setSaving((s) => ({ ...s, [room.id]: '' }))
      setMessage({ error: true, text: res.data?.error || 'The room could not be changed.' })
      return false
    }
    replaceRoom(res.data.room)
    setSaving((s) => ({ ...s, [room.id]: '' }))
    return true
  }

  async function addBatch(list) {
    const res = await call('/rooms/faculty', { room_ids: list.map((r) => r.id), on: true })
    if (res.ok) {
      setRooms(res.data.rooms)
      return true
    }
    if (res.status === 404) {
      for (const room of list) {
        if (!(await setMine(room, true))) return false
      }
      return true
    }
    setMessage({ error: true, text: res.data?.error || 'The rooms could not be added.' })
    return false
  }
  async function remove(room) {
    if (await setMine(room, false))
      setMessage({ text: `${room.label || room.name} removed from the rooms of ${faculty}.`, undo: room })
  }

  async function sync() {
    const res = await call('/rooms/sync', {})
    if (res.ok) {
      setRooms(res.data.rooms)
      setMessage({ text: `Room list updated: ${res.data.total} rooms in the Timetable.` })
    } else setMessage({ error: true, text: res.data?.error || 'The rooms could not be updated.' })
  }

  if (!rooms)
    return (
      <div className="ep-empty">
        <p>{loadError || 'Loading rooms…'}</p>
      </div>
    )

  return (
    <div className="ep-stack">
      {message && (
        <p className={'ep-banner' + (message.error ? ' error' : '')} role={message.error ? 'alert' : 'status'}>
          {message.text}
          {message.undo && (
            <button
              type="button"
              className="ep-link"
              onClick={async () => {
                const room = message.undo
                if (await setMine(room, true)) setMessage({ text: `${room.label || room.name} is back in your rooms.` })
              }}
            >
              Undo
            </button>
          )}
          <button type="button" className="ep-dismiss" aria-label="Dismiss" onClick={() => setMessage(null)}>
            ×
          </button>
        </p>
      )}

      <div className="ep-card">
        <div className="ep-card-head">
          <div>
            <h3>Rooms of {faculty}</h3>
            <p className="ep-hint">
              {mine.length === 0 ? (
                'The planner only uses the rooms listed here.'
              ) : (
                <>
                  {plural(mine.length, 'room')} the planner may use
                  {missing > 0 && (
                    <>
                      {' · '}
                      <strong className="ep-warn-text">{missing} without capacity</strong> (not used until filled
                      in)
                    </>
                  )}
                  {blockedCount > 0 && (
                    <>
                      {' · '}
                      <strong className="ep-danger-text">{blockedCount} blocked</strong>
                    </>
                  )}
                </>
              )}
            </p>
          </div>
          <div className="ep-actions">
            <button
              type="button"
              className={'btn' + (adding || mine.length === 0 ? ' primary' : '')}
              aria-expanded={adding}
              onClick={() => setAdding((a) => !a)}
            >
              {adding ? 'Done adding' : '+ Add rooms'}
            </button>
          </div>
        </div>

        {adding && (
          <AddRooms
            rooms={all}
            faculty={faculty}
            buildings={buildings}
            saving={saving}
            add={(room) => setMine(room, true)}
            addBatch={addBatch}
            sync={sync}
          />
        )}

        {mine.length === 0 ? (
          !adding && (
            <div className="ep-empty ep-empty-inline">
              <p>
                <strong>{faculty} has no rooms yet.</strong>
              </p>
              <p className="ep-hint">
                Add the rooms your faculty may use for exams. You can add a whole building at once.
              </p>
              <button type="button" className="btn primary" onClick={() => setAdding(true)}>
                Add rooms
              </button>
            </div>
          )
        ) : (
          <>
            <div className="ep-row">
              <input
                type="search"
                placeholder="Search your rooms"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                aria-label="Search your rooms"
              />
              <select value={building} onChange={(e) => setBuilding(e.target.value)} aria-label="Building">
                <option value="">All buildings</option>
                {[...new Set(mine.map((r) => r.building).filter(Boolean))].sort().map((b) => (
                  <option key={b}>{b}</option>
                ))}
              </select>
              {missing > 0 && (
                <label className="ep-check">
                  <input type="checkbox" checked={missingOnly} onChange={(e) => setMissingOnly(e.target.checked)} />
                  Only without capacity
                </label>
              )}
            </div>
            <div className="ep-table-wrap">
              {/* Fixed column widths: blocking a room or saving must not shift the table. */}
              <table className="ep-table ep-rooms-table">
                <colgroup>
                  <col />
                  <col className="ep-col-building" />
                  <col className="ep-col-capacity" />
                  <col className="ep-col-block" />
                  <col className="ep-col-remove" />
                  <col className="ep-col-status" />
                </colgroup>
                <thead>
                  <tr>
                    <th>Room</th>
                    <th>Building</th>
                    <th>Capacity</th>
                    <th aria-label="Block" />
                    <th aria-label="Remove" />
                    <th aria-label="Status" />
                  </tr>
                </thead>
                <tbody>
                  {shown.length === 0 && (
                    <tr>
                      <td colSpan={6} className="ep-hint ep-center">
                        No room matches the filters.
                      </td>
                    </tr>
                  )}
                  {shown.map((room) => {
                    return (
                      <tr key={room.id} className={room.blocked ? 'blocked' : room.capacity == null ? 'missing' : ''}>
                        <td>
                          <strong>{room.label || room.name}</strong>
                          <span className="ep-sub">
                            {room.name}
                            {room.blocked && <span className="ep-badge blocked">Blocked</span>}
                          </span>
                        </td>
                        <td>{room.building || '—'}</td>
                        <td>
                          {canManageRooms ? (
                            <input
                              key={`${room.id}-${room.capacity ?? ''}`}
                              className="ep-capacity"
                              type="number"
                              min="1"
                              defaultValue={room.capacity ?? ''}
                              placeholder="—"
                              aria-label={`Capacity of ${room.name}`}
                              onBlur={(e) => saveCapacity(room, e.target)}
                              onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
                            />
                          ) : (
                            <span>{room.capacity ?? '—'}</span>
                          )}
                        </td>
                        <td>
                          {canManageRooms && (
                            <button
                              type="button"
                              className={'btn ep-block' + (room.blocked ? ' on' : '')}
                              aria-pressed={room.blocked}
                              title={
                                room.blocked
                                  ? 'Make the room available again'
                                  : 'No faculty can use this room until it is unblocked'
                              }
                              onClick={() => toggleBlock(room)}
                            >
                              {room.blocked ? 'Unblock' : 'Block'}
                            </button>
                          )}
                        </td>
                        <td>
                          <button
                            type="button"
                            className="ep-link ep-danger-link"
                            disabled={saving[room.id] === 'saving'}
                            onClick={() => remove(room)}
                            aria-label={`Remove ${room.name} from the rooms of ${faculty}`}
                            title={`${faculty} stops using this room; the other faculties keep it`}
                          >
                            Remove
                          </button>
                        </td>
                        <td
                          className={
                            'ep-save' +
                            (saving[room.id] && !['saving', 'saved'].includes(saving[room.id]) ? ' error' : '')
                          }
                          aria-live="polite"
                        >
                          {saving[room.id] === 'saving'
                            ? 'Saving…'
                            : saving[room.id] === 'saved'
                              ? 'Saved'
                              : saving[room.id] || ''}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            <p className="ep-hint">
              {canManageRooms
                ? 'The capacity and the block apply to every faculty that uses the room.'
                : 'Room capacity and blocking are managed by the platform administrator.'}
            </p>
          </>
        )}
      </div>
    </div>
  )
}

// Every room of the university that the faculty does not use yet.
function AddRooms({ rooms, faculty, buildings, saving, add, addBatch, sync }) {
  const [query, setQuery] = useState('')
  const [building, setBuilding] = useState('')
  const [bulk, setBulk] = useState(false)
  const candidates = rooms.filter(
    (r) =>
      !r.faculties.includes(faculty) &&
      (!building || r.building === building) &&
      matches(query, r.name, r.label || '', r.building || '')
  )
  const listed = candidates.slice(0, ADD_LIMIT)

  async function addAll() {
    const ok = await ask({
      title: `Add ${plural(candidates.length, 'room')} to ${faculty}?`,
      body: `Every room ${building ? `of ${building} ` : ''}that matches the search becomes one of the rooms the planner may use for ${faculty}.`,
      confirm: `Add ${plural(candidates.length, 'room')}`
    })
    if (!ok) return
    setBulk(true)
    await addBatch(candidates)
    setBulk(false)
  }

  return (
    <section className="ep-add-rooms" aria-label="Add rooms">
      <div className="ep-add-head">
        <strong>Add rooms to {faculty}</strong>
        <span className="ep-hint">Every room in the Timetable. Search, or pick a building.</span>
        <button type="button" className="ep-link" onClick={sync} title="Fetch the rooms added to the Timetable since">
          Missing a room? Update the list
        </button>
      </div>
      <div className="ep-row">
        <input
          type="search"
          placeholder="Room or building"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          aria-label="Search all rooms"
          autoFocus
        />
        <select value={building} onChange={(e) => setBuilding(e.target.value)} aria-label="Building of the rooms to add">
          <option value="">All buildings</option>
          {buildings.map((b) => (
            <option key={b}>{b}</option>
          ))}
        </select>
        {(building || query) && candidates.length > 1 && (
          <button type="button" className="btn" disabled={bulk} onClick={addAll}>
            {bulk ? 'Adding…' : `Add all ${candidates.length}`}
          </button>
        )}
      </div>
      {candidates.length === 0 ? (
        <p className="ep-hint ep-center">
          {rooms.every((r) => r.faculties.includes(faculty))
            ? `${faculty} already uses every room.`
            : 'No room matches. Try another word or building.'}
        </p>
      ) : (
        <ul className="ep-add-list">
          {listed.map((room) => (
            <li key={room.id}>
              <span className="ep-add-room">
                <strong>{room.label || room.name}</strong>
                <span className="ep-sub">
                  {room.building || 'No building'}
                  {' · '}
                  {room.capacity ? `${room.capacity} seats` : 'no capacity yet'}
                  {room.blocked && ' · blocked'}
                </span>
              </span>
              <button
                type="button"
                className="btn"
                disabled={bulk || saving[room.id] === 'saving'}
                onClick={() => add(room)}
                aria-label={`Add ${room.name}`}
              >
                Add
              </button>
            </li>
          ))}
        </ul>
      )}
      {candidates.length > listed.length && (
        <p className="ep-hint ep-center">
          {listed.length} of {candidates.length} shown: search or pick a building to see the rest.
        </p>
      )}
    </section>
  )
}

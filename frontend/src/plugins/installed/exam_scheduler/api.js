const BASE = '/api/plugins/exam_scheduler'

export async function fetchScenarios() {
  const res = await fetch(`${BASE}/scenarios`)
  const data = await res.json()
  return { ok: res.ok, status: res.status, data }
}

export function getScenarioCsvUrl(scenarioId) {
  return `${BASE}/scenarios/${encodeURIComponent(scenarioId)}/csv`
}

export async function fetchCampusRooms(limit = null) {
  const qs = limit ? `?limit=${encodeURIComponent(limit)}` : ''
  const res = await fetch(`${BASE}/campus-rooms${qs}`)
  const data = await res.json()
  return { ok: res.ok, status: res.status, data }
}

export async function fetchRoomsConfig() {
  const res = await fetch(`${BASE}/rooms-config`)
  const data = await res.json()
  return { ok: res.ok, status: res.status, data }
}

export async function saveRoomsConfig(payload) {
  const res = await fetch(`${BASE}/rooms-config`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  })
  const data = await res.json()
  return { ok: res.ok, status: res.status, data }
}

export async function validateData(payload) {
  const res = await fetch(`${BASE}/validate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  })
  const data = await res.json()
  return { ok: res.ok, status: res.status, data }
}

export async function fetchAvailability(fromDate, toDate) {
  const params = new URLSearchParams({ from: fromDate, to: toDate })
  const res = await fetch(`${BASE}/availability?${params.toString()}`)
  const data = await res.json()
  return { ok: res.ok, status: res.status, data }
}

export async function solveSchedule(payload) {
  const res = await fetch(`${BASE}/solve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  })
  const data = await res.json()
  return { ok: res.ok, status: res.status, data }
}

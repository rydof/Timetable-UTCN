// Client for /api/plugins/exam_scheduler. Returns { status, ok, data } so the
// views can react to 401 (sign in), 409 (confirm / unpin) and 503.
const BASE = '/api/plugins/exam_scheduler'
let csrfToken = null
let faculty = ''

// TODO(outlook-login): the faculty will come from the signed-in account.
export function setFaculty(code) {
  faculty = code || ''
}

async function token() {
  if (csrfToken) return csrfToken
  const res = await fetch(BASE + '/session')
  if (!res.ok) return null
  csrfToken = (await res.json()).csrf_token
  return csrfToken
}

export async function api(path, body) {
  const options = { method: body === undefined ? 'GET' : 'POST', headers: {} }
  if (faculty) options.headers['X-Faculty'] = faculty
  if (body !== undefined) {
    options.headers['Content-Type'] = 'application/json'
    const csrf = await token()
    if (csrf) options.headers['X-CSRF-Token'] = csrf
    options.body = JSON.stringify(body)
  }
  let res
  try {
    res = await fetch(BASE + path, options)
  } catch (e) {
    return { status: 0, ok: false, data: { error: 'The server cannot be reached.' } }
  }
  let data = null
  try {
    data = await res.json()
  } catch (e) {}
  if (res.status === 400 && /csrf/i.test(data?.error || '')) csrfToken = null
  return { status: res.status, ok: res.ok, data }
}

// Links (downloads) cannot send headers, so the faculty goes in the query.
export function href(path) {
  if (!faculty) return BASE + path
  return BASE + path + (path.includes('?') ? '&' : '?') + `faculty=${encodeURIComponent(faculty)}`
}

export function resetToken() {
  csrfToken = null
}

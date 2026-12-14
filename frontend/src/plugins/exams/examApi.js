// Client for /api/plugins/exam_scheduler. Returns { status, ok, data } so the
// views can react to 401 (sign in), 409 (confirm / unpin) and 503.
const BASE = '/api/plugins/exam_scheduler'
let csrfToken = null
let inFlight = null
let faculty = ''
let demoRole = ''
let demoEmail = ''

// TODO(outlook-login): the faculty will come from the signed-in account.
export function setFaculty(code) {
  faculty = code || ''
}

export function setDemoRole(role) {
  demoRole = role || ''
}

export function setDemoEmail(email) {
  demoEmail = email || ''
}

async function token() {
  if (csrfToken) return csrfToken
  if (!inFlight) {
    inFlight = fetch(BASE + '/session')
      .then(async (res) => (res.ok ? (await res.json()).csrf_token : null))
      .catch(() => null)
      .finally(() => {
        inFlight = null
      })
  }
  csrfToken = await inFlight
  return csrfToken
}

async function send(path, body) {
  const options = { method: body === undefined ? 'GET' : 'POST', headers: {} }
  if (faculty) options.headers['X-Faculty'] = faculty
  if (demoRole) options.headers['X-Demo-Role'] = demoRole
  if (demoEmail) options.headers['X-Demo-Email'] = demoEmail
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
  return { status: res.status, ok: res.ok, data }
}

export async function api(path, body) {
  let result = await send(path, body)
  if (body !== undefined && result.status === 400 && /csrf/i.test(result.data?.error || '')) {
    csrfToken = null
    result = await send(path, body)
  }
  return result
}

// Links (downloads) cannot send headers, so the faculty goes in the query.
export function href(path) {
  let url = BASE + path
  const params = []
  if (faculty) params.push(`faculty=${encodeURIComponent(faculty)}`)
  if (demoRole) params.push(`demo_role=${encodeURIComponent(demoRole)}`)
  if (demoEmail) params.push(`demo_email=${encodeURIComponent(demoEmail)}`)
  if (!params.length) return url
  return url + (url.includes('?') ? '&' : '?') + params.join('&')
}

export function resetToken() {
  csrfToken = null
  inFlight = null
}

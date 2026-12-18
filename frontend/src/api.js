const BASE = '/api/v1'

// Returns a request function that sends this user's token with every call. The X-User-Id
// header is ignored by the server unless it runs with AUTH_ENABLED=false.
export function makeApi(user) {
  return async function request(method, path, body) {
    const headers = { Authorization: `Bearer ${user.token}`, 'X-User-Id': String(user.id) }
    if (body) headers['Content-Type'] = 'application/json'
    let response
    try {
      response = await fetch(`${BASE}${path}`, {
        method,
        headers,
        body: body ? JSON.stringify(body) : undefined,
      })
    } catch {
      throw new Error('No response from the server. It is safe to try again.')
    }
    const data = await response.json().catch(() => null)
    if (!response.ok) {
      const error = new Error(
        data?.error?.message ?? `Request failed (${response.status}). Try again.`)
      error.status = response.status
      error.code = data?.error?.code
      throw error
    }
    return data
  }
}

export const money = (cents) => `$${(cents / 100).toFixed(2)}`

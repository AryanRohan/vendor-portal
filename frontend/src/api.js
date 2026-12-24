let accessToken = null
let refreshing = null
let onUnauthorized = null

export function setOnUnauthorized(handler) {
  onUnauthorized = handler
}

export class ApiError extends Error {
  constructor(status, code, message, details) {
    super(message)
    this.status = status
    this.code = code
    this.details = details || {}
  }
}

export function refreshSession() {
  refreshing ??= navigator.locks
    .request('vp-refresh', async () => {
      const res = await fetch('/api/v1/auth/refresh', { method: 'POST' })
      if (!res.ok) {
        accessToken = null
        return null
      }
      const data = await res.json()
      accessToken = data.access_token
      return data
    })
    .finally(() => { refreshing = null })
  return refreshing
}

export async function api(path, { method = 'GET', body } = {}, retry = true) {
  const isForm = body instanceof FormData
  const headers = {}
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json'
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`
  const res = await fetch(`/api/v1${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
  })
  const skipRefresh = path === '/auth/login' || path === '/auth/register' || path === '/auth/refresh'
  if (res.status === 401 && retry && !skipRefresh && (await refreshSession())) {
    return api(path, { method, body }, false)
  }
  const data = res.status === 204 ? null : await res.json().catch(() => ({}))
  if (!res.ok) {
    if (res.status === 401 && !skipRefresh) {
      accessToken = null
      onUnauthorized?.()
    }
    throw new ApiError(res.status, data?.code, data?.message || 'Request failed', data?.details)
  }
  return data
}

export async function apiDownload(path, filename, retry = true) {
  const headers = {}
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`
  const res = await fetch(`/api/v1${path}`, { headers })
  if (res.status === 401 && retry && (await refreshSession())) {
    return apiDownload(path, filename, false)
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    if (res.status === 401) {
      accessToken = null
      onUnauthorized?.()
    }
    throw new ApiError(res.status, data?.code, data?.message || 'Download failed', data?.details)
  }
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

export async function login(email, password) {
  const data = await api('/auth/login', { method: 'POST', body: { email, password } })
  accessToken = data.access_token
  return data
}

export async function register(payload) {
  const data = await api('/auth/register', { method: 'POST', body: payload })
  accessToken = data.access_token
  return data
}

export async function logout() {
  await api('/auth/logout', { method: 'POST' }).catch(() => {})
  accessToken = null
}

export async function logoutAll() {
  await api('/auth/logout-all', { method: 'POST' })
  accessToken = null
}

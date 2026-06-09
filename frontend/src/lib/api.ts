import { clearAuthToken, getAuthToken } from './auth'

const runtimeApiUrl = (window as any).__APP_CONFIG__?.API_URL
const rawApiUrl = runtimeApiUrl || import.meta.env.VITE_API_URL || 'http://localhost:8000'
export const API_URL = rawApiUrl.replace(/\/+$/, '')

export const getAdminPassword = () =>
  sessionStorage.getItem('admin_password') || ''

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

const clearSessionAuth = () => {
  clearAuthToken()
  sessionStorage.removeItem('admin_password')
  localStorage.removeItem('admin_password')
}

const encodeHeaderValue = (value: string) => {
  try {
    return `b64:${btoa(unescape(encodeURIComponent(value)))}`
  } catch {
    return `b64:${btoa(value)}`
  }
}

export async function apiFetch(path: string, options: RequestInit = {}, admin = false) {
  const headers = new Headers(options.headers || {})
  const token = getAuthToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (admin) {
    const pwd = getAdminPassword()
    if (pwd) headers.set('X-Admin-Password', encodeHeaderValue(pwd))
  }
  const res = await fetch(`${API_URL}${path}`, { ...options, headers })
  if (!res.ok) {
    let detail = '\u041e\u0448\u0438\u0431\u043a\u0430 \u0437\u0430\u043f\u0440\u043e\u0441\u0430'
    try {
      const data = await res.json()
      detail = data.detail || detail
    } catch {
      // ignore
    }
    if (res.status === 401) clearSessionAuth()
    throw new ApiError(res.status, detail)
  }
  if (res.status === 204) return null
  const contentType = res.headers.get('content-type') || ''
  if (contentType.includes('application/json')) return res.json()
  return res
}

export function toFormData(payload: Record<string, any>) {
  const form = new FormData()
  Object.entries(payload).forEach(([key, value]) => {
    if (value === undefined || value === null) return
    form.append(key, String(value))
  })
  return form
}

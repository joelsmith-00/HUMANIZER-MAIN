import { supabase } from '../supabaseClient'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '')
const SESSION_EXPIRED_MESSAGE = 'Your session expired. Please sign in again.'

function notifySessionExpired() {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('humanizer:session-expired', { detail: SESSION_EXPIRED_MESSAGE }))
  }
}

async function getAccessToken() {
  if (!supabase) throw new Error('Supabase authentication is not configured.')
  const { data, error } = await supabase.auth.getSession()
  if (error) throw error
  return data.session?.access_token || null
}

async function requestWithToken(path, options, accessToken) {
  const headers = new Headers(options.headers || {})
  headers.set('Authorization', `Bearer ${accessToken}`)
  return fetch(`${API_BASE_URL}${path}`, { ...options, headers })
}

async function expireSession() {
  if (supabase) {
    try {
      await supabase.auth.signOut()
    } catch {
      // The local auth state still transitions through the application event below.
    }
  }
  notifySessionExpired()
}

function notifyUsageChanged(options) {
  const method = (options.method || 'GET').toUpperCase()
  if (method !== 'GET' && typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('humanizer:usage-changed'))
}

export async function apiFetch(path, options = {}) {
  const response = await apiFetchInner(path, options)
  notifyUsageChanged(options)
  return response
}

async function apiFetchInner(path, options = {}) {
  let accessToken
  try {
    accessToken = await getAccessToken()
  } catch (error) {
    await expireSession()
    throw new Error(SESSION_EXPIRED_MESSAGE, { cause: error })
  }

  if (!accessToken) {
    await expireSession()
    throw new Error(SESSION_EXPIRED_MESSAGE)
  }

  let response = await requestWithToken(path, options, accessToken)
  if (response.status !== 401) return response

  const { data: refreshed, error: refreshError } = await supabase.auth.refreshSession()
  const refreshedToken = refreshed?.session?.access_token
  if (refreshError || !refreshedToken) {
    await expireSession()
    throw new Error(SESSION_EXPIRED_MESSAGE, { cause: refreshError })
  }

  response = await requestWithToken(path, options, refreshedToken)
  if (response.status === 401) {
    await expireSession()
    throw new Error(SESSION_EXPIRED_MESSAGE)
  }
  return response
}

export { API_BASE_URL, SESSION_EXPIRED_MESSAGE }

import { useEffect, useState } from 'react'
import { apiFetch } from './api'

// One shared copy of /api/usage/me, refreshed after every tool request.
let cache = null
let inflight = null
const listeners = new Set()

function publish(value) {
  cache = value
  listeners.forEach((listener) => listener(value))
}

export function refreshUsage() {
  if (!inflight) {
    inflight = apiFetch('/api/usage/me')
      .then((response) => (response.ok ? response.json() : null))
      .then((payload) => { if (payload) publish(payload) })
      .catch(() => {})
      .finally(() => { inflight = null })
  }
  return inflight
}

if (typeof window !== 'undefined') {
  window.addEventListener('humanizer:usage-changed', () => { window.setTimeout(refreshUsage, 250) })
}

/** Usage for the signed-in user: { limit, unlimited, tools: { key: { label, used, remaining, reset_in } } } */
export function useToolUsage() {
  const [usage, setUsage] = useState(cache)
  useEffect(() => {
    listeners.add(setUsage)
    if (!cache) refreshUsage()
    const timer = window.setInterval(refreshUsage, 60000)
    return () => { listeners.delete(setUsage); window.clearInterval(timer) }
  }, [])
  return usage
}

export function minutesText(seconds) {
  const minutes = Math.max(1, Math.ceil((seconds || 0) / 60))
  return `${minutes} min`
}

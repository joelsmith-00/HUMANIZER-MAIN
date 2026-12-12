export async function readError(response, fallback = 'Something went wrong') {
  try {
    const payload = await response.json()
    if (typeof payload.message === 'string') return payload.message
    if (typeof payload.detail === 'string') return payload.detail
    if (payload.detail?.message) return payload.detail.message
  } catch {
    // fall through to the generic message
  }
  return `${fallback} (HTTP ${response.status}).`
}

export function filenameFrom(response, fallback) {
  const header = response.headers.get('Content-Disposition') || ''
  const match = header.match(/filename\s*=\s*(?:"([^"]+)"|([^;]+))/i)
  return match?.[1] || match?.[2]?.trim() || fallback
}

export function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** POST a form and save the file the server returns. Throws an Error with the server's message on failure. */
export async function downloadFrom(apiFetch, path, formData, fallbackName) {
  const response = await apiFetch(path, { method: 'POST', body: formData })
  if (!response.ok) throw new Error(await readError(response, 'Unable to create the file'))
  const blob = await response.blob()
  triggerDownload(blob, filenameFrom(response, fallbackName))
  return response
}

export function plural(count, word) {
  if (count === 1) return `${count} ${word}`
  return `${count} ${word}${/(?:s|x|z|ch|sh)$/.test(word) ? 'es' : 's'}`
}

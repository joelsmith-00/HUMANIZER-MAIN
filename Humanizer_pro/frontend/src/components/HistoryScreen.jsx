import { useEffect, useState } from 'react'
import { ArrowDownToLine, Clock3, FileClock, RefreshCw, Sparkles, Trash2 } from 'lucide-react'
import { Badge, Button, Card, Toast } from './UI'

const TYPE_LABELS = {
  generated_paper: 'Generated Paper',
  humanized_paper: 'Humanized Paper',
  humanized_upload: 'Humanized Upload',
  integrity_report: 'Integrity Report',
  reformatted_paper: 'Reformatted Paper',
  slides: 'Slides',
  poster: 'Poster',
}

const FILE_LABELS = { pdf: 'PDF', docx: 'Word', zip: 'LaTeX zip', pptx: 'PowerPoint' }

function relativeDate(value) {
  const timestamp = new Date(value).getTime()
  if (!Number.isFinite(timestamp)) return 'Date unavailable'
  const elapsedSeconds = Math.max(0, Math.floor((Date.now() - timestamp) / 1000))
  const intervals = [
    ['year', 60 * 60 * 24 * 365],
    ['month', 60 * 60 * 24 * 30],
    ['week', 60 * 60 * 24 * 7],
    ['day', 60 * 60 * 24],
    ['hour', 60 * 60],
    ['minute', 60],
  ]
  const [unit, seconds] = intervals.find(([, interval]) => elapsedSeconds >= interval) || ['second', 1]
  const amount = Math.floor(elapsedSeconds / seconds)
  return amount < 1 ? 'Just now' : `${amount} ${unit}${amount === 1 ? '' : 's'} ago`
}

function formatLabel(document) {
  if (document.publisher_format) return document.publisher_format.toUpperCase()
  return FILE_LABELS[document.file_format] || 'File'
}

async function readError(response, fallback) {
  try {
    const payload = await response.json()
    return typeof payload.detail === 'string' ? payload.detail : fallback
  } catch {
    return fallback
  }
}

export default function HistoryScreen({ apiFetch, onNavigate }) {
  const [documents, setDocuments] = useState([])
  const [loading, setLoading] = useState(true)
  const [busyId, setBusyId] = useState('')
  const [error, setError] = useState('')
  const [reloadCount, setReloadCount] = useState(0)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    async function loadDocuments() {
      try {
        const response = await apiFetch('/api/documents')
        if (!response.ok) throw new Error(await readError(response, `Unable to load history (HTTP ${response.status}).`))
        const payload = await response.json()
        if (!Array.isArray(payload)) throw new Error('The history service returned an invalid response.')
        if (active) setDocuments(payload)
      } catch (requestError) {
        if (active) setError(requestError instanceof Error ? requestError.message : 'Unable to load document history.')
      } finally {
        if (active) setLoading(false)
      }
    }
    loadDocuments()
    return () => { active = false }
  }, [apiFetch, reloadCount])

  async function downloadDocument(document) {
    setBusyId(`download:${document.id}`)
    setError('')
    try {
      const response = await apiFetch(`/api/documents/${encodeURIComponent(document.id)}/download`)
      if (!response.ok) throw new Error(await readError(response, `Unable to download this document (HTTP ${response.status}).`))
      const payload = await response.json()
      if (!payload.signed_url) throw new Error('The history service did not return a download link.')
      const anchor = window.document.createElement('a')
      anchor.href = payload.signed_url
      anchor.download = payload.filename || `${document.title}.${document.file_format || 'docx'}`
      anchor.rel = 'noopener'
      window.document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to download this document.')
    } finally {
      setBusyId('')
    }
  }

  async function deleteDocument(document) {
    if (!window.confirm(`Delete “${document.title}” from your history? This also removes its stored file.`)) return
    setBusyId(`delete:${document.id}`)
    setError('')
    try {
      const response = await apiFetch(`/api/documents/${encodeURIComponent(document.id)}`, {
        method: 'DELETE',
      })
      if (!response.ok) throw new Error(await readError(response, `Unable to delete this document (HTTP ${response.status}).`))
      setDocuments((current) => current.filter((item) => item.id !== document.id))
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to delete this document.')
    } finally {
      setBusyId('')
    }
  }

  return (
    <section className="fade-slide mx-auto w-full max-w-5xl">
      <Toast message={error} onDismiss={() => setError('')} />
      <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-3xl">
          <p className="eyebrow"><span className="eyebrow-line" /> Your workspace</p>
          <h1 className="page-title">Document history</h1>
          <p className="page-intro">Your generated and humanized files, ready to revisit.</p>
        </div>
        {!loading && <Button aria-label="Refresh history" className="!min-h-9 !px-3 text-xs" disabled={Boolean(busyId)} onClick={() => setReloadCount((count) => count + 1)} type="button" variant="secondary"><RefreshCw size={14} />Refresh</Button>}
      </div>

      {loading ? (
        <Card className="flex min-h-44 items-center justify-center gap-3 p-6 text-sm text-muted"><RefreshCw className="animate-spin text-accent" size={17} />Loading your history...</Card>
      ) : error ? (
        <Card className="flex min-h-56 flex-col items-center justify-center px-6 py-10 text-center">
          <FileClock aria-hidden="true" className="text-danger" size={28} />
          <h2 className="mt-4 font-display text-lg font-semibold text-copy">History couldn’t load</h2>
          <p className="mt-2 max-w-md text-sm leading-6 text-muted">Check the history service and try again.</p>
          <Button className="mt-5" onClick={() => setReloadCount((count) => count + 1)} type="button" variant="secondary"><RefreshCw size={14} />Try again</Button>
        </Card>
      ) : documents.length === 0 ? (
        <Card className="flex min-h-72 flex-col items-center justify-center px-6 py-12 text-center">
          <span className="grid h-14 w-14 place-items-center rounded-full border border-accent/20 bg-accent/[0.08] text-accent"><FileClock aria-hidden="true" size={25} strokeWidth={1.7} /></span>
          <h2 className="mt-5 font-display text-xl font-semibold text-copy">Your history starts here</h2>
          <p className="mt-2 max-w-md text-sm leading-6 text-muted">Analyze and humanize a document or generate a paper. Completed files will appear here for you to download later.</p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <Button onClick={() => onNavigate('analyze')} type="button" variant="secondary"><Sparkles size={15} />Analyze &amp; Humanize</Button>
            <Button onClick={() => onNavigate('paper')} type="button" variant="primary">Generate Paper</Button>
          </div>
        </Card>
      ) : (
        <div className="space-y-3">
          {documents.map((document) => {
            const publisher = document.publisher_format ? document.publisher_format.toUpperCase() : null
            const fileLabel = FILE_LABELS[document.file_format] || 'File'
            return (
              <Card className="flex flex-col gap-4 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5" key={document.id}>
                <div className="flex min-w-0 items-start gap-3">
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-control border border-line bg-white/[0.035] text-accent"><Clock3 aria-hidden="true" size={18} /></span>
                  <div className="min-w-0">
                    <h2 className="truncate text-sm font-semibold text-copy" title={document.title}>{document.title}</h2>
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <Badge tone="neutral">{TYPE_LABELS[document.doc_type] || 'Document'}</Badge>
                      {publisher && <Badge tone="accent">{publisher}</Badge>}
                      <Badge tone={publisher ? 'neutral' : 'accent'}>{fileLabel}</Badge>
                      <span className="text-xs text-subtle">{relativeDate(document.created_at)}</span>
                    </div>
                  </div>
                </div>
                <div className="flex shrink-0 gap-2 sm:justify-end">
                  <Button className="!min-h-9 !px-3 text-xs" disabled={Boolean(busyId)} loading={busyId === `download:${document.id}`} onClick={() => downloadDocument(document)} type="button" variant="secondary"><ArrowDownToLine size={15} />Download</Button>
                  <Button className="!min-h-9 !px-3 text-xs" disabled={Boolean(busyId)} loading={busyId === `delete:${document.id}`} onClick={() => deleteDocument(document)} type="button" variant="ghost"><Trash2 size={15} />Delete</Button>
                </div>
              </Card>
            )
          })}
        </div>
      )}
    </section>
  )
}

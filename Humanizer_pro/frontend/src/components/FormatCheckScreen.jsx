import { useState } from 'react'
import { AlertTriangle, CheckCircle2, ClipboardCheck, Download, Info, XCircle } from 'lucide-react'
import { UploadZone } from './DocumentParts'
import { Badge, Button, Card, Toast } from './UI'

const FORMAT_OPTIONS = [
  { id: 'ieee', label: 'IEEE', limit: 6 },
  { id: 'acm', label: 'ACM', limit: 10 },
  { id: 'springer', label: 'Springer', limit: 15 },
]

const STATUS = {
  pass: { icon: CheckCircle2, tone: 'success', label: 'Pass', className: 'text-success' },
  warn: { icon: AlertTriangle, tone: 'warning', label: 'Check', className: 'text-warning' },
  fail: { icon: XCircle, tone: 'danger', label: 'Fix', className: 'text-danger' },
  info: { icon: Info, tone: 'accent', label: 'Note', className: 'text-accent' },
}
const STATUS_ORDER = { fail: 0, warn: 1, info: 2, pass: 3 }

function plural(count, word) {
  return `${count} ${word}${count === 1 ? '' : 's'}`
}

async function readError(response) {
  try {
    const payload = await response.json()
    if (typeof payload.message === 'string') return payload.message
    if (typeof payload.detail === 'string') return payload.detail
  } catch {
    // fall through to the generic message
  }
  return `Unable to check this document (HTTP ${response.status}).`
}

function reportText(result) {
  const lines = [
    `${result.format_label} format check - ${result.filename}`,
    `Score: ${result.score}/100  (pass ${result.summary.pass}, check ${result.summary.warn}, fix ${result.summary.fail})`,
    `Words: ${result.stats.word_count}  Estimated pages: ${result.stats.estimated_pages} / ${result.stats.page_limit}`,
    '',
  ]
  ;[...result.checks].sort((a, b) => STATUS_ORDER[a.status] - STATUS_ORDER[b.status]).forEach((check) => {
    lines.push(`[${STATUS[check.status].label.toUpperCase()}] ${check.label}: ${check.message}`)
    check.details.forEach((detail) => lines.push(`    - ${detail}`))
  })
  return lines.join('\n')
}

export default function FormatCheckScreen({ apiFetch }) {
  const [file, setFile] = useState(null)
  const [inputKey, setInputKey] = useState(0)
  const [publisherFormat, setPublisherFormat] = useState('ieee')
  const [maxPages, setMaxPages] = useState(6)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)

  function chooseFormat(option) {
    setPublisherFormat(option.id)
    setMaxPages(option.limit)
  }

  async function runCheck() {
    if (!file) return
    setBusy(true)
    setError('')
    setResult(null)
    try {
      const formData = new FormData()
      formData.append('file', file)
      formData.append('publisher_format', publisherFormat)
      formData.append('max_pages', String(maxPages))
      const response = await apiFetch('/api/check-format', { method: 'POST', body: formData })
      if (!response.ok) throw new Error(await readError(response))
      setResult(await response.json())
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to check this document.')
    } finally {
      setBusy(false)
    }
  }

  function downloadReport() {
    const blob = new Blob([reportText(result)], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `${result.filename.replace(/\.[^.]+$/, '')}_${result.publisher_format}_format_check.txt`
    anchor.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  const sortedChecks = result ? [...result.checks].sort((a, b) => STATUS_ORDER[a.status] - STATUS_ORDER[b.status]) : []
  const scoreTone = !result ? '' : result.score >= 85 ? 'text-success' : result.score >= 60 ? 'text-warning' : 'text-danger'

  return (
    <section className="fade-slide mx-auto w-full max-w-5xl">
      <Toast message={error} onDismiss={() => setError('')} />
      <div className="mb-7 max-w-3xl">
        <p className="eyebrow"><span className="eyebrow-line" /> Submission checklist</p>
        <h1 className="page-title">Check your paper against {FORMAT_OPTIONS.find((option) => option.id === publisherFormat)?.label} rules.</h1>
        <p className="page-intro">Upload your paper to find missing sections, citation and reference mismatches, caption mistakes, undefined acronyms, leftover placeholders and length problems. These are fixed rules, so no AI is used and nothing in your document is changed.</p>
      </div>

      <Card elevated className="space-y-5 p-5 sm:p-7">
        <UploadZone file={file} inputKey={inputKey} onError={setError} onFile={(next) => { setFile(next); setResult(null) }} />
        <div className="grid gap-4 border-t border-line pt-5 sm:grid-cols-[minmax(0,1fr)_10rem_auto] sm:items-end">
          <fieldset>
            <legend className="mb-2 block text-sm font-semibold text-copy">Publisher format</legend>
            <div className="flex flex-wrap gap-2">
              {FORMAT_OPTIONS.map((option) => (
                <button aria-pressed={publisherFormat === option.id} className={`min-h-10 rounded-control border px-4 text-sm font-semibold transition ${publisherFormat === option.id ? 'border-accent/70 bg-accent text-ink' : 'border-line text-muted hover:text-copy'}`} key={option.id} onClick={() => chooseFormat(option)} type="button">{option.label}</button>
              ))}
            </div>
          </fieldset>
          <label className="block">
            <span className="mb-2 block text-sm font-semibold text-copy">Page limit</span>
            <input className="field-input field-shell w-full" max="50" min="1" onChange={(event) => setMaxPages(Number(event.target.value))} type="number" value={maxPages} />
          </label>
          <Button disabled={!file || busy || !(maxPages >= 1 && maxPages <= 50)} loading={busy} onClick={runCheck} variant="primary"><ClipboardCheck size={16} />Check format</Button>
        </div>
      </Card>

      {result && (
        <div className="mt-6 space-y-5">
          <Card className="grid gap-5 p-5 sm:grid-cols-[auto_minmax(0,1fr)_auto] sm:items-center sm:p-7">
            <div className="text-center">
              <p className={`font-display text-5xl font-semibold ${scoreTone}`}>{result.score}</p>
              <p className="mt-1 text-xs text-muted">out of 100</p>
            </div>
            <div className="min-w-0">
              <h2 className="truncate font-display text-lg font-semibold text-copy">{result.filename}</h2>
              <div className="mt-2 flex flex-wrap gap-2">
                <Badge tone="danger">{result.summary.fail} to fix</Badge>
                <Badge tone="warning">{result.summary.warn} to check</Badge>
                <Badge tone="success">{result.summary.pass} passed</Badge>
              </div>
              <p className="mt-3 text-xs leading-5 text-muted">
                {[
                  plural(result.stats.word_count, 'word'),
                  `abstract ${plural(result.stats.abstract_words, 'word')}`,
                  plural(result.stats.keyword_count, 'keyword'),
                  plural(result.stats.reference_count, 'reference'),
                  plural(result.stats.citation_count, 'citation'),
                  plural(result.stats.figure_count, 'figure'),
                  plural(result.stats.table_count, 'table'),
                  `about ${result.stats.estimated_pages} of ${result.stats.page_limit} pages`,
                ].join(' · ')}
              </p>
            </div>
            <Button onClick={downloadReport}><Download size={16} />Save report</Button>
          </Card>

          <ul className="space-y-3">
            {sortedChecks.map((check) => {
              const status = STATUS[check.status]
              const Icon = status.icon
              return (
                <li key={check.id}>
                  <Card className="flex gap-4 p-4 sm:p-5">
                    <Icon aria-hidden="true" className={`mt-0.5 shrink-0 ${status.className}`} size={20} />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-sm font-semibold text-copy">{check.label}</h3>
                        <Badge tone={status.tone}>{status.label}</Badge>
                      </div>
                      <p className="mt-1 text-sm leading-6 text-copy/85">{check.message}</p>
                      {check.details.length > 0 && (
                        <ul className="mt-2 list-disc space-y-1 pl-5 text-xs leading-5 text-muted">
                          {check.details.map((detail) => <li key={detail}>{detail}</li>)}
                        </ul>
                      )}
                    </div>
                  </Card>
                </li>
              )
            })}
          </ul>
          <p className="text-center text-[11px] leading-5 text-subtle">These are automatic checks. Always compare the final paper with your conference&apos;s official template and author guidelines.</p>
          <div className="text-center"><Button onClick={() => { setFile(null); setResult(null); setInputKey((key) => key + 1) }} variant="ghost">Check another document</Button></div>
        </div>
      )}
    </section>
  )
}

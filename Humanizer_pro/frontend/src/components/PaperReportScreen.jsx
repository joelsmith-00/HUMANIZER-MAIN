import { useState } from 'react'
import { AlertTriangle, BookCheck, CheckCircle2, Download, FileSearch, Info, Quote, XCircle } from 'lucide-react'
import FilePicker from './FilePicker'
import { Badge, Button, Card, Toast } from './UI'
import { filenameFrom, plural, readError, triggerDownload } from '../lib/download'

const FORMATS = [
  { id: 'ieee', label: 'IEEE', limit: 6 },
  { id: 'acm', label: 'ACM', limit: 10 },
  { id: 'springer', label: 'Springer', limit: 15 },
]
const STATUS_ICON = { pass: CheckCircle2, warn: AlertTriangle, fail: XCircle, info: Info }
const STATUS_CLASS = { pass: 'text-success', warn: 'text-warning', fail: 'text-danger', info: 'text-accent' }
const REF_TONE = { verified: 'success', likely: 'accent', not_found: 'danger', error: 'warning' }
const REF_LABEL = { verified: 'Verified', likely: 'Likely match', not_found: 'Not found', error: 'Lookup failed' }

function tone(value, low, high) {
  return value >= high ? 'text-danger' : value >= low ? 'text-warning' : 'text-success'
}

function Meter({ value, color }) {
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-white/[0.06]">
      <div className={`h-full rounded-full ${color}`} style={{ width: `${Math.min(100, Math.max(0, value))}%` }} />
    </div>
  )
}

function Stat({ label, value, suffix = '', className = '', hint }) {
  return (
    <Card className="p-4">
      <p className="text-xs font-semibold uppercase tracking-[0.12em] text-subtle">{label}</p>
      <p className={`mt-2 font-display text-3xl font-semibold ${className}`}>{value}<span className="text-lg">{suffix}</span></p>
      {hint && <p className="mt-1 text-xs leading-5 text-muted">{hint}</p>}
    </Card>
  )
}

function Section({ title, icon: Icon, children, count }) {
  return (
    <Card className="p-5 sm:p-6">
      <h2 className="mb-4 flex items-center gap-2 font-display text-lg font-semibold text-copy">
        {Icon && <Icon className="text-accent" size={18} />}{title}
        {count !== undefined && <Badge className="ml-auto">{count}</Badge>}
      </h2>
      {children}
    </Card>
  )
}

export default function PaperReportScreen({ apiFetch, initialInputs, onReviewMatches, rewriteBusy }) {
  const [paper, setPaper] = useState(initialInputs?.paper || null)
  const [sources, setSources] = useState(initialInputs?.sources || [])
  const [publisherFormat, setPublisherFormat] = useState('ieee')
  const [maxPages, setMaxPages] = useState(6)
  const [verifyRefs, setVerifyRefs] = useState(true)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [report, setReport] = useState(null)

  async function run() {
    if (!paper) return
    setBusy('check')
    setError('')
    setReport(null)
    try {
      const formData = new FormData()
      formData.append('file', paper)
      sources.forEach((source) => formData.append('sources', source))
      formData.append('publisher_format', publisherFormat)
      formData.append('max_pages', String(maxPages))
      formData.append('verify_refs', verifyRefs ? 'true' : 'false')
      const response = await apiFetch('/api/paper-report', { method: 'POST', body: formData })
      if (!response.ok) throw new Error(await readError(response, 'Unable to check this paper'))
      setReport(await response.json())
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to check this paper.')
    } finally {
      setBusy('')
    }
  }

  async function downloadPdf() {
    setBusy('pdf')
    try {
      const response = await apiFetch(`/api/paper-report/${report.report_id}/pdf`)
      if (!response.ok) throw new Error(await readError(response, 'Unable to create the PDF'))
      triggerDownload(await response.blob(), filenameFrom(response, 'integrity_report.pdf'))
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to create the PDF.')
    } finally {
      setBusy('')
    }
  }

  const similarity = report?.similarity
  const uncredited = similarity ? similarity.matches.filter((match) => !match.credited) : []
  const sortedChecks = report ? [...report.format.checks].sort((a, b) => ({ fail: 0, warn: 1, info: 2, pass: 3 }[a.status] - { fail: 0, warn: 1, info: 2, pass: 3 }[b.status])) : []

  return (
    <section className="fade-slide mx-auto w-full max-w-6xl">
      <Toast message={error} onDismiss={() => setError('')} />
      <div className="mb-7 max-w-3xl">
        <p className="eyebrow"><span className="eyebrow-line" /> Integrity report</p>
        <h1 className="page-title">Check your conference paper for plagiarism.</h1>
        <p className="page-intro">One report that shows which parts read as AI-like, which sentences match your sources without credit, and what to fix in the format, writing and references. You get a neat PDF with a highlighted copy of your paper. Choose whether to revise paragraphs with source matches after reviewing the report.</p>
      </div>

      <Card elevated className="space-y-5 p-5 sm:p-7">
        <fieldset className="space-y-5" disabled={Boolean(busy)}>
        <FilePicker accept={['.docx', '.pdf', '.txt']} files={paper} hint="Your paper: .docx, .pdf or .txt" label="Your paper" onChange={(next) => { if (!busy) { setPaper(next); setReport(null) } }} onError={setError} />
        <FilePicker accept={['.docx', '.pdf', '.txt']} files={sources} hint="Optional: papers and articles you read or used (up to 10)" label="Sources to compare against (for the plagiarism check)" multiple onChange={(next) => { if (!busy) { setSources(next); setReport(null) } }} onError={setError} />
        <p className="-mt-2 text-xs leading-5 text-subtle">The similarity check compares your paper only with the sources you upload here. It does not search the internet or other students' work, so a low score does not prove a paper is original.</p>
        <div className="grid gap-4 border-t border-line pt-5 md:grid-cols-[minmax(0,1fr)_9rem_minmax(0,1fr)_auto] md:items-end">
          <fieldset>
            <legend className="mb-2 block text-sm font-semibold text-copy">Format</legend>
            <div className="flex flex-wrap gap-2">
              {FORMATS.map((option) => (
                <button aria-pressed={publisherFormat === option.id} className={`min-h-10 rounded-control border px-4 text-sm font-semibold transition ${publisherFormat === option.id ? 'border-accent/70 bg-accent text-ink' : 'border-line text-muted hover:text-copy'}`} key={option.id} onClick={() => { setPublisherFormat(option.id); setMaxPages(option.limit) }} type="button">{option.label}</button>
              ))}
            </div>
          </fieldset>
          <label className="block">
            <span className="mb-2 block text-sm font-semibold text-copy">Page limit</span>
            <input className="field-input field-shell w-full" max="50" min="1" onChange={(event) => setMaxPages(Number(event.target.value))} type="number" value={maxPages} />
          </label>
          <label className="flex min-h-11 items-center gap-3 text-sm text-copy">
            <input checked={verifyRefs} className="h-4 w-4 accent-accent" onChange={(event) => setVerifyRefs(event.target.checked)} type="checkbox" />
            Check references on Crossref
          </label>
          <Button disabled={!paper || Boolean(busy) || !(maxPages >= 1 && maxPages <= 50)} loading={busy === 'check'} onClick={run} variant="primary"><FileSearch size={16} />Create report</Button>
        </div>
        </fieldset>
      </Card>

      {busy === 'check' && <p className="mt-5 text-center text-sm text-muted">Reading every paragraph. Long papers can take a minute.</p>}

      {report && (
        <div className="mt-6 space-y-5">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat className={tone(report.ai.ai_like_percent, 20, 40)} hint={`${report.ai.mixed_percent}% more is mixed`} label="AI-like writing" suffix="%" value={report.ai.ai_like_percent} />
            <Stat className={similarity ? tone(similarity.similarity_percent, 10, 25) : 'text-muted'} hint={similarity ? `${similarity.credited_percent}% of body words occur in quoted or cited matches` : 'Upload sources to check'} label="Uncredited similarity" suffix={similarity ? '%' : ''} value={similarity ? similarity.similarity_percent : 'N/A'} />
            <Stat className={report.format.score >= 85 ? 'text-success' : report.format.score >= 60 ? 'text-warning' : 'text-danger'} hint={`${report.format.summary.fail} to fix, ${report.format.summary.warn} to check`} label="Format score" suffix="/100" value={report.format.score} />
            <Stat className="text-copy" hint={report.references ? `${report.references.filter((r) => r.status === 'verified').length} verified on Crossref` : 'Crossref check was off'} label="References" value={report.references ? report.references.length : report.format.stats?.reference_count ?? 'N/A'} />
          </div>

          <Card className="flex flex-col gap-4 border-accent/30 p-5 sm:flex-row sm:items-start sm:p-6">
            <div className="min-w-0 flex-1">
              <h2 className="font-display text-lg font-semibold text-copy">What to fix</h2>
              <ol className="mt-3 list-decimal space-y-2 pl-5 text-sm leading-6 text-copy/90">
                {report.next_steps.map((step) => <li key={step}>{step}</li>)}
              </ol>
            </div>
            <Button loading={busy === 'pdf'} onClick={downloadPdf} variant="primary"><Download size={16} />Download PDF report</Button>
          </Card>

          <div className="grid gap-5 lg:grid-cols-2">
            <Section count={plural(report.ai.flagged_paragraphs.length, 'flagged paragraph')} icon={FileSearch} title="AI-like writing by section">
              <div className="space-y-3">
                {report.ai.sections.map((section) => (
                  <div key={section.section}>
                    <div className="mb-1 flex justify-between gap-3 text-sm"><span className="truncate text-copy">{section.section}</span><span className={tone(section.ai_like_percent, 20, 40)}>{section.ai_like_percent}%</span></div>
                    <Meter color={section.ai_like_percent >= 40 ? 'bg-danger' : section.ai_like_percent >= 20 ? 'bg-warning' : 'bg-success'} value={section.ai_like_percent} />
                  </div>
                ))}
              </div>
              <p className="mt-4 text-xs leading-5 text-subtle">{report.ai.note}</p>
            </Section>

            <Section count={similarity ? plural(similarity.matches.length, 'match') : undefined} icon={Quote} title="Similarity with your sources">
              {!similarity && <p className="text-sm text-muted">No sources were uploaded, so the similarity check was skipped.</p>}
              {similarity && (
                <div className="space-y-3">
                  {similarity.sources.map((source) => (
                    <div key={source.name}>
                      <div className="mb-1 flex justify-between gap-3 text-sm"><span className="truncate text-copy">{source.name}</span><span className={tone(source.percent, 5, 15)}>{source.percent}%</span></div>
                      <Meter color={source.percent >= 15 ? 'bg-danger' : source.percent >= 5 ? 'bg-warning' : 'bg-success'} value={source.percent} />
                    </div>
                  ))}
                  <p className="pt-1 text-xs leading-5 text-subtle">{similarity.note}</p>
                </div>
              )}
            </Section>
          </div>

          {report.ai.flagged_paragraphs.length > 0 && (
            <Section icon={AlertTriangle} title="Paragraphs that read as AI-like">
              <div className="space-y-3">
                {report.ai.flagged_paragraphs.slice(0, 12).map((item) => (
                  <div className="rounded-control border border-warning/25 bg-warning/[0.06] p-3" key={item.index}>
                    <div className="mb-1 flex flex-wrap items-center gap-2 text-xs"><Badge tone="warning">{item.ai_likelihood}%</Badge><span className="text-muted">{item.section}</span></div>
                    <p className="text-sm leading-6 text-copy/90">{item.excerpt}{item.excerpt.length >= 260 ? '…' : ''}</p>
                    {item.reason && <p className="mt-1 text-xs text-muted">Why: {item.reason}</p>}
                  </div>
                ))}
              </div>
              <p className="mt-3 text-xs leading-5 text-subtle">Rewrite these in your own words: explain what you did and why, using your project's details. The tool does not rewrite them for you.</p>
            </Section>
          )}

          {uncredited.length > 0 && (
            <Section count={plural(uncredited.length, 'sentence')} icon={Quote} title="Sentences that match a source without credit">
              <div className="space-y-3">
                {uncredited.map((match, index) => (
                  <div className="grid gap-2 rounded-control border border-danger/25 bg-danger/[0.05] p-3 md:grid-cols-2" key={`${match.paragraph_index}-${index}`}>
                    <div><p className="mb-1 text-xs font-semibold text-danger">Your paper · {match.score}% {match.type}</p><p className="text-sm leading-6 text-copy/90">{match.text}</p></div>
                    <div><p className="mb-1 truncate text-xs font-semibold text-muted">{match.source_name}</p><p className="text-sm leading-6 text-muted">{match.source_text}</p></div>
                  </div>
                ))}
              </div>
              <p className="mt-3 text-xs leading-5 text-subtle">Put copied words in quotation marks with a citation, or explain the idea in your own words and cite the source. Review citations again after rewriting.</p>
              <Button disabled={Boolean(busy) || rewriteBusy} onClick={() => onReviewMatches(paper, sources, uncredited)} variant="primary">Revise matching paragraphs</Button>
            </Section>
          )}

          <div className="grid gap-5 lg:grid-cols-2">
            <Section icon={BookCheck} title="Format checklist">
              <ul className="space-y-2">
                {sortedChecks.map((check) => {
                  const Icon = STATUS_ICON[check.status]
                  return (
                    <li className="flex gap-2 text-sm" key={check.id}>
                      <Icon className={`mt-0.5 shrink-0 ${STATUS_CLASS[check.status]}`} size={16} />
                      <span><span className="font-semibold text-copy">{check.label}.</span> <span className="text-muted">{check.message}</span></span>
                    </li>
                  )
                })}
              </ul>
            </Section>
            <Section icon={Info} title="Writing feedback">
              <dl className="grid grid-cols-2 gap-3 text-sm">
                <div><dt className="text-xs text-subtle">Reading ease</dt><dd className="text-copy">{report.writing.readability.flesch_reading_ease}</dd></div>
                <div><dt className="text-xs text-subtle">Average sentence</dt><dd className="text-copy">{report.writing.readability.average_sentence_words} words</dd></div>
                <div><dt className="text-xs text-subtle">Long sentences</dt><dd className="text-copy">{report.writing.readability.long_sentence_count}</dd></div>
                <div><dt className="text-xs text-subtle">Passive voice</dt><dd className="text-copy">{report.writing.readability.passive_percent}%</dd></div>
              </dl>
              <ul className="mt-4 space-y-1.5 text-sm text-muted">
                {report.writing.missing_citations.length > 0 && <li>• {plural(report.writing.missing_citations.length, 'sentence')} may need a citation.</li>}
                {report.writing.consistency.map((finding) => <li key={finding.issue + JSON.stringify(finding.forms)}>• {finding.issue}: {Object.keys(finding.forms).join(' / ')}</li>)}
                {report.writing.abstract.issues.map((issue) => <li key={issue}>• Abstract: {issue}</li>)}
                {(report.writing.figures_tables?.issues || []).map((issue) => <li key={issue}>• {issue}</li>)}
              </ul>
            </Section>
          </div>

          {report.references && report.references.length > 0 && (
            <Section icon={BookCheck} title="References on Crossref">
              <ul className="space-y-2">
                {report.references.map((ref, index) => (
                  <li className="flex flex-col gap-1 border-b border-line pb-2 text-sm last:border-0 sm:flex-row sm:items-start sm:gap-3" key={index}>
                    <Badge className="shrink-0" tone={REF_TONE[ref.status]}>{REF_LABEL[ref.status]}</Badge>
                    <span className="min-w-0 text-copy/90">{ref.reference}</span>
                  </li>
                ))}
              </ul>
            </Section>
          )}
        </div>
      )}
    </section>
  )
}

import { useEffect, useRef, useState } from 'react'
import { ChevronDown, ChevronRight, FileText, FileUp, Info, ScanText, Sparkles, X } from 'lucide-react'
import { Badge, Button, Card, Skeleton } from './UI'

export function scoreTone(score) {
  if (score < 30) return { name: 'success', label: 'Lower signal', color: 'var(--success)' }
  if (score <= 70) return { name: 'warning', label: 'Mixed signal', color: 'var(--warning)' }
  return { name: 'danger', label: 'Higher signal', color: 'var(--danger)' }
}

export function ScoreGauge({ score, size = 'large' }) {
  const value = Math.max(0, Math.min(100, Number(score) || 0))
  const tone = scoreTone(value)
  const large = size === 'large'
  return (
    <div aria-label={`${value}% likely AI-written`} className={`score-gauge ${large ? 'score-gauge-large' : 'score-gauge-small'}`} role="img" style={{ '--score': `${value}%`, '--score-color': tone.color }}>
      <span className="score-gauge-center">{value}<span className="text-[0.55em]">%</span></span>
    </div>
  )
}

export function UploadZone({ file, inputKey, onFile, onError }) {
  const [dragging, setDragging] = useState(false)
  const [localError, setLocalError] = useState('')
  const inputRef = useRef(null)

  function acceptFile(candidate) {
    if (!candidate) return
    const supportedExtensions = ['.docx', '.pdf', '.txt']
    const fileExtension = candidate.name.slice(candidate.name.lastIndexOf('.')).toLowerCase()
    if (!supportedExtensions.includes(fileExtension)) {
      const message = 'Choose a .docx, .pdf, or .txt document.'
      setLocalError(message)
      onError(message)
      onFile(null)
      if (inputRef.current) inputRef.current.value = ''
      return
    }
    setLocalError('')
    onError('')
    onFile(candidate)
  }

  return (
    <div
      className={`upload-zone ${dragging ? 'upload-zone-active' : ''} ${file ? 'upload-zone-selected' : ''}`}
      onDragEnter={(event) => { event.preventDefault(); setDragging(true) }}
      onDragLeave={(event) => { event.preventDefault(); setDragging(false) }}
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => { event.preventDefault(); setDragging(false); acceptFile(event.dataTransfer.files?.[0]) }}
    >
      <input
        key={inputKey}
        ref={inputRef}
        accept=".docx,.pdf,.txt,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/pdf,text/plain"
        className="sr-only"
        onChange={(event) => acceptFile(event.target.files?.[0])}
        type="file"
      />
      {file ? (
        <div className="flex w-full flex-col items-center text-center">
          <span className="mb-5 grid h-14 w-14 place-items-center rounded-panel border border-accent/20 bg-accent/10 text-accent"><FileText size={25} strokeWidth={1.7} /></span>
          <p className="max-w-full truncate text-base font-semibold text-copy">{file.name}</p>
          <p className="mt-1 text-xs text-muted">{(file.size / 1024 / 1024).toFixed(2)} MB <span className="px-1.5 text-line-strong">/</span> {file.name.slice(file.name.lastIndexOf('.') + 1).toUpperCase()} document</p>
          <div className="mt-5 flex flex-wrap justify-center gap-2">
            <Button onClick={() => inputRef.current?.click()} variant="secondary">Choose another file</Button>
            <Button aria-label="Remove selected document" onClick={() => { onFile(null); setLocalError(''); if (inputRef.current) inputRef.current.value = '' }} variant="ghost"><X size={16} /> Remove</Button>
          </div>
        </div>
      ) : (
        <div className="flex max-w-sm flex-col items-center text-center">
          <span className="mb-5 grid h-16 w-16 place-items-center rounded-panel border border-line bg-white/[0.035] text-accent"><FileUp size={27} strokeWidth={1.55} /></span>
          <p className="font-display text-lg font-semibold text-copy">Drop your document here</p>
          <p className="mt-1 text-sm text-muted">or browse your device for a supported document</p>
          <Button className="mt-5" onClick={() => inputRef.current?.click()} variant="secondary">Browse files <ChevronRight size={15} /></Button>
          <p className="mt-4 text-[10px] font-semibold uppercase tracking-[0.15em] text-subtle">DOCX · PDF · TXT</p>
        </div>
      )}
      {localError && <p aria-live="polite" className="mt-5 rounded-control border border-danger/25 bg-danger/[0.08] px-3 py-2 text-xs font-medium text-danger" role="alert">{localError}</p>}
    </div>
  )
}

function renderHighlightedText(text, flags) {
  if (!flags.length) return text
  const matches = flags
    .map((flag) => ({ ...flag, start: text.indexOf(flag.text) }))
    .filter((flag) => flag.start >= 0)
    .sort((left, right) => left.start - right.start)
  if (!matches.length) return text

  const chunks = []
  let cursor = 0
  for (const match of matches) {
    if (match.start < cursor) continue
    if (match.start > cursor) chunks.push(text.slice(cursor, match.start))
    chunks.push(
      <mark aria-label={`Flagged sentence ${match.sentence_index + 1}. ${match.reason}`} className="sentence-highlight" key={`${match.sentence_index}-${match.start}`} tabIndex={0} title={match.reason}>
        {text.slice(match.start, match.start + match.text.length)}
      </mark>,
    )
    cursor = match.start + match.text.length
  }
  if (cursor < text.length) chunks.push(text.slice(cursor))
  return chunks
}

export function ParagraphCard({ paragraph, checked, onToggle, order = 0 }) {
  const [expanded, setExpanded] = useState(false)
  const tone = scoreTone(Number(paragraph.ai_likelihood))
  const flaggedSentences = Array.isArray(paragraph.flagged_sentences) ? paragraph.flagged_sentences : []
  const flags = flaggedSentences.map((sentence) => ({ ...sentence, text: sentence.text || '' }))

  return (
    <article className={`paragraph-card ${checked ? 'paragraph-card-selected' : ''}`} id={`paragraph-${paragraph.index}`} style={{ animationDelay: `${Math.min(order * 35, 280)}ms` }}>
      <div className="flex items-start gap-3 p-4 sm:gap-4 sm:p-5">
        <input
          aria-label={`Select paragraph ${paragraph.index + 1} for rewriting`}
          checked={checked}
          className="mt-1 h-[18px] w-[18px] shrink-0 cursor-pointer accent-[var(--accent)] focus-visible:ring-2 focus-visible:ring-accent"
          onChange={() => onToggle(paragraph.index)}
          type="checkbox"
        />
        <div className="min-w-0 flex-1">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <span className="text-[10px] font-bold uppercase tracking-[0.14em] text-subtle">Paragraph {paragraph.index + 1}</span>
            {flaggedSentences.length > 0 && <Badge tone="warning">{flaggedSentences.length} sentence{flaggedSentences.length === 1 ? '' : 's'} flagged</Badge>}
          </div>
          <p className={`paragraph-copy ${expanded ? '' : 'paragraph-copy-collapsed'}`}>{renderHighlightedText(paragraph.text, flags)}</p>
          {paragraph.text.length > 190 && (
            <button className="mt-2 min-h-9 text-xs font-semibold text-accent hover:text-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent" onClick={() => setExpanded((value) => !value)} type="button">
              {expanded ? 'Show less' : 'Show more'}
            </button>
          )}
          <p className="mt-3 text-xs leading-5 text-muted"><span className="font-semibold text-copy/80">Signal note</span><span className="px-1.5 text-line-strong">/</span>{paragraph.reason}</p>
          {flaggedSentences.length > 0 && (
            <div className="mt-3 flex items-start gap-2 border-t border-line/70 pt-3 text-[11px] leading-5 text-subtle">
              <Info className="mt-0.5 shrink-0 text-warning" size={14} />
              <p>Highlighted text has a sentence-level signal. Hover or focus it to see the reason.</p>
            </div>
          )}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1.5">
          <Badge tone={tone.name}>{paragraph.ai_likelihood}%</Badge>
          <span className="hidden text-[10px] text-subtle sm:inline">{tone.label}</span>
        </div>
      </div>
    </article>
  )
}

const STYLE_OPTIONS = [
  { id: 'casual', label: 'Casual', icon: Sparkles },
  { id: 'formal', label: 'Formal', icon: FileText },
  { id: 'academic', label: 'Academic', icon: ScanText },
]

export function StyleSelector({ style, onChange, suggested = 'academic' }) {
  return (
    <fieldset className="min-w-0">
      <legend className="sr-only">Rewrite style</legend>
      <div aria-label="Rewrite voice" className="style-segments" role="group">
        {STYLE_OPTIONS.map(({ id, label, icon: Icon }) => (
          <button aria-pressed={style === id} className={`style-segment ${style === id ? 'style-segment-active' : ''}`} key={id} onClick={() => onChange(id)} type="button">
            <Icon aria-hidden="true" size={15} />
            <span>{label}</span>
            {suggested === id && <span className="hidden rounded-full bg-accent/10 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide text-accent md:inline">Suggested</span>}
          </button>
        ))}
      </div>
    </fieldset>
  )
}

export function SkippedPanel({ indices }) {
  const [open, setOpen] = useState(false)
  if (!indices.length) return null
  return (
    <Card className="mt-5 overflow-hidden border-warning/20 bg-warning/[0.045]">
      <button aria-expanded={open} className="flex min-h-12 w-full items-center gap-3 px-4 py-3 text-left" onClick={() => setOpen((value) => !value)} type="button">
        <Info className="shrink-0 text-warning" size={17} />
        <span className="min-w-0 flex-1 text-sm font-medium text-copy/85">{indices.length} paragraph{indices.length === 1 ? '' : 's'} left unchanged</span>
        {open ? <ChevronDown className="text-muted" size={16} /> : <ChevronRight className="text-muted" size={16} />}
      </button>
      {open && <div className="border-t border-warning/15 px-4 pb-4 pt-3 text-xs leading-5 text-muted">Headings and titles are preserved. A paragraph is also left untouched when citation placeholders do not return intact. Skipped paragraph indices: <span className="font-semibold text-warning">{indices.join(', ')}</span>.</div>}
    </Card>
  )
}

export function AnalysisSkeleton({ restoringSession = false }) {
  const statuses = ['Reading document...', 'Scoring paragraphs...', 'Detecting paper type...']
  const [statusIndex, setStatusIndex] = useState(0)

  useEffect(() => {
    const timer = window.setInterval(() => setStatusIndex((index) => (index + 1) % statuses.length), 1900)
    return () => window.clearInterval(timer)
  }, [])

  return (
    <Card aria-live="polite" className="p-5 sm:p-7" role="status">
      <div className="flex items-center gap-3 border-b border-line pb-4">
        <span className="spinner-orbit" />
        <div className="min-w-0"><p className="text-sm font-semibold text-copy">{restoringSession ? 'Restoring your session' : 'Scanning document'}</p><p aria-live="polite" className="analysis-status mt-1 text-xs text-muted">{restoringSession ? 'Checking saved session...' : statuses[statusIndex]}</p></div>
      </div>
      <div className="mt-5 space-y-3">
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-16 w-4/5" />
      </div>
      <div className="mt-5 h-1 overflow-hidden rounded-full bg-white/[0.07]"><span className="progress-shimmer block h-full w-1/3 rounded-full bg-accent" /></div>
    </Card>
  )
}

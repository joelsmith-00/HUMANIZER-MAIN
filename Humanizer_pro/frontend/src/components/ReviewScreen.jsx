import { useState } from 'react'
import { ArrowLeft, ChevronDown, ChevronRight, Download, Eye, EyeOff, FileText, Info, SlidersHorizontal } from 'lucide-react'
import { Badge, Button, Card } from './UI'
import { ParagraphCard, ScoreGauge, scoreTone, StyleSelector } from './DocumentParts'
import PdfPagePreview from './PdfPagePreview'

const SCOPE_OPTIONS = [
  { id: 'flagged', label: 'Flagged only', description: 'Rewrite paragraphs scoring 40 or higher.' },
  { id: 'all', label: 'Whole document', description: 'Rewrite every eligible body paragraph.' },
  { id: 'selected', label: 'Selected paragraphs', description: 'Use the paragraphs you choose below.' },
]

const INTENSITY_OPTIONS = [
  { id: 'light', label: 'Light', description: 'One rewrite pass.' },
  { id: 'standard', label: 'Standard', description: 'Up to two passes.' },
  { id: 'thorough', label: 'Thorough', description: 'Up to three passes.' },
]

function renderPreviewText(text, paragraph, highlights) {
  if (!highlights) return text
  const flags = (paragraph.flagged_sentences || [])
    .map((flag) => ({ ...flag, start: text.indexOf(flag.text) }))
    .filter((flag) => flag.start >= 0)
    .sort((left, right) => left.start - right.start)
  if (!flags.length) return text
  const chunks = []
  let cursor = 0
  flags.forEach((flag, index) => {
    if (flag.start < cursor) return
    if (flag.start > cursor) chunks.push(text.slice(cursor, flag.start))
    chunks.push(<mark className="sentence-highlight" key={`${paragraph.index}-${index}`} title={flag.reason}>{text.slice(flag.start, flag.start + flag.text.length)}</mark>)
    cursor = flag.start + flag.text.length
  })
  if (cursor < text.length) chunks.push(text.slice(cursor))
  return chunks
}

function formatName(format) {
  return format === 'pdf' ? '.pdf' : format === 'txt' ? '.txt' : '.docx'
}

export default function ReviewScreen({
  file,
  analysis,
  paragraphs,
  selectedIndices,
  style,
  setStyle,
  scope,
  setScope,
  intensity,
  setIntensity,
  onToggleParagraph,
  onHumanize,
  onDownloadReport,
  onChangeDocument,
}) {
  const [highlights, setHighlights] = useState(true)
  const [showManual, setShowManual] = useState(false)
  const [selectedParagraph, setSelectedParagraph] = useState(null)
  const [categoryFilter, setCategoryFilter] = useState('all')
  const flaggedCount = paragraphs.filter((paragraph) => Number(paragraph.ai_likelihood) >= 40).length
  const tone = scoreTone(Number(analysis.document_ai_percent))
  const suggested = analysis.document_type === 'business_report' ? 'formal' : 'academic'
  const selectedReady = scope !== 'selected' || selectedIndices.size > 0
  const visibleParagraphs = categoryFilter === 'all' ? paragraphs : paragraphs.filter((paragraph) => paragraph.category === categoryFilter)
  const breakdown = analysis.breakdown || {}

  return (
    <section className="fade-slide mx-auto w-full max-w-6xl pb-36">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <Button className="mb-4 !min-h-9 !px-2 text-xs" onClick={onChangeDocument} variant="ghost"><ArrowLeft size={14} /> Change document</Button>
          <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.16em] text-accent">Step 2 · Report &amp; preview</p>
          <h1 className="max-w-full truncate font-display text-2xl font-semibold tracking-tight text-copy sm:text-3xl">{file?.name}</h1>
          <p className="mt-1.5 text-xs text-muted">Nothing has been changed. Review the signals, then decide what to humanize.</p>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
        <div className="space-y-4">
          <Card className="p-4 sm:p-5">
            <div className="grid grid-cols-3 gap-2">
              {['ai', 'mixed', 'human'].map((category) => <div className="rounded-control border border-line bg-white/[0.025] p-3" key={category}><p className="text-[10px] font-bold uppercase tracking-[0.12em] text-subtle">{category}</p><p className="mt-1 font-display text-xl font-semibold text-copy">{breakdown[category]?.percentage || 0}%</p><p className="mt-1 text-[10px] text-muted">{breakdown[category]?.word_count || 0} words</p></div>)}
            </div>
            <div className="mt-4 flex h-3 overflow-hidden rounded-full bg-white/[0.06]"><span className="bg-danger" style={{ width: `${breakdown.ai?.percentage || 0}%` }} /><span className="bg-warning" style={{ width: `${breakdown.mixed?.percentage || 0}%` }} /><span className="bg-success" style={{ width: `${breakdown.human?.percentage || 0}%` }} /></div>
            {analysis.analysis_quality === 'degraded' && <p className="mt-3 rounded-control border border-warning/25 bg-warning/[0.08] p-2 text-[11px] leading-5 text-warning">Analysis is degraded: {analysis.degraded_reason || 'some chunks used heuristic-only scoring.'}</p>}
            <div className="mt-4 flex flex-wrap gap-2">{['all', 'ai', 'mixed', 'human'].map((category) => <Button className="!min-h-8 !px-3 text-xs" key={category} onClick={() => setCategoryFilter(category)} variant={categoryFilter === category ? 'primary' : 'ghost'}>{category === 'all' ? 'All' : category[0].toUpperCase() + category.slice(1)}</Button>)}</div>
            <Button className="mt-3 !min-h-9 text-xs" onClick={() => onDownloadReport('pdf')} variant="secondary"><Download size={14} /> Download report</Button>
            <div className="mt-2 flex gap-2"><button className="text-[11px] text-muted underline" onClick={() => onDownloadReport('csv')} type="button">CSV</button><button className="text-[11px] text-muted underline" onClick={() => onDownloadReport('json')} type="button">JSON</button></div>
          </Card>
          <Card elevated className="p-5 sm:p-7">
            <div className="flex items-center gap-5">
              <ScoreGauge score={analysis.document_ai_percent} />
              <div className="min-w-0">
                <p className="text-[10px] font-bold uppercase tracking-[0.13em] text-subtle">Document signal</p>
                <p className={`mt-1 font-display text-xl font-semibold ${tone.name === 'danger' ? 'text-danger' : tone.name === 'warning' ? 'text-warning' : 'text-success'}`}>{analysis.document_ai_percent}% of this document reads as AI-written</p>
                <p className="mt-2 text-xs leading-5 text-muted">{analysis.word_count || 0} words <span className="px-1 text-line-strong">/</span> {analysis.flagged_paragraph_count || flaggedCount} flagged paragraphs</p>
              </div>
            </div>
            <p className="mt-5 border-t border-line pt-4 text-[11px] leading-5 text-subtle">Approximate style-based estimate, not certified AI detection.</p>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between gap-3">
              <div><p className="text-[10px] font-bold uppercase tracking-[0.13em] text-subtle">Humanize settings</p><p className="mt-1 text-xs text-muted">Choose what happens after you confirm.</p></div>
              <SlidersHorizontal className="text-accent" size={18} />
            </div>
            <fieldset className="mt-5">
              <legend className="mb-2 text-xs font-semibold text-copy">Scope</legend>
              <div className="grid gap-2">
                {SCOPE_OPTIONS.map((option) => (
                  <label className={`flex cursor-pointer items-start gap-3 rounded-control border p-3 transition ${scope === option.id ? 'border-accent/50 bg-accent/[0.08]' : 'border-line bg-white/[0.02] hover:bg-white/[0.05]'}`} key={option.id}>
                    <input checked={scope === option.id} className="mt-1 accent-[var(--accent)]" name="scope" onChange={() => setScope(option.id)} type="radio" />
                    <span><span className="block text-sm font-semibold text-copy">{option.label}</span><span className="mt-0.5 block text-[11px] text-muted">{option.description}</span></span>
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="mt-5">
              <p className="mb-2 text-xs font-semibold text-copy">Tone</p>
              <StyleSelector onChange={setStyle} style={style} suggested={suggested} />
            </div>
            <fieldset className="mt-5">
              <legend className="mb-2 text-xs font-semibold text-copy">Intensity</legend>
              <div className="grid grid-cols-3 gap-2">
                {INTENSITY_OPTIONS.map((option) => <label className={`cursor-pointer rounded-control border p-2.5 text-center transition ${intensity === option.id ? 'border-accent/50 bg-accent/[0.08]' : 'border-line bg-white/[0.02]'}`} key={option.id}><input checked={intensity === option.id} className="sr-only" name="intensity" onChange={() => setIntensity(option.id)} type="radio" /><span className="block text-xs font-semibold text-copy">{option.label}</span><span className="mt-1 block text-[10px] text-muted">{option.description}</span></label>)}
              </div>
            </fieldset>
          </Card>
        </div>

        <Card className="min-w-0 p-4 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div><p className="text-[10px] font-bold uppercase tracking-[0.13em] text-subtle">Document preview</p><p className="mt-1 text-xs text-muted">Click a paragraph to inspect its score and reason.</p></div>
            <Button className="!min-h-9 !px-3 text-xs" onClick={() => setHighlights((value) => !value)} variant="ghost">{highlights ? <EyeOff size={14} /> : <Eye size={14} />} {highlights ? 'Hide highlights' : 'Show highlights'}</Button>
          </div>
          <div className="document-preview mt-4 space-y-4">
            {file?.name?.toLowerCase().endsWith('.pdf') ? (
              <PdfPagePreview
                analysis={{ ...analysis, paragraphs: visibleParagraphs.filter((paragraph) => paragraph.category !== 'human') }}
                file={file}
                onBlockClick={(paragraph) => setSelectedParagraph(selectedParagraph === paragraph.index ? null : paragraph.index)}
                showHighlights={highlights}
                title="PDF page preview"
              />
            ) : visibleParagraphs.map((paragraph) => {
              const isHeading = paragraph.is_heading || /heading|title/i.test(paragraph.style || '')
              const isOpen = selectedParagraph === paragraph.index
              return (
                <button className={`document-preview-paragraph ${isOpen ? 'document-preview-paragraph-active' : ''} ${isHeading ? 'document-preview-heading' : ''}`} key={paragraph.index} onClick={() => setSelectedParagraph(isOpen ? null : paragraph.index)} type="button">
                  <span className="mb-2 block text-[9px] font-bold uppercase tracking-[0.14em] text-subtle">Paragraph {paragraph.index + 1}</span>
                  <span className="block text-left">{renderPreviewText(paragraph.text, paragraph, highlights)}</span>
                  {isOpen && <span className="mt-3 block border-t border-line pt-3 text-left text-[11px] leading-5 text-muted"><strong className="text-copy">{paragraph.ai_likelihood}% signal</strong><span className="px-1.5 text-line-strong">/</span>{paragraph.reason}</span>}
                </button>
              )
            })}
          </div>
          <p className="mt-4 flex items-start gap-2 text-[11px] leading-5 text-subtle"><Info className="mt-0.5 shrink-0 text-accent" size={14} /> {file?.name?.toLowerCase().endsWith('.pdf') ? 'Click a highlighted block to inspect its score and reason.' : 'This preview is text-based and may not match the original layout exactly.'}</p>
          {file?.name?.toLowerCase().endsWith('.pdf') && selectedParagraph !== null && (() => {
            const paragraph = paragraphs.find((item) => item.index === selectedParagraph)
            return paragraph ? <div className="mt-3 rounded-control border border-accent/25 bg-accent/[0.06] p-3 text-xs text-muted"><strong className="text-copy">{paragraph.ai_likelihood}% signal</strong><span className="px-1.5 text-line-strong">/</span>{paragraph.reason}</div> : null
          })()}
        </Card>
      </div>

      <Card className="mt-4 overflow-hidden">
        <button aria-expanded={showManual} className="flex min-h-12 w-full items-center gap-3 px-4 py-3 text-left sm:px-5" onClick={() => setShowManual((value) => !value)} type="button">
          <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-copy">Choose paragraphs manually</span><span className="mt-0.5 block text-xs text-muted">{selectedIndices.size} selected · optional when using Selected paragraphs</span></span>
          {showManual ? <ChevronDown className="text-muted" size={17} /> : <ChevronRight className="text-muted" size={17} />}
        </button>
        {showManual && <div className="space-y-3 border-t border-line p-4 sm:p-5">{paragraphs.map((paragraph) => <ParagraphCard checked={selectedIndices.has(paragraph.index)} key={paragraph.index} onToggle={onToggleParagraph} paragraph={paragraph} />)}</div>}
      </Card>

      <div className="review-action-dock fixed inset-x-0 bottom-0 z-40 px-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-2 sm:px-6">
        <div className="glass-panel mx-auto flex max-w-6xl flex-col gap-2 rounded-panel border border-line-strong p-3 shadow-dock backdrop-blur-2xl sm:flex-row sm:items-center sm:justify-between sm:px-4">
          <p className="text-center text-[11px] text-muted sm:text-left">You&apos;ll get a <span className="font-semibold text-copy">{formatName(file?.name?.split('.').pop()?.toLowerCase())}</span> back</p>
          <Button className="w-full shrink-0 sm:w-auto" disabled={!selectedReady} onClick={onHumanize} variant="primary">Start humanizing <ChevronRight size={16} /></Button>
        </div>
      </div>
    </section>
  )
}

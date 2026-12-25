import { useEffect, useState } from 'react'
import { Check, Download, RotateCcw, Sparkles } from 'lucide-react'
import { Button, Card, Skeleton } from './UI'
import { ScoreGauge, SkippedPanel } from './DocumentParts'
import { PdfComparison } from './PdfPagePreview'

const PROGRESS_MESSAGES = ['Rewriting paragraphs...', 'Re-checking results...', 'Preparing your file...']

function formatLabel(name) {
  const extension = name?.split('.').pop()?.toLowerCase()
  return extension === 'pdf' || extension === 'txt' ? `.${extension}` : '.docx'
}

function ProgressView({ jobProgress }) {
  const [messageIndex, setMessageIndex] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(() => setMessageIndex((index) => (index + 1) % PROGRESS_MESSAGES.length), 1500)
    return () => window.clearInterval(timer)
  }, [])
  return (
    <Card aria-live="polite" className="p-5 sm:p-8" role="status">
      <div className="flex items-center gap-3 border-b border-line pb-4"><span className="spinner-orbit" /><div><p className="text-sm font-semibold text-copy">Humanizing your document</p><p className="mt-1 text-xs text-muted">{PROGRESS_MESSAGES[messageIndex]}</p></div></div>
      <div className="mt-6 space-y-3"><Skeleton className="h-16 w-full" /><Skeleton className="h-16 w-full" /><Skeleton className="h-16 w-3/4" /></div>
      <p className="mt-5 text-xs text-muted">{jobProgress.done} of {jobProgress.total || '...'} paragraphs rewritten</p>
      <div className="mt-2 h-1 overflow-hidden rounded-full bg-white/[0.07]"><span className="block h-full rounded-full bg-accent transition-all" style={{ width: `${jobProgress.total ? Math.min(100, (jobProgress.done / jobProgress.total) * 100) : 12}%` }} /></div>
    </Card>
  )
}

function Comparison({ before, after }) {
  const afterByIndex = new Map((after?.paragraphs || []).map((paragraph) => [paragraph.index, paragraph]))
  const changed = (before?.paragraphs || []).filter((paragraph) => afterByIndex.get(paragraph.index)?.text !== paragraph.text)
  if (!changed.length) return <p className="mt-5 text-sm text-muted">No paragraph text differences were returned.</p>
  return (
    <div className="mt-5 space-y-3">
      {changed.map((paragraph) => (
        <div className="grid gap-3 md:grid-cols-2" key={paragraph.index}>
          <div className="rounded-control border border-line bg-white/[0.025] p-3"><p className="mb-2 text-[9px] font-bold uppercase tracking-[0.13em] text-subtle">Original · paragraph {paragraph.index + 1}</p><p className="text-xs leading-6 text-muted">{paragraph.text}</p></div>
          <div className="rounded-control border border-accent/20 bg-accent/[0.045] p-3"><p className="mb-2 text-[9px] font-bold uppercase tracking-[0.13em] text-accent">Humanized</p><p className="text-xs leading-6 text-copy/90">{afterByIndex.get(paragraph.index)?.text}</p></div>
        </div>
      ))}
    </div>
  )
}

export default function ResultScreen({ busy, beforeAnalysis, afterAnalysis, downloadName, resultBlob, originalFile, skippedIndices, skippedReasons = [], rewriteSummary, outputFallback, jobProgress = { done: 0, total: 0 }, onDownload, onDownloadReport, onRunAgain, onCheckSimilarity, onRetrySkipped, onStartOver }) {
  if (busy === 'humanizing') {
    return <section className="fade-slide mx-auto w-full max-w-4xl"><div className="mb-7"><p className="mb-2 text-[10px] font-bold uppercase tracking-[0.16em] text-accent">Step 3 · Progress</p><h1 className="font-display text-3xl font-semibold tracking-tight text-copy sm:text-4xl">Working carefully through your document.</h1><p className="mt-3 text-sm leading-6 text-muted">Nothing is downloaded until the result has been checked.</p></div><ProgressView jobProgress={jobProgress} /></section>
  }

  const afterScore = Number(afterAnalysis?.document_ai_percent) || 0
  const stillHigh = afterScore > 30
  const format = formatLabel(downloadName)
  const isPdfResult = /\.pdf$/i.test(downloadName || '') && /\.pdf$/i.test(originalFile?.name || '') && resultBlob
  const changedIds = new Set((beforeAnalysis?.paragraphs || []).filter((paragraph) => afterAnalysis?.paragraphs?.find((item) => item.index === paragraph.index)?.text !== paragraph.text).map((paragraph) => paragraph.index))
  return (
    <section className="fade-slide mx-auto w-full max-w-6xl">
      <div className="mb-7"><p className="mb-2 text-[10px] font-bold uppercase tracking-[0.16em] text-accent">Step 4 · Result</p><h1 className="font-display text-3xl font-semibold tracking-tight text-copy sm:text-4xl">{stillHigh ? 'The signal is still present.' : 'Your document is ready to review.'}</h1><p className="mt-3 max-w-2xl text-sm leading-6 text-muted">{stillHigh ? 'The score improved, but it remains above the lower-signal range. You can run another pass or download this honest result.' : 'Compare the changes below before downloading your humanized file.'}</p></div>
      <Card elevated className="p-5 sm:p-8">
        <div className="flex flex-col gap-6 sm:flex-row sm:items-center">
          <div className="flex items-center gap-4"><ScoreGauge score={beforeAnalysis?.document_ai_percent} /><span className="text-2xl text-subtle">→</span><ScoreGauge score={afterScore} /></div>
          <div className="min-w-0 flex-1"><p className="text-[10px] font-bold uppercase tracking-[0.14em] text-subtle">Before vs after</p><p className="mt-1 font-display text-2xl font-semibold text-copy">{beforeAnalysis?.document_ai_percent}% <span className="text-accent">→</span> {afterScore}%</p><p className="mt-1 text-xs text-muted">{afterAnalysis?.word_count || 0} words in the returned file</p></div>
          <div className="flex flex-wrap gap-2"><Button className="w-full sm:w-auto" disabled={!resultBlob} onClick={onDownload} variant="primary"><Download size={17} /> Download {format}</Button><Button disabled={!resultBlob} onClick={onCheckSimilarity} variant="secondary">Check revised paper for similarity</Button><Button className="w-full sm:w-auto" onClick={() => onDownloadReport('pdf')} variant="secondary"><Download size={15} /> Download comparison report</Button></div>
        </div>
        {outputFallback && <p className="mt-5 rounded-control border border-warning/25 bg-warning/[0.08] px-3 py-2 text-xs leading-5 text-warning">A Word file was returned instead: {outputFallback}</p>}
        {rewriteSummary && <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-control border border-line bg-white/[0.025] p-4"><div><p className="text-xs text-muted"><span className="font-semibold text-copy">{rewriteSummary.rewritten} paragraphs rewritten</span>, {rewriteSummary.skipped} left unchanged</p>{skippedReasons.length > 0 && <p className="mt-2 text-[11px] leading-5 text-warning">{Object.entries(skippedReasons.reduce((counts, item) => ({ ...counts, [item.reason]: (counts[item.reason] || 0) + 1 }), {})).map(([reason, count]) => `${count} ${reason.toLowerCase().replaceAll('_', ' ')}`).join(', ')}</p>}</div>{rewriteSummary.skipped > 0 && <Button onClick={onRetrySkipped} variant="secondary"><Sparkles size={15} /> Retry unchanged with Light</Button>}</div>}
        {stillHigh && <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-control border border-warning/20 bg-warning/[0.06] p-4"><p className="text-xs leading-5 text-warning">This is an approximate style estimate, not proof of AI authorship. Another pass may help, but cannot guarantee a lower score.</p><Button onClick={onRunAgain} variant="secondary"><Sparkles size={15} /> Run another pass</Button></div>}
        <SkippedPanel indices={skippedIndices || []} />
      </Card>
      <Card className="mt-4 p-5 sm:p-6"><div><p className="text-[10px] font-bold uppercase tracking-[0.13em] text-subtle">Changed paragraphs</p><p className="mt-1 text-xs text-muted">Original text on the left, returned text on the right.</p></div><Comparison after={afterAnalysis} before={beforeAnalysis} /></Card>
      {isPdfResult && <Card className="mt-4 p-4 sm:p-6"><div><p className="text-[10px] font-bold uppercase tracking-[0.13em] text-subtle">PDF page comparison</p><p className="mt-1 text-xs text-muted">Changed blocks are outlined on the humanized pages.</p></div><div className="mt-5"><PdfComparison changedIds={changedIds} originalAnalysis={beforeAnalysis} originalFile={originalFile} resultAnalysis={afterAnalysis} resultFile={new File([resultBlob], downloadName, { type: resultBlob.type })} /></div></Card>}
      <Button className="mt-5" onClick={onStartOver} variant="secondary"><RotateCcw size={15} /> Start over</Button>
    </section>
  )
}

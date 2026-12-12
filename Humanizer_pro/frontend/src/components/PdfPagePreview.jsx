import { useEffect, useRef, useState } from 'react'
import { AlertCircle, LoaderCircle } from 'lucide-react'
import { loadPdfjs } from '../lib/pdfjs'

function isPdf(file) {
  return file?.type === 'application/pdf' || /\.pdf$/i.test(file?.name || '')
}

function PageCanvas({ documentProxy, pageNumber, blocks, changedIds = new Set(), onBlockClick }) {
  const hostRef = useRef(null)
  const canvasRef = useRef(null)
  const [active, setActive] = useState(false)
  const [renderState, setRenderState] = useState('idle')

  useEffect(() => {
    const host = hostRef.current
    if (!host) return undefined
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setActive(true)
        observer.disconnect()
      }
    }, { rootMargin: '240px 0px' })
    observer.observe(host)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!active || !documentProxy || !canvasRef.current) return undefined
    let cancelled = false
    let renderTask
    setRenderState('loading')
    documentProxy.getPage(pageNumber).then((page) => {
      if (cancelled) return
      const canvas = canvasRef.current
      const context = canvas.getContext('2d', { alpha: false })
      const baseViewport = page.getViewport({ scale: 1 })
      const scale = Math.min(1.6, Math.max(0.75, 720 / baseViewport.width))
      const viewport = page.getViewport({ scale })
      canvas.width = Math.ceil(viewport.width)
      canvas.height = Math.ceil(viewport.height)
      renderTask = page.render({ canvasContext: context, viewport })
      return renderTask.promise
    }).then(() => {
      if (!cancelled) setRenderState('ready')
    }).catch(() => {
      if (!cancelled) setRenderState('error')
    })
    return () => {
      cancelled = true
      renderTask?.cancel()
    }
  }, [active, documentProxy, pageNumber])

  return (
    <div className="relative mx-auto w-full max-w-[720px] overflow-hidden rounded-sm bg-white shadow-glass" ref={hostRef}>
      <canvas className={`block h-auto w-full ${renderState === 'ready' ? '' : 'invisible'}`} ref={canvasRef} />
      {renderState === 'idle' && <div className="flex aspect-[0.707] items-center justify-center text-xs text-muted">Scroll to render page {pageNumber}</div>}
      {renderState === 'loading' && <div className="absolute inset-0 flex items-center justify-center bg-white/80 text-slate-600"><LoaderCircle className="animate-spin" size={18} /></div>}
      {renderState === 'error' && <div className="flex aspect-[0.707] items-center justify-center gap-2 p-4 text-xs text-danger"><AlertCircle size={16} /> Unable to render this page.</div>}
      {renderState === 'ready' && blocks.map((block) => {
        const changed = changedIds.has(Number(block.index))
        return (
          <button
            aria-label={`Paragraph ${Number(block.index) + 1}, score ${block.ai_likelihood ?? 'unavailable'}`}
            className={`absolute rounded-[2px] border text-left transition ${changed || block.category === 'ai' ? 'border-danger bg-danger/[0.12]' : 'border-warning/70 bg-warning/[0.16]'} hover:bg-accent/[0.25]`}
            key={block.index}
            onClick={() => onBlockClick?.(block)}
            style={{
              left: `${block.bbox[0] * 100}%`,
              top: `${block.bbox[1] * 100}%`,
              width: `${(block.bbox[2] - block.bbox[0]) * 100}%`,
              height: `${Math.max((block.bbox[3] - block.bbox[1]) * 100, 1.5)}%`,
            }}
            type="button"
          />
        )
      })}
    </div>
  )
}

export default function PdfPagePreview({ file, analysis, changedIds, onBlockClick, showHighlights = true, title = 'PDF preview' }) {
  const [documentProxy, setDocumentProxy] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!isPdf(file)) return undefined
    let cancelled = false
    let loadingTask
    setDocumentProxy(null)
    setError('')
    Promise.all([file.arrayBuffer(), loadPdfjs()]).then(([data, pdfjsLib]) => {
      if (cancelled) return
      loadingTask = pdfjsLib.getDocument({ data })
      return loadingTask.promise
    }).then((document) => {
      if (!cancelled) setDocumentProxy(document)
    }).catch(() => {
      if (!cancelled) setError('Unable to render this PDF preview.')
    })
    return () => {
      cancelled = true
      loadingTask?.destroy()
    }

  }, [file])

  if (!isPdf(file)) return null
  if (error) return <div className="rounded-control border border-danger/30 bg-danger/[0.08] p-4 text-xs text-danger">{error}</div>
  if (!documentProxy) return <div className="flex min-h-32 items-center justify-center gap-2 rounded-control border border-line bg-white/[0.02] text-xs text-muted"><LoaderCircle className="animate-spin" size={16} /> Loading {title}...</div>

  const pages = Array.from({ length: documentProxy.numPages }, (_, index) => index + 1)
  return (
    <div className="space-y-4" aria-label={title}>
      {pages.map((pageNumber) => (
        <PageCanvas
          blocks={showHighlights ? (analysis?.paragraphs || []).filter((paragraph) => Number(paragraph.page) === pageNumber && Array.isArray(paragraph.bbox)) : []}
          changedIds={changedIds}
          documentProxy={documentProxy}
          key={pageNumber}
          onBlockClick={onBlockClick}
          pageNumber={pageNumber}
        />
      ))}
    </div>
  )
}

export function PdfComparison({ originalFile, originalAnalysis, resultFile, resultAnalysis, changedIds }) {
  const [documents, setDocuments] = useState([null, null])
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    const tasks = [originalFile, resultFile].map((file) => file && Promise.all([file.arrayBuffer(), loadPdfjs()]).then(([data, pdfjsLib]) => pdfjsLib.getDocument({ data }).promise))
    Promise.all(tasks).then((loaded) => {
      if (!cancelled) setDocuments(loaded)
    }).catch(() => {
      if (!cancelled) setError('Unable to render the PDF comparison.')
    })
    return () => { cancelled = true }
  }, [originalFile, resultFile])

  if (error) return <div className="rounded-control border border-danger/30 bg-danger/[0.08] p-4 text-xs text-danger">{error}</div>
  if (!documents[0] || !documents[1]) return <div className="flex min-h-32 items-center justify-center gap-2 rounded-control border border-line bg-white/[0.02] text-xs text-muted"><LoaderCircle className="animate-spin" size={16} /> Loading PDF comparison...</div>
  const pageCount = Math.max(documents[0].numPages, documents[1].numPages)
  return (
    <div className="space-y-5">
      {Array.from({ length: pageCount }, (_, index) => {
        const pageNumber = index + 1
        return (
          <div className="grid gap-3 lg:grid-cols-2" key={pageNumber}>
            {[0, 1].map((side) => (
              <div className="min-w-0" key={side}>
                <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.13em] text-subtle">{side === 0 ? 'Original' : 'Humanized'} · page {pageNumber}</p>
                {documents[side].numPages >= pageNumber ? (
                  <PageCanvas
                    blocks={(side === 0 ? originalAnalysis : resultAnalysis)?.paragraphs?.filter((paragraph) => Number(paragraph.page) === pageNumber && Array.isArray(paragraph.bbox)) || []}
                    changedIds={side === 1 ? changedIds : new Set()}
                    documentProxy={documents[side]}
                    onBlockClick={() => {}}
                    pageNumber={pageNumber}
                  />
                ) : <div className="rounded-control border border-line p-6 text-xs text-muted">No page {pageNumber}</div>}
              </div>
            ))}
          </div>
        )
      })}
    </div>
  )
}

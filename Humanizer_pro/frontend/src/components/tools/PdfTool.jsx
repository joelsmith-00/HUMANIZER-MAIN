import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowDown, ArrowDownUp, ArrowLeft, ArrowRight, ArrowUp, Combine, Download, FileOutput, FilePlus, Hash, Images, LoaderCircle, Minimize2, RotateCw, Scissors, Stamp, Timer, Trash2, X } from 'lucide-react'
import FilePicker from '../FilePicker'
import { Button } from '../UI'
import { Segmented } from './common'
import { filenameFrom, readError, triggerDownload } from '../../lib/download'
import { loadPdfjs } from '../../lib/pdfjs'
import { minutesText, useToolUsage } from '../../lib/usage'

const OPERATIONS = [
  { id: 'merge', label: 'Merge PDFs', icon: Combine, body: 'Join several PDFs into one, in the order you choose.', input: 'pdfs' },
  { id: 'remove', label: 'Remove pages', icon: Trash2, body: 'Click the pages to delete.', input: 'pdf', pick: true },
  { id: 'extract', label: 'Extract pages', icon: FileOutput, body: 'Make a new PDF from the pages you pick.', input: 'pdf', pick: true },
  { id: 'split', label: 'Split PDF', icon: Scissors, body: 'Cut a PDF into parts, downloaded as a .zip.', input: 'pdf' },
  { id: 'insert', label: 'Add pages', icon: FilePlus, body: 'Insert another PDF or blank pages anywhere.', input: 'pdf' },
  { id: 'rotate', label: 'Rotate pages', icon: RotateCw, body: 'Turn the pages you pick by 90°, 180° or 270°.', input: 'pdf', pick: true },
  { id: 'reorder', label: 'Reorder pages', icon: ArrowDownUp, body: 'Drag the pages into a new order.', input: 'pdf' },
  { id: 'images', label: 'Images to PDF', icon: Images, body: 'Turn JPG or PNG images into one PDF.', input: 'images' },
  { id: 'page-numbers', label: 'Page numbers', icon: Hash, body: 'Add page numbers in the position you choose.', input: 'pdf' },
  { id: 'watermark', label: 'Watermark', icon: Stamp, body: 'Stamp text such as DRAFT across every page.', input: 'pdf' },
  { id: 'compress', label: 'Compress PDF', icon: Minimize2, body: 'Make the file smaller for email or upload portals.', input: 'pdf' },
]

const POSITIONS = [
  ['top-left', 'Top left'], ['top-center', 'Top centre'], ['top-right', 'Top right'],
  ['bottom-left', 'Bottom left'], ['bottom-center', 'Bottom centre'], ['bottom-right', 'Bottom right'],
]

const MAX_THUMBNAILS = 300

function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return ''
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

/** {1,2,3,5} -> "1-3, 5" */
function toRanges(numbers) {
  const sorted = [...numbers].sort((a, b) => a - b)
  const parts = []
  for (let index = 0; index < sorted.length; index += 1) {
    const start = sorted[index]
    let end = start
    while (sorted[index + 1] === end + 1) { end += 1; index += 1 }
    parts.push(start === end ? `${start}` : `${start}-${end}`)
  }
  return parts.join(', ')
}

/** "1-3, 5" -> Set{1,2,3,5}; ignores anything it can't read (the server checks it properly). */
function fromRanges(text, pageCount) {
  const result = new Set()
  for (const raw of text.split(',')) {
    const part = raw.trim()
    const match = part.match(/^(\d+)?\s*-\s*(\d+)?$/)
    if (match && (match[1] || match[2])) {
      const start = Number(match[1] || 1)
      const end = Number(match[2] || pageCount)
      for (let page = Math.min(start, end); page <= Math.max(start, end) && page <= pageCount; page += 1) if (page >= 1) result.add(page)
    } else if (/^\d+$/.test(part)) {
      const page = Number(part)
      if (page >= 1 && page <= pageCount) result.add(page)
    }
  }
  return result
}

function usePdfDocument(file) {
  const [state, setState] = useState({ doc: null, pages: 0, error: '', loading: false })
  useEffect(() => {
    if (!file) { setState({ doc: null, pages: 0, error: '', loading: false }); return undefined }
    let cancelled = false
    let loaded = null
    setState({ doc: null, pages: 0, error: '', loading: true })
    Promise.all([file.arrayBuffer(), loadPdfjs()])
      .then(([data, pdfjsLib]) => pdfjsLib.getDocument({ data }).promise)
      .then((doc) => {
        loaded = doc
        if (cancelled) { doc.destroy(); return }
        setState({ doc, pages: doc.numPages, error: '', loading: false })
      })
      .catch((error) => {
        if (cancelled) return
        const locked = /password/i.test(error?.message || '') || error?.name === 'PasswordException'
        setState({ doc: null, pages: 0, error: locked ? 'This PDF is password protected. Remove the password first.' : 'This file could not be opened as a PDF.', loading: false })
      })
    return () => { cancelled = true; if (loaded) loaded.destroy() }
  }, [file])
  return state
}

function Thumb({ doc, pageNumber, rotation = 0 }) {
  const hostRef = useRef(null)
  const canvasRef = useRef(null)
  const [visible, setVisible] = useState(false)
  const [ready, setReady] = useState(false)

  useEffect(() => {
    const host = hostRef.current
    if (!host) return undefined
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) { setVisible(true); observer.disconnect() }
    }, { rootMargin: '200px' })
    observer.observe(host)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!visible || !doc) return undefined
    let cancelled = false
    let task
    doc.getPage(pageNumber).then((page) => {
      if (cancelled || !canvasRef.current) return undefined
      const base = page.getViewport({ scale: 1 })
      const viewport = page.getViewport({ scale: 220 / Math.max(base.width, base.height) })
      const canvas = canvasRef.current
      canvas.width = Math.ceil(viewport.width)
      canvas.height = Math.ceil(viewport.height)
      task = page.render({ canvasContext: canvas.getContext('2d', { alpha: false }), viewport })
      return task.promise
    }).then(() => { if (!cancelled) setReady(true) }).catch(() => {})
    return () => { cancelled = true; task?.cancel?.() }
  }, [visible, doc, pageNumber])

  return (
    <span className="pdf-thumb-frame" ref={hostRef}>
      {!ready && <LoaderCircle className="absolute animate-spin text-subtle" size={16} />}
      <canvas className="pdf-thumb-canvas" ref={canvasRef} style={{ transform: `rotate(${rotation}deg)`, opacity: ready ? 1 : 0 }} />
    </span>
  )
}

function PageGrid({ doc, pages, mode, variant, selected, onToggle, order, onMove, rotateBy = 0 }) {
  const [dragging, setDragging] = useState(null)
  const shown = mode === 'reorder' ? order : Array.from({ length: Math.min(pages, MAX_THUMBNAILS) }, (_, index) => index + 1)

  return (
    <div>
      <ol className="pdf-grid">
        {shown.map((pageNumber, position) => {
          const isSelected = selected?.has(pageNumber)
          const common = { className: `pdf-thumb ${isSelected ? `pdf-thumb-selected pdf-thumb-${variant}` : ''} ${dragging === position ? 'pdf-thumb-dragging' : ''}` }
          if (mode === 'reorder') {
            return (
              <li {...common} key={pageNumber} draggable onDragEnd={() => setDragging(null)} onDragOver={(event) => event.preventDefault()} onDragStart={() => setDragging(position)} onDrop={() => { if (dragging !== null) onMove(dragging, position); setDragging(null) }}>
                <Thumb doc={doc} pageNumber={pageNumber} />
                <span className="pdf-thumb-label">Page {pageNumber}</span>
                <span className="pdf-thumb-arrows">
                  <button aria-label={`Move page ${pageNumber} earlier`} disabled={position === 0} onClick={() => onMove(position, position - 1)} type="button"><ArrowLeft size={12} /></button>
                  <button aria-label={`Move page ${pageNumber} later`} disabled={position === shown.length - 1} onClick={() => onMove(position, position + 1)} type="button"><ArrowRight size={12} /></button>
                </span>
              </li>
            )
          }
          return (
            <li {...common} key={pageNumber}>
              <button aria-pressed={mode === 'pick' ? Boolean(isSelected) : undefined} className="pdf-thumb-button" disabled={mode !== 'pick'} onClick={() => onToggle?.(pageNumber)} type="button">
                <Thumb doc={doc} pageNumber={pageNumber} rotation={isSelected ? rotateBy : 0} />
                <span className="pdf-thumb-label">{pageNumber}</span>
                {isSelected && <span className="pdf-thumb-mark">{variant === 'remove' ? <Trash2 size={12} /> : variant === 'rotate' ? <RotateCw size={12} /> : '✓'}</span>}
              </button>
            </li>
          )
        })}
      </ol>
      {pages > MAX_THUMBNAILS && mode !== 'reorder' && <p className="mt-2 text-xs text-subtle">Showing the first {MAX_THUMBNAILS} of {pages} pages. Type page numbers in the box for the rest.</p>}
    </div>
  )
}

function OrderedFileList({ files, onChange, kind }) {
  function move(from, to) {
    const next = [...files]
    const [item] = next.splice(from, 1)
    next.splice(to, 0, item)
    onChange(next)
  }
  if (!files.length) return null
  return (
    <ol className="mt-3 space-y-2">
      {files.map((file, index) => (
        <li className="flex items-center gap-3 rounded-control border border-line bg-background/40 px-3 py-2 text-sm" key={`${file.name}-${index}`}>
          <span className="font-mono text-xs text-subtle">{index + 1}</span>
          <span className="min-w-0 flex-1 truncate text-copy">{file.name}</span>
          <span className="text-xs text-subtle">{formatBytes(file.size)}</span>
          <button aria-label={`Move ${file.name} up`} className="icon-control" disabled={index === 0} onClick={() => move(index, index - 1)} type="button"><ArrowUp size={14} /></button>
          <button aria-label={`Move ${file.name} down`} className="icon-control" disabled={index === files.length - 1} onClick={() => move(index, index + 1)} type="button"><ArrowDown size={14} /></button>
          <button aria-label={`Remove ${file.name}`} className="icon-control" onClick={() => onChange(files.filter((_, position) => position !== index))} type="button"><X size={14} /></button>
        </li>
      ))}
      <li className="text-xs text-subtle">{kind === 'images' ? 'Each image becomes one page, in this order.' : 'The PDFs are joined in this order.'}</li>
    </ol>
  )
}

function Field({ label, children, hint }) {
  return <label className="block"><span className="mb-1.5 block text-sm font-semibold text-copy">{label}</span>{children}{hint && <span className="mt-1 block text-xs text-subtle">{hint}</span>}</label>
}

const INPUT = 'field-shell w-full !min-h-10 text-sm text-copy outline-none'

export default function PdfTool({ apiFetch, onError, onSuccess }) {
  const usage = useToolUsage()
  const [operation, setOperation] = useState('merge')
  const [pdf, setPdf] = useState(null)
  const [pdfs, setPdfs] = useState([])
  const [images, setImages] = useState([])
  const [selected, setSelected] = useState(new Set())
  const [pagesText, setPagesText] = useState('')
  const [order, setOrder] = useState([])
  const [angle, setAngle] = useState('90')
  const [splitMode, setSplitMode] = useState('every')
  const [splitValue, setSplitValue] = useState('1')
  const [insertMode, setInsertMode] = useState('pdf')
  const [insertFile, setInsertFile] = useState(null)
  const [afterPage, setAfterPage] = useState(0)
  const [blankPages, setBlankPages] = useState(1)
  const [pageSize, setPageSize] = useState('a4')
  const [position, setPosition] = useState('bottom-center')
  const [startNumber, setStartNumber] = useState(1)
  const [skipFirst, setSkipFirst] = useState(false)
  const [numberFormat, setNumberFormat] = useState('{n}')
  const [watermarkText, setWatermarkText] = useState('DRAFT')
  const [opacity, setOpacity] = useState(0.15)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)

  const op = OPERATIONS.find((item) => item.id === operation)
  const { doc, pages, error: pdfError, loading } = usePdfDocument(op.input === 'pdf' ? pdf : null)
  const quota = usage?.tools?.[`pdf-${operation}`]
  const limited = usage && !usage.unlimited && quota && quota.remaining === 0

  useEffect(() => {
    setSelected(new Set())
    setPagesText('')
    setOrder(Array.from({ length: pages }, (_, index) => index + 1))
    setAfterPage(pages)
  }, [pages, pdf])

  useEffect(() => { setResult(null) }, [operation, pdf, pdfs, images])

  function choose(id) {
    setOperation(id)
    setSelected(new Set())
    setPagesText('')
  }

  function toggle(pageNumber) {
    const next = new Set(selected)
    if (next.has(pageNumber)) next.delete(pageNumber)
    else next.add(pageNumber)
    setSelected(next)
    setPagesText(toRanges(next))
  }

  function moveInOrder(from, to) {
    if (to < 0 || to >= order.length) return
    const next = [...order]
    const [item] = next.splice(from, 1)
    next.splice(to, 0, item)
    setOrder(next)
  }

  const ready = useMemo(() => {
    if (op.input === 'pdfs') return pdfs.length >= 2
    if (op.input === 'images') return images.length >= 1
    if (!pdf || pdfError || loading) return false
    if (op.pick) return pagesText.trim().length > 0
    if (operation === 'insert') return insertMode === 'pdf' ? Boolean(insertFile) : blankPages > 0
    if (operation === 'watermark') return watermarkText.trim().length > 0
    if (operation === 'split') return splitValue.trim().length > 0
    return true
  }, [op, pdfs, images, pdf, pdfError, loading, pagesText, operation, insertMode, insertFile, blankPages, watermarkText, splitValue])

  async function run() {
    const form = new FormData()
    if (op.input === 'pdfs') pdfs.forEach((file) => form.append('files', file))
    else if (op.input === 'images') images.forEach((file) => form.append('files', file))
    else form.append('files', pdf)
    if (op.pick) form.append('pages', pagesText)
    if (operation === 'rotate') form.append('angle', angle)
    if (operation === 'reorder') form.append('order', order.join(','))
    if (operation === 'split') { form.append('split_mode', splitMode); form.append('split_value', splitValue) }
    if (operation === 'insert') {
      form.append('after_page', String(afterPage))
      if (insertMode === 'pdf' && insertFile) form.append('insert_file', insertFile)
      else form.append('blank_pages', String(blankPages))
    }
    if (operation === 'images') form.append('page_size', pageSize)
    if (operation === 'page-numbers') {
      form.append('position', position)
      form.append('start_number', String(startNumber))
      form.append('skip_first', String(skipFirst))
      form.append('number_format', numberFormat)
    }
    if (operation === 'watermark') { form.append('watermark_text', watermarkText); form.append('opacity', String(opacity)) }

    setBusy(true)
    setResult(null)
    try {
      const response = await apiFetch(`/api/pdf/${operation}`, { method: 'POST', body: form })
      if (!response.ok) throw new Error(await readError(response, `Unable to ${op.label.toLowerCase()}`))
      const blob = await response.blob()
      const name = filenameFrom(response, `result.${operation === 'split' ? 'zip' : 'pdf'}`)
      triggerDownload(blob, name)
      const before = op.input === 'pdfs' ? pdfs.reduce((sum, file) => sum + file.size, 0) : op.input === 'images' ? images.reduce((sum, file) => sum + file.size, 0) : pdf.size
      setResult({ name, size: blob.size, before, pages: Number(response.headers.get('X-Page-Count') || 0) })
      onSuccess?.(`${op.label}: done. ${name} downloaded.`)
    } catch (error) {
      onError?.(error.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <div className="mb-5">
        <h2 className="font-display text-xl font-semibold text-copy">PDF Tools</h2>
        <p className="mt-1.5 max-w-3xl text-sm leading-6 text-muted">Merge, split, add, remove, rotate and reorder pages, and more. Files are processed and sent straight back; nothing is saved.</p>
      </div>

      <div className="pdf-ops" role="tablist" aria-label="PDF operation">
        {OPERATIONS.map((item) => {
          const Icon = item.icon
          const left = usage?.tools?.[`pdf-${item.id}`]
          return (
            <button aria-selected={operation === item.id} className={`pdf-op ${operation === item.id ? 'pdf-op-active' : ''}`} key={item.id} onClick={() => choose(item.id)} role="tab" type="button">
              <span className="pdf-op-icon"><Icon size={17} /></span>
              <span className="min-w-0 text-left"><span className="block text-sm font-semibold text-copy">{item.label}</span><span className="mt-0.5 block text-xs leading-5 text-muted">{item.body}</span></span>
              {usage && !usage.unlimited && left && <span className={`pdf-op-left ${left.remaining === 0 ? 'text-danger' : 'text-subtle'}`}>{left.remaining}/{usage.limit}</span>}
            </button>
          )
        })}
      </div>

      <div className="mt-6 space-y-5 rounded-panel border border-line bg-background/30 p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="flex items-center gap-2 font-display text-lg font-semibold text-copy">{(() => { const Icon = op.icon; return <Icon className="text-accent" size={18} /> })()}{op.label}</h3>
          {usage && !usage.unlimited && quota && (
            <span className={`usage-chip ${quota.remaining === 0 ? 'usage-chip-empty' : quota.remaining === 1 ? 'usage-chip-low' : 'usage-chip-ok'}`}><Timer size={13} />{quota.remaining === 0 ? `Limit reached · try again in ${minutesText(quota.reset_in)}` : `${quota.remaining} of ${usage.limit} uses left this hour`}</span>
          )}
        </div>

        {op.input === 'pdfs' && <><FilePicker accept={['.pdf']} files={pdfs} hint="Add 2 to 20 PDFs" label="PDFs to merge" max={20} multiple onChange={setPdfs} onError={onError} /><OrderedFileList files={pdfs} kind="pdfs" onChange={setPdfs} /></>}
        {op.input === 'images' && <><FilePicker accept={['.jpg', '.jpeg', '.png']} files={images} hint="Add JPG or PNG images" label="Images" max={60} multiple onChange={setImages} onError={onError} /><OrderedFileList files={images} kind="images" onChange={setImages} /></>}
        {op.input === 'pdf' && <FilePicker accept={['.pdf']} files={pdf} hint="Drop a PDF here" label="Your PDF" onChange={setPdf} onError={onError} />}

        {op.input === 'pdf' && pdf && (
          <div>
            {loading && <p className="flex items-center gap-2 text-sm text-muted"><LoaderCircle className="animate-spin" size={15} /> Reading pages…</p>}
            {pdfError && <p className="text-sm text-danger">{pdfError}</p>}
            {doc && <p className="mb-3 text-xs text-subtle">{pages} page{pages === 1 ? '' : 's'} · {formatBytes(pdf.size)}{op.pick ? ' · click pages to select them' : ''}{operation === 'reorder' ? ' · drag pages, or use the arrows' : ''}</p>}
            {doc && (op.pick || operation === 'reorder') && (
              <PageGrid doc={doc} mode={operation === 'reorder' ? 'reorder' : 'pick'} onMove={moveInOrder} onToggle={toggle} order={order} pages={pages} rotateBy={operation === 'rotate' ? Number(angle) : 0} selected={selected} variant={operation} />
            )}
          </div>
        )}

        {op.pick && pdf && doc && (
          <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
            <Field hint="For example 1, 3-5, 8- (8 to the end)" label={operation === 'remove' ? 'Pages to remove' : operation === 'extract' ? 'Pages to keep' : 'Pages to rotate'}>
              <input className={INPUT} onBlur={() => setSelected(fromRanges(pagesText, pages))} onChange={(event) => setPagesText(event.target.value)} placeholder="1, 3-5" value={pagesText} />
            </Field>
            <div className="flex gap-2">
              <Button className="!min-h-10" onClick={() => { const all = new Set(Array.from({ length: pages }, (_, index) => index + 1)); setSelected(all); setPagesText(toRanges(all)) }}>Select all</Button>
              <Button className="!min-h-10" onClick={() => { setSelected(new Set()); setPagesText('') }} variant="ghost">Clear</Button>
            </div>
          </div>
        )}

        {operation === 'rotate' && <Segmented label="Rotate by" onChange={setAngle} options={[{ id: '90', label: '90° right' }, { id: '180', label: '180°' }, { id: '270', label: '90° left' }]} value={angle} />}

        {operation === 'split' && pdf && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Segmented label="Split by" onChange={(value) => { setSplitMode(value); setSplitValue(value === 'every' ? '1' : '') }} options={[{ id: 'every', label: 'Every N pages' }, { id: 'ranges', label: 'Custom ranges' }]} value={splitMode} />
            <Field hint={splitMode === 'every' ? `${pages ? Math.ceil(pages / Math.max(1, Number(splitValue) || 1)) : '–'} files` : 'For example 1-3, 4-6, 7-'} label={splitMode === 'every' ? 'Pages per file' : 'Ranges'}>
              <input className={INPUT} inputMode={splitMode === 'every' ? 'numeric' : 'text'} onChange={(event) => setSplitValue(event.target.value)} value={splitValue} />
            </Field>
          </div>
        )}

        {operation === 'insert' && pdf && doc && (
          <div className="space-y-4">
            <Segmented label="What to add" onChange={setInsertMode} options={[{ id: 'pdf', label: 'Pages from another PDF' }, { id: 'blank', label: 'Blank pages' }]} value={insertMode} />
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Where">
                <select className={INPUT} onChange={(event) => setAfterPage(Number(event.target.value))} value={afterPage}>
                  <option value={0}>At the start</option>
                  {Array.from({ length: pages }, (_, index) => <option key={index + 1} value={index + 1}>{index + 1 === pages ? `At the end (after page ${pages})` : `After page ${index + 1}`}</option>)}
                </select>
              </Field>
              {insertMode === 'blank' && <Field label="Number of blank pages"><input className={INPUT} max={50} min={1} onChange={(event) => setBlankPages(Math.max(1, Math.min(50, Number(event.target.value) || 1)))} type="number" value={blankPages} /></Field>}
            </div>
            {insertMode === 'pdf' && <FilePicker accept={['.pdf']} files={insertFile} hint="The PDF whose pages you want to add" label="PDF to add" onChange={setInsertFile} onError={onError} />}
          </div>
        )}

        {operation === 'images' && <Segmented label="Page size" onChange={setPageSize} options={[{ id: 'a4', label: 'A4' }, { id: 'letter', label: 'US Letter' }, { id: 'fit', label: 'Same as image' }]} value={pageSize} />}

        {operation === 'page-numbers' && pdf && (
          <div className="grid gap-4 sm:grid-cols-2">
            <fieldset>
              <legend className="mb-1.5 block text-sm font-semibold text-copy">Position</legend>
              <div className="position-grid">
                {POSITIONS.map(([id, label]) => <button aria-label={label} aria-pressed={position === id} className={`position-cell ${position === id ? 'position-cell-active' : ''}`} key={id} onClick={() => setPosition(id)} title={label} type="button"><span /></button>)}
              </div>
              <span className="mt-1 block text-xs text-subtle">{POSITIONS.find(([id]) => id === position)?.[1]}</span>
            </fieldset>
            <div className="space-y-3">
              <Field label="Format"><select className={INPUT} onChange={(event) => setNumberFormat(event.target.value)} value={numberFormat}><option value="{n}">1</option><option value="Page {n}">Page 1</option><option value="Page {n} of {total}">Page 1 of N</option><option value="- {n} -">- 1 -</option></select></Field>
              <Field label="Start at"><input className={INPUT} min={0} onChange={(event) => setStartNumber(Number(event.target.value) || 1)} type="number" value={startNumber} /></Field>
              <label className="flex items-center gap-2 text-sm text-copy"><input checked={skipFirst} className="h-4 w-4 accent-[rgb(var(--accent))]" onChange={(event) => setSkipFirst(event.target.checked)} type="checkbox" /> No number on the first page (cover)</label>
            </div>
          </div>
        )}

        {operation === 'watermark' && pdf && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Text"><input className={INPUT} maxLength={60} onChange={(event) => setWatermarkText(event.target.value)} value={watermarkText} /></Field>
            <Field hint={`${Math.round(opacity * 100)}% visible`} label="Strength"><input className="w-full accent-[rgb(var(--accent))]" max={0.6} min={0.05} onChange={(event) => setOpacity(Number(event.target.value))} step={0.05} type="range" value={opacity} /></Field>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
          <p className="text-xs text-subtle">{limited ? `You've used ${op.label} ${usage.limit} times this hour.` : 'The result downloads automatically.'}</p>
          <Button disabled={!ready || limited} loading={busy} onClick={run} variant="primary"><Download size={16} />{op.label}</Button>
        </div>

        {result && (
          <div className="rounded-control border border-success/30 bg-success/10 p-3 text-sm text-copy" role="status">
            <span className="font-semibold">{result.name}</span> downloaded · {formatBytes(result.size)}{result.pages ? ` · ${result.pages} page${result.pages === 1 ? '' : 's'}` : ''}
            {operation === 'compress' && result.before > 0 && (result.size < result.before ? ` · ${Math.round((1 - result.size / result.before) * 100)}% smaller than before` : ' · this PDF was already compact, so it is unchanged')}
          </div>
        )}
      </div>
    </div>
  )
}

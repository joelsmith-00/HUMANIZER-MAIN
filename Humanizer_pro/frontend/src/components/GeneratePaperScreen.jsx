import { useEffect, useRef, useState } from 'react'
import { FileImage, FilePlus2, ImagePlus, Plus, Search, Sigma, Table2, Trash2 } from 'lucide-react'
import { Button, Card, Toast } from './UI'
import { StyleSelector } from './DocumentParts'

const FORMAT_ORDER = ['ieee', 'acm', 'springer']
const IMAGE_LIMIT = 20 * 1024 * 1024
const ACCEPTED_IMAGES = ['.png', '.jpg', '.jpeg']

const loadingMessages = ['Structuring your paper...', 'Formatting citations...', 'Placing figures...']
const emptyAuthor = { name: '', department: '', university: '', email: '' }
const emptyReference = { authors: '', title: '', venue: '', year: '', volume: '', number: '', pages: '', doi: '' }
const emptyTable = { section: '', caption: '', rowsText: 'Method | Accuracy (%)\nBaseline | 88.1\nProposed | 93.4' }
const emptyEquation = { section: '', text: '' }

// One row per line; cells separated by | or tabs (so rows pasted from Excel work too). The first row is the header.
export function parseTableRows(text) {
  return text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean)
    .map((line) => line.split(line.includes('\t') ? '\t' : '|').map((cell) => cell.trim()))
}

function pageRange(pages) {
  return pages.trim().replace(/(\d)\s*-{1,2}\s*(?=\d)/g, '$1\u2013')
}

function cleanDoi(doi) {
  return doi.trim().replace(/^(?:https?:\/\/(?:dx\.)?doi\.org\/|doi:\s*)/i, '')
}

// Mirrors backend/paper_builder.py format_reference so users see the result before generating.
export function formatReferencePreview(reference, index, format) {
  const authors = reference.authors.trim()
  const title = reference.title.trim().replace(/\.$/, '')
  const venue = reference.venue.trim().replace(/\.$/, '')
  const year = reference.year.trim()
  const volume = (reference.volume || '').trim()
  const number = (reference.number || '').trim()
  const pages = pageRange(reference.pages || '')
  const doi = cleanDoi(reference.doi || '')
  if (!authors || !title || !venue || !year) return ''
  if (format === 'springer') {
    let text = `${authors} (${year}) ${title}. ${venue}`
    if (volume) text += ` ${volume}${number ? `(${number})` : ''}`
    if (pages) text += volume ? `:${pages}` : `, pp. ${pages}`
    return `${text}.${doi ? ` https://doi.org/${doi}` : ''}`
  }
  if (format === 'acm') {
    let text = `[${index}] ${authors}. ${year}. ${title}. ${venue}`
    if (volume) text += ` ${volume}${number ? `, ${number}` : ''}`
    if (pages) text += `, ${pages}`
    return `${text}.${doi ? ` https://doi.org/${doi}` : ''}`
  }
  const parts = [`[${index}] ${authors}, \u201c${title},\u201d ${venue}`]
  if (volume) parts.push(`vol. ${volume}`)
  if (number) parts.push(`no. ${number}`)
  if (pages) parts.push(pages.includes('\u2013') ? `pp. ${pages}` : `p. ${pages}`)
  parts.push(year)
  return `${parts.join(', ')}${doi ? `, doi: ${doi}` : ''}.`
}

export function buildDisclosure({ tool, purpose }) {
  const toolName = tool.trim() || 'an AI assistant'
  const use = purpose.trim().replace(/\.$/, '') || 'help with language editing'
  return `The authors used ${toolName} to ${use}. All AI-assisted output was reviewed and edited by the authors, who take full responsibility for the content of this paper.`
}
const FRONT_MATTER_HEADINGS = new Set(['abstract', 'index terms', 'keywords', 'ccs concepts', 'references'])

async function getErrorMessage(response, fallback) {
  try {
    const payload = await response.json()
    if (typeof payload.message === 'string') return payload.message
    return typeof payload.detail === 'string' ? payload.detail : JSON.stringify(payload.detail || payload)
  } catch {
    return fallback
  }
}

export default function GeneratePaperScreen({ apiFetch, onDownload, onError }) {
  const [title, setTitle] = useState('')
  const [authors, setAuthors] = useState([{ ...emptyAuthor }])
  const [references, setReferences] = useState([])
  const [rawContent, setRawContent] = useState('')
  const [publisherFormat, setPublisherFormat] = useState('')
  const [style, setStyle] = useState('academic')
  const [targetPages, setTargetPages] = useState(6)
  const [formats, setFormats] = useState({})
  const [images, setImages] = useState([])
  const [busy, setBusy] = useState('')
  const [draft, setDraft] = useState(null)
  const [outputFormat, setOutputFormat] = useState('docx')
  const [loadingIndex, setLoadingIndex] = useState(0)
  const [error, setError] = useState('')
  const [keywords, setKeywords] = useState('')
  const [acknowledgment, setAcknowledgment] = useState('')
  const [usedAi, setUsedAi] = useState(false)
  const [aiTool, setAiTool] = useState('')
  const [aiPurpose, setAiPurpose] = useState('')
  const [presets, setPresets] = useState([])
  const [presetId, setPresetId] = useState('')
  const [tables, setTables] = useState([])
  const [equations, setEquations] = useState([])
  const [doiBusy, setDoiBusy] = useState(-1)
  const inputRef = useRef(null)
  const imagesRef = useRef([])

  useEffect(() => {
    let active = true
    apiFetch('/api/paper-formats')
      .then((response) => {
        if (!response.ok) throw new Error('Unable to load paper formats.')
        return response.json()
      })
      .then((payload) => {
        if (active) setFormats(payload)
      })
      .catch((requestError) => {
        if (active) setError(requestError instanceof Error ? requestError.message : 'Unable to load paper formats.')
      })
    return () => { active = false }
  }, [apiFetch])

  useEffect(() => {
    let active = true
    apiFetch('/api/conference-presets')
      .then((response) => (response.ok ? response.json() : { presets: [] }))
      .then((payload) => { if (active) setPresets(payload.presets || []) })
      .catch(() => {})
    return () => { active = false }
  }, [apiFetch])

  useEffect(() => {
    imagesRef.current = images
  }, [images])

  useEffect(() => () => {
    imagesRef.current.forEach((image) => URL.revokeObjectURL(image.preview))
  }, [])

  useEffect(() => {
    if (!busy) return undefined
    const timer = window.setInterval(() => setLoadingIndex((index) => (index + 1) % 4), 1900)
    return () => window.clearInterval(timer)
  }, [busy])

  function addImages(files) {
    const nextFiles = Array.from(files || [])
    const invalid = nextFiles.find((file) => !ACCEPTED_IMAGES.includes(file.name.slice(file.name.lastIndexOf('.')).toLowerCase()))
    if (invalid) {
      setError('Images must be .png, .jpg, or .jpeg files.')
      return
    }
    const existingSize = images.reduce((total, image) => total + image.file.size, 0)
    const incomingSize = nextFiles.reduce((total, file) => total + file.size, 0)
    if (existingSize + incomingSize > IMAGE_LIMIT) {
      setError('Combined image uploads must be 20MB or smaller.')
      return
    }
    setError('')
    setImages((current) => [...current, ...nextFiles.map((file) => ({ file, caption: '', section: '', preview: URL.createObjectURL(file) }))])
  }

  function removeImage(index) {
    setImages((current) => {
      URL.revokeObjectURL(current[index].preview)
      return current.filter((_, imageIndex) => imageIndex !== index)
    })
    if (inputRef.current) inputRef.current.value = ''
  }

  function updateCaption(index, caption) {
    setImages((current) => current.map((image, imageIndex) => imageIndex === index ? { ...image, caption } : image))
  }

  function updateImageSection(index, section) {
    setImages((current) => current.map((image, imageIndex) => imageIndex === index ? { ...image, section } : image))
  }

  function changePublisherFormat(format) {
    const nextSections = formats[format]?.sections || []
    const nextBodySections = nextSections.filter((heading) => !FRONT_MATTER_HEADINGS.has(heading.trim().toLowerCase()))
    setPublisherFormat(format)
    const keepSection = (item) => ({ ...item, section: nextBodySections.includes(item.section) ? item.section : '' })
    setImages((current) => current.map(keepSection))
    setTables((current) => current.map(keepSection))
    setEquations((current) => current.map(keepSection))
  }

  function choosePreset(id) {
    setPresetId(id)
    const preset = presets.find((item) => item.id === id)
    if (!preset) return
    changePublisherFormat(preset.publisher_format)
    setTargetPages(preset.pages)
  }

  async function fillFromDoi(index) {
    const doi = references[index]?.doi?.trim()
    if (!doi) {
      setError('Type the DOI first, then press the search button.')
      return
    }
    setDoiBusy(index)
    try {
      const response = await apiFetch(`/api/citations/doi?doi=${encodeURIComponent(doi)}`)
      if (!response.ok) throw new Error(await getErrorMessage(response, 'DOI lookup failed.'))
      const { reference } = await response.json()
      setReferences((current) => current.map((item, itemIndex) => (itemIndex === index ? { ...emptyReference, ...reference } : item)))
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'DOI lookup failed.')
    } finally {
      setDoiBusy(-1)
    }
  }

  function updateTable(index, field, value) {
    setTables((current) => current.map((table, tableIndex) => (tableIndex === index ? { ...table, [field]: value } : table)))
  }

  function updateEquation(index, field, value) {
    setEquations((current) => current.map((equation, equationIndex) => (equationIndex === index ? { ...equation, [field]: value } : equation)))
  }

  async function generatePaper(event) {
    event.preventDefault()
    if (!title.trim() || !rawContent.trim() || !publisherFormat) return
    setDraft(null)
    setBusy('generating')
    setLoadingIndex(0)
    setError('')
    try {
      const formData = new FormData()
      formData.append('title', title.trim())
      formData.append('authors', JSON.stringify(authors))
      formData.append('references', JSON.stringify(references))
      formData.append('raw_content', rawContent)
      formData.append('publisher_format', publisherFormat)
      formData.append('style', style)
      formData.append('target_pages', String(targetPages))
      formData.append('keywords', keywords)
      formData.append('acknowledgment', fullAcknowledgment)
      images.forEach(({ file, caption }) => {
        formData.append('images', file)
        formData.append('image_captions', caption)
      })
      images.forEach(({ section }) => formData.append('image_sections', section))
      if (tables.length) formData.append('tables', JSON.stringify(tables.map((table) => ({ section: table.section, caption: table.caption.trim(), rows: parseTableRows(table.rowsText) }))))
      if (equations.length) formData.append('equations', JSON.stringify(equations.map((equation) => ({ section: equation.section, text: equation.text.trim() }))))
      const response = await apiFetch('/api/generate-paper-draft', {
        method: 'POST',
        body: formData,
      })
      if (!response.ok) throw new Error(await getErrorMessage(response, 'Unable to generate the paper draft.'))
      const payload = await response.json()
      if (!payload.draft_id || typeof payload.preview_text !== 'string') throw new Error('The paper service returned an invalid draft preview.')
      setDraft(payload)
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : 'Unable to generate the paper draft.'
      setError(message)
    } finally {
      setBusy('')
    }
  }

  async function finalizePaper(humanize) {
    if (!draft?.draft_id) return
    setBusy(humanize ? 'humanizing' : 'downloading')
    setError('')
    try {
      const response = await apiFetch('/api/finalize-paper', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ draft_id: draft.draft_id, humanize, output_format: outputFormat }),
      })
      if (!response.ok) throw new Error(await getErrorMessage(response, 'Unable to finalize the paper.'))
      const blob = await response.blob()
      if (!blob.size) throw new Error('The paper service returned an empty document.')
      const extension = outputFormat === 'latex' ? 'zip' : outputFormat
      const filename = response.headers.get('Content-Disposition')?.match(/filename="?([^";]+)"?/i)?.[1] || `${title.trim()}_${publisherFormat}_${humanize ? 'humanized' : 'draft'}.${extension}`
      onDownload(blob, filename)
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : 'Unable to finalize the paper.'
      setError(/draft.*expired|expired.*draft/i.test(message) ? 'This draft expired. Please regenerate it.' : message)
    } finally {
      setBusy('')
    }
  }

  function updateAuthor(index, field, value) {
    setAuthors((current) => current.map((author, authorIndex) => authorIndex === index ? { ...author, [field]: value } : author))
  }

  function updateReference(index, field, value) {
    setReferences((current) => current.map((reference, referenceIndex) => referenceIndex === index ? { ...reference, [field]: value } : reference))
  }

  const disclosure = usedAi ? buildDisclosure({ tool: aiTool, purpose: aiPurpose }) : ''
  const fullAcknowledgment = [acknowledgment.trim(), disclosure].filter(Boolean).join(' ')
  const keywordHint = formats[publisherFormat]?.keyword_count
  const keywordCount = keywords.split(/[;,\n]/).map((item) => item.trim()).filter(Boolean).length
  const totalImageSize = images.reduce((total, image) => total + image.file.size, 0)
  const imageSections = formats[publisherFormat]?.sections || []
  const bodyImageSections = imageSections.filter((heading) => !FRONT_MATTER_HEADINGS.has(heading.trim().toLowerCase()))
  const canGenerate = Boolean(title.trim() && rawContent.trim() && publisherFormat && authors.length > 0 && authors.every((author) => author.name.trim()) && targetPages >= 2 && targetPages <= 15 && images.every((image) => image.caption.trim() && bodyImageSections.includes(image.section)) && tables.every((table) => bodyImageSections.includes(table.section) && parseTableRows(table.rowsText).length > 0) && equations.every((equation) => bodyImageSections.includes(equation.section) && equation.text.trim()))
  const loadingMessage = busy === 'generating'
    ? (loadingIndex === 3 ? `Applying ${publisherFormat.toUpperCase()} conventions...` : loadingMessages[loadingIndex])
    : busy === 'humanizing' ? 'Humanizing your paper...'
        : busy === 'downloading' ? 'Preparing download...'
        : 'Generate Paper'

  return (
    <section className="fade-slide mx-auto w-full max-w-5xl">
      <Toast message={error} onDismiss={() => setError('')} />
      <div className="mb-7 max-w-3xl"><p className="eyebrow"><span className="eyebrow-line" /> Structured paper draft</p><h1 className="page-title">Turn project notes into a formatted first draft.</h1><p className="page-intro">This structures and formats content you provide. It does not invent research findings, data, results, or citations.</p></div>
      <Card className="mb-5 border-warning/25 bg-warning/[0.055] p-4 text-sm leading-6 text-copy/85"><strong className="text-warning">Draft, not submission-ready.</strong> This generates a structured draft formatted to common conventions. Before submitting, copy the content into your target venue&apos;s official template and confirm their exact requirements — formatting rules vary by conference and journal.</Card>
      <form className="space-y-5" onSubmit={generatePaper}>
        <Card elevated className="space-y-5 p-5 sm:p-7">
          <div><label className="mb-2 block text-sm font-semibold text-copy" htmlFor="paper-content">Project content</label><textarea className="min-h-56 w-full resize-y rounded-control border border-line bg-background/45 p-4 text-sm leading-6 text-copy outline-none placeholder:text-subtle focus:border-accent/60 focus:ring-2 focus:ring-accent/15" id="paper-content" onChange={(event) => setRawContent(event.target.value)} placeholder="Paste your project description, notes, or draft here" required value={rawContent} /></div>
          <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_9rem]"><label className="block"><span className="mb-2 block text-sm font-semibold text-copy">Title</span><input className="field-input field-shell w-full" onChange={(event) => setTitle(event.target.value)} placeholder="Your paper title" required type="text" value={title} /></label><label className="block"><span className="mb-2 block text-sm font-semibold text-copy">Target pages</span><input className="field-input field-shell w-full" max="15" min="2" onChange={(event) => setTargetPages(Number(event.target.value))} required type="number" value={targetPages} /><span className="mt-1 block text-xs leading-5 text-muted">Approximate — actual length depends on content and formatting.</span></label></div>
          <div className="space-y-3 border-t border-line pt-5">
            <div className="flex items-center justify-between gap-3"><div><h2 className="text-sm font-semibold text-copy">Authors</h2><p className="mt-1 text-xs text-muted">Each author can have a separate affiliation.</p></div><Button className="!min-h-9 !px-3 text-xs" onClick={() => setAuthors((current) => [...current, { ...emptyAuthor }])} type="button"><Plus size={15} />Add author</Button></div>
            {authors.length === 0 && <p className="text-sm text-muted">Add at least one author to generate a paper.</p>}
            <div className="overflow-x-auto">
              <table className="w-full min-w-[820px] border-collapse text-left text-sm">
                <thead><tr className="border-b border-line text-xs text-muted"><th className="px-2 py-2 font-medium" scope="col">Name</th><th className="px-2 py-2 font-medium" scope="col">Department</th><th className="px-2 py-2 font-medium" scope="col">University</th><th className="px-2 py-2 font-medium" scope="col">Email</th><th className="w-12 px-2 py-2" scope="col"><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>
                  {authors.map((author, index) => <tr className="border-b border-line/70 last:border-0" key={`author-${index}`}>
                    <td className="px-2 py-2"><input aria-label={`Author ${index + 1} name`} className="field-input field-shell w-full" onChange={(event) => updateAuthor(index, 'name', event.target.value)} placeholder="Name" required={index === 0} value={author.name} /></td>
                    <td className="px-2 py-2"><input aria-label={`Author ${index + 1} department`} className="field-input field-shell w-full" onChange={(event) => updateAuthor(index, 'department', event.target.value)} placeholder="Department" value={author.department} /></td>
                    <td className="px-2 py-2"><input aria-label={`Author ${index + 1} university`} className="field-input field-shell w-full" onChange={(event) => updateAuthor(index, 'university', event.target.value)} placeholder="University" value={author.university} /></td>
                    <td className="px-2 py-2"><input aria-label={`Author ${index + 1} email`} className="field-input field-shell w-full" onChange={(event) => updateAuthor(index, 'email', event.target.value)} placeholder="Email" type="email" value={author.email} /></td>
                    <td className="px-2 py-2"><button aria-label={`Remove author ${index + 1}`} className="icon-control" onClick={() => setAuthors((current) => current.filter((_, authorIndex) => authorIndex !== index))} title="Remove author" type="button"><Trash2 size={16} /></button></td>
                  </tr>)}
                </tbody>
              </table>
            </div>
          </div>
        </Card>
        <Card className="space-y-5 p-5 sm:p-7">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between"><div><h2 className="font-display text-lg font-semibold text-copy">Publisher format</h2><p className="mt-1 text-xs text-muted">Choose the conventions your draft should follow, or start from a conference preset.</p></div>
            {presets.length > 0 && <label className="block sm:w-80"><span className="mb-1 block text-xs font-medium text-muted">Conference preset</span><select className="field-input field-shell w-full text-sm" onChange={(event) => choosePreset(event.target.value)} value={presetId}><option value="">Choose a preset (sets format and pages)</option>{presets.map((preset) => <option key={preset.id} value={preset.id}>{preset.label}</option>)}</select><span className="mt-1 block text-[11px] text-subtle">Typical limits only: check your conference's call for papers.</span></label>}
          </div>
          <div className="grid gap-3 md:grid-cols-3">{FORMAT_ORDER.map((format) => { const spec = formats[format]; return <button aria-pressed={publisherFormat === format} className={`format-card ${publisherFormat === format ? 'format-card-selected' : ''}`} key={format} onClick={() => changePublisherFormat(format)} type="button"><span className="format-card-mark">{format.slice(0, 1).toUpperCase()}</span><span className="min-w-0 text-left"><strong className="block text-sm text-copy">{spec?.label || format.toUpperCase()}</strong><span className="mt-1 block text-xs leading-5 text-muted">{spec?.description || 'Loading format details...'}</span></span></button> })}</div>
          <div className="border-t border-line pt-5"><StyleSelector onChange={setStyle} style={style} suggested={publisherFormat === 'business_report' ? 'formal' : 'academic'} /></div>
        </Card>
        <Card className="space-y-4 p-5 sm:p-7">
          <div className="flex items-center justify-between gap-3"><div><h2 className="font-display text-lg font-semibold text-copy">References <span className="font-normal text-muted">(optional)</span></h2><p className="mt-1 text-xs text-muted">These are inserted as supplied and are never generated or rewritten. Type a DOI and press the search button to fill a row from Crossref.</p></div><Button className="!min-h-9 !px-3 text-xs" onClick={() => setReferences((current) => [...current, { ...emptyReference }])} type="button"><Plus size={15} />Add reference</Button></div>
          {references.length === 0 && <p className="text-sm text-muted">No references added. A placeholder will appear in the generated paper.</p>}
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1180px] border-collapse text-left text-sm">
              <thead><tr className="border-b border-line text-xs text-muted"><th className="px-2 py-2 font-medium" scope="col">Authors</th><th className="px-2 py-2 font-medium" scope="col">Title</th><th className="px-2 py-2 font-medium" scope="col">Venue/Journal</th><th className="w-24 px-2 py-2 font-medium" scope="col">Year</th><th className="w-20 px-2 py-2 font-medium" scope="col">Vol.</th><th className="w-20 px-2 py-2 font-medium" scope="col">No.</th><th className="w-28 px-2 py-2 font-medium" scope="col">Pages</th><th className="w-44 px-2 py-2 font-medium" scope="col">DOI</th><th className="w-12 px-2 py-2" scope="col"><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>
                {references.map((reference, index) => <tr className="border-b border-line/70 last:border-0" key={`reference-${index}`}>
                  <td className="px-2 py-2"><input aria-label={`Reference ${index + 1} authors`} className="field-input field-shell w-full" onChange={(event) => updateReference(index, 'authors', event.target.value)} placeholder="Authors" required value={reference.authors} /></td>
                  <td className="px-2 py-2"><input aria-label={`Reference ${index + 1} title`} className="field-input field-shell w-full" onChange={(event) => updateReference(index, 'title', event.target.value)} placeholder="Title" required value={reference.title} /></td>
                  <td className="px-2 py-2"><input aria-label={`Reference ${index + 1} venue`} className="field-input field-shell w-full" onChange={(event) => updateReference(index, 'venue', event.target.value)} placeholder="Venue or journal" required value={reference.venue} /></td>
                  <td className="px-2 py-2"><input aria-label={`Reference ${index + 1} year`} className="field-input field-shell w-full" onChange={(event) => updateReference(index, 'year', event.target.value)} placeholder="Year" required value={reference.year} /></td>
                  <td className="px-2 py-2"><input aria-label={`Reference ${index + 1} volume`} className="field-input field-shell w-full" onChange={(event) => updateReference(index, 'volume', event.target.value)} placeholder="Opt." value={reference.volume} /></td>
                  <td className="px-2 py-2"><input aria-label={`Reference ${index + 1} issue number`} className="field-input field-shell w-full" onChange={(event) => updateReference(index, 'number', event.target.value)} placeholder="Opt." value={reference.number} /></td>
                  <td className="px-2 py-2"><input aria-label={`Reference ${index + 1} pages`} className="field-input field-shell w-full" onChange={(event) => updateReference(index, 'pages', event.target.value)} placeholder="e.g. 12-19" value={reference.pages} /></td>
                  <td className="px-2 py-2"><div className="flex gap-1"><input aria-label={`Reference ${index + 1} DOI`} className="field-input field-shell w-full" onChange={(event) => updateReference(index, 'doi', event.target.value)} placeholder="10.1109/..." value={reference.doi} /><button aria-label={`Fill reference ${index + 1} from its DOI`} className="icon-control shrink-0" disabled={doiBusy === index} onClick={() => fillFromDoi(index)} title="Fill the other fields from this DOI (Crossref)" type="button"><Search className={doiBusy === index ? 'animate-pulse' : ''} size={16} /></button></div></td>
                  <td className="px-2 py-2"><button aria-label={`Remove reference ${index + 1}`} className="icon-control" onClick={() => setReferences((current) => current.filter((_, referenceIndex) => referenceIndex !== index))} title="Remove reference" type="button"><Trash2 size={16} /></button></td>
                </tr>)}
              </tbody>
            </table>
          </div>
          {references.length > 0 && <div className="rounded-control border border-line bg-background/45 p-4">
            <p className="mb-2 text-xs font-semibold text-muted">Preview ({(formats[publisherFormat]?.label || 'IEEE')} style)</p>
            <ol className="space-y-1.5 text-xs leading-5 text-copy/90">
              {references.map((reference, index) => <li key={`preview-${index}`}>{formatReferencePreview(reference, index + 1, publisherFormat || 'ieee') || <span className="text-subtle">Reference {index + 1}: fill in authors, title, venue and year.</span>}</li>)}
            </ol>
          </div>}
        </Card>
        <Card className="space-y-5 p-5 sm:p-7">
          <div><h2 className="font-display text-lg font-semibold text-copy">Keywords &amp; acknowledgment <span className="font-normal text-muted">(optional)</span></h2><p className="mt-1 text-xs text-muted">Your keywords replace the generated Index Terms and are sorted alphabetically, as IEEE requires. The acknowledgment appears, unnumbered, just before the references.</p></div>
          <label className="block"><span className="mb-2 block text-sm font-semibold text-copy">Keywords</span><input className="field-input field-shell w-full" onChange={(event) => setKeywords(event.target.value)} placeholder="e.g. deep learning, crop disease, image classification" type="text" value={keywords} /><span className={`mt-1 block text-xs ${keywordHint && keywordCount && (keywordCount < keywordHint[0] || keywordCount > keywordHint[1]) ? 'text-warning' : 'text-muted'}`}>{keywordCount} keyword{keywordCount === 1 ? '' : 's'}{keywordHint ? ` · recommended ${keywordHint[0]}-${keywordHint[1]}` : ''}</span></label>
          <label className="block"><span className="mb-2 block text-sm font-semibold text-copy">Acknowledgment</span><textarea className="min-h-24 w-full resize-y rounded-control border border-line bg-background/45 p-3 text-sm leading-6 text-copy outline-none placeholder:text-subtle focus:border-accent/60 focus:ring-2 focus:ring-accent/15" maxLength={2400} onChange={(event) => setAcknowledgment(event.target.value)} placeholder="e.g. The authors thank Dr. ... for guidance and the Department of CSE for lab facilities." value={acknowledgment} /></label>
          <div className="rounded-control border border-line bg-background/45 p-4">
            <label className="flex items-start gap-3 text-sm text-copy"><input checked={usedAi} className="mt-1 h-4 w-4 accent-accent" onChange={(event) => setUsedAi(event.target.checked)} type="checkbox" /><span><strong>Add an AI-use disclosure</strong><span className="mt-0.5 block text-xs leading-5 text-muted">IEEE asks authors to state in the acknowledgment which AI tools they used and for what. Many colleges require it too.</span></span></label>
            {usedAi && <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <label className="block"><span className="mb-1 block text-xs font-medium text-muted">Tool(s) used</span><input className="field-input field-shell w-full text-sm" onChange={(event) => setAiTool(event.target.value)} placeholder="e.g. ChatGPT, Claude, Grammarly" value={aiTool} /></label>
              <label className="block"><span className="mb-1 block text-xs font-medium text-muted">Used to...</span><input className="field-input field-shell w-full text-sm" onChange={(event) => setAiPurpose(event.target.value)} placeholder="e.g. improve the grammar of Sections I and II" value={aiPurpose} /></label>
              <p className="text-xs leading-5 text-copy/85 sm:col-span-2"><span className="font-semibold text-muted">Will be added: </span>{disclosure}</p>
            </div>}
          </div>
        </Card>
        <Card className="space-y-5 p-5 sm:p-7">
          <div><h2 className="font-display text-lg font-semibold text-copy">Figures <span className="font-normal text-muted">(optional)</span></h2><p className="mt-1 text-xs text-muted">Add PNG or JPG images and describe each image before generating.</p></div>
          <div className="paper-image-drop" onClick={() => inputRef.current?.click()} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); addImages(event.dataTransfer.files) }}><input accept=".png,.jpg,.jpeg,image/png,image/jpeg" className="sr-only" multiple onChange={(event) => addImages(event.target.files)} ref={inputRef} type="file" /><ImagePlus className="text-accent" size={25} /><p className="mt-3 text-sm font-semibold text-copy">Drop images here or browse</p><p className="mt-1 text-xs text-muted">PNG/JPG only · {((IMAGE_LIMIT - totalImageSize) / 1024 / 1024).toFixed(1)}MB remaining</p></div>
          {images.length > 0 && <div className="grid gap-3 sm:grid-cols-2">{images.map((image, index) => <div className="figure-upload-card" key={`${image.file.name}-${index}`}><img alt={`Figure ${index + 1} preview`} className="figure-thumbnail" src={image.preview} /><div className="min-w-0 flex-1"><p className="truncate text-xs font-semibold text-copy">Fig. {index + 1} · {image.file.name}</p><input aria-label={`Description for image ${index + 1}`} className="field-input field-shell mt-2 w-full text-xs" onChange={(event) => updateCaption(index, event.target.value)} placeholder="Describe what this image shows (e.g. 'System architecture diagram showing the three main modules')" required type="text" value={image.caption} /><label className="mt-2 block"><span className="mb-1 block text-xs font-medium text-muted">Place in section</span><select aria-label={`Section for image ${index + 1}`} className="field-input field-shell w-full text-xs" onChange={(event) => updateImageSection(index, event.target.value)} required value={image.section}><option value="">Choose a body section</option>{bodyImageSections.map((section) => <option key={section} value={section}>{section}</option>)}</select></label></div><button aria-label={`Remove figure ${index + 1}`} className="icon-control shrink-0" onClick={() => removeImage(index)} type="button"><Trash2 size={16} /></button></div>)}</div>}
          <p className="text-right text-[11px] text-subtle">Total images: {images.length} · {(totalImageSize / 1024 / 1024).toFixed(2)}MB / 20MB</p>
        </Card>
        <Card className="space-y-5 p-5 sm:p-7">
          <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="font-display text-lg font-semibold text-copy">Tables &amp; equations <span className="font-normal text-muted">(optional)</span></h2><p className="mt-1 text-xs text-muted">Tables get IEEE captions above them ("TABLE I"); equations are centred and numbered (1), (2)… Use your own measured results only.</p></div>
            <div className="flex gap-2"><Button className="!min-h-9 !px-3 text-xs" onClick={() => setTables((current) => [...current, { ...emptyTable }])} type="button"><Table2 size={15} />Add table</Button><Button className="!min-h-9 !px-3 text-xs" onClick={() => setEquations((current) => [...current, { ...emptyEquation }])} type="button"><Sigma size={15} />Add equation</Button></div></div>
          {tables.map((table, index) => {
            const rows = parseTableRows(table.rowsText)
            return (
              <div className="space-y-3 rounded-control border border-line bg-background/40 p-4" key={`table-${index}`}>
                <div className="flex items-center justify-between"><p className="text-xs font-semibold text-copy">Table {index + 1}</p><button aria-label={`Remove table ${index + 1}`} className="icon-control" onClick={() => setTables((current) => current.filter((_, tableIndex) => tableIndex !== index))} type="button"><Trash2 size={16} /></button></div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <input aria-label={`Caption for table ${index + 1}`} className="field-input field-shell w-full text-sm" maxLength={300} onChange={(event) => updateTable(index, 'caption', event.target.value)} placeholder="Caption, e.g. Comparison of model accuracy" value={table.caption} />
                  <select aria-label={`Section for table ${index + 1}`} className="field-input field-shell w-full text-sm" onChange={(event) => updateTable(index, 'section', event.target.value)} value={table.section}><option value="">Choose a body section</option>{bodyImageSections.map((section) => <option key={section} value={section}>{section}</option>)}</select>
                </div>
                <textarea aria-label={`Rows for table ${index + 1}`} className="min-h-28 w-full resize-y rounded-control border border-line bg-background/45 p-3 font-mono text-xs leading-5 text-copy outline-none focus:border-accent/60" onChange={(event) => updateTable(index, 'rowsText', event.target.value)} value={table.rowsText} />
                <p className="text-[11px] text-subtle">One row per line, cells separated by | (or paste from Excel). First row is the header. {rows.length} rows × {Math.max(0, ...rows.map((row) => row.length))} columns.</p>
              </div>
            )
          })}
          {equations.map((equation, index) => (
            <div className="grid gap-3 rounded-control border border-line bg-background/40 p-4 sm:grid-cols-[minmax(0,1fr)_14rem_auto] sm:items-center" key={`equation-${index}`}>
              <input aria-label={`Equation ${index + 1}`} className="field-input field-shell w-full font-mono text-sm" maxLength={500} onChange={(event) => updateEquation(index, 'text', event.target.value)} placeholder={`(${index + 1})  e.g. F_1 = \\frac{2PR}{P+R}`} value={equation.text} />
              <select aria-label={`Section for equation ${index + 1}`} className="field-input field-shell w-full text-sm" onChange={(event) => updateEquation(index, 'section', event.target.value)} value={equation.section}><option value="">Choose a section</option>{bodyImageSections.map((section) => <option key={section} value={section}>{section}</option>)}</select>
              <button aria-label={`Remove equation ${index + 1}`} className="icon-control" onClick={() => setEquations((current) => current.filter((_, equationIndex) => equationIndex !== index))} type="button"><Trash2 size={16} /></button>
            </div>
          ))}
          {equations.length > 0 && <p className="text-[11px] text-subtle">Write equations in LaTeX (x^2, \alpha, \frac{"{a}{b}"}). The LaTeX download keeps them exactly; the Word file shows a readable version.</p>}
        </Card>
        <div className="flex flex-col items-center justify-between gap-3 rounded-panel border border-line bg-surface/70 p-4 sm:flex-row"><p className="flex items-center gap-2 text-xs text-muted"><FilePlus2 className="text-accent" size={16} /> Download the draft as Word, PDF or a LaTeX (Overleaf) project.</p><Button className="w-full sm:w-auto" disabled={!canGenerate || Boolean(busy)} loading={busy === 'generating'} type="submit" variant="primary">{busy === 'generating' ? loadingMessage : 'Generate Draft'}</Button></div>
      </form>
      {draft && <Card className="mt-5 space-y-4 p-5 sm:p-7">
        <div><h2 className="font-display text-lg font-semibold text-copy">Draft ready</h2><p className="mt-1 text-sm text-muted">Estimated page count: {draft.estimated_pages} pages</p></div>
        <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded-control border border-line bg-background/45 p-4 font-sans text-sm leading-6 text-copy">{draft.preview_text || 'No body preview is available.'}</pre>
        <div className="flex flex-col justify-end gap-3 sm:flex-row sm:items-center">
          <fieldset aria-label="Download format" className="flex items-center gap-1 rounded-control border border-line bg-background/45 p-1">
            <legend className="sr-only">Download format</legend>
            <button aria-pressed={outputFormat === 'docx'} className={`min-h-8 rounded-control px-3 text-xs font-semibold transition ${outputFormat === 'docx' ? 'bg-accent text-ink' : 'text-muted hover:text-copy'}`} disabled={Boolean(busy)} onClick={() => setOutputFormat('docx')} type="button">Word</button>
            <button aria-pressed={outputFormat === 'pdf'} className={`min-h-8 rounded-control px-3 text-xs font-semibold transition ${outputFormat === 'pdf' ? 'bg-accent text-ink' : 'text-muted hover:text-copy'}`} disabled={Boolean(busy)} onClick={() => setOutputFormat('pdf')} type="button">PDF</button>
            <button aria-pressed={outputFormat === 'latex'} className={`min-h-8 rounded-control px-3 text-xs font-semibold transition ${outputFormat === 'latex' ? 'bg-accent text-ink' : 'text-muted hover:text-copy'}`} disabled={Boolean(busy)} onClick={() => setOutputFormat('latex')} title="IEEEtran .tex project with figures, ready for Overleaf" type="button">LaTeX</button>
          </fieldset>
          <Button disabled={Boolean(busy)} loading={busy === 'humanizing'} onClick={() => finalizePaper(true)} type="button" variant="primary">{busy === 'humanizing' ? 'Humanizing your paper...' : 'Humanize this paper'}</Button>
          <Button disabled={Boolean(busy)} loading={busy === 'downloading'} onClick={() => finalizePaper(false)} type="button" variant="secondary">{busy === 'downloading' ? 'Preparing download...' : 'Download as-is'}</Button>
        </div>
      </Card>}
    </section>
  )
}

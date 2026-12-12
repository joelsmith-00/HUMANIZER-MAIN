import { useState } from 'react'
import { Copy, Search, ShieldCheck } from 'lucide-react'
import { Badge, Button, Card } from '../UI'
import { readError } from '../../lib/download'
import { TEXTAREA, ToolHeader } from './common'

const TONE = { verified: 'success', likely: 'accent', not_found: 'danger', error: 'warning' }
const LABEL = { verified: 'Verified', likely: 'Likely match', not_found: 'Not found', error: 'Lookup failed' }

export function ieeeReference(ref) {
  const parts = [`${ref.authors}, "${ref.title}," ${ref.venue}`]
  if (ref.volume) parts.push(`vol. ${ref.volume}`)
  if (ref.number) parts.push(`no. ${ref.number}`)
  if (ref.pages) parts.push(`pp. ${ref.pages.replace('-', '–')}`)
  parts.push(ref.year)
  return `${parts.join(', ')}${ref.doi ? `, doi: ${ref.doi}` : ''}.`
}

export default function CitationTool({ apiFetch, onError }) {
  const [doi, setDoi] = useState('')
  const [found, setFound] = useState(null)
  const [references, setReferences] = useState('')
  const [results, setResults] = useState(null)
  const [busy, setBusy] = useState('')

  async function lookup() {
    setBusy('doi')
    setFound(null)
    try {
      const response = await apiFetch(`/api/citations/doi?doi=${encodeURIComponent(doi.trim())}`)
      if (!response.ok) throw new Error(await readError(response, 'DOI lookup failed'))
      setFound((await response.json()).reference)
    } catch (error) {
      onError(error.message)
    } finally {
      setBusy('')
    }
  }

  async function verify() {
    setBusy('verify')
    setResults(null)
    try {
      const entries = references.split(/\n\s*\n|\n(?=\s*\[\d+\])/).map((entry) => entry.trim()).filter(Boolean)
      const response = await apiFetch('/api/citations/verify', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ references: entries }),
      })
      if (!response.ok) throw new Error(await readError(response, 'Reference check failed'))
      setResults((await response.json()).results)
    } catch (error) {
      onError(error.message)
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="space-y-6">
      <ToolHeader title="Citation helper">Paste a DOI to get a correctly formatted IEEE reference, or paste your reference list to check that each paper really exists on Crossref.</ToolHeader>
      <Card className="p-5">
        <h3 className="mb-3 text-sm font-semibold text-copy">Reference from a DOI</h3>
        <div className="flex flex-col gap-3 sm:flex-row">
          <input className="field-input field-shell flex-1" onChange={(event) => setDoi(event.target.value)} onKeyDown={(event) => event.key === 'Enter' && doi.trim() && lookup()} placeholder="10.1109/CVPR.2016.90 or https://doi.org/..." value={doi} />
          <Button disabled={!doi.trim()} loading={busy === 'doi'} onClick={lookup} variant="primary"><Search size={16} />Look up</Button>
        </div>
        {found && (
          <div className="mt-4 rounded-control border border-line bg-background/40 p-3">
            <p className="text-sm leading-6 text-copy">{ieeeReference(found)}</p>
            <Button className="mt-2 !min-h-9 text-xs" onClick={() => navigator.clipboard?.writeText(ieeeReference(found))} variant="secondary"><Copy size={14} />Copy</Button>
          </div>
        )}
      </Card>
      <Card className="p-5">
        <h3 className="mb-3 text-sm font-semibold text-copy">Check a reference list</h3>
        <textarea className={`${TEXTAREA} min-h-40`} onChange={(event) => setReferences(event.target.value)} placeholder={'[1] K. He, X. Zhang, S. Ren, and J. Sun, "Deep residual learning for image recognition," in Proc. CVPR, 2016.\n[2] ...'} value={references} />
        <Button className="mt-3" disabled={!references.trim()} loading={busy === 'verify'} onClick={verify} variant="primary"><ShieldCheck size={16} />Check references</Button>
        {results && (
          <ul className="mt-4 space-y-3">
            {results.map((result, index) => (
              <li className="border-b border-line pb-3 text-sm last:border-0" key={index}>
                <div className="flex flex-col gap-2 sm:flex-row sm:items-start"><Badge className="shrink-0" tone={TONE[result.status]}>{LABEL[result.status]}</Badge><span className="text-copy/90">{result.reference}</span></div>
                {result.match && result.status !== 'verified' && <p className="mt-1 text-xs text-muted">Closest match: {ieeeReference(result.match)}</p>}
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-xs leading-5 text-subtle">"Not found" does not always mean fake (some books and reports are not on Crossref), but check every one by hand. AI tools often invent references that look real.</p>
      </Card>
    </div>
  )
}

import { useEffect, useState } from 'react'
import { GitCompare } from 'lucide-react'
import FilePicker from '../FilePicker'
import { Badge, Button, Card } from '../UI'
import { readError } from '../../lib/download'
import { ToolHeader } from './common'

function Side({ label, file, setFile, documentId, setDocumentId, documents, onError }) {
  return (
    <div className="space-y-2">
      <FilePicker files={file} label={label} onChange={(next) => { setFile(next); if (next) setDocumentId('') }} onError={onError} />
      {documents.length > 0 && (
        <select className="field-input field-shell w-full text-sm" onChange={(event) => { setDocumentId(event.target.value); if (event.target.value) setFile(null) }} value={documentId}>
          <option value="">…or pick from History</option>
          {documents.map((doc) => <option key={doc.id} value={doc.id}>{doc.title} ({doc.file_format}, {new Date(doc.created_at).toLocaleDateString()})</option>)}
        </select>
      )}
    </div>
  )
}

export default function CompareTool({ apiFetch, onError }) {
  const [oldFile, setOldFile] = useState(null)
  const [newFile, setNewFile] = useState(null)
  const [oldId, setOldId] = useState('')
  const [newId, setNewId] = useState('')
  const [documents, setDocuments] = useState([])
  const [result, setResult] = useState(null)
  const [onlyChanges, setOnlyChanges] = useState(true)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    apiFetch('/api/documents').then((response) => (response.ok ? response.json() : null)).then((payload) => {
      if (active && Array.isArray(payload)) setDocuments(payload.filter((doc) => ['docx', 'pdf'].includes(doc.file_format)))
    }).catch(() => {})
    return () => { active = false }
  }, [apiFetch])

  async function run() {
    setBusy(true)
    try {
      const formData = new FormData()
      if (oldFile) formData.append('old_file', oldFile)
      if (newFile) formData.append('new_file', newFile)
      formData.append('old_document_id', oldId)
      formData.append('new_document_id', newId)
      const response = await apiFetch('/api/compare', { method: 'POST', body: formData })
      if (!response.ok) throw new Error(await readError(response, 'Compare failed'))
      setResult(await response.json())
    } catch (error) {
      onError(error.message)
    } finally {
      setBusy(false)
    }
  }

  const rows = result ? result.rows.filter((row) => !onlyChanges || row.type !== 'same') : []
  return (
    <div className="space-y-5">
      <ToolHeader title="Compare two versions">See exactly what changed between two drafts, side by side: added text in green, removed text in red.</ToolHeader>
      <Card className="space-y-5 p-5">
        <div className="grid gap-5 md:grid-cols-2">
          <Side documentId={oldId} documents={documents} file={oldFile} label="Older version" onError={onError} setDocumentId={setOldId} setFile={setOldFile} />
          <Side documentId={newId} documents={documents} file={newFile} label="Newer version" onError={onError} setDocumentId={setNewId} setFile={setNewFile} />
        </div>
        <Button disabled={!(oldFile || oldId) || !(newFile || newId)} loading={busy} onClick={run} variant="primary"><GitCompare size={16} />Compare</Button>
      </Card>
      {result && (
        <Card className="p-5">
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <Badge tone="warning">{result.stats.changed} changed</Badge>
            <Badge tone="success">{result.stats.added} added</Badge>
            <Badge tone="danger">{result.stats.removed} removed</Badge>
            <Badge>{result.stats.same} unchanged</Badge>
            <span className="text-xs text-muted">{result.stats.old_words} → {result.stats.new_words} words</span>
            <label className="ml-auto flex items-center gap-2 text-xs text-muted"><input checked={onlyChanges} className="accent-accent" onChange={(event) => setOnlyChanges(event.target.checked)} type="checkbox" />Only show changes</label>
          </div>
          <div className="mb-2 grid grid-cols-2 gap-3 text-xs font-semibold uppercase tracking-[0.1em] text-subtle"><span>{result.old_name}</span><span>{result.new_name}</span></div>
          <div className="space-y-2">
            {rows.length === 0 && <p className="text-sm text-muted">The two versions are identical.</p>}
            {rows.map((row, index) => (
              <div className="grid grid-cols-2 gap-3 border-t border-line pt-2 text-sm leading-6" key={index}>
                <div className={row.type === 'removed' ? 'rounded bg-danger/10 p-1.5 text-copy' : 'p-1.5 text-copy/85'}>
                  {row.type === 'changed' ? row.segments.filter((s) => s.type !== 'added').map((s, i) => <span className={s.type === 'removed' ? 'rounded bg-danger/25 text-copy line-through decoration-danger/70' : ''} key={i}>{s.text}</span>) : row.old}
                </div>
                <div className={row.type === 'added' ? 'rounded bg-success/10 p-1.5 text-copy' : 'p-1.5 text-copy/85'}>
                  {row.type === 'changed' ? row.segments.filter((s) => s.type !== 'removed').map((s, i) => <span className={s.type === 'added' ? 'rounded bg-success/25 text-copy' : ''} key={i}>{s.text}</span>) : row.new}
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  )
}

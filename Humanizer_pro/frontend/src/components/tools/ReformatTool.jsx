import { useState } from 'react'
import { Wand2 } from 'lucide-react'
import FilePicker from '../FilePicker'
import { Button, Card } from '../UI'
import { downloadFrom, plural } from '../../lib/download'
import { FORMAT_OPTIONS, Segmented, ToolHeader } from './common'

const OUTPUTS = [{ id: 'docx', label: 'Word (.docx)' }, { id: 'pdf', label: 'PDF' }, { id: 'latex', label: 'LaTeX (Overleaf zip)' }]

export default function ReformatTool({ apiFetch, onError, onSuccess }) {
  const [file, setFile] = useState(null)
  const [publisherFormat, setPublisherFormat] = useState('ieee')
  const [output, setOutput] = useState('docx')
  const [busy, setBusy] = useState(false)
  const [summary, setSummary] = useState('')

  async function run() {
    setBusy(true)
    setSummary('')
    try {
      const formData = new FormData()
      formData.append('file', file)
      formData.append('publisher_format', publisherFormat)
      formData.append('output_format', output)
      const response = await downloadFrom(apiFetch, '/api/reformat', formData, `paper_${publisherFormat}.${output === 'latex' ? 'zip' : output}`)
      const count = (header) => Number(response.headers.get(header) || 0)
      const found = [plural(count('X-Sections-Found'), 'section'), plural(count('X-Figures-Found'), 'figure'), plural(count('X-Tables-Found'), 'table')].join(', ')
      setSummary(`Done: found ${found}. Open the file and check headings, figures and tables before submitting.`)
      onSuccess?.('Reformatted paper downloaded.')
    } catch (error) {
      onError(error.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-5">
      <ToolHeader title="Fix the format of your Word paper">Upload a paper you wrote in Word. It is rebuilt in the IEEE, ACM or Springer layout: two columns, correct margins, numbered headings, captions and references. Your words are copied exactly as written.</ToolHeader>
      <Card className="space-y-5 p-5">
        <FilePicker accept={['.docx']} files={file} hint="Word file (.docx). Put each heading on its own line." label="Your paper" onChange={setFile} onError={onError} />
        <div className="grid gap-5 md:grid-cols-2">
          <Segmented label="Layout" onChange={setPublisherFormat} options={FORMAT_OPTIONS} value={publisherFormat} />
          <Segmented label="Download as" onChange={setOutput} options={OUTPUTS} value={output} />
        </div>
        <Button disabled={!file} loading={busy} onClick={run} variant="primary"><Wand2 size={16} />Reformat and download</Button>
        {summary && <p className="text-sm text-success">{summary}</p>}
        <p className="text-xs leading-5 text-subtle">Tips: the first line should be the title, author details come next, and headings like "I. Introduction" or "Abstract" must each be on their own line. Captions should start with "Fig. 1." or "TABLE I".</p>
      </Card>
    </div>
  )
}

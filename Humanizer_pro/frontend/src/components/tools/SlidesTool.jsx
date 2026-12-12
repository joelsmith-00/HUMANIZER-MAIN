import { useState } from 'react'
import { LayoutTemplate, Presentation } from 'lucide-react'
import FilePicker from '../FilePicker'
import { Button, Card } from '../UI'
import { downloadFrom } from '../../lib/download'
import { ToolHeader } from './common'

export default function SlidesTool({ apiFetch, onError, onSuccess }) {
  const [file, setFile] = useState(null)
  const [presenter, setPresenter] = useState('')
  const [busy, setBusy] = useState('')

  async function make(kind) {
    setBusy(kind)
    try {
      const formData = new FormData()
      formData.append('file', file)
      if (kind === 'slides') formData.append('presenter', presenter)
      await downloadFrom(apiFetch, `/api/${kind}`, formData, kind === 'slides' ? 'slides.pptx' : 'poster.pdf')
      onSuccess?.(kind === 'slides' ? 'Slides downloaded. Open them in PowerPoint or Google Slides to adjust.' : 'Poster downloaded.')
    } catch (error) {
      onError(error.message)
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="space-y-5">
      <ToolHeader title="Slides and poster from your paper">Turn your finished paper into a presentation (16:9 PowerPoint) or a one-page conference poster (48 × 36 in, three columns). The bullet points are sentences taken from your paper, so edit them into your own speaking notes.</ToolHeader>
      <Card className="space-y-5 p-5">
        <FilePicker accept={['.docx', '.pdf']} files={file} hint="Your finished paper (.docx keeps figures and tables best)" label="Paper" onChange={setFile} onError={onError} />
        <label className="block max-w-md"><span className="mb-2 block text-sm font-semibold text-copy">Presenter name (optional)</span><input className="field-input field-shell w-full" maxLength={120} onChange={(event) => setPresenter(event.target.value)} placeholder="Shown on the first slide" value={presenter} /></label>
        <div className="flex flex-wrap gap-3">
          <Button disabled={!file || Boolean(busy)} loading={busy === 'slides'} onClick={() => make('slides')} variant="primary"><Presentation size={16} />Make slides (.pptx)</Button>
          <Button disabled={!file || Boolean(busy)} loading={busy === 'poster'} onClick={() => make('poster')}><LayoutTemplate size={16} />Make poster (PDF)</Button>
        </div>
      </Card>
    </div>
  )
}

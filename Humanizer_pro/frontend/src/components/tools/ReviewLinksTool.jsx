import { useCallback, useEffect, useState } from 'react'
import { Copy, ExternalLink, Link2, MessageSquare, Trash2 } from 'lucide-react'
import FilePicker from '../FilePicker'
import { Badge, Button, Card } from '../UI'
import { readError } from '../../lib/download'
import { ToolHeader } from './common'

function reviewUrl(token) {
  return `${window.location.origin}/review/${token}`
}

export default function ReviewLinksTool({ apiFetch, onError, onSuccess }) {
  const [file, setFile] = useState(null)
  const [title, setTitle] = useState('')
  const [days, setDays] = useState(14)
  const [reviews, setReviews] = useState([])
  const [open, setOpen] = useState(null)
  const [busy, setBusy] = useState('')

  const load = useCallback(async () => {
    try {
      const response = await apiFetch('/api/reviews')
      if (response.ok) setReviews((await response.json()).reviews)
    } catch {
      // the list is a convenience; errors show when the user acts
    }
  }, [apiFetch])

  useEffect(() => { load() }, [load])

  async function create() {
    setBusy('create')
    try {
      const formData = new FormData()
      formData.append('file', file)
      formData.append('title', title)
      formData.append('expires_days', String(days))
      const response = await apiFetch('/api/reviews', { method: 'POST', body: formData })
      if (!response.ok) throw new Error(await readError(response, 'Unable to create the link'))
      const created = await response.json()
      await navigator.clipboard?.writeText(reviewUrl(created.token)).catch(() => {})
      onSuccess?.('Review link created and copied. Send it to your guide.')
      setFile(null)
      setTitle('')
      load()
    } catch (error) {
      onError(error.message)
    } finally {
      setBusy('')
    }
  }

  async function show(review) {
    if (open?.id === review.id) { setOpen(null); return }
    const response = await apiFetch(`/api/reviews/${review.id}`)
    if (!response.ok) { onError(await readError(response, 'Unable to load comments')); return }
    setOpen({ id: review.id, ...(await response.json()) })
  }

  async function remove(review) {
    if (!window.confirm(`Delete the review link for "${review.title}"? Comments on it are deleted too.`)) return
    const response = await apiFetch(`/api/reviews/${review.id}`, { method: 'DELETE' })
    if (!response.ok) { onError(await readError(response, 'Unable to delete')); return }
    if (open?.id === review.id) setOpen(null)
    load()
  }

  return (
    <div className="space-y-5">
      <ToolHeader title="Guide review links">Share a read-only copy of your paper with your guide or teacher. They open the link without an account and leave comments on any paragraph. Links expire automatically.</ToolHeader>
      <Card className="space-y-4 p-5">
        <FilePicker files={file} label="Paper to share" onChange={setFile} onError={onError} />
        <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_9rem]">
          <label className="block"><span className="mb-2 block text-sm font-semibold text-copy">Title shown to your guide</span><input className="field-input field-shell w-full" maxLength={200} onChange={(event) => setTitle(event.target.value)} placeholder="e.g. Final year paper, draft 2" value={title} /></label>
          <label className="block"><span className="mb-2 block text-sm font-semibold text-copy">Expires after</span><select className="field-input field-shell w-full" onChange={(event) => setDays(Number(event.target.value))} value={days}>{[3, 7, 14, 30, 60].map((d) => <option key={d} value={d}>{d} days</option>)}</select></label>
        </div>
        <Button disabled={!file} loading={busy === 'create'} onClick={create} variant="primary"><Link2 size={16} />Create link</Button>
        <p className="text-xs leading-5 text-subtle">Anyone with the link can read the paper and comment until it expires, so share it only with your guide.</p>
      </Card>
      {reviews.length > 0 && (
        <Card className="p-5">
          <h3 className="mb-3 text-sm font-semibold text-copy">Your links</h3>
          <ul className="space-y-3">
            {reviews.map((review) => {
              const expired = review.expires_at && new Date(review.expires_at) < new Date()
              return (
                <li className="rounded-control border border-line bg-background/40 p-3" key={review.id}>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="min-w-0 flex-1 truncate text-sm font-semibold text-copy">{review.title}</span>
                    <Badge tone={review.comment_count ? 'accent' : 'neutral'}><MessageSquare size={12} />{review.comment_count || 0}</Badge>
                    <Badge tone={expired ? 'danger' : 'neutral'}>{expired ? 'Expired' : `Until ${new Date(review.expires_at).toLocaleDateString()}`}</Badge>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <Button className="!min-h-8 !px-2.5 text-xs" onClick={() => navigator.clipboard?.writeText(reviewUrl(review.token))}><Copy size={13} />Copy link</Button>
                    <a className="inline-flex min-h-8 items-center gap-1.5 rounded-control border border-line px-2.5 text-xs font-semibold text-copy hover:bg-white/[0.06]" href={reviewUrl(review.token)} rel="noreferrer" target="_blank"><ExternalLink size={13} />Open</a>
                    <Button className="!min-h-8 !px-2.5 text-xs" onClick={() => show(review)}>{open?.id === review.id ? 'Hide comments' : 'Show comments'}</Button>
                    <Button className="!min-h-8 !px-2.5 text-xs" onClick={() => remove(review)} variant="ghost"><Trash2 size={13} />Delete</Button>
                  </div>
                  {open?.id === review.id && (
                    <div className="mt-3 space-y-2 border-t border-line pt-3">
                      {open.comments.length === 0 && <p className="text-sm text-muted">No comments yet.</p>}
                      {open.comments.map((comment) => (
                        <div className="text-sm" key={comment.id}>
                          <p className="text-xs text-subtle">{comment.author_name} on paragraph {comment.paragraph_index + 1}: “{(open.paragraphs[comment.paragraph_index] || '').slice(0, 80)}…”</p>
                          <p className="text-copy">{comment.body}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        </Card>
      )}
    </div>
  )
}

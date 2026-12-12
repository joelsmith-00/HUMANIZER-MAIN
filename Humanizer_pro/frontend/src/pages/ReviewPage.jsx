import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { MessageSquare, Send, Sparkles } from 'lucide-react'
import { API_BASE_URL } from '../lib/api'

/** Public page a guide opens from a share link. No login; read-only paper with paragraph comments. */
export default function ReviewPage() {
  const { token } = useParams()
  const [review, setReview] = useState(null)
  const [error, setError] = useState('')
  const [activeIndex, setActiveIndex] = useState(null)
  const [name, setName] = useState(() => window.localStorage.getItem('humanizer.reviewer') || '')
  const [body, setBody] = useState('')
  const [sending, setSending] = useState(false)

  useEffect(() => {
    let active = true
    fetch(`${API_BASE_URL}/api/review/${encodeURIComponent(token)}`)
      .then(async (response) => {
        const payload = await response.json().catch(() => ({}))
        if (!response.ok) throw new Error(payload.message || payload.detail || 'This review link is invalid or has expired.')
        if (active) setReview(payload)
      })
      .catch((requestError) => active && setError(requestError.message))
    return () => { active = false }
  }, [token])

  async function send(event) {
    event.preventDefault()
    if (!body.trim() || activeIndex === null) return
    setSending(true)
    try {
      window.localStorage.setItem('humanizer.reviewer', name)
      const response = await fetch(`${API_BASE_URL}/api/review/${encodeURIComponent(token)}/comments`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ paragraph_index: activeIndex, author_name: name, body }),
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.message || payload.detail || 'Unable to save the comment.')
      setReview({ ...review, comments: [...review.comments, payload] })
      setBody('')
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setSending(false)
    }
  }

  const commentsFor = (index) => (review?.comments || []).filter((comment) => comment.paragraph_index === index)

  return (
    <div className="app-background min-h-screen">
      <div className="mx-auto max-w-4xl px-4 py-8 sm:px-6">
        <header className="mb-8 flex items-center gap-3 border-b border-line pb-4">
          <span className="brand-mark"><Sparkles size={18} /></span>
          <div><p className="font-display text-sm font-bold text-copy">Humanizer <span className="text-accent">Pro</span></p><p className="text-[10px] font-semibold uppercase tracking-[0.17em] text-subtle">Guide review</p></div>
        </header>
        {error && <p className="mb-4 rounded-control border border-danger/30 bg-danger/10 p-3 text-sm text-danger" role="alert">{error}</p>}
        {!review && !error && <p className="text-sm text-muted">Loading…</p>}
        {review && (
          <>
            <h1 className="font-display text-2xl font-semibold text-copy sm:text-3xl">{review.title}</h1>
            <p className="mt-2 text-sm text-muted">Click any paragraph to comment on it. {review.expires_at && `This link works until ${new Date(review.expires_at).toLocaleDateString()}.`}</p>
            <label className="mt-5 block max-w-sm"><span className="mb-1 block text-xs font-semibold text-muted">Your name (shown with your comments)</span><input className="field-input field-shell w-full" maxLength={80} onChange={(event) => setName(event.target.value)} placeholder="e.g. Dr. Priya (Guide)" value={name} /></label>
            <article className="mt-6 space-y-2">
              {review.paragraphs.map((paragraph, index) => {
                const comments = commentsFor(index)
                const active = activeIndex === index
                return (
                  <div className={`rounded-control border p-3 transition ${active ? 'border-accent/50 bg-accent/[0.05]' : 'border-transparent hover:border-line hover:bg-white/[0.02]'}`} key={index}>
                    <button className="w-full text-left text-[15px] leading-7 text-copy/90" onClick={() => setActiveIndex(active ? null : index)} type="button">
                      {paragraph}
                      {comments.length > 0 && <span className="ml-2 inline-flex items-center gap-1 rounded-full bg-accent/15 px-2 align-middle text-[11px] font-semibold text-accent"><MessageSquare size={11} />{comments.length}</span>}
                    </button>
                    {(active || comments.length > 0) && (
                      <div className="mt-2 space-y-2 border-l-2 border-accent/40 pl-3">
                        {comments.map((comment) => <p className="text-sm text-copy" key={comment.id}><span className="font-semibold text-accent">{comment.author_name}:</span> {comment.body}</p>)}
                        {active && (
                          <form className="flex flex-col gap-2 sm:flex-row" onSubmit={send}>
                            <textarea autoFocus className="min-h-20 flex-1 rounded-control border border-line bg-background/45 p-2 text-sm text-copy outline-none focus:border-accent/60" maxLength={2000} onChange={(event) => setBody(event.target.value)} placeholder="Write a comment for the student" value={body} />
                            <button className="inline-flex min-h-10 items-center justify-center gap-2 self-end rounded-control border border-accent/80 bg-accent px-4 text-sm font-semibold text-ink disabled:opacity-50" disabled={!body.trim() || sending} type="submit"><Send size={14} />{sending ? 'Saving…' : 'Comment'}</button>
                          </form>
                        )}
                      </div>
                    )}
                  </div>
                )
              })}
            </article>
          </>
        )}
      </div>
    </div>
  )
}

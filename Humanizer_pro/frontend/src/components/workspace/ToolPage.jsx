import { Suspense, useState } from 'react'
import { Skeleton, Toast } from '../UI'

/** Wraps one of the smaller tools as its own workspace tab. */
export default function ToolPage({ component: Tool, apiFetch, intro }) {
  const [message, setMessage] = useState({ text: '', tone: 'danger' })
  return (
    <section className="fade-slide mx-auto w-full max-w-5xl">
      <Toast message={message.text} onDismiss={() => setMessage({ text: '', tone: 'danger' })} tone={message.tone} />
      {intro && <p className="mb-5 max-w-3xl text-sm leading-6 text-muted">{intro}</p>}
      <div className="tool-surface">
        <Suspense fallback={<div className="space-y-3"><Skeleton className="h-8 w-1/2" /><Skeleton className="h-40 w-full" /></div>}>
          <Tool apiFetch={apiFetch} onError={(text) => setMessage({ text, tone: 'danger' })} onSuccess={(text) => setMessage({ text, tone: 'success' })} />
        </Suspense>
      </div>
    </section>
  )
}

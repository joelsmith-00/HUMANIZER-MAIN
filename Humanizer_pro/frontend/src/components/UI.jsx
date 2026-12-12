import { AlertCircle, Check, CheckCircle2, LoaderCircle, X } from 'lucide-react'

const BUTTON_STYLES = {
  primary: 'border border-accent/80 bg-accent text-ink shadow-glow hover:bg-accent-bright disabled:border-white/10 disabled:bg-white/10 disabled:text-white/35',
  secondary: 'border border-line bg-white/[0.035] text-copy hover:border-line-strong hover:bg-white/[0.07] disabled:opacity-45',
  ghost: 'border border-transparent text-muted hover:bg-white/[0.06] hover:text-copy disabled:opacity-45',
}

export function Button({ variant = 'secondary', loading = false, className = '', children, disabled, type = 'button', ...props }) {
  return (
    <button
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-control px-4 py-2.5 text-sm font-semibold transition duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:cursor-not-allowed ${BUTTON_STYLES[variant]} ${className}`}
      disabled={disabled || loading}
      type={type}
      {...props}
    >
      {loading && <LoaderCircle aria-hidden="true" className="animate-spin" size={16} />}
      {children}
    </button>
  )
}

export function Card({ elevated = false, className = '', children, ...props }) {
  return (
    <div className={`glass-panel rounded-panel border border-line ${elevated ? 'bg-surface-elevated/95 shadow-panel' : ''} ${className}`} {...props}>
      {children}
    </div>
  )
}

const BADGE_STYLES = {
  neutral: 'border-line bg-white/[0.045] text-muted',
  success: 'border-success/20 bg-success/10 text-success',
  warning: 'border-warning/25 bg-warning/10 text-warning',
  danger: 'border-danger/25 bg-danger/10 text-danger',
  accent: 'border-accent/25 bg-accent/10 text-accent',
}

export function Badge({ tone = 'neutral', className = '', children, ...props }) {
  return (
    <span className={`inline-flex min-h-7 items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold ${BADGE_STYLES[tone]} ${className}`} {...props}>
      {children}
    </span>
  )
}

const ERROR_HINTS = {
  LLM_RATE_LIMIT: 'The AI service is busy; retry in a minute.',
  LLM_UNAVAILABLE: 'The AI service is unavailable; check the server configuration and retry.',
  LLM_BAD_OUTPUT: 'The AI returned an unusable response; try Light intensity.',
  ALL_REWRITES_REJECTED: 'No rewrite passed the quality checks; try Light intensity.',
  PDF_EDIT_FAILED: 'The PDF could not be edited in place; try DOCX output.',
  CONVERSION_FAILED: 'The requested format conversion failed; try the original format.',
  FILE_TOO_LARGE: 'Use a file smaller than 25 MB.',
  TIMEOUT: 'The document took too long; try fewer paragraphs or Light intensity.',
}

export function Toast({ message, tone = 'danger', details, onDismiss }) {
  if (!message) return null
  const success = tone === 'success'
  return (
    <div aria-live={success ? 'polite' : 'assertive'} className={`toast-in fixed right-4 top-4 z-[80] flex w-[min(28rem,calc(100vw-2rem))] items-start gap-3 rounded-panel border bg-surface-elevated/95 p-4 text-sm text-copy shadow-panel backdrop-blur-xl ${success ? 'border-success/25' : 'border-danger/25'}`} role={success ? 'status' : 'alert'}>
      {success ? <CheckCircle2 className="mt-0.5 shrink-0 text-success" size={17} /> : <AlertCircle className="mt-0.5 shrink-0 text-danger" size={17} />}
      <div className="min-w-0 flex-1 leading-5"><p>{message}</p>{details?.error_code && <p className="mt-1 text-[10px] text-muted">{ERROR_HINTS[details.error_code] || 'Retry the request or contact support.'} Code: {details.error_code} · Request: {details.request_id || 'unavailable'}</p>}</div>
      <button aria-label="Dismiss notification" className="grid min-h-8 min-w-8 place-items-center rounded-control text-muted transition hover:bg-white/10 hover:text-copy focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent" onClick={onDismiss} type="button">
        <X size={15} />
      </button>
    </div>
  )
}

export function Skeleton({ className = '' }) {
  return <span aria-hidden="true" className={`block animate-pulse rounded-control bg-white/[0.075] ${className}`} />
}

export function ProgressStepper({ stage }) {
  const steps = [
    { id: 'upload', label: 'Upload' },
    { id: 'review', label: 'Report' },
    { id: 'progress', label: 'Progress' },
    { id: 'result', label: 'Result' },
  ]
  const current = steps.findIndex((step) => step.id === stage)
  return (
    <nav aria-label="Workflow progress" className="flex items-center gap-1 sm:gap-3">
      {steps.map((step, index) => {
        const complete = index < current
        const active = index === current
        return (
          <div className="flex items-center gap-1 sm:gap-3" key={step.id}>
            <div aria-current={active ? 'step' : undefined} className={`flex items-center gap-2 rounded-full px-1.5 py-1 text-[11px] font-semibold sm:px-2.5 ${active ? 'bg-accent/[0.09] text-copy' : complete ? 'text-accent' : 'text-subtle'}`}>
              <span className={`grid h-7 w-7 place-items-center rounded-full border text-[10px] ${active ? 'border-accent/60 bg-accent text-ink' : complete ? 'border-accent/35 bg-accent/10' : 'border-line bg-white/[0.02]'}`}>
                {complete ? <Check size={13} strokeWidth={2.5} /> : `0${index + 1}`}
              </span>
              <span className="hidden sm:inline">{step.label}</span>
            </div>
            {index < steps.length - 1 && <span aria-hidden="true" className={`h-px w-3 sm:w-8 ${complete ? 'bg-accent/45' : 'bg-line'}`} />}
          </div>
        )
      })}
    </nav>
  )
}

export const TEXTAREA = 'w-full resize-y rounded-control border border-line bg-background/45 p-3 text-sm leading-6 text-copy outline-none placeholder:text-subtle focus:border-accent/60 focus:ring-2 focus:ring-accent/15'

export function ToolHeader({ title, children }) {
  return (
    <div className="mb-5">
      <h2 className="font-display text-xl font-semibold text-copy">{title}</h2>
      {children && <p className="mt-1.5 max-w-3xl text-sm leading-6 text-muted">{children}</p>}
    </div>
  )
}

export function Segmented({ options, value, onChange, label }) {
  return (
    <fieldset>
      {label && <legend className="mb-2 block text-sm font-semibold text-copy">{label}</legend>}
      <div className="flex flex-wrap gap-2">
        {options.map((option) => (
          <button aria-pressed={value === option.id} className={`min-h-10 rounded-control border px-3.5 text-sm font-semibold transition ${value === option.id ? 'border-accent/70 bg-accent text-ink' : 'border-line text-muted hover:text-copy'}`} key={option.id} onClick={() => onChange(option.id)} type="button">{option.label}</button>
        ))}
      </div>
    </fieldset>
  )
}

export const FORMAT_OPTIONS = [
  { id: 'ieee', label: 'IEEE' },
  { id: 'acm', label: 'ACM' },
  { id: 'springer', label: 'Springer' },
]

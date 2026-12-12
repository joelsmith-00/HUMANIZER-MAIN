import { useRef } from 'react'
import { FileText, Upload, X } from 'lucide-react'

/** Compact file input with a configurable list of extensions. Supports several files with `multiple`. */
export default function FilePicker({ label, hint, accept = ['.docx', '.pdf', '.txt'], multiple = false, max = 10, files, onChange, onError }) {
  const inputRef = useRef(null)
  const list = multiple ? files || [] : files ? [files] : []

  function choose(fileList) {
    const chosen = [...(fileList || [])]
    const bad = chosen.find((file) => !accept.includes(file.name.slice(file.name.lastIndexOf('.')).toLowerCase()))
    if (bad) {
      onError?.(`${bad.name}: choose a ${accept.join(', ')} file.`)
      if (inputRef.current) inputRef.current.value = ''
      return
    }
    onError?.('')
    if (multiple) onChange([...list, ...chosen].slice(0, max))
    else onChange(chosen[0] || null)
    if (inputRef.current) inputRef.current.value = ''
  }

  function remove(index) {
    if (multiple) onChange(list.filter((_, position) => position !== index))
    else onChange(null)
  }

  return (
    <div>
      {label && <span className="mb-2 block text-sm font-semibold text-copy">{label}</span>}
      <div
        className="flex flex-col gap-3 rounded-control border border-dashed border-line-strong bg-background/40 p-3 sm:flex-row sm:items-center"
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => { event.preventDefault(); choose(event.dataTransfer.files) }}
      >
        <input accept={accept.join(',')} className="sr-only" multiple={multiple} onChange={(event) => choose(event.target.files)} ref={inputRef} type="file" />
        <button className="inline-flex min-h-10 items-center justify-center gap-2 rounded-control border border-line bg-white/[0.035] px-3 text-sm font-semibold text-copy hover:bg-white/[0.07]" onClick={() => inputRef.current?.click()} type="button">
          <Upload size={15} />{multiple ? 'Add files' : list.length ? 'Replace file' : 'Choose file'}
        </button>
        <div className="flex min-w-0 flex-1 flex-wrap gap-2">
          {list.length === 0 && <span className="text-xs text-subtle">{hint || `Drop a ${accept.join(' / ')} file here`}</span>}
          {list.map((file, index) => (
            <span className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-line bg-white/[0.04] py-1 pl-2.5 pr-1 text-xs text-copy" key={`${file.name}-${index}`}>
              <FileText className="shrink-0 text-accent" size={13} />
              <span className="truncate">{file.name}</span>
              <button aria-label={`Remove ${file.name}`} className="grid h-5 w-5 place-items-center rounded-full text-muted hover:bg-white/10 hover:text-copy" onClick={() => remove(index)} type="button"><X size={12} /></button>
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}

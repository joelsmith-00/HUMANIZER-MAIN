import { useEffect, useState } from 'react'
import { ArrowRight, BookMarked, Check, ClipboardCheck, Combine, FilePlus2, FileSearch, GitCompare, Hash, LayoutTemplate, Link2, ListChecks, PenLine, RotateCw, ScanText, Scissors, Timer, Trash2, Wand2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ScrollReveal } from './HomeSections'

const GROUPS = [
  {
    id: 'check',
    label: 'Check',
    blurb: 'Find what needs fixing before your guide or reviewer does.',
    tools: [
      { icon: ScanText, name: 'Analyze & Humanize' },
      { icon: FileSearch, name: 'Paper Report' },
      { icon: ClipboardCheck, name: 'Format Check' },
      { icon: PenLine, name: 'Writing & grammar' },
      { icon: BookMarked, name: 'Citations' },
    ],
    preview: 'report',
  },
  {
    id: 'create',
    label: 'Create',
    blurb: 'Turn your work into a formatted paper, slides and a poster.',
    tools: [
      { icon: FilePlus2, name: 'Generate Paper' },
      { icon: Wand2, name: 'Reformat Word paper' },
      { icon: LayoutTemplate, name: 'Slides & poster' },
    ],
    preview: 'create',
  },
  {
    id: 'pdf',
    label: 'PDF Tools',
    blurb: 'Merge, split, add, remove, rotate and reorder pages, plus page numbers, watermarks and compression.',
    tools: [
      { icon: Combine, name: 'Merge PDFs' },
      { icon: Trash2, name: 'Remove pages' },
      { icon: Scissors, name: 'Split PDF' },
      { icon: RotateCw, name: 'Rotate & reorder' },
      { icon: Hash, name: 'Page numbers' },
    ],
    preview: 'pdf',
  },
  {
    id: 'collaborate',
    label: 'Collaborate',
    blurb: 'Work with your team and your guide in one place.',
    tools: [
      { icon: GitCompare, name: 'Compare versions' },
      { icon: Link2, name: 'Guide review links' },
      { icon: ListChecks, name: 'Team & checklist' },
    ],
    preview: 'collab',
  },
]

function PreviewReport() {
  return (
    <div className="explorer-preview-body">
      {[['Abstract', 71, 'warning'], ['Introduction', 18, 'success'], ['Related Work', 32, 'danger'], ['Methodology', 22, 'success']].map(([name, value, tone], index) => (
        <div className="explorer-bar" key={name} style={{ '--delay': `${index * 90}ms` }}>
          <span>{name}</span><span className="explorer-bar-track"><span className={`explorer-bar-fill explorer-${tone}`} style={{ '--value': `${value}%` }} /></span><span className="font-mono">{value}%</span>
        </div>
      ))}
    </div>
  )
}

function PreviewCreate() {
  return (
    <div className="explorer-preview-body grid max-w-md grid-cols-3 gap-3">
      {['IEEE paper', 'Slides', 'Poster'].map((name, index) => (
        <div className="explorer-doc" key={name} style={{ '--delay': `${index * 120}ms` }}>
          <span className="explorer-doc-page">{Array.from({ length: index === 1 ? 3 : 6 }, (_, line) => <span key={line} style={{ width: `${60 + ((line * 17) % 40)}%` }} />)}</span>
          <span className="mt-2 block text-center text-[11px] font-semibold text-copy">{name}</span>
        </div>
      ))}
    </div>
  )
}

function PreviewPdf() {
  return (
    <div className="explorer-preview-body">
      <div className="grid max-w-lg grid-cols-5 gap-2">
        {[1, 2, 3, 4, 5].map((page, index) => (
          <span className={`explorer-page ${page === 3 ? 'explorer-page-removed' : ''}`} key={page} style={{ '--delay': `${index * 80}ms` }}>
            <span className="explorer-page-lines"><span /><span /><span /></span>
            <span className="explorer-page-number">{page}</span>
            {page === 3 && <span className="explorer-page-x"><Trash2 size={11} /></span>}
          </span>
        ))}
      </div>
      <p className="mt-3 flex items-center gap-2 text-xs text-muted"><Check className="text-success" size={14} /> Page 3 removed · 4 pages · downloaded</p>
    </div>
  )
}

function PreviewCollab() {
  return (
    <div className="explorer-preview-body space-y-2">
      {[['Priya', 'Introduction', 'Done'], ['Arun', 'Methodology', 'In review'], ['You', 'Results', 'Writing']].map(([who, section, status], index) => (
        <div className="explorer-row" key={who} style={{ '--delay': `${index * 100}ms` }}>
          <span className="user-avatar">{who.charAt(0)}</span>
          <span className="min-w-0 flex-1"><span className="block text-xs font-semibold text-copy">{section}</span><span className="block text-[11px] text-subtle">{who}</span></span>
          <span className={`explorer-status ${status === 'Done' ? 'explorer-status-done' : ''}`}>{status}</span>
        </div>
      ))}
    </div>
  )
}

const PREVIEWS = { report: PreviewReport, create: PreviewCreate, pdf: PreviewPdf, collab: PreviewCollab }

export function ToolsExplorerSection() {
  const [active, setActive] = useState(0)
  const [paused, setPaused] = useState(false)

  useEffect(() => {
    if (paused || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return undefined
    const timer = window.setInterval(() => setActive((current) => (current + 1) % GROUPS.length), 5200)
    return () => window.clearInterval(timer)
  }, [paused])

  const group = GROUPS[active]
  const Preview = PREVIEWS[group.preview]

  return (
    <section className="home-section" id="workspace">
      <div className="home-container">
        <ScrollReveal className="section-heading-wrap"><p className="home-eyebrow">The workspace</p><h2 className="home-heading">Every tool has <span className="text-gradient">its own tab.</span></h2><p className="home-lede">A clean sidebar groups the tools by what you are doing, so you always know where to go next.</p></ScrollReveal>
        <ScrollReveal className="explorer mt-10" delay={80}>
          <div className="explorer-tabs" onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)} role="tablist" aria-label="Tool groups">
            {GROUPS.map((item, index) => (
              <button aria-selected={index === active} className={`explorer-tab ${index === active ? 'explorer-tab-active' : ''}`} key={item.id} onClick={() => { setActive(index); setPaused(true) }} role="tab" type="button">
                <span className="explorer-tab-label">{item.label}</span>
                <span className="explorer-tab-count">{item.tools.length} tools</span>
                {index === active && !paused && <span aria-hidden="true" className="explorer-tab-timer" />}
              </button>
            ))}
          </div>
          <div className="explorer-window" role="tabpanel">
            <div className="explorer-window-bar"><span /><span /><span /><p>humanizer-pro / app / {group.id}</p></div>
            <div className="explorer-window-body">
              <aside className="explorer-side">
                {GROUPS.map((item, index) => (
                  <div className={`explorer-side-group ${index === active ? 'explorer-side-group-active' : ''}`} key={item.id}>
                    <p>{item.label}</p>
                    {index === active && item.tools.map(({ icon: Icon, name }, toolIndex) => <span className={`explorer-side-link ${toolIndex === 0 ? 'explorer-side-link-active' : ''}`} key={name}><Icon size={13} />{name}</span>)}
                  </div>
                ))}
              </aside>
              <div className="explorer-main" key={group.id}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-display text-lg font-bold text-copy">{group.tools[0].name}</p>
                  <span className="explorer-chip"><Timer size={12} /> 3 of 3 uses left this hour</span>
                </div>
                <p className="mt-1 max-w-md text-sm leading-6 text-muted">{group.blurb}</p>
                <Preview />
              </div>
            </div>
          </div>
        </ScrollReveal>
      </div>
    </section>
  )
}

/* A small live meter: uses tick down, the limit is reached, then it refills, on a loop. */
function UsageMeterDemo() {
  const [left, setLeft] = useState(3)
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return undefined
    const timer = window.setInterval(() => setLeft((value) => (value === 0 ? 3 : value - 1)), 1600)
    return () => window.clearInterval(timer)
  }, [])
  return (
    <div aria-hidden="true" className={`usage-demo ${left === 0 ? 'usage-demo-empty' : ''}`}>
      <span className="usage-demo-pips">{[0, 1, 2].map((index) => <span className={index < left ? 'usage-demo-pip-on' : ''} key={index} />)}</span>
      <span className="usage-demo-text">{left === 0 ? 'Limit reached · refills in 60 min' : `${left} of 3 uses left this hour`}</span>
    </div>
  )
}

export function FairUseSection() {
  const points = ['Every tool, free for students', '3 uses of each tool per hour', 'Failed attempts never count', 'Your papers stay private']
  return (
    <section className="home-container py-6 sm:py-10">
      <ScrollReveal>
        <div className="fair-use">
          <div className="max-w-xl">
            <p className="home-eyebrow">Fair use</p>
            <h2 className="mt-3 font-display text-2xl font-bold tracking-tight text-copy sm:text-3xl">Free to use, with a fair hourly limit.</h2>
            <p className="mt-3 text-sm leading-6 text-muted">Each tool can be used 3 times an hour per student, so the service stays fast for everyone. The counter on every tab shows how many uses you have left.</p>
            <UsageMeterDemo />
          </div>
          <ul className="fair-use-list">
            {points.map((point) => <li key={point}><span className="fair-use-check"><Check size={13} /></span>{point}</li>)}
          </ul>
          <Link className="fair-use-cta" to="/app">Start now <ArrowRight size={15} /></Link>
        </div>
      </ScrollReveal>
    </section>
  )
}


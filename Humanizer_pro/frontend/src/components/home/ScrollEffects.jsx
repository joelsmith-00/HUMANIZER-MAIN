import { useEffect, useRef, useState } from 'react'
import { BookMarked, Check, Download, FileCode2, FileSearch, FileText, Quote, ScanText, Upload } from 'lucide-react'
import { ScrollReveal } from './HomeSections'

function reducedMotion() {
  return typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

/* A thin bar at the top of the page that fills as you scroll, plus a CSS variable
   (--hero-shift) the hero uses for a light parallax. */
export function ScrollProgress() {
  const barRef = useRef(null)
  useEffect(() => {
    const root = document.documentElement
    const reduced = reducedMotion()
    let frame = 0
    const update = () => {
      frame = 0
      const max = root.scrollHeight - window.innerHeight
      const progress = max > 0 ? Math.min(1, window.scrollY / max) : 0
      if (barRef.current) barRef.current.style.transform = `scaleX(${progress})`
      if (!reduced) root.style.setProperty('--hero-shift', `${Math.min(window.scrollY, 900)}px`)
      root.style.setProperty('--hero-fade', String(Math.max(0, 1 - window.scrollY / 220)))
      root.style.setProperty('--scroll', progress.toFixed(4))
    }
    const onScroll = () => { if (!frame) frame = requestAnimationFrame(update) }
    update()
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onScroll)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onScroll)
      root.style.removeProperty('--hero-shift')
      root.style.removeProperty('--hero-fade')
      root.style.removeProperty('--scroll')
    }
  }, [])
  return <div aria-hidden="true" className="scroll-progress"><span ref={barRef} /></div>
}

/* Soft glowing shapes behind the whole page. They drift on their own and shift colour and
   position as you scroll (driven by the --scroll variable above). */
export function AmbientBackdrop() {
  return (
    <div aria-hidden="true" className="ambient">
      <span className="ambient-orb ambient-orb-a" />
      <span className="ambient-orb ambient-orb-b" />
      <span className="ambient-orb ambient-orb-c" />
      <span className="ambient-noise" />
    </div>
  )
}

const RAIL = [
  { id: 'top', label: 'Start' },
  { id: 'features', label: 'Features' },
  { id: 'workspace', label: 'Workspace' },
  { id: 'report', label: 'Paper Report' },
  { id: 'how-it-works', label: 'How it works' },
  { id: 'faq', label: 'FAQ' },
]

/* Dots on the right edge (wide screens): one per section, the current one lit, click to jump. */
export function SectionRail() {
  const [active, setActive] = useState('top')
  useEffect(() => {
    if (!('IntersectionObserver' in window)) return undefined
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => { if (entry.isIntersecting) setActive(entry.target.id) })
    }, { rootMargin: '-45% 0px -50% 0px' })
    RAIL.forEach(({ id }) => { const element = document.getElementById(id); if (element) observer.observe(element) })
    return () => observer.disconnect()
  }, [])
  const index = Math.max(0, RAIL.findIndex((item) => item.id === active))
  return (
    <nav aria-label="Page sections" className="section-rail">
      <span aria-hidden="true" className="section-rail-track"><span style={{ transform: `scaleY(${index / (RAIL.length - 1)})` }} /></span>
      {RAIL.map((item) => (
        <a aria-current={active === item.id ? 'true' : undefined} className={`section-rail-dot ${active === item.id ? 'section-rail-active' : ''}`} href={`#${item.id}`} key={item.id}>
          <span className="section-rail-label">{item.label}</span>
        </a>
      ))}
    </nav>
  )
}

/* A thin line between sections that draws itself when it scrolls into view, with a light running along it. */
export function SectionDivider() {
  const ref = useRef(null)
  useEffect(() => {
    const element = ref.current
    if (!element) return undefined
    if (reducedMotion() || !('IntersectionObserver' in window)) { element.classList.add('divider-visible'); return undefined }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) { element.classList.add('divider-visible'); observer.disconnect() }
    }, { threshold: 1 })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return <div aria-hidden="true" className="section-divider home-container" ref={ref}><span className="section-divider-line" /><span className="section-divider-spark" /></div>
}

/* The animated mouse at the bottom of the hero. */
export function ScrollCue({ target = '#features' }) {
  return (
    <a aria-label="Scroll down to features" className="scroll-cue" href={target}>
      <span className="scroll-cue-mouse"><span className="scroll-cue-wheel" /></span>
      <span className="scroll-cue-label">Scroll</span>
    </a>
  )
}

const STORY = [
  { icon: Upload, number: '01', title: 'Upload your paper', body: 'Drop in a .pdf, .docx or .txt. Add the papers and websites you used if you want a similarity check against them.' },
  { icon: ScanText, number: '02', title: 'Every section is checked', body: 'Each section is scored for AI-like writing, compared with your sources, and checked for missing citations and conference format rules.' },
  { icon: Download, number: '03', title: 'Revise and export', body: 'Fix what is flagged in your own words, download the report as a PDF, and export your paper as Word, PDF or LaTeX.' },
]

/* "How it works": the steps scroll past while the picture on the left stays in place
   and changes to match the step in the middle of the screen. */
export function ScrollStorySection() {
  const [active, setActive] = useState(0)
  const [progress, setProgress] = useState(0)
  const sectionRef = useRef(null)
  const stepRefs = useRef([])

  useEffect(() => {
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) setActive(Number(entry.target.dataset.step))
      })
    }, { rootMargin: '-45% 0px -45% 0px' })
    stepRefs.current.forEach((step) => step && observer.observe(step))

    let frame = 0
    const update = () => {
      frame = 0
      const section = sectionRef.current
      if (!section) return
      const rect = section.getBoundingClientRect()
      const total = rect.height - window.innerHeight * 0.5
      const passed = window.innerHeight * 0.5 - rect.top
      setProgress(Math.max(0, Math.min(1, passed / Math.max(total, 1))))
    }
    const onScroll = () => { if (!frame) frame = requestAnimationFrame(update) }
    update()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      observer.disconnect()
      cancelAnimationFrame(frame)
      window.removeEventListener('scroll', onScroll)
    }
  }, [])

  return (
    <section className="home-section" id="how-it-works">
      <div className="home-container">
        <ScrollReveal className="section-heading-wrap"><p className="home-eyebrow">How it works</p><h2 className="home-heading">Three steps. <span className="text-gradient">You stay in control.</span></h2><p className="home-lede">Keep scrolling to see each step. The tools point things out; the writing stays yours.</p></ScrollReveal>
        <div className="story-layout mt-12" ref={sectionRef}>
          <div className="story-sticky">
            <div className="story-visual">
              <StoryUpload visible={active === 0} />
              <StoryCheck visible={active === 1} />
              <StoryExport visible={active === 2} />
              <div className="story-dots">{STORY.map((step, index) => <span className={index === active ? 'story-dot-active' : ''} key={step.number} />)}</div>
            </div>
          </div>
          <div className="story-steps">
            <span aria-hidden="true" className="story-rail"><span style={{ transform: `scaleY(${progress})` }} /></span>
            {STORY.map(({ icon: Icon, number, title, body }, index) => (
              <article className={`story-step ${index === active ? 'story-step-active' : ''}`} data-step={index} key={number} ref={(element) => { stepRefs.current[index] = element }}>
                <span className="story-step-marker"><Icon size={18} strokeWidth={1.8} /></span>
                <p className="story-step-number">Step {number}</p>
                <h3 className="story-step-title">{title}</h3>
                <p className="story-step-body">{body}</p>
                <div className="story-step-mobile">{index === 0 ? <StoryUpload visible /> : index === 1 ? <StoryCheck visible /> : <StoryExport visible />}</div>
              </article>
            ))}
          </div>
        </div>
      </div>
    </section>
  )
}

function StoryUpload({ visible }) {
  return (
    <div aria-hidden={!visible} className={`story-scene ${visible ? 'story-scene-in' : ''}`}>
      <div className="story-drop">
        <span className="story-drop-icon"><Upload size={22} /></span>
        <p className="mt-3 text-sm font-semibold text-copy">Drop your paper here</p>
        <p className="mt-1 text-xs text-subtle">PDF · DOCX · TXT</p>
      </div>
      <div className="story-file story-file-1"><FileText size={16} className="text-accent" /><span><span className="block text-xs font-semibold text-copy">ieee_paper_final.pdf</span><span className="block text-[11px] text-subtle">6 pages · 2.1 MB</span></span><Check size={15} className="ml-auto text-success" /></div>
      <div className="story-chips"><span className="story-chip story-chip-1"><BookMarked size={12} /> source_1.pdf</span><span className="story-chip story-chip-2"><BookMarked size={12} /> source_2.pdf</span><span className="story-chip story-chip-3"><BookMarked size={12} /> survey.pdf</span></div>
    </div>
  )
}

const CHECK_ROWS = [
  ['Abstract', 'AI-like 71%', 'warning', ScanText],
  ['Related Work', 'Matches [3]', 'danger', Quote],
  ['Methodology', 'Needs citation', 'cite', BookMarked],
  ['Results', 'Looks fine', 'success', Check],
]

function StoryCheck({ visible }) {
  return (
    <div aria-hidden={!visible} className={`story-scene ${visible ? 'story-scene-in' : ''}`}>
      <div className="story-paper">
        {visible && <span className="story-scan" />}
        {CHECK_ROWS.map(([section, label, tone, Icon], index) => (
          <div className="story-row" key={section} style={{ '--row-delay': `${index * 260 + 300}ms` }}>
            <div className="flex items-center justify-between gap-2"><span className="text-xs font-semibold text-copy">{section}</span><span className={`story-badge story-badge-${tone}`}><Icon size={11} />{label}</span></div>
            <span className="story-line" /><span className="story-line story-line-short" />
          </div>
        ))}
      </div>
    </div>
  )
}

function StoryExport({ visible }) {
  const files = [
    ['Paper report', 'PDF with highlights', FileSearch],
    ['IEEE paper', 'Word · .docx', FileText],
    ['Camera-ready', 'PDF', FileText],
    ['Overleaf', 'LaTeX · .zip', FileCode2],
  ]
  return (
    <div aria-hidden={!visible} className={`story-scene ${visible ? 'story-scene-in' : ''}`}>
      <div className="story-exports">
        {files.map(([title, detail, Icon], index) => (
          <div className="story-export" key={title} style={{ '--row-delay': `${index * 140 + 150}ms` }}>
            <span className="story-export-icon"><Icon size={18} /></span>
            <span className="min-w-0"><span className="block truncate text-sm font-semibold text-copy">{title}</span><span className="block text-xs text-subtle">{detail}</span></span>
            <Download size={15} className="ml-auto text-accent" />
          </div>
        ))}
      </div>
    </div>
  )
}

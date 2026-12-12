import { useEffect, useRef, useState } from 'react'
import { ArrowRight, ArrowUpRight, BookMarked, ChevronDown, ClipboardCheck, FilePlus2, FileStack, FileSearch, FileText, GitCompareArrows, MessageSquareText, Presentation, ShieldCheck, SpellCheck, Users, Wand2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { CountUp, ReportBars } from './LiveVisuals'

const features = [
  { icon: FileSearch, title: 'Paper Report', body: 'Estimated AI-likeness per section, similarity to the sources you upload, and sentences that need a citation, in one PDF with a highlighted copy.', wide: true, tag: 'New' },
  { icon: ClipboardCheck, title: 'Format Check', body: 'A 0-100 score against IEEE, ACM or Springer rules: sections, abstract, keywords, references, figures and length.' },
  { icon: FilePlus2, title: 'Generate Paper', body: 'Turn your notes into a structured IEEE, ACM or Springer draft with authors, references, figures, tables and equations.' },
  { icon: Wand2, title: 'Reformat Word papers', body: 'Upload a .docx and get it back in conference layout as Word, PDF or LaTeX, with your text kept as written.' },
  { icon: BookMarked, title: 'Citations', body: 'Fill references from a DOI or title, and check every reference against Crossref.' },
  { icon: SpellCheck, title: 'Writing feedback', body: 'Grammar suggestions you accept one by one, readability, consistent terms and an abstract check.' },
  { icon: GitCompareArrows, title: 'Compare & review', body: 'See what changed between versions and share a read-only link your guide can comment on.' },
  { icon: Users, title: 'Team workspace', body: 'Assign sections to teammates, track progress and work through the submission checklist.' },
  { icon: Presentation, title: 'Slides & poster', body: 'A .pptx deck and a conference poster made from your paper, ready for your presentation.', wide: true },
  { icon: FileStack, title: 'PDF Tools', body: 'Merge, split, add, remove, rotate and reorder pages, add page numbers or a watermark, and compress.', tag: 'New' },
]

const documentTypes = ['IEEE conference papers', 'ACM papers', 'Springer LNCS', 'Journal articles', 'Theses', 'Project reports', 'Survey papers', 'Posters & slides']

const questions = [
  { question: 'Can it tell me how much of my paper is AI-written?', answer: 'It gives an estimated AI-likeness for each section and paragraph and highlights the passages that read most like AI. These are estimates, not proof: no detector can say for certain who wrote a text.' },
  { question: 'How does the plagiarism check work?', answer: 'Upload the papers and websites you used as sources. The report shows what percentage of your paper matches them, word for word or paraphrased, and whether each match is cited. It does not search the whole internet, so it does not replace your college’s plagiarism checker.' },
  { question: 'Does it rewrite the flagged parts for me?', answer: 'No. The report highlights what to look at and you revise it in your own words. That keeps the paper yours and keeps you within your college’s rules.' },
  { question: 'Which formats are supported?', answer: 'Upload .pdf, .docx or .txt. Export to Word, PDF or LaTeX (IEEEtran) in IEEE, ACM or Springer style, plus slides (.pptx) and a poster (PDF).' },
  { question: 'Is there a usage limit?', answer: 'Each tool can be used 3 times an hour per student, so the service stays fast for everyone. If you reach the limit, that tool tells you how many minutes to wait; your other tools keep working. Failed attempts are not counted.' },
  { question: 'Are my documents private?', answer: 'Your files are tied to your account and only you can see them in History. Review links are read-only and you can delete them at any time.' },
  { question: 'Should I disclose AI assistance?', answer: 'Yes. IEEE and most colleges ask you to name any AI tools you used in the Acknowledgment. Generate Paper can add that sentence for you.' },
]

export function ScrollReveal({ children, className = '', delay = 0, ...props }) {
  const ref = useRef(null)
  useEffect(() => {
    const element = ref.current
    if (!element) return undefined
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches || !('IntersectionObserver' in window)) {
      element.classList.add('reveal-visible')
      return undefined
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        element.classList.add('reveal-visible')
        observer.unobserve(element)
      }
    }, { threshold: 0.12 })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return <div className={`scroll-reveal ${className}`} ref={ref} style={{ '--reveal-delay': `${delay}ms` }} {...props}>{children}</div>
}

/* The glow follows the pointer across each card. */
function SpotlightCard({ className = '', children, style }) {
  function track(event) {
    const rect = event.currentTarget.getBoundingClientRect()
    event.currentTarget.style.setProperty('--spot-x', `${event.clientX - rect.left}px`)
    event.currentTarget.style.setProperty('--spot-y', `${event.clientY - rect.top}px`)
  }
  return <div className={`spotlight-card ${className}`} onPointerMove={track} style={style}>{children}</div>
}

export function StatsStrip() {
  const stats = [
    { value: 22, suffix: '', label: 'tools for your paper' },
    { value: 3, suffix: '', label: 'publisher formats' },
    { value: 6, suffix: '', label: 'checks in one report' },
    { value: 3, suffix: '', label: 'export types: Word, PDF, LaTeX' },
  ]
  return (
    <section aria-label="At a glance" className="home-container">
      <ScrollReveal className="stats-strip">
        {stats.map((stat) => <div className="stat-item" key={stat.label}><span className="stat-value"><CountUp value={stat.value} suffix={stat.suffix} /></span><span className="stat-label">{stat.label}</span></div>)}
      </ScrollReveal>
    </section>
  )
}

export function FeaturesSection() {
  return (
    <section className="home-section" id="features">
      <div className="home-container">
        <ScrollReveal className="section-heading-wrap"><p className="home-eyebrow">Everything in one studio</p><h2 className="home-heading">From first draft to <span className="text-gradient">camera-ready.</span></h2><p className="home-lede">Check, format and present your research paper without switching between a dozen websites.</p></ScrollReveal>
        <div className="bento-grid mt-10">
          {features.map(({ icon: Icon, title, body, wide, tag }, index) => (
            <ScrollReveal className={wide ? 'bento-wide' : ''} delay={(index % 3) * 80} key={title}>
              <SpotlightCard className="feature-tile h-full" style={{ '--i': index }}>
                <div className="flex items-start justify-between gap-3"><span className="feature-icon"><Icon size={22} strokeWidth={1.7} /></span>{tag && <span className="feature-tag">{tag}</span>}</div>
                <h3 className="mt-5 font-display text-base font-semibold text-copy">{title}</h3>
                <p className="mt-2 text-sm leading-6 text-muted">{body}</p>
              </SpotlightCard>
            </ScrollReveal>
          ))}
        </div>
      </div>
    </section>
  )
}

export function ReportShowcaseSection() {
  const findings = [
    { tone: 'warning', title: 'Abstract reads as AI-like (71%)', body: 'Rewrite it in your own words: what problem, what you did, what you found.' },
    { tone: 'danger', title: '2 sentences match source [3] without a citation', body: 'Quote and cite them, or explain the idea in your own words and cite [3].' },
    { tone: 'accent', title: '4 sentences state a fact with no citation', body: 'Add the reference each fact comes from.' },
  ]
  return (
    <section aria-labelledby="report-heading" className="home-section home-section-soft" id="report">
      <div className="home-container report-layout">
        <ScrollReveal>
          <p className="home-eyebrow">Paper Report</p>
          <h2 className="home-heading" id="report-heading">Know exactly <span className="text-gradient">where to look.</span></h2>
          <p className="home-lede">See which sections read most like AI, which sentences match your sources, and what to fix first. Download it all as a neat PDF with your paper highlighted.</p>
          <ul className="mt-7 space-y-3">
            {findings.map((finding) => <li className={`finding-row finding-${finding.tone}`} key={finding.title}><span className="finding-dot" /><span><span className="block text-sm font-semibold text-copy">{finding.title}</span><span className="mt-0.5 block text-xs leading-5 text-muted">{finding.body}</span></span></li>)}
          </ul>
          <p className="mt-5 flex items-start gap-2 text-[11px] leading-5 text-subtle"><ShieldCheck className="mt-0.5 shrink-0 text-accent" size={14} /> AI scores are estimates. Similarity covers only the sources you upload.</p>
        </ScrollReveal>
        <ScrollReveal delay={120}>
          <div className="report-window">
            <div className="report-window-bar"><span /><span /><span /><p>Paper report · by section</p></div>
            <div className="p-5 sm:p-6"><ReportBars /></div>
          </div>
        </ScrollReveal>
      </div>
    </section>
  )
}

export function SupportedDocumentsSection() {
  return <section aria-label="Supported document types" className="home-container py-10 sm:py-14"><ScrollReveal><div className="supported-strip"><p className="supported-label text-[10px] font-bold uppercase tracking-[0.16em] text-subtle">Built for academic writing</p><div aria-label="Supported formats" className="supported-marquee"><div className="supported-track">{[0, 1].map((group) => <div aria-hidden={group === 1} className="supported-group" key={group}>{documentTypes.map((name) => <span className="supported-item" key={`${group}-${name}`}><FileText size={12} className="text-accent" />{name}</span>)}</div>)}</div></div></div></ScrollReveal></section>
}

function FAQItem({ question, answer }) {
  const [open, setOpen] = useState(false)
  const [contentHeight, setContentHeight] = useState(0)
  const contentRef = useRef(null)

  useEffect(() => {
    if (!open || !contentRef.current) return undefined
    const content = contentRef.current
    const updateHeight = () => setContentHeight(content.scrollHeight)
    updateHeight()
    const observer = new ResizeObserver(updateHeight)
    observer.observe(content)
    return () => observer.disconnect()
  }, [open])

  return (
    <div className={`faq-item ${open ? 'faq-item-open' : ''}`}>
      <button aria-expanded={open} className="faq-question" onClick={() => setOpen((value) => !value)} type="button">
        <span>{question}</span><ChevronDown aria-hidden="true" className="faq-chevron" size={17} />
      </button>
      <div className="faq-answer" style={{ maxHeight: open ? `${contentHeight}px` : '0px' }}>
        <div className="faq-answer-inner" ref={contentRef}><p>{answer}</p></div>
      </div>
    </div>
  )
}

export function FAQSection() {
  return (
    <section className="home-section faq-section" id="faq"><span aria-hidden="true" className="faq-orb faq-orb-a" /><span aria-hidden="true" className="faq-orb faq-orb-b" /><div className="home-container faq-layout"><ScrollReveal><p className="home-eyebrow">Questions</p><h2 className="home-heading">Straight answers.</h2><p className="home-lede">What the scores mean, how the plagiarism check works, and what the app will and won’t do.</p></ScrollReveal><ScrollReveal delay={100}><div className="faq-list">{questions.map(({ question, answer }, index) => <ScrollReveal delay={index * 45} key={question}><FAQItem question={question} answer={answer} /></ScrollReveal>)}</div></ScrollReveal></div></section>
  )
}

export function FinalCTASection() {
  return <section className="home-container pb-16 pt-4 sm:pb-24"><ScrollReveal><div className="final-cta"><div aria-hidden="true" className="final-cta-grid" /><div aria-hidden="true" className="final-cta-orb" /><div className="relative z-10 max-w-2xl"><p className="home-eyebrow">Ready when you are</p><h2 className="font-display text-3xl font-semibold leading-tight tracking-tight text-copy sm:text-4xl">Check your paper before your reviewer does.</h2><p className="mt-3 text-sm leading-6 text-muted">Upload a draft and see what to fix first.</p></div><span className="final-cta-action"><span aria-hidden="true" className="final-cta-button-glow" /><Link className="final-cta-button relative z-10 inline-flex min-h-12 min-w-44 items-center justify-center gap-2 rounded-control border border-accent/80 bg-accent px-5 py-2.5 text-sm font-semibold text-ink shadow-glow transition hover:bg-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent" to="/app">Get started <ArrowRight size={16} /></Link></span></div></ScrollReveal></section>
}

export function HomeFooter() {
  return (
    <footer className="home-footer">
      <span aria-hidden="true" className="footer-glow-line" />
      <div className="footer-grid home-container grid gap-8 py-10 sm:grid-cols-[1.4fr_1fr_1fr]">
        <div>
          <p className="font-display text-sm font-bold text-copy">Humanizer <span className="text-accent">Pro</span></p>
          <p className="mt-2 max-w-sm text-xs leading-5 text-subtle">A research paper studio for students: check, format and present your work. AI-likeness scores are estimates, not certified detection.</p>
        </div>
        <div className="flex flex-col gap-2 text-xs text-muted"><span className="mb-1 text-[10px] font-bold uppercase tracking-[0.14em] text-subtle">Product</span><a href="#features">Features</a><a href="#report">Paper Report</a><a href="#how-it-works">How it works</a></div>
        <div className="flex flex-col gap-2 text-xs text-muted"><span className="mb-1 text-[10px] font-bold uppercase tracking-[0.14em] text-subtle">Get started</span><Link to="/app">Sign in <ArrowUpRight className="inline" size={13} /></Link><a href="#faq">FAQ</a><span className="inline-flex items-center gap-1.5"><MessageSquareText size={12} /> Built for student research teams</span></div>
      </div>
      <div className="home-container flex flex-wrap items-center justify-between gap-2 border-t border-line/60 py-4 text-[10px] text-subtle"><span>© {new Date().getFullYear()} Humanizer Pro</span><span className="footer-status"><span className="footer-status-dot" />All tools running</span></div>
    </footer>
  )
}

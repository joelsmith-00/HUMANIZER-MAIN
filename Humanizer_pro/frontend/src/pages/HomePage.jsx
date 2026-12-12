import { ArrowRight, ArrowUpRight, Menu, Sparkles, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { FAQSection, FeaturesSection, FinalCTASection, HomeFooter, ReportShowcaseSection, ScrollReveal, StatsStrip, SupportedDocumentsSection } from '../components/home/HomeSections'
import { LiveScanDemo, NeuralCanvas, TypingText } from '../components/home/LiveVisuals'
import { AmbientBackdrop, ScrollCue, ScrollProgress, ScrollStorySection, SectionDivider, SectionRail } from '../components/home/ScrollEffects'
import { FairUseSection, ToolsExplorerSection } from '../components/home/ToolsExplorer'
import IntroOverlay from '../components/IntroOverlay'
import '../components/home/home.css'

const INTRO_SEEN_KEY = 'humanizer_intro_seen_session'
const HERO_PHRASES = ['AI-like sections.', 'uncited matches.', 'missing citations.', 'format mistakes.']

/* The intro plays once per browser session. Add ?intro to the address to play it again (handy for demos). */
function shouldShowIntro() {
  if (typeof window === 'undefined') return false
  try {
    if (new URLSearchParams(window.location.search).has('intro')) return true
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return false
    return window.sessionStorage.getItem(INTRO_SEEN_KEY) !== 'true'
  } catch {
    return false
  }
}

function HomeHeader({ signedIn }) {
  const [menuOpen, setMenuOpen] = useState(false)
  const [scrolled, setScrolled] = useState(false)
  const appLabel = signedIn ? 'Open workspace' : 'Sign in'

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  return (
    <header className={`home-header sticky top-0 z-50 ${scrolled ? 'home-header-scrolled' : ''}`}>
      <div className="home-container home-header-inner">
        <Link aria-label="Humanizer Pro home" className="home-brand" onClick={() => setMenuOpen(false)} to="/">
          <span className="brand-mark"><Sparkles size={18} strokeWidth={2} /></span>
          <span><span className="block font-display text-sm font-bold tracking-tight text-copy">Humanizer <span className="text-accent">Pro</span></span><span className="mt-0.5 block text-[9px] font-semibold uppercase tracking-[0.17em] text-subtle">Research paper studio</span></span>
        </Link>
        <nav aria-label="Main navigation" className={`home-nav ${menuOpen ? 'home-nav-open' : ''}`}>
          <a href="#features" onClick={() => setMenuOpen(false)}>Features</a>
          <a href="#workspace" onClick={() => setMenuOpen(false)}>Workspace</a>
          <a href="#report" onClick={() => setMenuOpen(false)}>Paper Report</a>
          <a href="#how-it-works" onClick={() => setMenuOpen(false)}>How it works</a>
          <a href="#faq" onClick={() => setMenuOpen(false)}>FAQ</a>
          <Link aria-label={appLabel} className="home-nav-cta" onClick={() => setMenuOpen(false)} to="/app">{appLabel}<ArrowUpRight size={15} /></Link>
        </nav>
        <button aria-expanded={menuOpen} aria-label={menuOpen ? 'Close navigation menu' : 'Open navigation menu'} className="home-menu-toggle" onClick={() => setMenuOpen((open) => !open)} type="button">{menuOpen ? <X size={19} /> : <Menu size={19} />}</button>
        <Link className="home-header-cta" to="/app">{appLabel}<ArrowUpRight size={15} /></Link>
      </div>
    </header>
  )
}

function HeroSection({ signedIn }) {
  return (
    <section className="home-hero-wrap" id="top">
      <NeuralCanvas className="hero-canvas" />
      <div aria-hidden="true" className="hero-aurora" />
      <div aria-hidden="true" className="hero-grid" />
      <div className="home-hero home-container">
        <div className="hero-copy">
          <ScrollReveal>
            <span className="hero-kicker"><span className="hero-kicker-dot" /> AI-powered paper checks<span className="hero-kicker-extra">&nbsp;· IEEE · ACM · Springer</span></span>
            <h1 className="hero-title">Your research paper, <span className="text-gradient">checked before it’s submitted.</span></h1>
            <p className="hero-typing">Find <TypingText phrases={HERO_PHRASES} /></p>
            <p className="hero-subhead">Upload your paper and see, section by section, what reads as AI-written, what matches your sources, and what breaks the conference format. Then fix it in your own words and export a clean, camera-ready file.</p>
            <div className="hero-actions">
              <Link className="hero-primary inline-flex min-h-12 items-center justify-center gap-2 rounded-control border border-accent/80 bg-accent px-5 py-2.5 text-sm font-semibold text-ink shadow-glow transition hover:bg-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent" to="/app">{signedIn ? 'Open workspace' : 'Check my paper'} <ArrowRight size={16} /></Link>
              <a className="hero-secondary" href="#report"><span className="hero-play">↓</span> See a sample report</a>
            </div>
            <ul className="hero-trust" aria-label="Works with">{['IEEE', 'ACM', 'Springer', 'Overleaf', 'Word'].map((name) => <li key={name}>{name}</li>)}</ul>
            <p className="hero-disclaimer">AI-likeness scores are estimates, not proof of authorship.</p>
          </ScrollReveal>
        </div>
        <ScrollReveal className="hero-visual" delay={120}><div className="hero-parallax"><LiveScanDemo /></div></ScrollReveal>
      </div>
      <ScrollCue />
    </section>
  )
}

export default function HomePage({ session }) {
  const [showIntro, setShowIntro] = useState(shouldShowIntro)
  const dismissIntro = useCallback(() => {
    try {
      window.sessionStorage.setItem(INTRO_SEEN_KEY, 'true')
    } catch {
      // The intro still dismisses when browser storage is unavailable.
    }
    setShowIntro(false)
  }, [])

  useEffect(() => {
    if (showIntro) window.scrollTo(0, 0)
  }, [showIntro])

  const signedIn = Boolean(session)
  return (
    <div className={`home-page app-background min-h-screen overflow-x-clip ${showIntro ? 'home-intro-playing' : ''}`}>
      {showIntro && <IntroOverlay onDismiss={dismissIntro} />}
      <AmbientBackdrop />
      <ScrollProgress />
      <SectionRail />
      <HomeHeader signedIn={signedIn} />
      <main>
        <HeroSection signedIn={signedIn} />
        <StatsStrip />
        <FeaturesSection />
        <SectionDivider />
        <ToolsExplorerSection />
        <ReportShowcaseSection />
        <ScrollStorySection />
        <SectionDivider />
        <SupportedDocumentsSection />
        <FairUseSection />
        <SectionDivider />
        <FAQSection />
        <FinalCTASection />
      </main>
      <HomeFooter />
    </div>
  )
}

import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, BookMarked, Check, FileSearch, Quote, ScanText } from 'lucide-react'

function prefersReducedMotion() {
  return typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

/* A slowly drifting network of nodes with pulses travelling along the links. */
export function NeuralCanvas({ className = '', density = 1 }) {
  const canvasRef = useRef(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return undefined
    const context = canvas.getContext('2d')
    if (!context) return undefined
    const reduced = prefersReducedMotion()
    let width = 0
    let height = 0
    let nodes = []
    let pulses = []
    let frame = 0
    let visible = true
    let lastTime = 0

    function resize() {
      const ratio = Math.min(window.devicePixelRatio || 1, 2)
      const rect = canvas.getBoundingClientRect()
      width = rect.width
      height = rect.height
      canvas.width = Math.max(1, Math.round(width * ratio))
      canvas.height = Math.max(1, Math.round(height * ratio))
      context.setTransform(ratio, 0, 0, ratio, 0, 0)
      const count = Math.round(Math.min(70, Math.max(18, (width * height) / 16000)) * density)
      nodes = Array.from({ length: count }, () => ({
        x: Math.random() * width,
        y: Math.random() * height,
        vx: (Math.random() - 0.5) * 0.22,
        vy: (Math.random() - 0.5) * 0.22,
        r: 1 + Math.random() * 1.6,
        phase: Math.random() * Math.PI * 2,
      }))
      pulses = []
    }

    const linkDistance = () => Math.min(170, Math.max(110, width / 8))

    function draw(time) {
      const delta = Math.min(48, time - (lastTime || time)) / 16.7
      lastTime = time
      context.clearRect(0, 0, width, height)
      const maxDistance = linkDistance()
      for (const node of nodes) {
        if (!reduced) {
          node.x += node.vx * delta
          node.y += node.vy * delta
          if (node.x < -20) node.x = width + 20
          if (node.x > width + 20) node.x = -20
          if (node.y < -20) node.y = height + 20
          if (node.y > height + 20) node.y = -20
        }
      }
      for (let i = 0; i < nodes.length; i += 1) {
        for (let j = i + 1; j < nodes.length; j += 1) {
          const a = nodes[i]
          const b = nodes[j]
          const distance = Math.hypot(a.x - b.x, a.y - b.y)
          if (distance < maxDistance) {
            const alpha = (1 - distance / maxDistance) * 0.22
            context.strokeStyle = `rgba(160, 220, 140, ${alpha})`
            context.lineWidth = 0.7
            context.beginPath()
            context.moveTo(a.x, a.y)
            context.lineTo(b.x, b.y)
            context.stroke()
            if (!reduced && Math.random() < 0.0009 * delta && pulses.length < 14) pulses.push({ a, b, t: 0 })
          }
        }
      }
      pulses = pulses.filter((pulse) => {
        pulse.t += 0.012 * delta
        if (pulse.t >= 1) return false
        const x = pulse.a.x + (pulse.b.x - pulse.a.x) * pulse.t
        const y = pulse.a.y + (pulse.b.y - pulse.a.y) * pulse.t
        const glow = context.createRadialGradient(x, y, 0, x, y, 9)
        glow.addColorStop(0, 'rgba(211, 249, 158, 0.9)')
        glow.addColorStop(1, 'rgba(211, 249, 158, 0)')
        context.fillStyle = glow
        context.beginPath()
        context.arc(x, y, 9, 0, Math.PI * 2)
        context.fill()
        return true
      })
      for (const node of nodes) {
        const twinkle = reduced ? 0.6 : 0.45 + Math.sin(time / 900 + node.phase) * 0.25
        context.fillStyle = `rgba(200, 240, 160, ${twinkle})`
        context.beginPath()
        context.arc(node.x, node.y, node.r, 0, Math.PI * 2)
        context.fill()
      }
      if (!reduced && visible) frame = requestAnimationFrame(draw)
    }

    resize()
    frame = requestAnimationFrame(draw)
    const resizeObserver = new ResizeObserver(() => { resize(); if (reduced) draw(0) })
    resizeObserver.observe(canvas)
    const intersection = new IntersectionObserver(([entry]) => {
      const wasVisible = visible
      visible = entry.isIntersecting
      if (visible && !wasVisible && !reduced) {
        lastTime = 0
        frame = requestAnimationFrame(draw)
      }
    })
    intersection.observe(canvas)
    const onVisibility = () => {
      if (document.hidden) cancelAnimationFrame(frame)
      else if (visible && !reduced) { lastTime = 0; frame = requestAnimationFrame(draw) }
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      cancelAnimationFrame(frame)
      resizeObserver.disconnect()
      intersection.disconnect()
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [density])

  return <canvas aria-hidden="true" className={`neural-canvas ${className}`} ref={canvasRef} />
}

/* Counts up to `value` once the number scrolls into view. */
export function CountUp({ value, suffix = '', duration = 1400, decimals = 0 }) {
  const ref = useRef(null)
  const [shown, setShown] = useState(prefersReducedMotion() ? value : 0)

  useEffect(() => {
    const element = ref.current
    if (!element || prefersReducedMotion()) {
      setShown(value)
      return undefined
    }
    let frame = 0
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return
      observer.disconnect()
      const start = performance.now()
      const step = (now) => {
        const progress = Math.min(1, (now - start) / duration)
        const eased = 1 - (1 - progress) ** 3
        setShown(value * eased)
        if (progress < 1) frame = requestAnimationFrame(step)
      }
      frame = requestAnimationFrame(step)
    }, { threshold: 0.4 })
    observer.observe(element)
    return () => { observer.disconnect(); cancelAnimationFrame(frame) }
  }, [value, duration])

  return <span ref={ref}>{shown.toFixed(decimals)}{suffix}</span>
}

/* Types each phrase, holds it, deletes it, then moves to the next one. */
export function TypingText({ phrases, className = '' }) {
  const [index, setIndex] = useState(0)
  const [length, setLength] = useState(prefersReducedMotion() ? phrases[0].length : 0)
  const [deleting, setDeleting] = useState(false)

  useEffect(() => {
    if (prefersReducedMotion()) return undefined
    const phrase = phrases[index]
    let delay = deleting ? 28 : 55
    if (!deleting && length === phrase.length) delay = 1900
    if (deleting && length === 0) delay = 350
    const timer = window.setTimeout(() => {
      if (!deleting && length === phrase.length) setDeleting(true)
      else if (deleting && length === 0) {
        setDeleting(false)
        setIndex((current) => (current + 1) % phrases.length)
      } else setLength((current) => current + (deleting ? -1 : 1))
    }, delay)
    return () => window.clearTimeout(timer)
  }, [deleting, index, length, phrases])

  return <span className={`typing-text ${className}`}><span className="sr-only">{phrases.join(', ')}</span><span aria-hidden="true">{phrases[index].slice(0, length)}</span><span aria-hidden="true" className="typing-caret" /></span>
}

const SCAN_ROWS = [
  { section: 'Abstract', lines: [92, 100, 84, 60], finding: { kind: 'ai', label: 'AI-like 71%', icon: ScanText } },
  { section: 'I. Introduction', lines: [100, 96, 88, 100, 42], finding: { kind: 'ok', label: 'Reads as yours', icon: Check } },
  { section: 'II. Related Work', lines: [96, 100, 72, 90], finding: { kind: 'match', label: 'Matches source [3]', icon: Quote } },
  { section: 'III. Methodology', lines: [100, 86, 94, 54], finding: { kind: 'cite', label: 'Needs a citation', icon: BookMarked } },
  { section: 'IV. Results', lines: [88, 100, 64], finding: { kind: 'ok', label: 'Reads as yours', icon: Check } },
]

/* A looping demo: a scan line moves down a paper and each section gets a finding. */
export function LiveScanDemo() {
  const reduced = prefersReducedMotion()
  const [step, setStep] = useState(reduced ? SCAN_ROWS.length : 0)

  useEffect(() => {
    if (reduced) return undefined
    const timer = window.setInterval(() => setStep((current) => (current >= SCAN_ROWS.length + 3 ? 0 : current + 1)), 1100)
    return () => window.clearInterval(timer)
  }, [reduced])

  const done = Math.min(step, SCAN_ROWS.length)
  const finished = done === SCAN_ROWS.length
  const scanTop = `${(Math.min(step, SCAN_ROWS.length) / SCAN_ROWS.length) * 100}%`

  return (
    <div aria-label="Animated example of a paper being checked section by section" className="scan-stage" role="img">
      <div aria-hidden="true" className="scan-halo" />
      <div className="scan-card">
        <div className="scan-card-head">
          <span className="scan-file"><FileSearch size={15} /></span>
          <span className="min-w-0"><span className="block truncate text-xs font-semibold text-copy">ieee_conference_paper.pdf</span><span className="mt-0.5 block text-[10px] text-subtle">{finished ? 'Report ready' : 'Checking sections…'}</span></span>
          <span className={`scan-status ${finished ? 'scan-status-done' : ''}`}><span className="scan-status-dot" />{finished ? 'Done' : 'Live'}</span>
        </div>
        <div className="scan-body">
          {!finished && !reduced && <div aria-hidden="true" className="scan-beam" style={{ top: scanTop }} />}
          {SCAN_ROWS.map((row, index) => {
            const revealed = index < done
            const FindingIcon = row.finding.icon
            return (
              <div className={`scan-row ${revealed ? `scan-row-${row.finding.kind}` : ''}`} key={row.section}>
                <div className="flex items-center justify-between gap-2">
                  <span className="scan-section">{row.section}</span>
                  <span className={`scan-finding scan-finding-${row.finding.kind} ${revealed ? 'scan-finding-in' : ''}`}><FindingIcon size={11} />{row.finding.label}</span>
                </div>
                <div className="mt-2 space-y-1.5">{row.lines.map((width, line) => <span className="scan-line" key={line} style={{ width: `${width}%` }} />)}</div>
              </div>
            )
          })}
        </div>
        <div className="scan-foot">
          <ScanMeter label="AI-like" tone="warning" value={finished ? 24 : Math.round((done / SCAN_ROWS.length) * 24)} />
          <ScanMeter label="Similarity" tone="danger" value={finished ? 9 : Math.round((done / SCAN_ROWS.length) * 9)} />
          <ScanMeter label="Format" tone="success" value={finished ? 86 : Math.round((done / SCAN_ROWS.length) * 86)} />
        </div>
      </div>
      <div className={`scan-chip scan-chip-top ${finished ? 'scan-chip-in' : ''}`}><AlertTriangle size={13} className="text-warning" /> 3 things to fix</div>
      <div className={`scan-chip scan-chip-bottom ${finished ? 'scan-chip-in' : ''}`}><Check size={13} className="text-success" /> PDF report with highlights</div>
    </div>
  )
}

function ScanMeter({ label, value, tone }) {
  return (
    <div className="scan-meter">
      <div className="flex items-baseline justify-between"><span className="text-[9px] font-bold uppercase tracking-[0.12em] text-subtle">{label}</span><span className="font-display text-sm font-semibold text-copy tabular-nums">{value}%</span></div>
      <span className="scan-meter-track"><span className={`scan-meter-fill scan-meter-${tone}`} style={{ width: `${value}%` }} /></span>
    </div>
  )
}

const REPORT_BARS = [
  { section: 'Abstract', ai: 71, match: 0 },
  { section: 'Introduction', ai: 18, match: 4 },
  { section: 'Related Work', ai: 32, match: 27 },
  { section: 'Methodology', ai: 22, match: 6 },
  { section: 'Results', ai: 12, match: 0 },
  { section: 'Conclusion', ai: 46, match: 0 },
]

/* Section bars that grow when they scroll into view. */
export function ReportBars() {
  const ref = useRef(null)
  const [visible, setVisible] = useState(prefersReducedMotion())
  useEffect(() => {
    const element = ref.current
    if (!element || visible) return undefined
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) { setVisible(true); observer.disconnect() }
    }, { threshold: 0.3 })
    observer.observe(element)
    return () => observer.disconnect()
  }, [visible])

  return (
    <div className="report-bars" ref={ref}>
      <div className="mb-4 flex flex-wrap items-center gap-4 text-[10px] font-semibold text-muted"><span className="flex items-center gap-1.5"><span className="report-key report-key-ai" /> AI-like (estimate)</span><span className="flex items-center gap-1.5"><span className="report-key report-key-match" /> Matches your sources</span></div>
      {REPORT_BARS.map((bar, index) => (
        <div className="report-bar-row" key={bar.section}>
          <span className="report-bar-label">{bar.section}</span>
          <span className="report-bar-track">
            <span className="report-bar-fill report-bar-ai" style={{ width: visible ? `${bar.ai}%` : 0, transitionDelay: `${index * 90}ms` }} />
            <span className="report-bar-fill report-bar-match" style={{ width: visible ? `${bar.match}%` : 0, transitionDelay: `${index * 90 + 200}ms` }} />
          </span>
          <span className="report-bar-value">{bar.ai}%</span>
        </div>
      ))}
    </div>
  )
}

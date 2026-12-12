import { useCallback, useEffect, useRef, useState } from 'react'
import { SkipForward, Sparkles } from 'lucide-react'

/* A short animated intro, drawn in code (no video):
   particles stream in, a paper is drawn and scanned, results pop up, the name appears,
   then the intro opens like a lens onto the landing page underneath. About 4 seconds. */

const TOTAL_MS = 4300
const EXIT_MS = 750
const TITLE = 'Humanizer Pro'
const CHIPS = [
  { label: 'AI-like', value: '24%', tone: 'warning', x: '-118%', y: '18%', delay: 1500 },
  { label: 'Sources', value: '9%', tone: 'danger', x: '108%', y: '34%', delay: 1750 },
  { label: 'Format', value: '86', tone: 'success', x: '-104%', y: '64%', delay: 2000 },
  { label: 'Citations', value: '✓', tone: 'accent', x: '112%', y: '74%', delay: 2250 },
]

function IntroParticles({ leaving }) {
  const canvasRef = useRef(null)
  const leavingRef = useRef(leaving)
  leavingRef.current = leaving

  useEffect(() => {
    const canvas = canvasRef.current
    const context = canvas?.getContext('2d')
    if (!canvas || !context) return undefined
    const ratio = Math.min(window.devicePixelRatio || 1, 2)
    let width = 0
    let height = 0
    let frame = 0
    const start = performance.now()
    const resize = () => {
      width = window.innerWidth
      height = window.innerHeight
      canvas.width = width * ratio
      canvas.height = height * ratio
      context.setTransform(ratio, 0, 0, ratio, 0, 0)
    }
    resize()
    const count = width < 640 ? 70 : 130
    const particles = Array.from({ length: count }, (_, index) => {
      const angle = Math.random() * Math.PI * 2
      const radius = Math.max(width, height) * (0.55 + Math.random() * 0.5)
      return { angle, radius, speed: 0.0016 + Math.random() * 0.002, size: 0.6 + Math.random() * 1.6, hue: index % 3, target: 60 + Math.random() * Math.min(width, height) * 0.38 }
    })
    const colors = ['190,237,128', '143,224,184', '159,181,255']

    const draw = (now) => {
      const elapsed = now - start
      const cx = width / 2
      const cy = height / 2
      context.clearRect(0, 0, width, height)
      const pull = Math.min(1, elapsed / 1600)
      const ease = 1 - Math.pow(1 - pull, 3)
      const burst = leavingRef.current ? 1 : 0
      const points = []
      for (const particle of particles) {
        particle.angle += particle.speed * (1 + (1 - ease) * 2)
        const goal = burst ? particle.target * 4 : particle.target
        particle.radius += (goal - particle.radius) * (burst ? 0.06 : 0.035 + ease * 0.02)
        const x = cx + Math.cos(particle.angle) * particle.radius
        const y = cy + Math.sin(particle.angle) * particle.radius * 0.72
        points.push([x, y, particle])
        context.beginPath()
        context.fillStyle = `rgba(${colors[particle.hue]},${0.35 + ease * 0.5})`
        context.arc(x, y, particle.size, 0, Math.PI * 2)
        context.fill()
      }
      context.lineWidth = 0.6
      for (let a = 0; a < points.length; a += 1) {
        for (let b = a + 1; b < points.length; b += 3) {
          const dx = points[a][0] - points[b][0]
          const dy = points[a][1] - points[b][1]
          const distance = dx * dx + dy * dy
          if (distance < 5200) {
            context.strokeStyle = `rgba(190,237,128,${(1 - distance / 5200) * 0.22 * ease})`
            context.beginPath()
            context.moveTo(points[a][0], points[a][1])
            context.lineTo(points[b][0], points[b][1])
            context.stroke()
          }
        }
      }
      frame = requestAnimationFrame(draw)
    }
    frame = requestAnimationFrame(draw)
    window.addEventListener('resize', resize)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('resize', resize)
    }
  }, [])

  return <canvas aria-hidden="true" className="intro-canvas" ref={canvasRef} />
}

export default function IntroOverlay({ onDismiss }) {
  const [leaving, setLeaving] = useState(false)
  const [percent, setPercent] = useState(0)
  const doneRef = useRef(false)

  const finish = useCallback(() => {
    if (doneRef.current) return
    doneRef.current = true
    setLeaving(true)
    window.setTimeout(onDismiss, EXIT_MS)
  }, [onDismiss])

  useEffect(() => {
    const start = performance.now()
    let frame = 0
    const tick = (now) => {
      const progress = Math.min(1, (now - start) / (TOTAL_MS - 400))
      setPercent(Math.round(100 * (1 - Math.pow(1 - progress, 2))))
      if (progress < 1) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    const timer = window.setTimeout(finish, TOTAL_MS)
    const onKey = (event) => { if (event.key === 'Escape' || event.key === 'Enter' || event.key === ' ') finish() }
    window.addEventListener('keydown', onKey)
    document.documentElement.classList.add('intro-lock')
    return () => {
      cancelAnimationFrame(frame)
      window.clearTimeout(timer)
      window.removeEventListener('keydown', onKey)
      document.documentElement.classList.remove('intro-lock')
    }
  }, [finish])

  return (
    <div aria-label="Humanizer Pro introduction" aria-live="polite" className={`intro ${leaving ? 'intro-leaving' : ''}`} role="dialog">
      <div aria-hidden="true" className="intro-grid" />
      <div aria-hidden="true" className="intro-aurora" />
      <IntroParticles leaving={leaving} />

      <div className="intro-stage">
        <div aria-hidden="true" className="intro-paper-wrap">
          <svg className="intro-paper" viewBox="0 0 120 156">
            <path className="intro-paper-outline" d="M8 4 H92 L116 28 V150 A4 4 0 0 1 112 154 H8 A4 4 0 0 1 4 150 V8 A4 4 0 0 1 8 4 Z" />
            <path className="intro-paper-fold" d="M92 4 V28 H116" />
            {[22, 32, 46, 56, 66, 80, 90, 100, 114, 124, 134].map((y, index) => (
              <line className="intro-paper-line" key={y} style={{ '--line-delay': `${700 + index * 70}ms` }} x1="16" x2={index % 3 === 2 ? 70 : index % 4 === 0 ? 60 : 102} y1={y} y2={y} />
            ))}
            <rect className="intro-highlight intro-highlight-warning" height="6" rx="2" width="80" x="14" y="43" />
            <rect className="intro-highlight intro-highlight-danger" height="6" rx="2" width="58" x="14" y="87" />
          </svg>
          <span className="intro-scan" />
          {CHIPS.map((chip) => (
            <span className={`intro-chip intro-chip-${chip.tone} ${chip.x.startsWith('-') ? 'intro-chip-left' : 'intro-chip-right'}`} key={chip.label} style={{ '--chip-x': chip.x, top: chip.y, '--chip-delay': `${chip.delay}ms` }}>
              <span className="intro-chip-dot" />{chip.label}<b>{chip.value}</b>
            </span>
          ))}
        </div>

        <div className="intro-brand">
          <span aria-hidden="true" className="intro-logo"><Sparkles size={22} /></span>
          <h1 className="intro-title" aria-label={TITLE}>
            {TITLE.split('').map((letter, index) => (
              <span aria-hidden="true" className={index >= 10 ? 'intro-letter intro-letter-accent' : 'intro-letter'} key={index} style={{ '--letter-delay': `${2350 + index * 45}ms` }}>{letter === ' ' ? ' ' : letter}</span>
            ))}
          </h1>
          <p className="intro-tagline">Check your research paper before it’s submitted.</p>
          <div aria-hidden="true" className="intro-progress"><span style={{ transform: `scaleX(${percent / 100})` }} /></div>
          <p aria-hidden="true" className="intro-percent">{String(percent).padStart(3, '0')}%</p>
        </div>
      </div>

      <button className="intro-skip" onClick={finish} type="button">Skip intro <SkipForward aria-hidden="true" size={15} /></button>
    </div>
  )
}

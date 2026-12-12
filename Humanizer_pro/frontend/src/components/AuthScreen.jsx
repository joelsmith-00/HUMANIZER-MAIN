import { useEffect, useState } from 'react'
import { ArrowLeft, ArrowRight, AtSign, BookMarked, CheckCircle2, ClipboardCheck, Eye, EyeOff, FileSearch, LockKeyhole, Mail, Phone, Presentation, Sparkles, UserRound } from 'lucide-react'
import { NeuralCanvas } from './home/LiveVisuals'
import { useLocation, useNavigate } from 'react-router-dom'
import { supabase, supabaseConfigured } from '../supabaseClient'
import { Button, Card, Toast } from './UI'

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
// Indian mobile numbers: 10 digits starting with 6, 7, 8 or 9 (entered without +91).
const INDIAN_MOBILE = /^[6-9]\d{9}$/
const PHONE_ERROR = 'Enter a 10-digit Indian mobile number starting with 6, 7, 8 or 9.'

function mobileDigits(value) {
  let digits = value.replace(/\D/g, '')
  if (digits.length > 10 && digits.startsWith('91')) digits = digits.slice(2)
  if (digits.length === 11 && digits.startsWith('0')) digits = digits.slice(1)
  return digits.slice(0, 10)
}

const toE164 = (digits) => `+91${digits}`
const toDisplay = (digits) => `+91 ${digits.slice(0, 5)} ${digits.slice(5)}`.trim()

export default function AuthScreen() {
  const navigate = useNavigate()
  const location = useLocation()
  const [mode, setMode] = useState('sign-in')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [phone, setPhone] = useState('')
  const [role, setRole] = useState('')
  const [otp, setOtp] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState(location.state?.passwordResetNotice || '')
  const [fieldErrors, setFieldErrors] = useState({})
  const [phoneStep, setPhoneStep] = useState('phone')

  function validateSignUp() {
    const errors = {}
    if (!fullName.trim()) errors.fullName = 'Enter your full name.'
    if (!EMAIL_PATTERN.test(email.trim())) errors.email = 'Enter a valid email address.'
    if (password.length < 8) errors.password = 'Use at least 8 characters.'
    if (!phone) errors.phone = 'Enter your mobile number.'
    else if (!INDIAN_MOBILE.test(phone)) errors.phone = PHONE_ERROR
    if (!role) errors.role = 'Choose Student or Faculty.'
    setFieldErrors(errors)
    return Object.keys(errors).length === 0
  }

  async function submitPassword(event) {
    event.preventDefault()
    if (!supabase) return
    if (mode === 'sign-up' && !validateSignUp()) return
    if (mode === 'sign-in') {
      const errors = {}
      if (!EMAIL_PATTERN.test(email.trim())) errors.email = 'Enter a valid email address.'
      if (!password) errors.password = 'Enter your password.'
      setFieldErrors(errors)
      if (Object.keys(errors).length) return
    }
    setBusy(mode)
    setError('')
    setNotice('')
    try {
      const result = mode === 'sign-in'
        ? await supabase.auth.signInWithPassword({ email: email.trim(), password })
        : await supabase.auth.signUp({
          email: email.trim(),
          password,
          options: {
            data: { full_name: fullName.trim(), phone: toDisplay(phone), role },
          },
        })
      if (result.error) throw result.error
      if (result.data.session) {
        navigate('/app', { replace: true })
      } else if (mode === 'sign-up') {
        setNotice('Check your inbox to confirm your email and finish creating your account. Your profile will be created when Supabase creates the account.')
      }
    } catch (authError) {
      setError(authError instanceof Error ? authError.message : 'Authentication failed.')
    } finally {
      setBusy('')
    }
  }

  async function sendMagicLink() {
    if (!supabase) return
    const emailError = EMAIL_PATTERN.test(email.trim()) ? '' : 'Enter a valid email address.'
    setFieldErrors((current) => ({ ...current, email: emailError }))
    if (emailError) return
    setBusy('magic-link')
    setError('')
    setNotice('')
    try {
      const { error: authError } = await supabase.auth.signInWithOtp({
        email: email.trim(),
        options: { emailRedirectTo: `${window.location.origin}/app` },
      })
      if (authError) throw authError
      setNotice('Your sign-in link is on its way. Check your inbox.')
    } catch (authError) {
      setError(authError instanceof Error ? authError.message : 'Unable to send a sign-in link.')
    } finally {
      setBusy('')
    }
  }

  async function requestPasswordReset(event) {
    event.preventDefault()
    if (!supabase) return
    const emailError = EMAIL_PATTERN.test(email.trim()) ? '' : 'Enter a valid email address.'
    setFieldErrors({ email: emailError })
    if (emailError) return
    setBusy('reset')
    setError('')
    setNotice('')
    try {
      const { error: resetError } = await supabase.auth.resetPasswordForEmail(email.trim(), {
        redirectTo: `${window.location.origin}/reset-password`,
      })
      if (resetError) throw resetError
      setNotice('If an account exists for this email, a password reset link is on its way.')
    } catch (resetError) {
      setError(resetError instanceof Error ? resetError.message : 'Unable to send a password reset email.')
    } finally {
      setBusy('')
    }
  }

  async function sendPhoneCode(event) {
    event.preventDefault()
    if (!supabase) return
    const phoneError = INDIAN_MOBILE.test(phone) ? '' : PHONE_ERROR
    setFieldErrors({ phone: phoneError })
    if (phoneError) return
    setBusy('phone-send')
    setError('')
    setNotice('')
    try {
      const { error: otpError } = await supabase.auth.signInWithOtp({ phone: toE164(phone) })
      if (otpError) throw otpError
      setPhoneStep('code')
      setNotice('A six-digit verification code was sent to your phone.')
    } catch (otpError) {
      const message = otpError instanceof Error ? otpError.message : 'Unable to send a code.'
      setError(`${message} Check that Phone is enabled and an SMS provider is configured in Supabase Authentication → Providers → Phone.`)
    } finally {
      setBusy('')
    }
  }

  async function verifyPhoneCode(event) {
    event.preventDefault()
    if (!supabase) return
    const code = otp.replace(/\s/g, '')
    if (!/^\d{6}$/.test(code)) {
      setFieldErrors({ otp: 'Enter the six-digit code from your message.' })
      return
    }
    setFieldErrors({})
    setBusy('phone-verify')
    setError('')
    try {
      const { error: verifyError } = await supabase.auth.verifyOtp({ phone: toE164(phone), token: code, type: 'sms' })
      if (verifyError) throw verifyError
      navigate('/app', { replace: true })
    } catch (verifyError) {
      const message = verifyError instanceof Error ? verifyError.message : 'Unable to verify the code.'
      setFieldErrors({ otp: `${message} Check that Phone is enabled and an SMS provider is configured in Supabase Authentication → Providers → Phone.` })
    } finally {
      setBusy('')
    }
  }

  async function resendPhoneCode() {
    if (!supabase || !INDIAN_MOBILE.test(phone)) return
    setBusy('phone-resend')
    setError('')
    setFieldErrors({})
    try {
      const { error: otpError } = await supabase.auth.signInWithOtp({ phone: toE164(phone) })
      if (otpError) throw otpError
      setOtp('')
      setNotice('A new six-digit verification code was sent to your phone.')
    } catch (otpError) {
      const message = otpError instanceof Error ? otpError.message : 'Unable to resend the code.'
      setError(`${message} Check that Phone is enabled and an SMS provider is configured in Supabase Authentication → Providers → Phone.`)
    } finally {
      setBusy('')
    }
  }

  function changeMode(nextMode) {
    setMode(nextMode)
    setError('')
    setNotice('')
    setFieldErrors({})
    if (nextMode === 'phone') setPhoneStep('phone')
  }

  function updateField(field, value, setter) {
    setter(value)
    setFieldErrors((current) => ({ ...current, [field]: '' }))
  }

  const fieldClass = 'field-input'

  return (
    <section className="fade-slide mx-auto grid w-full max-w-6xl items-stretch gap-8 lg:grid-cols-[1.08fr_0.92fr] lg:gap-12">
      <Toast message={error} onDismiss={() => setError('')} />
      <AuthShowcase />

      <div className="w-full max-w-md self-center justify-self-center lg:justify-self-end">
        <div className="mb-6 lg:hidden">
          <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.17em] text-accent">Research paper studio</p>
          <h1 className="font-display text-3xl font-semibold tracking-tight text-copy">Check your paper <span className="text-gradient">before you submit.</span></h1>
          <p className="mt-2 text-sm leading-6 text-muted">AI-likeness, source matches, citations and IEEE format, in one report.</p>
        </div>
        {!supabaseConfigured ? (
          <Card className="p-5 text-sm leading-6 text-warning">Authentication is not configured. Add `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` to `frontend/.env`, then restart Vite.</Card>
        ) : (
          <Card elevated className="auth-card p-5 sm:p-7">
            <div className="mb-5 hidden lg:block"><p className="inline-flex items-center gap-2 text-xs font-semibold text-accent"><span className="auth-live-dot" /> Your workspace</p><h2 className="mt-1 font-display text-2xl font-semibold text-copy">{mode === 'sign-up' ? 'Create your account' : mode === 'forgot' ? 'Reset your password' : mode === 'phone' ? 'Sign in with phone' : 'Sign in to continue'}</h2><p className="mt-2 text-sm leading-6 text-muted">Your papers stay private to your account.</p></div>
            {notice && mode !== 'phone' ? (
              <div aria-live="polite" className="py-5 text-center"><span className="mx-auto grid h-14 w-14 place-items-center rounded-full border border-success/25 bg-success/10 text-success"><CheckCircle2 size={27} /></span><h2 className="mt-5 font-display text-xl font-semibold text-copy">Check your email</h2><p className="mx-auto mt-2 max-w-xs text-sm leading-6 text-muted">{notice}</p><Button className="mt-6 w-full" onClick={() => { setNotice(''); changeMode('sign-in') }} variant="secondary">Back to sign in</Button></div>
            ) : mode === 'forgot' ? (
              <>
                <Button className="mb-4 !min-h-9 !px-1 text-xs" onClick={() => changeMode('sign-in')} variant="ghost"><ArrowLeft size={14} /> Back to sign in</Button>
                <p className="mb-4 text-sm leading-6 text-muted">Enter the email address associated with your account. We’ll send a secure reset link.</p>
                <form className="space-y-4" onSubmit={requestPasswordReset} noValidate>
                  <Field label="Email address" icon={AtSign} error={fieldErrors.email}><input autoComplete="email" className={fieldClass} onChange={(event) => updateField('email', event.target.value, setEmail)} placeholder="you@example.com" required type="email" value={email} /></Field>
                  <Button className="w-full" loading={busy === 'reset'} type="submit" variant="primary">Send reset link</Button>
                </form>
              </>
            ) : mode === 'phone' ? (
              <>
                <div aria-label="Authentication method" className="mb-5 grid grid-cols-3 rounded-control border border-line bg-background/65 p-1" role="tablist"><ModeTab active={false} onClick={() => changeMode('sign-in')}>Email</ModeTab><ModeTab active={false} onClick={() => changeMode('sign-up')}>Sign up</ModeTab><ModeTab active onClick={() => changeMode('phone')}>Phone</ModeTab></div>
                {phoneStep === 'phone' ? (
                  <form className="space-y-4" onSubmit={sendPhoneCode} noValidate>
                    <IndianPhoneField error={fieldErrors.phone} onChange={(value) => updateField('phone', mobileDigits(value), setPhone)} value={phone} />
                    <Button className="w-full" loading={busy === 'phone-send'} type="submit" variant="primary">Send verification code</Button>
                  </form>
                ) : (
                  <div>
                    <div aria-live="polite" className="mb-4 text-center">
                      <span className="mx-auto grid h-12 w-12 place-items-center rounded-full border border-success/25 bg-success/10 text-success"><CheckCircle2 size={23} /></span>
                      <h2 className="mt-4 font-display text-xl font-semibold text-copy">Check your phone</h2>
                      <p className="mt-2 text-sm leading-6 text-muted">{notice || 'Enter the six-digit code sent to your phone.'}<span className="mt-1 block font-semibold text-copy">{toDisplay(phone)}</span></p>
                    </div>
                    <form className="space-y-4" onSubmit={verifyPhoneCode} noValidate>
                      <Field label="6-digit verification code" icon={LockKeyhole} error={fieldErrors.otp}><input autoComplete="one-time-code" autoFocus className={`${fieldClass} text-center font-mono text-lg tracking-[0.35em]`} inputMode="numeric" maxLength={6} onChange={(event) => updateField('otp', event.target.value.replace(/\D/g, '').slice(0, 6), setOtp)} placeholder="000000" required type="text" value={otp} /></Field>
                      <Button className="w-full" loading={busy === 'phone-verify'} type="submit" variant="primary">Verify code</Button>
                    </form>
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                      <Button className="!min-h-10 !px-2 text-xs" disabled={Boolean(busy)} loading={busy === 'phone-resend'} onClick={resendPhoneCode} variant="ghost">Resend code</Button>
                      <Button className="!min-h-10 !px-2 text-xs" disabled={Boolean(busy)} onClick={() => { setPhoneStep('phone'); setOtp(''); setNotice(''); setFieldErrors({}) }} variant="ghost">Use another phone</Button>
                    </div>
                  </div>
                )}
              </>
            ) : (
              <>
                <div aria-label="Authentication method" className="mb-5 grid grid-cols-3 rounded-control border border-line bg-background/65 p-1" role="tablist"><ModeTab active={mode === 'sign-in'} onClick={() => changeMode('sign-in')}>Sign in</ModeTab><ModeTab active={mode === 'sign-up'} onClick={() => changeMode('sign-up')}>Sign up</ModeTab><ModeTab active={false} onClick={() => changeMode('phone')}>Phone</ModeTab></div>
                <form className="space-y-3.5" onSubmit={submitPassword} noValidate>
                  {mode === 'sign-up' && <>
                    <Field label="Full name" icon={UserRound} error={fieldErrors.fullName}><input autoComplete="name" className={fieldClass} onChange={(event) => updateField('fullName', event.target.value, setFullName)} placeholder="Your full name" required type="text" value={fullName} /></Field>
                    <IndianPhoneField error={fieldErrors.phone} onChange={(value) => updateField('phone', mobileDigits(value), setPhone)} value={phone} />
                    <fieldset>
                      <legend className="mb-2 text-xs font-semibold text-muted">Role</legend>
                      <div aria-label="Role" className="grid grid-cols-2 gap-2" role="radiogroup">
                        {['Student', 'Faculty'].map((option) => <button aria-checked={role === option} className={`min-h-11 rounded-control border text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent ${role === option ? 'border-accent/40 bg-accent/10 text-accent' : 'border-line bg-background/50 text-muted hover:text-copy'}`} key={option} onClick={() => { setRole(option); setFieldErrors((current) => ({ ...current, role: '' })) }} role="radio" type="button">{option}</button>)}
                      </div>
                      {fieldErrors.role && <FieldError>{fieldErrors.role}</FieldError>}
                    </fieldset>
                  </>}
                  <Field label="Email address" icon={AtSign} error={fieldErrors.email}><input autoComplete="email" className={fieldClass} onChange={(event) => updateField('email', event.target.value, setEmail)} placeholder="you@example.com" required type="email" value={email} /></Field>
                  <Field label="Password" icon={LockKeyhole} error={fieldErrors.password}><span className="flex min-w-0 flex-1 items-center"><input autoComplete={mode === 'sign-up' ? 'new-password' : 'current-password'} className={fieldClass} minLength={mode === 'sign-up' ? 8 : undefined} onChange={(event) => updateField('password', event.target.value, setPassword)} placeholder={mode === 'sign-up' ? 'At least 8 characters' : 'Your password'} required type={showPassword ? 'text' : 'password'} value={password} /><button aria-label={showPassword ? 'Hide password' : 'Show password'} className="icon-control" onClick={() => setShowPassword((visible) => !visible)} type="button">{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button></span></Field>
                  {mode === 'sign-in' && <div className="flex justify-end"><button className="min-h-9 text-xs font-semibold text-accent hover:text-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent" onClick={() => changeMode('forgot')} type="button">Forgot password?</button></div>}
                  <Button className="w-full" loading={busy === mode} type="submit" variant="primary">{mode === 'sign-in' ? 'Sign in' : 'Create account'} {busy !== mode && <ArrowRight size={16} />}</Button>
                </form>
                <div className="my-5 flex items-center gap-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-subtle"><span className="h-px flex-1 bg-line" />or continue with<span className="h-px flex-1 bg-line" /></div>
                <Button className="w-full" disabled={!email || Boolean(busy)} loading={busy === 'magic-link'} onClick={sendMagicLink} variant="secondary">{busy !== 'magic-link' && <Mail size={16} />} Send a magic link</Button>
              </>
            )}
          </Card>
        )}
        <p className="mt-4 text-center text-[11px] leading-5 text-subtle">By continuing, you agree to use writing scores as guidance, not proof.</p>
      </div>
    </section>
  )
}

function ModeTab({ active, onClick, children }) {
  return <button aria-selected={active} className={`min-h-11 rounded-control px-2 text-xs font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent sm:text-sm ${active ? 'bg-surface-elevated text-copy shadow-control' : 'text-subtle hover:text-muted'}`} onClick={onClick} role="tab" type="button">{children}</button>
}

function IndianPhoneField({ value, onChange, error }) {
  const pretty = value.length > 5 ? `${value.slice(0, 5)} ${value.slice(5)}` : value
  return (
    <label className="block">
      <span className="mb-2 block text-xs font-semibold text-muted">Mobile number</span>
      <span className={`field-shell !pl-0 ${error ? 'border-danger/60 focus-within:border-danger' : ''}`}>
        <span className="phone-prefix"><span aria-hidden="true" className="phone-flag" />+91</span>
        <Phone aria-hidden="true" className="shrink-0 text-subtle" size={16} />
        <input aria-label="Mobile number, 10 digits" autoComplete="tel-national" className="field-input tabular-nums" inputMode="numeric" maxLength={17} onChange={(event) => onChange(event.target.value)} placeholder="98765 43210" required type="tel" value={pretty} />
        {value.length === 10 && !error && <CheckCircle2 aria-hidden="true" className="shrink-0 text-success" size={16} />}
      </span>
      {error ? <FieldError>{error}</FieldError> : <span className="mt-1.5 block text-[11px] text-subtle">India (+91) · 10-digit mobile number</span>}
    </label>
  )
}

function Field({ label, icon: Icon, error, children }) {
  return <label className="block"><span className="mb-2 block text-xs font-semibold text-muted">{label}</span><span className={`field-shell ${error ? 'border-danger/60 focus-within:border-danger' : ''}`}><Icon aria-hidden="true" className="shrink-0 text-subtle" size={17} />{children}</span>{error && <FieldError>{error}</FieldError>}</label>
}

function FieldError({ children }) {
  return <span className="mt-1.5 block text-xs font-medium text-danger" role="alert">{children}</span>
}

const SHOWCASE = [
  { icon: FileSearch, title: 'Paper Report', body: 'See which sections read as AI-like and which sentences match your sources.', meters: [['AI-like', 24, 'warning'], ['Similarity', 9, 'danger'], ['Format', 86, 'success']] },
  { icon: ClipboardCheck, title: 'Format Check', body: 'Score your paper against IEEE, ACM or Springer rules before you submit.', meters: [['Sections', 100, 'success'], ['References', 78, 'warning'], ['Figures', 92, 'success']] },
  { icon: BookMarked, title: 'Citations', body: 'Fill references from a DOI and check every one against Crossref.', meters: [['Found', 94, 'success'], ['Uncited', 12, 'warning'], ['Style', 88, 'success']] },
  { icon: Presentation, title: 'Slides & poster', body: 'Turn your paper into a .pptx deck and a conference poster.', meters: [['Slides', 100, 'success'], ['Poster', 100, 'success'], ['Figures', 75, 'warning']] },
]

function AuthShowcase() {
  const [active, setActive] = useState(0)
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return undefined
    const timer = window.setInterval(() => setActive((current) => (current + 1) % SHOWCASE.length), 3800)
    return () => window.clearInterval(timer)
  }, [])
  const item = SHOWCASE[active]
  const Icon = item.icon
  return (
    <div className="auth-showcase hidden lg:flex">
      <NeuralCanvas className="auth-canvas" density={0.8} />
      <div aria-hidden="true" className="auth-orb" />
      <div className="relative z-10 flex h-full flex-col">
        <span className="inline-flex w-fit items-center gap-2 rounded-full border border-accent/20 bg-accent/[0.07] px-3 py-1.5 text-[11px] font-semibold uppercase tracking-[0.13em] text-accent"><Sparkles size={13} /> Research paper studio</span>
        <h1 className="mt-7 font-display text-5xl font-bold leading-[1.06] tracking-[-0.04em] text-copy">Check your paper <span className="text-gradient">before you submit.</span></h1>
        <p className="mt-5 max-w-md text-base leading-7 text-muted">AI-likeness, source matches, missing citations and conference format, in one clear report.</p>
        <div aria-live="polite" className="auth-feature mt-auto" key={item.title}>
          <div className="flex items-center gap-3"><span className="auth-feature-icon"><Icon size={18} /></span><span><span className="block text-sm font-semibold text-copy">{item.title}</span><span className="mt-0.5 block text-xs leading-5 text-muted">{item.body}</span></span></div>
          <div className="mt-4 grid grid-cols-3 gap-3">{item.meters.map(([label, value, tone]) => <div key={label}><div className="flex items-baseline justify-between text-[10px]"><span className="font-semibold uppercase tracking-[0.1em] text-subtle">{label}</span><span className="font-display font-semibold text-copy">{value}%</span></div><span className="auth-meter"><span className={`auth-meter-fill auth-meter-${tone}`} style={{ '--meter': `${value}%` }} /></span></div>)}</div>
        </div>
        <div className="mt-4 flex gap-1.5">{SHOWCASE.map((entry, index) => <button aria-label={`Show ${entry.title}`} className={`auth-dot ${index === active ? 'auth-dot-active' : ''}`} key={entry.title} onClick={() => setActive(index)} type="button" />)}</div>
        <p className="mt-6 max-w-md border-l border-accent/35 pl-4 text-xs leading-5 text-subtle">AI-likeness scores are estimates, not proof of authorship.</p>
      </div>
    </div>
  )
}

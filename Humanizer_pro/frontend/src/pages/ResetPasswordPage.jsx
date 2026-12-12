import { useEffect, useState } from 'react'
import { ArrowLeft, CheckCircle2, Eye, EyeOff, LockKeyhole, Sparkles } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { supabase, supabaseConfigured } from '../supabaseClient'
import { Button, Card, Toast } from '../components/UI'

export default function ResetPasswordPage() {
  const navigate = useNavigate()
  const [recoveryReady, setRecoveryReady] = useState(false)
  const [checkingSession, setCheckingSession] = useState(true)
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!supabase) {
      setCheckingSession(false)
      return undefined
    }
    let active = true
    supabase.auth.getSession().then(({ data }) => {
      if (!active) return
      setRecoveryReady(Boolean(data.session))
      setCheckingSession(false)
    }).catch(() => {
      if (active) setCheckingSession(false)
    })
    const { data: { subscription } } = supabase.auth.onAuthStateChange((event, session) => {
      if (event === 'PASSWORD_RECOVERY') setRecoveryReady(Boolean(session))
    })
    return () => {
      active = false
      subscription.unsubscribe()
    }
  }, [])

  async function updatePassword(event) {
    event.preventDefault()
    if (!supabase) return
    setError('')
    if (password.length < 8) {
      setError('Use at least 8 characters for your new password.')
      return
    }
    if (password !== confirmPassword) {
      setError('The passwords do not match.')
      return
    }
    setBusy(true)
    try {
      const { error: updateError } = await supabase.auth.updateUser({ password })
      if (updateError) throw updateError
      const { error: signOutError } = await supabase.auth.signOut()
      if (signOutError) throw signOutError
      navigate('/app', {
        replace: true,
        state: { passwordResetNotice: 'Your password has been updated. Sign in with your new password.' },
      })
    } catch (updateError) {
      setError(updateError instanceof Error ? updateError.message : 'Unable to update your password.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="app-background grid min-h-screen place-items-center px-4 py-10">
      <Toast message={error} onDismiss={() => setError('')} />
      <section className="w-full max-w-md">
        <Link aria-label="Humanizer Pro home" className="mb-6 inline-flex min-h-11 items-center gap-3" to="/">
          <span className="brand-mark"><Sparkles size={18} /></span><span className="font-display text-sm font-bold text-copy">Humanizer <span className="text-accent">Pro</span></span>
        </Link>
        <Card elevated className="p-5 sm:p-7">
          <Button className="mb-5 !min-h-9 !px-1 text-xs" onClick={() => navigate('/app', { replace: true })} variant="ghost"><ArrowLeft size={14} /> Back to sign in</Button>
          <p className="text-[10px] font-bold uppercase tracking-[0.15em] text-accent">Account recovery</p>
          <h1 className="mt-2 font-display text-2xl font-semibold text-copy">Choose a new password</h1>
          {checkingSession ? (
            <p className="mt-4 text-sm text-muted">Checking your recovery link...</p>
          ) : !supabaseConfigured ? (
            <p className="mt-4 text-sm leading-6 text-warning">Supabase authentication is not configured.</p>
          ) : !recoveryReady ? (
            <div className="mt-4">
              <p className="text-sm leading-6 text-muted">This recovery link is missing or has expired. Request a new password reset email and open its link again.</p>
              <Link className="mt-5 inline-flex min-h-11 items-center rounded-control border border-accent/40 px-4 text-sm font-semibold text-accent" to="/app">Return to sign in</Link>
            </div>
          ) : (
            <form className="mt-5 space-y-4" onSubmit={updatePassword} noValidate>
              <label className="block"><span className="mb-2 block text-xs font-semibold text-muted">New password</span><span className="field-shell"><LockKeyhole aria-hidden="true" className="shrink-0 text-subtle" size={17} /><input autoComplete="new-password" className="field-input" minLength={8} onChange={(event) => setPassword(event.target.value)} placeholder="At least 8 characters" required type={showPassword ? 'text' : 'password'} value={password} /><button aria-label={showPassword ? 'Hide password' : 'Show password'} className="icon-control" onClick={() => setShowPassword((visible) => !visible)} type="button">{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button></span></label>
              <label className="block"><span className="mb-2 block text-xs font-semibold text-muted">Confirm new password</span><span className="field-shell"><LockKeyhole aria-hidden="true" className="shrink-0 text-subtle" size={17} /><input autoComplete="new-password" className="field-input" minLength={8} onChange={(event) => setConfirmPassword(event.target.value)} placeholder="Enter it again" required type={showPassword ? 'text' : 'password'} value={confirmPassword} /></span></label>
              <Button className="w-full" loading={busy} type="submit" variant="primary">Update password</Button>
            </form>
          )}
        </Card>
        <p className="mt-4 flex items-center justify-center gap-2 text-center text-[11px] text-subtle"><CheckCircle2 size={13} /> Your password is managed securely by Supabase Auth.</p>
      </section>
    </main>
  )
}

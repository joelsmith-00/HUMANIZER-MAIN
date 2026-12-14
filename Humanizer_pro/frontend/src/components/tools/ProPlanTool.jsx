import { useEffect, useRef, useState } from 'react'
import { BadgeCheck, Check, Crown, Infinity as InfinityIcon, Lock, ShieldCheck, Timer, X } from 'lucide-react'
import { Button, Card, Skeleton } from '../UI'
import { useAuth } from '../../auth/AuthContext'
import { readError } from '../../lib/download'
import { refreshUsage, useToolUsage } from '../../lib/usage'

const CHECKOUT_SRC = 'https://checkout.razorpay.com/v1/checkout.js'
const SERVER_ERROR = 'Could not reach the Humanizer Pro server. It may be waking up (this can take up to a minute on the free plan). Please try again.'

/* Razorpay's checkout script is loaded only when someone opens this page. */
function loadCheckout() {
  if (window.Razorpay) return Promise.resolve(true)
  return new Promise((resolve) => {
    const existing = document.querySelector(`script[src="${CHECKOUT_SRC}"]`)
    const script = existing || document.createElement('script')
    script.addEventListener('load', () => resolve(Boolean(window.Razorpay)))
    script.addEventListener('error', () => resolve(false))
    if (!existing) {
      script.src = CHECKOUT_SRC
      script.async = true
      document.body.appendChild(script)
    }
  })
}

function dateText(value) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })
}

function periodText(days) {
  if (days % 365 === 0) return days === 365 ? 'year' : `${days / 365} years`
  if (days % 30 === 0) return days === 30 ? 'month' : `${days / 30} months`
  return `${days} days`
}

const FREE_POINTS = [[true, 'Every tool'], [true, 'PDF Tools'], [false, '3 uses of each tool per hour'], [false, 'Wait up to an hour after the limit']]
const PRO_POINTS = ['Every tool, as often as you like', 'No waiting, ever', 'PDF Tools without limits', 'Pay with UPI, card, netbanking or wallet']

export default function ProPlanTool({ apiFetch, onError, onSuccess }) {
  const { session } = useAuth()
  const usage = useToolUsage()
  const onErrorRef = useRef(onError)
  onErrorRef.current = onError
  const [config, setConfig] = useState(null)
  const [busy, setBusy] = useState(false)
  const [paid, setPaid] = useState(null)
  const [selectedPlanId, setSelectedPlanId] = useState('pro_30')
  const [reloadCount, setReloadCount] = useState(0)
  const [timedOut, setTimedOut] = useState(false)
  const [payments, setPayments] = useState(null)
  const [paymentId, setPaymentId] = useState('')
  const [claimBusy, setClaimBusy] = useState(false)
  const [claimError, setClaimError] = useState('')
  const [claimSuccess, setClaimSuccess] = useState('')

  useEffect(() => {
    let alive = true
    apiFetch('/api/billing/config')
      .then((response) => {
        if (!response.ok) throw new Error(SERVER_ERROR)
        return response.json()
      })
      .then((payload) => { if (alive) setConfig(payload) })
      .catch(() => {
        if (alive) {
          setConfig(null)
          onErrorRef.current?.(SERVER_ERROR)
        }
      })
    return () => { alive = false }
  }, [apiFetch, reloadCount])

  async function loadPaymentHistory() {
    try {
      const response = await apiFetch('/api/billing/me')
      if (!response.ok) throw new Error('Unable to load payment history')
      const body = await response.json()
      setPayments(body.payments || [])
    } catch {
      setPayments([])
    }
  }

  useEffect(() => {
    loadPaymentHistory()
  }, [apiFetch])

  useEffect(() => {
    setTimedOut(false)
    const timer = window.setTimeout(() => setTimedOut(true), 20000)
    return () => window.clearTimeout(timer)
  }, [reloadCount])

  function retry() {
    setConfig(null)
    setTimedOut(false)
    setReloadCount((count) => count + 1)
    refreshUsage()
  }

  async function pay() {
    setBusy(true)
    try {
      const [ready, response] = await Promise.all([
        loadCheckout(),
        apiFetch('/api/billing/order', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ plan_id: selectedPlanId }),
        }),
      ])
      if (!response.ok) throw new Error(await readError(response, 'Could not start the payment'))
      if (!ready) throw new Error('Razorpay could not load. Check your internet connection or turn off an ad blocker, then try again.')
      const order = await response.json()
      const checkout = new window.Razorpay({
        key: order.key_id,
        order_id: order.order_id,
        amount: order.amount,
        currency: order.currency,
        name: 'Humanizer Pro',
        description: `Pro plan · ${order.days} days`,
        prefill: { name: order.name || '', email: order.email || '' },
        notes: { plan: 'pro' },
        theme: { color: '#bef080' },
        handler: async (result) => {
          setBusy(true)
          try {
            const confirm = await apiFetch('/api/billing/verify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(result) })
            if (!confirm.ok) throw new Error(await readError(confirm, 'The payment could not be confirmed'))
            const body = await confirm.json()
            setPaid(body)
            await refreshUsage()
            await loadPaymentHistory()
            onSuccess?.(`Payment received: ${selectedPlan?.days || order.days} days of Pro, until ${dateText(body.pro_until)}. Razorpay has emailed your receipt.`)
          } catch (confirmError) {
            onError?.(`${confirmError.message} Payment id: ${result.razorpay_payment_id}`)
          } finally {
            setBusy(false)
          }
        },
        modal: { ondismiss: () => setBusy(false) },
      })
      checkout.on('payment.failed', (event) => {
        onError?.(event?.error?.description || 'The payment failed. No money was taken; please try again.')
        setBusy(false)
      })
      checkout.open()
    } catch (payError) {
      onError?.(payError.message)
      setBusy(false)
    }
  }

  async function claimPayment() {
    setClaimBusy(true)
    setClaimError('')
    setClaimSuccess('')
    try {
      const response = await apiFetch('/api/billing/claim', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ payment_id: paymentId.trim() }),
      })
      if (!response.ok) throw new Error(await readError(response, 'The payment could not be claimed'))
      const body = await response.json()
      setPaid(body)
      setClaimSuccess(`Pro is active for ${body.days} days, until ${dateText(body.pro_until)}.`)
      await refreshUsage()
      await loadPaymentHistory()
    } catch (claimError) {
      setClaimError(claimError.message)
    } finally {
      setClaimBusy(false)
    }
  }

  if (!config || !usage) {
    if (timedOut) {
      return (
        <div className="rounded-control border border-line bg-background/40 p-5">
          <p className="text-sm leading-6 text-muted">{SERVER_ERROR}</p>
          <Button className="mt-4" onClick={retry} variant="secondary">Try again</Button>
        </div>
      )
    }
    return <div className="space-y-3"><Skeleton className="h-8 w-1/2" /><Skeleton className="h-56 w-full" /></div>
  }

  const isPro = usage.plan === 'pro'
  const until = paid?.pro_until || usage.pro_until
  const plans = config.plans ?? []
  const selectedPlan = plans.find((plan) => plan.id === selectedPlanId) || plans[0]
  const price = selectedPlan?.price_inr ?? config.price_inr ?? 100
  const period = periodText(selectedPlan?.days ?? config.days ?? 30)
  const userEmail = session?.user?.email || ''

  return (
    <div className="space-y-6">
      <div>
        <h2 className="flex items-center gap-2 font-display text-xl font-semibold text-copy"><Crown className="text-accent" size={20} />Humanizer Pro</h2>
        <p className="mt-1.5 max-w-2xl text-sm leading-6 text-muted">Use every tool as often as you like. Free accounts can use each tool 3 times an hour.</p>
      </div>

      {isPro && (
        <div className="pro-status">
          <BadgeCheck className="shrink-0 text-accent" size={22} />
          <div className="min-w-0 flex-1">
            <p className="font-semibold text-copy">You are on Pro.</p>
            <p className="text-sm text-muted">{until ? `Your Pro plan is active until ${dateText(until)}. Paying again adds another ${period}.` : usage.is_admin ? 'Admins never have a limit.' : 'Your admin gave you Pro with no end date.'}</p>
          </div>
        </div>
      )}

      <div className="pro-plans">
        <div className="pro-card">
          <p className="text-sm font-semibold text-muted">Free</p>
          <p className="mt-2 font-display text-3xl font-bold text-copy">₹0</p>
          <ul className="mt-5 space-y-2.5 text-sm">
            {FREE_POINTS.map(([good, text]) => <li className="flex items-center gap-2.5 text-muted" key={text}>{good ? <Check className="text-success" size={15} /> : <Timer className="text-warning" size={15} />}{text}</li>)}
          </ul>
          {!isPro && <p className="mt-6 text-xs text-subtle">Your current plan</p>}
        </div>

        {plans.map((plan) => (
          <button
            type="button"
            key={plan.id}
            aria-pressed={selectedPlanId === plan.id}
            className={`pro-card text-left ${selectedPlanId === plan.id ? 'pro-card-featured' : ''}`}
            onClick={() => setSelectedPlanId(plan.id)}
          >
            {plan.id === 'pro_30' && <span className="pro-card-ribbon">Best value</span>}
            <p className="flex items-center gap-1.5 text-sm font-semibold text-accent"><Crown size={14} />Pro</p>
            <p className="mt-2 font-display text-3xl font-bold text-copy">₹{plan.price_inr}<span className="ml-1 text-sm font-medium text-muted">/ {plan.days} days</span></p>
            <ul className="mt-5 space-y-2.5 text-sm">
              {PRO_POINTS.map((text) => <li className="flex items-center gap-2.5 text-copy" key={text}><InfinityIcon className="text-accent" size={15} />{text}</li>)}
            </ul>
          </button>
        ))}
      </div>

      <Card className="p-5">
        <h2 className="text-sm font-semibold text-copy">Your payments</h2>
        {payments === null ? (
          <Skeleton className="mt-4 h-20 w-full" />
        ) : payments.length ? (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full min-w-[38rem] text-left text-sm">
              <thead className="text-xs uppercase tracking-[0.1em] text-subtle"><tr><th className="pb-2">Date</th><th className="pb-2">Plan</th><th className="pb-2">Amount</th><th className="pb-2">Payment id</th><th className="pb-2">Pro until</th></tr></thead>
              <tbody>
                {payments.map((payment) => (
                  <tr className="border-t border-line" key={payment.payment_id}>
                    <td className="py-2 text-muted">{dateText(payment.paid_at)}</td>
                    <td className="py-2 text-copy">{payment.days} days</td>
                    <td className="py-2 text-copy">₹{payment.amount_inr}</td>
                    <td className="py-2 font-mono text-xs text-muted">{payment.payment_id}</td>
                    <td className="py-2 text-muted">{dateText(payment.pro_until)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="mt-3 text-sm text-muted">No payments yet.</p>
        )}
      </Card>

      {config.enabled ? (
        <Button className="w-full" disabled={usage.is_admin || (isPro && !until) || !selectedPlan} loading={busy} onClick={pay} variant="primary">
          <Lock size={15} />Pay ₹{price} with Razorpay
        </Button>
      ) : (
        <p className="flex items-start gap-2 rounded-control border border-line bg-background/40 p-3 text-xs leading-5 text-muted"><X className="mt-0.5 shrink-0 text-subtle" size={14} />Online payment is not switched on yet. Ask your admin to give you Pro.</p>
      )}
      {config.enabled && config.test_mode && <p className="mt-2 text-center text-[11px] text-warning">Test mode: no real money is taken.</p>}
      {config.payment_page_url && (
        <Card className="min-w-0 p-5">
          <h2 className="text-sm font-semibold text-copy">Or pay with our Razorpay page</h2>
          <div className="mt-4 space-y-5">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.08em] text-subtle">Step 1</p>
              <p className="mt-2 text-sm leading-6 text-muted">Enter Rs {price} on the payment page.</p>
              <p className="mt-1 break-all text-sm leading-6 text-muted">Use the same email as your Humanizer Pro account: {userEmail}</p>
              <a
                className="mt-3 inline-flex min-h-11 items-center justify-center rounded-control border border-line bg-white/[0.035] px-4 py-2.5 text-sm font-semibold text-copy transition hover:border-line-strong hover:bg-white/[0.07] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                href={config.payment_page_url}
                rel="noopener noreferrer"
                target="_blank"
              >
                Open payment page
              </a>
            </div>
            <div className="min-w-0 border-t border-line pt-5">
              <p className="text-xs font-semibold uppercase tracking-[0.08em] text-subtle">Step 2</p>
              <label className="mt-2 block text-sm leading-6 text-muted" htmlFor="razorpay-payment-id">Payment ID (starts with pay_)</label>
              <div className="mt-2 flex min-w-0 flex-col gap-2 sm:flex-row">
                <input
                  aria-label="Payment ID (starts with pay_)"
                  autoComplete="off"
                  className="field-input field-shell min-w-0 flex-1"
                  id="razorpay-payment-id"
                  onChange={(event) => setPaymentId(event.target.value)}
                  placeholder="pay_..."
                  type="text"
                  value={paymentId}
                />
                <Button className="w-full sm:w-auto" disabled={!paymentId.trim()} loading={claimBusy} onClick={claimPayment} variant="primary">
                  I have paid - activate Pro
                </Button>
              </div>
              {claimError && <p role="alert" className="mt-3 text-sm leading-6 text-danger">{claimError}</p>}
              {claimSuccess && <p role="status" className="mt-3 text-sm leading-6 text-success">{claimSuccess}</p>}
            </div>
          </div>
        </Card>
      )}
      <p className="flex items-center gap-2 text-xs text-subtle"><ShieldCheck className="text-accent" size={14} />Payments are handled by Razorpay. Humanizer Pro never sees or stores your card or UPI details. Pro is one-time per {period}; it does not renew by itself.</p>
    </div>
  )
}

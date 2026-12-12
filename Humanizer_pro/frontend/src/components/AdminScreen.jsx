import { useEffect, useState } from 'react'
import { Crown, IndianRupee, RefreshCw, Search, Users } from 'lucide-react'
import { Badge, Button, Card, Toast } from './UI'
import { readError } from '../lib/download'

function duration(seconds) {
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  return hours ? `${hours} h ${minutes} min` : `${minutes} min`
}

function when(value) {
  if (!value) return '—'
  const date = typeof value === 'number' ? new Date(value * 1000) : new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
}

function seconds(value) {
  if (!value) return null
  if (typeof value === 'number') return value
  const time = new Date(value).getTime()
  return Number.isNaN(time) ? null : time / 1000
}

function ago(value) {
  const stamp = seconds(value)
  if (!stamp) return 'Never'
  const elapsed = Math.max(0, Date.now() / 1000 - stamp)
  if (elapsed < 120) return 'Just now'
  if (elapsed < 3600) return `${Math.round(elapsed / 60)} min ago`
  if (elapsed < 86400) return `${Math.round(elapsed / 3600)} h ago`
  return `${Math.round(elapsed / 86400)} days ago`
}

function lastSeen(user) {
  const stamps = [seconds(user.last_active), seconds(user.last_sign_in)].filter(Boolean)
  return stamps.length ? Math.max(...stamps) : null
}

const SOURCE_NOTE = {
  'supabase-auth': 'Everyone who has signed up, from Supabase. Pro users have no hourly limit.',
  supabase: 'Everyone in the profiles table. Pro users have no hourly limit.',
  activity: 'People who have used the app on this server since it started. Set SUPABASE_SERVICE_ROLE_KEY on the server to list everyone who has signed up.',
}

function PaymentsCard({ data }) {
  const rows = data?.payments || []
  const billing = data?.billing
  return (
    <Card className="p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-copy"><IndianRupee className="text-accent" size={16} />Pro payments <Badge>{rows.length}</Badge></h2>
        {billing && <span className="text-xs text-subtle">{billing.enabled ? `Razorpay ${billing.test_mode ? 'test mode' : 'live'} · ₹${billing.price_inr} for ${billing.days} days` : 'Razorpay is not set up (add RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET on the server).'}</span>}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[30rem] text-left text-sm">
          <thead className="text-xs uppercase tracking-[0.1em] text-subtle"><tr><th className="pb-2">Name</th><th className="pb-2">Amount</th><th className="pb-2">Date</th><th className="pb-2">Payment id</th></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr className="border-t border-line" key={row.payment_id}>
                <td className="py-2 font-medium text-copy">{row.name}</td>
                <td className="py-2 text-copy">{row.amount_inr != null ? `₹${row.amount_inr}` : '—'}</td>
                <td className="py-2 text-muted">{when(row.at)}</td>
                <td className="py-2 font-mono text-xs text-muted">{row.payment_id}</td>
              </tr>
            ))}
            {!rows.length && <tr><td className="py-5 text-center text-muted" colSpan={4}>No payments yet.</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-[11px] text-subtle">Payments recorded by this server. The Razorpay dashboard has the full list, refunds and settlements.</p>
    </Card>
  )
}

function UsersCard({ data, query, setQuery, onPlan, savingId }) {
  const [filter, setFilter] = useState('all')
  const all = data?.users || []
  const proCount = all.filter((user) => user.plan === 'pro').length
  const users = all
    .filter((user) => filter === 'all' || (filter === 'pro' ? user.plan === 'pro' : user.plan !== 'pro'))
    .filter((user) => user.name.toLowerCase().includes(query.trim().toLowerCase()))
  const filters = [['all', 'All', all.length], ['pro', 'Pro', proCount], ['free', 'Free', all.length - proCount]]
  return (
    <Card className="p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-copy"><Users className="text-accent" size={16} />Users <Badge>{data?.total ?? 0}</Badge><Badge tone="accent"><Crown size={11} /> {proCount} Pro</Badge></h2>
          <p className="mt-1 max-w-xl text-xs leading-5 text-subtle">{SOURCE_NOTE[data?.source] || SOURCE_NOTE.activity}</p>
        </div>
        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
          <div aria-label="Filter by plan" className="plan-filter" role="tablist">
            {filters.map(([id, label, count]) => <button aria-selected={filter === id} className={filter === id ? 'plan-filter-active' : ''} key={id} onClick={() => setFilter(id)} role="tab" type="button">{label} <span>{count}</span></button>)}
          </div>
          <label className="field-shell !min-h-10 w-full sm:w-56"><Search className="text-subtle" size={15} /><input className="field-input !py-2" onChange={(event) => setQuery(event.target.value)} placeholder="Search names" value={query} /></label>
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[44rem] text-left text-sm">
          <thead className="text-xs uppercase tracking-[0.1em] text-subtle"><tr><th className="pb-2">Name</th><th className="pb-2">Role</th><th className="pb-2">Plan</th><th className="pb-2">Joined</th><th className="pb-2">Last seen</th><th className="pb-2 text-right">Tool uses</th><th className="pb-2 text-right"><span className="sr-only">Change plan</span></th></tr></thead>
          <tbody>
            {users.map((user) => {
              const pro = user.plan === 'pro'
              return (
                <tr className="border-t border-line" key={user.id}>
                  <td className="py-2"><span className="flex items-center gap-2.5"><span aria-hidden="true" className={`user-avatar ${pro ? 'user-avatar-pro' : ''}`}>{user.name.charAt(0).toUpperCase()}</span><span className="font-medium text-copy">{user.name}</span></span></td>
                  <td className="py-2">{user.role ? <Badge tone={/faculty|guide/i.test(user.role) ? 'accent' : 'neutral'}>{user.role}</Badge> : <span className="text-subtle">—</span>}</td>
                  <td className="py-2">{pro ? <span className="flex flex-col items-start gap-0.5"><span className="plan-badge plan-badge-pro"><Crown size={11} />Pro</span><span className="text-[10px] text-subtle">{user.pro_until ? `paid · until ${when(user.pro_until)}` : 'given by admin'}</span></span> : <span className="plan-badge">Free</span>}</td>
                  <td className="py-2 text-muted">{when(user.joined)}</td>
                  <td className="py-2 text-muted">{ago(lastSeen(user))}</td>
                  <td className="py-2 text-right font-mono text-copy">{user.tool_uses}</td>
                  <td className="py-2 pl-3 text-right">
                    <button className={`plan-action ${pro ? 'plan-action-remove' : ''}`} disabled={savingId === user.id} onClick={() => onPlan(user, pro ? 'free' : 'pro')} type="button">
                      {savingId === user.id ? 'Saving…' : pro ? 'Remove Pro' : <><Crown size={12} />Give Pro</>}
                    </button>
                  </td>
                </tr>
              )
            })}
            {!users.length && <tr><td className="py-6 text-center text-muted" colSpan={7}>{query ? 'No names match your search.' : filter === 'pro' ? 'No one is on Pro yet.' : 'No users yet.'}</td></tr>}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

export default function AdminScreen({ apiFetch }) {
  const [users, setUsers] = useState(null)
  const [query, setQuery] = useState('')
  const [stats, setStats] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [payments, setPayments] = useState(null)
  const [savingId, setSavingId] = useState(null)

  async function changePlan(user, plan) {
    if (plan === 'free' && !window.confirm(`Move ${user.name} back to the Free plan (3 uses of each tool an hour)?`)) return
    setSavingId(user.id)
    try {
      const response = await apiFetch(`/api/admin/users/${encodeURIComponent(user.id)}/plan`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ plan }) })
      if (!response.ok) throw new Error(await readError(response, 'Unable to change the plan'))
      setUsers((current) => current && {
        ...current,
        pro: (current.pro || 0) + (plan === 'pro' ? 1 : -1),
        users: current.users.map((item) => (item.id === user.id ? { ...item, plan } : item)),
      })
      setNotice(plan === 'pro' ? `${user.name} is now on Pro: no hourly limit.` : `${user.name} is back on the Free plan.`)
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setSavingId(null)
    }
  }

  async function load() {
    setBusy(true)
    try {
      const [response, usersResponse, paymentsResponse] = await Promise.all([apiFetch('/api/admin/stats'), apiFetch('/api/admin/users'), apiFetch('/api/admin/payments')])
      if (!response.ok) throw new Error(await readError(response, 'Unable to load stats'))
      setStats(await response.json())
      if (usersResponse.ok) setUsers(await usersResponse.json())
      if (paymentsResponse.ok) setPayments(await paymentsResponse.json())
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => { load() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const providers = Array.isArray(stats?.providers) ? stats.providers : []
  return (
    <section className="fade-slide mx-auto w-full max-w-6xl">
      <Toast message={error} onDismiss={() => setError('')} />
      <Toast message={notice} onDismiss={() => setNotice('')} tone="success" />
      <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow"><span className="eyebrow-line" /> Admin</p>
          <h1 className="page-title">Users, usage and server health</h1>
          <p className="page-intro">Everyone who has signed up, their plan (give Pro for unlimited use), request counts since the last restart, AI provider status and configuration. No paper content is shown here.</p>
        </div>
        <Button loading={busy} onClick={load}><RefreshCw size={15} />Refresh</Button>
      </div>
      {stats && (
        <div className="space-y-5">
          <UsersCard data={users} onPlan={changePlan} query={query} savingId={savingId} setQuery={setQuery} />
          <PaymentsCard data={payments} />
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              ['Uptime', duration(stats.usage.uptime_seconds)],
              ['Requests', stats.usage.total_requests],
              ['Signed-in users', stats.usage.active_users],
              ['Jobs in memory', `${stats.jobs.humanize_jobs_in_memory} / ${stats.jobs.paper_drafts_in_memory}`],
            ].map(([label, value]) => (
              <Card className="p-4" key={label}><p className="text-xs font-semibold uppercase tracking-[0.12em] text-subtle">{label}</p><p className="mt-2 font-display text-2xl font-semibold text-copy">{value}</p></Card>
            ))}
          </div>
          <div className="grid gap-5 lg:grid-cols-2">
            <Card className="p-5">
              <h2 className="mb-3 text-sm font-semibold text-copy">AI providers</h2>
              <ul className="space-y-2 text-sm">
                {providers.map((info) => (
                  <li className="flex items-center gap-2" key={info.provider}>
                    <span className="flex-1 text-copy">{info.provider} <span className="text-xs text-subtle">{info.model}</span></span>
                    <Badge tone={info.configured ? 'success' : 'neutral'}>{info.configured ? 'Key set' : 'No key'}</Badge>
                    {info.remaining_estimated_daily_tokens != null && <Badge>{Number(info.remaining_estimated_daily_tokens).toLocaleString()} tokens left today</Badge>}
                  </li>
                ))}
              </ul>
            </Card>
            <Card className="p-5">
              <h2 className="mb-3 text-sm font-semibold text-copy">Configuration</h2>
              <dl className="space-y-1.5 text-sm">
                {Object.entries(stats.config).map(([key, value]) => (
                  <div className="flex gap-3" key={key}><dt className="flex-1 text-muted">{key.replaceAll('_', ' ')}</dt><dd className="truncate text-copy">{typeof value === 'boolean' ? (value ? 'yes' : 'no') : String(value)}</dd></div>
                ))}
              </dl>
            </Card>
          </div>
          <Card className="overflow-x-auto p-5">
            <h2 className="mb-3 text-sm font-semibold text-copy">Endpoints</h2>
            <table className="w-full min-w-[32rem] text-left text-sm">
              <thead className="text-xs uppercase tracking-[0.1em] text-subtle"><tr><th className="pb-2">Route</th><th className="pb-2 text-right">Calls</th><th className="pb-2 text-right">Errors</th><th className="pb-2 text-right">Avg ms</th></tr></thead>
              <tbody>
                {stats.usage.endpoints.map((endpoint) => (
                  <tr className="border-t border-line" key={endpoint.route}>
                    <td className="py-1.5 font-mono text-xs text-copy">{endpoint.route}</td>
                    <td className="py-1.5 text-right text-copy">{endpoint.count}</td>
                    <td className={`py-1.5 text-right ${endpoint.errors ? 'text-danger' : 'text-muted'}`}>{endpoint.errors}</td>
                    <td className="py-1.5 text-right text-muted">{endpoint.avg_ms}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </div>
      )}
    </section>
  )
}

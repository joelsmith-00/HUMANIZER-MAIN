import { useEffect, useRef, useState } from 'react'
import { ChevronDown, Timer, Crown } from 'lucide-react'
import { NAV_GROUPS, findNavItem } from './nav'
import { useToolUsage } from '../../lib/usage'

/** True when every limited tool on this tab has no uses left this hour. */
function exhausted(item, usage) {
  if (!usage || usage.unlimited || !item.usage?.length) return false
  return item.usage.every((key) => usage.tools?.[key]?.remaining === 0)
}

export default function Sidebar({ active, isAdmin, name, onSelect }) {
  const usage = useToolUsage()
  const [open, setOpen] = useState(false)
  const panelRef = useRef(null)
  const current = findNavItem(active)
  const CurrentIcon = current?.icon

  useEffect(() => {
    if (!open) return undefined
    const close = (event) => { if (panelRef.current && !panelRef.current.contains(event.target)) setOpen(false) }
    const onKey = (event) => { if (event.key === 'Escape') setOpen(false) }
    document.addEventListener('pointerdown', close)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('pointerdown', close); document.removeEventListener('keydown', onKey) }
  }, [open])

  function choose(id) {
    onSelect(id)
    setOpen(false)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const groups = NAV_GROUPS.map((group) => ({ ...group, items: group.items.filter((item) => !item.adminOnly || isAdmin) }))

  return (
    <aside className="workspace-sidebar" ref={panelRef}>
      <button aria-expanded={open} className="sidebar-toggle" onClick={() => setOpen((value) => !value)} type="button">
        {CurrentIcon && <CurrentIcon className="text-accent" size={17} />}
        <span className="min-w-0 flex-1 truncate text-left"><span className="block text-[10px] font-semibold uppercase tracking-[0.12em] text-subtle">{current?.group}</span>{current?.label}</span>
        <ChevronDown className={`transition ${open ? 'rotate-180' : ''}`} size={17} />
      </button>
      <nav aria-label="Workspace" className={`sidebar-panel ${open ? 'sidebar-panel-open' : ''}`}>
        {name && <p className="sidebar-hello">Hi, {name} 👋</p>}
        {groups.map((group) => (
          <div className="sidebar-group" key={group.label}>
            <p className="sidebar-group-label">{group.label}</p>
            <ul>
              {group.items.map((item) => {
                const Icon = item.icon
                const isActive = item.id === active
                const empty = exhausted(item, usage)
                return (
                  <li key={item.id}>
                    <button aria-current={isActive ? 'page' : undefined} className={`sidebar-link ${isActive ? 'sidebar-link-active' : ''}`} onClick={() => choose(item.id)} type="button">
                      <Icon aria-hidden="true" size={16} />
                      <span className="min-w-0 flex-1 truncate">{item.label}</span>
                      {empty && <Timer aria-label="Hourly limit reached" className="text-warning" size={13} />}
                      {!empty && item.badge && <span className="sidebar-badge">{item.badge}</span>}
                    </button>
                  </li>
                )
              })}
            </ul>
          </div>
        ))}
        {usage?.plan === 'pro' && !usage.is_admin && <p className="sidebar-note sidebar-note-pro"><Crown size={13} /> Pro plan: use every tool as often as you like.</p>}
        {usage && !usage.unlimited && <p className="sidebar-note">Each tool can be used {usage.limit} times an hour. <button className="sidebar-note-link" onClick={() => choose('pro')} type="button">Go Pro</button> to remove the limit.</p>}
      </nav>
    </aside>
  )
}

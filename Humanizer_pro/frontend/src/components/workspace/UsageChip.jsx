import { Crown, Infinity as InfinityIcon, Timer } from 'lucide-react'
import { Link } from 'react-router-dom'
import { minutesText, useToolUsage } from '../../lib/usage'

/** "2 of 3 uses left this hour" for each tool key shown on a tab. */
export default function UsageChip({ keys = [] }) {
  const usage = useToolUsage()
  if (!usage) return null
  if (usage.plan === 'pro' && !usage.is_admin) {
    return <span className="usage-chip usage-chip-pro"><Crown size={13} /> Pro plan · unlimited</span>
  }
  if (!keys.length) return null
  if (usage.unlimited) {
    return <span className="usage-chip usage-chip-ok"><InfinityIcon size={13} /> No usage limit</span>
  }
  return (
    <span className="flex flex-wrap items-center justify-end gap-2">
      {keys.map((key) => {
        const tool = usage.tools?.[key]
        if (!tool) return null
        const empty = tool.remaining === 0
        return (
          <span className={`usage-chip ${empty ? 'usage-chip-empty' : tool.remaining === 1 ? 'usage-chip-low' : 'usage-chip-ok'}`} key={key} title={`Each tool can be used ${usage.limit} times an hour.`}>
            <Timer size={13} />
            {keys.length > 1 && <span className="font-semibold">{tool.label}:</span>}
            {empty ? `Limit reached · try again in ${minutesText(tool.reset_in)}` : `${tool.remaining} of ${usage.limit} uses left this hour`}
            <span aria-hidden="true" className="usage-pips">{Array.from({ length: usage.limit }, (_, index) => <span className={index < tool.remaining ? 'usage-pip-on' : ''} key={index} />)}</span>
          </span>
        )
      })}
      {keys.some((key) => usage.tools?.[key]?.remaining === 0) && <Link className="usage-chip usage-chip-pro" to="/app/pro"><Crown size={13} /> Go Pro: no limit</Link>}
    </span>
  )
}

import { BookMarked, ClipboardCheck, Crown, FilePlus2, FileSearch, FileStack, Gauge, GitCompare, History, LayoutTemplate, Link2, ListChecks, PenLine, ScanText, Wand2 } from 'lucide-react'

/* Every workspace tab, grouped for the sidebar. `usage` lists the tool keys whose
   hourly limit is shown on that tab (see backend/tool_quota.py). */
export const NAV_GROUPS = [
  {
    label: 'Check',
    items: [
      { id: 'analyze', label: 'Analyze & Humanize', icon: ScanText, usage: ['analyze', 'humanize'] },
      { id: 'report', label: 'Plagiarism & paper report', icon: FileSearch, usage: ['paper-report'], badge: 'New' },
      { id: 'format', label: 'Format Check', icon: ClipboardCheck, usage: ['format-check'] },
      { id: 'writing', label: 'Writing & grammar', icon: PenLine, usage: ['writing', 'grammar'] },
      { id: 'citations', label: 'Citations', icon: BookMarked, usage: ['reference-check'] },
    ],
  },
  {
    label: 'Create',
    items: [
      { id: 'paper', label: 'Generate Paper', icon: FilePlus2, usage: ['generate-paper'] },
      { id: 'reformat', label: 'Reformat Word paper', icon: Wand2, usage: ['reformat'] },
      { id: 'slides', label: 'Slides & poster', icon: LayoutTemplate, usage: ['slides', 'poster'] },
      { id: 'pdf', label: 'PDF Tools', icon: FileStack, usage: [], badge: 'New' },
    ],
  },
  {
    label: 'Collaborate',
    items: [
      { id: 'compare', label: 'Compare versions', icon: GitCompare, usage: ['compare'] },
      { id: 'review', label: 'Guide review links', icon: Link2, usage: ['review-links'] },
      { id: 'team', label: 'Team & checklist', icon: ListChecks, usage: [] },
    ],
  },
  {
    label: 'Account',
    items: [
      { id: 'pro', label: 'Go Pro', icon: Crown, usage: [] },
      { id: 'history', label: 'History', icon: History, usage: [] },
      { id: 'admin', label: 'Admin', icon: Gauge, usage: [], adminOnly: true },
    ],
  },
]

export const NAV_ITEMS = NAV_GROUPS.flatMap((group) => group.items.map((item) => ({ ...item, group: group.label })))

export function findNavItem(id) {
  return NAV_ITEMS.find((item) => item.id === id)
}

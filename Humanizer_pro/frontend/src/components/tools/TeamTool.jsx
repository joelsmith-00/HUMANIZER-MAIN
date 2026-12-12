import { useEffect, useState } from 'react'
import { CheckSquare, Plus, Square, Trash2, Users } from 'lucide-react'
import { Badge, Button, Card } from '../UI'
import { ToolHeader } from './common'

const STORAGE_KEY = 'humanizer.team.v1'
const SECTIONS = ['Abstract', 'I. Introduction', 'II. Related Work', 'III. Methodology', 'IV. Results and Discussion', 'V. Conclusion', 'References', 'Figures and tables']
const STATUSES = [
  { id: 'todo', label: 'Not started', tone: 'neutral' },
  { id: 'drafting', label: 'Writing', tone: 'warning' },
  { id: 'review', label: 'With guide', tone: 'accent' },
  { id: 'done', label: 'Done', tone: 'success' },
]
const CHECKLIST = [
  { id: 'template', label: "Used the conference's official template (or checked our layout against it)" },
  { id: 'pages', label: 'Within the page limit, including references' },
  { id: 'authors', label: 'Author names, departments, colleges and emails are correct' },
  { id: 'abstract', label: 'Abstract is 150 to 250 words, with no citations' },
  { id: 'keywords', label: '3 to 10 keywords, in alphabetical order' },
  { id: 'figures', label: 'Every figure and table is mentioned in the text and has a caption' },
  { id: 'equations', label: 'Equations are numbered and referred to as Eq. (1)' },
  { id: 'references', label: 'Every reference is real, cited in the text, and in IEEE style (checked with the Citation helper)' },
  { id: 'report', label: 'Read the integrity report and rewrote flagged parts in our own words' },
  { id: 'disclosure', label: 'Acknowledged any AI tools we used, as the conference requires' },
  { id: 'guide', label: 'Guide has reviewed and approved the final version' },
  { id: 'pdf', label: 'Final PDF checked (IEEE PDF eXpress if the conference asks for it)' },
  { id: 'copyright', label: 'Copyright form signed after acceptance' },
]

function load() {
  try {
    const stored = JSON.parse(window.localStorage.getItem(STORAGE_KEY) || 'null')
    if (stored && Array.isArray(stored.members)) return stored
  } catch {
    // corrupted storage: start fresh
  }
  return { members: [], sections: Object.fromEntries(SECTIONS.map((name) => [name, { owner: '', status: 'todo' }])), checklist: {} }
}

export default function TeamTool() {
  const [state, setState] = useState(load)
  const [name, setName] = useState('')
  const [role, setRole] = useState('Co-author')

  useEffect(() => { window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state)) }, [state])

  function addMember() {
    const clean = name.trim()
    if (!clean || state.members.some((member) => member.name === clean)) return
    setState({ ...state, members: [...state.members, { name: clean, role }] })
    setName('')
  }

  function removeMember(memberName) {
    const sections = Object.fromEntries(Object.entries(state.sections).map(([key, value]) => [key, value.owner === memberName ? { ...value, owner: '' } : value]))
    setState({ ...state, members: state.members.filter((member) => member.name !== memberName), sections })
  }

  function updateSection(section, patch) {
    setState({ ...state, sections: { ...state.sections, [section]: { ...(state.sections[section] || { owner: '', status: 'todo' }), ...patch } } })
  }

  const done = CHECKLIST.filter((item) => state.checklist[item.id]).length
  const sectionsDone = SECTIONS.filter((section) => state.sections[section]?.status === 'done').length

  return (
    <div className="space-y-5">
      <ToolHeader title="Team and submission checklist">Split the paper between team members, track who is writing what, and tick off everything the conference expects before you submit. Saved in this browser only.</ToolHeader>
      <Card className="p-5">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-copy"><Users className="text-accent" size={16} />Team</h3>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input className="field-input field-shell flex-1" maxLength={80} onChange={(event) => setName(event.target.value)} onKeyDown={(event) => event.key === 'Enter' && addMember()} placeholder="Name" value={name} />
          <select className="field-input field-shell sm:w-44" onChange={(event) => setRole(event.target.value)} value={role}>{['Lead author', 'Co-author', 'Guide'].map((r) => <option key={r}>{r}</option>)}</select>
          <Button disabled={!name.trim()} onClick={addMember}><Plus size={15} />Add</Button>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {state.members.map((member) => (
            <span className="inline-flex items-center gap-2 rounded-full border border-line bg-white/[0.04] py-1 pl-3 pr-1 text-xs text-copy" key={member.name}>
              {member.name} <span className="text-subtle">{member.role}</span>
              <button aria-label={`Remove ${member.name}`} className="grid h-6 w-6 place-items-center rounded-full text-muted hover:bg-white/10" onClick={() => removeMember(member.name)} type="button"><Trash2 size={12} /></button>
            </span>
          ))}
        </div>
      </Card>

      <Card className="p-5">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-copy">Sections <Badge tone={sectionsDone === SECTIONS.length ? 'success' : 'neutral'}>{sectionsDone}/{SECTIONS.length} done</Badge></h3>
        <div className="space-y-2">
          {SECTIONS.map((section) => {
            const entry = state.sections[section] || { owner: '', status: 'todo' }
            return (
              <div className="grid gap-2 border-b border-line pb-2 text-sm last:border-0 sm:grid-cols-[minmax(0,1fr)_12rem_10rem] sm:items-center" key={section}>
                <span className="text-copy">{section}</span>
                <select aria-label={`Owner of ${section}`} className="field-input field-shell text-xs" onChange={(event) => updateSection(section, { owner: event.target.value })} value={entry.owner}>
                  <option value="">Unassigned</option>
                  {state.members.map((member) => <option key={member.name} value={member.name}>{member.name}</option>)}
                </select>
                <select aria-label={`Status of ${section}`} className="field-input field-shell text-xs" onChange={(event) => updateSection(section, { status: event.target.value })} value={entry.status}>
                  {STATUSES.map((status) => <option key={status.id} value={status.id}>{status.label}</option>)}
                </select>
              </div>
            )
          })}
        </div>
      </Card>

      <Card className="p-5">
        <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-copy">Submission checklist <Badge tone={done === CHECKLIST.length ? 'success' : 'warning'}>{done}/{CHECKLIST.length}</Badge></h3>
        <div className="mb-4 h-2 overflow-hidden rounded-full bg-white/[0.06]"><div className="h-full rounded-full bg-accent transition-all" style={{ width: `${(100 * done) / CHECKLIST.length}%` }} /></div>
        <ul className="space-y-1">
          {CHECKLIST.map((item) => {
            const checked = Boolean(state.checklist[item.id])
            const Icon = checked ? CheckSquare : Square
            return (
              <li key={item.id}>
                <button className="flex w-full items-start gap-3 rounded-control px-2 py-2 text-left text-sm hover:bg-white/[0.04]" onClick={() => setState({ ...state, checklist: { ...state.checklist, [item.id]: !checked } })} type="button">
                  <Icon className={`mt-0.5 shrink-0 ${checked ? 'text-success' : 'text-subtle'}`} size={17} />
                  <span className={checked ? 'text-muted line-through' : 'text-copy'}>{item.label}</span>
                </button>
              </li>
            )
          })}
        </ul>
      </Card>
    </div>
  )
}

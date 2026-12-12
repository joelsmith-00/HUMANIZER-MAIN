import { useState } from 'react'
import { Check, SpellCheck, X } from 'lucide-react'
import { Badge, Button, Card } from '../UI'
import { plural, readError } from '../../lib/download'
import { Segmented, TEXTAREA, ToolHeader } from './common'

const LANGUAGES = [{ id: 'en-US', label: 'US English' }, { id: 'en-GB', label: 'UK English' }, { id: 'en-IN', label: 'Indian English' }]

function List({ title, items, render, empty }) {
  return (
    <div>
      <h4 className="mb-2 text-sm font-semibold text-copy">{title}</h4>
      {items.length === 0 ? <p className="text-sm text-muted">{empty}</p> : <ul className="space-y-1.5 text-sm text-muted">{items.map(render)}</ul>}
    </div>
  )
}

export default function WritingTool({ apiFetch, onError }) {
  const [text, setText] = useState('')
  const [language, setLanguage] = useState('en-US')
  const [result, setResult] = useState(null)
  const [grammar, setGrammar] = useState(null)
  const [busy, setBusy] = useState('')

  async function post(path, body) {
    const response = await apiFetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    if (!response.ok) throw new Error(await readError(response, 'Check failed'))
    return response.json()
  }

  async function runCheck() {
    setBusy('check')
    try { setResult(await post('/api/writing/check', { text })) } catch (error) { onError(error.message) } finally { setBusy('') }
  }

  async function runGrammar() {
    setBusy('grammar')
    try {
      const payload = await post('/api/writing/grammar', { text, language })
      setGrammar({ ...payload, matches: payload.matches.map((match) => ({ ...match, original: text.slice(match.offset, match.offset + match.length) })) })
    } catch (error) { onError(error.message) } finally { setBusy('') }
  }

  // Apply one suggestion: change only that span, then shift the positions of the suggestions after it.
  function apply(match, replacement) {
    if (text.slice(match.offset, match.offset + match.length) !== match.original) {
      dismiss(match) // the text was edited by hand since the check, so this suggestion no longer lines up
      return
    }
    const delta = replacement.length - match.length
    setText(text.slice(0, match.offset) + replacement + text.slice(match.offset + match.length))
    setGrammar({
      ...grammar,
      matches: grammar.matches.filter((item) => item !== match).map((item) => (item.offset > match.offset ? { ...item, offset: item.offset + delta } : item)),
    })
  }

  function dismiss(match) {
    setGrammar({ ...grammar, matches: grammar.matches.filter((item) => item !== match) })
  }

  const readability = result?.readability
  return (
    <div className="space-y-5">
      <ToolHeader title="Writing check">Paste a section or the whole paper. You get reading ease, long and passive sentences, wordy phrases, inconsistent terms, sentences that need a citation, an abstract check, and grammar and spelling suggestions you accept one at a time.</ToolHeader>
      <Card className="space-y-4 p-5">
        <textarea className={`${TEXTAREA} min-h-56`} onChange={(event) => { setText(event.target.value); setGrammar(null) }} placeholder="Paste your text here. Separate paragraphs with a blank line." value={text} />
        <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <Segmented label="Spelling" onChange={setLanguage} options={LANGUAGES} value={language} />
          <div className="flex flex-wrap gap-2">
            <Button disabled={!text.trim()} loading={busy === 'check'} onClick={runCheck} variant="primary">Check writing</Button>
            <Button disabled={!text.trim()} loading={busy === 'grammar'} onClick={runGrammar}><SpellCheck size={16} />Grammar &amp; spelling</Button>
          </div>
        </div>
        <p className="text-xs text-subtle">{text.trim() ? `${text.trim().split(/\s+/).length} words` : ''}</p>
      </Card>

      {grammar && (
        <Card className="p-5">
          <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-copy">Grammar and spelling <Badge>{plural(grammar.matches.length, 'suggestion')}</Badge>{grammar.engine === 'offline' && <Badge tone="warning">Basic offline check</Badge>}</h3>
          {grammar.matches.length === 0 && <p className="text-sm text-muted">No more suggestions.</p>}
          <ul className="space-y-3">
            {grammar.matches.slice(0, 40).map((match) => (
              <li className="rounded-control border border-line bg-background/40 p-3 text-sm" key={`${match.offset}-${match.message}`}>
                <p className="text-copy"><span className="rounded bg-danger/15 px-1 text-danger">{text.slice(match.offset, match.offset + match.length) || '(space)'}</span> <span className="text-muted">{match.message}</span></p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {match.replacements.slice(0, 4).map((replacement) => (
                    <button className="inline-flex min-h-8 items-center gap-1 rounded-control border border-success/30 bg-success/10 px-2.5 text-xs font-semibold text-success hover:bg-success/20" key={replacement} onClick={() => apply(match, replacement)} type="button"><Check size={12} />{replacement || '(remove)'}</button>
                  ))}
                  <button className="inline-flex min-h-8 items-center gap-1 rounded-control border border-line px-2.5 text-xs text-muted hover:text-copy" onClick={() => dismiss(match)} type="button"><X size={12} />Ignore</button>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}

      {result && (
        <div className="grid gap-5 lg:grid-cols-2">
          <Card className="space-y-4 p-5">
            <h3 className="text-sm font-semibold text-copy">Readability</h3>
            <dl className="grid grid-cols-2 gap-3 text-sm">
              <div><dt className="text-xs text-subtle">Reading ease</dt><dd className="text-copy">{readability.flesch_reading_ease}</dd></div>
              <div><dt className="text-xs text-subtle">Grade level</dt><dd className="text-copy">{readability.grade_level}</dd></div>
              <div><dt className="text-xs text-subtle">Average sentence</dt><dd className="text-copy">{readability.average_sentence_words} words</dd></div>
              <div><dt className="text-xs text-subtle">Passive voice</dt><dd className="text-copy">{readability.passive_percent}%</dd></div>
            </dl>
            <p className="text-xs leading-5 text-subtle">{readability.guidance}</p>
            <List empty="No sentences over 30 words." items={readability.long_sentences} render={(sentence, index) => <li key={index}>• ({sentence.split(/\s+/).length} words) {sentence.slice(0, 160)}{sentence.length > 160 ? '…' : ''}</li>} title="Long sentences" />
            <List empty="None found." items={readability.wordy_phrases} render={(item) => <li key={item.phrase}>• “{item.phrase}” → “{item.suggestion}” ({item.count}×)</li>} title="Wordy phrases" />
          </Card>
          <Card className="space-y-4 p-5">
            <List empty="Terms are used consistently." items={result.consistency} render={(item, index) => <li key={index}>• <span className="text-copy">{item.issue}:</span> {Object.entries(item.forms).map(([form, count]) => `${form} (${count})`).join(', ')}. {item.advice}</li>} title="Consistent terms" />
            <List empty="No uncited claims found." items={result.missing_citations} render={(item, index) => <li key={index}>• {item.sentence.slice(0, 180)} <span className="text-xs text-subtle">({item.reason})</span></li>} title="Sentences that may need a citation" />
            <List empty="Figures and tables are all mentioned." items={result.figures_tables?.issues || []} render={(issue) => <li key={issue}>• {issue}</li>} title="Figures and tables" />
            {result.abstract && <List empty="Abstract looks complete." items={result.abstract.issues} render={(issue) => <li key={issue}>• {issue}</li>} title={`Abstract (${result.abstract.word_count} words)`} />}
          </Card>
        </div>
      )}
    </div>
  )
}

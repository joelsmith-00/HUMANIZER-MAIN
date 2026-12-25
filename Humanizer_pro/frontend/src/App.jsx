import { Suspense, lazy, useEffect, useState } from 'react'
import { LogOut, ShieldCheck, Sparkles } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useAuth } from './auth/AuthContext'
import AuthScreen from './components/AuthScreen'
import { AnalysisSkeleton, UploadZone } from './components/DocumentParts'
import ReviewScreen from './components/ReviewScreen'
import { Button, ProgressStepper, Skeleton, Toast } from './components/UI'
import { apiFetch } from './lib/api'
import { supabase } from './supabaseClient'
import Sidebar from './components/workspace/Sidebar'
import ToolPage from './components/workspace/ToolPage'
import UsageChip from './components/workspace/UsageChip'
import { NAV_ITEMS, findNavItem } from './components/workspace/nav'

// Screens other than the default one load on first use, which keeps the first download small.
const AdminScreen = lazy(() => import('./components/AdminScreen'))
const FormatCheckScreen = lazy(() => import('./components/FormatCheckScreen'))
const GeneratePaperScreen = lazy(() => import('./components/GeneratePaperScreen'))
const HistoryScreen = lazy(() => import('./components/HistoryScreen'))
const PaperReportScreen = lazy(() => import('./components/PaperReportScreen'))
const ResultScreen = lazy(() => import('./components/ResultScreen'))

// The smaller tools, each on its own tab.
const TOOL_PAGES = {
  writing: { component: lazy(() => import('./components/tools/WritingTool')), intro: 'Grammar suggestions you accept one at a time, readability, consistent terms, an abstract check, and figure and table mentions.' },
  citations: { component: lazy(() => import('./components/tools/CitationTool')), intro: 'Fill a reference from its DOI or title, and check every reference in your list against Crossref.' },
  reformat: { component: lazy(() => import('./components/tools/ReformatTool')), intro: 'Upload a Word paper and get it back in IEEE, ACM or Springer layout. Your text is kept exactly as written.' },
  compare: { component: lazy(() => import('./components/tools/CompareTool')), intro: 'See what changed between two versions of your paper, word by word.' },
  review: { component: lazy(() => import('./components/tools/ReviewLinksTool')), intro: 'Share a read-only link with your guide. They can comment on paragraphs without an account.' },
  slides: { component: lazy(() => import('./components/tools/SlidesTool')), intro: 'Make a .pptx deck and a conference poster from your paper.' },
  team: { component: lazy(() => import('./components/tools/TeamTool')), intro: 'Assign sections to team members, track progress and work through the submission checklist.' },
  pdf: { component: lazy(() => import('./components/tools/PdfTool')) },
  pro: { component: lazy(() => import('./components/tools/ProPlanTool')) },
}

function ScreenFallback() {
  return <div className="mx-auto max-w-5xl space-y-4"><Skeleton className="h-10 w-2/3" /><Skeleton className="h-64 w-full" /></div>
}

async function responseError(response, fallback) {
  let message = fallback
  try {
    const payload = await response.json()
    if (typeof payload.detail === 'string') message = payload.detail
    else if (payload.detail) message = JSON.stringify(payload.detail)
    else if (typeof payload.message === 'string') message = payload.message
  } catch {
    try {
      const body = await response.text()
      if (body) message = body
    } catch {
      // Preserve the endpoint-specific fallback if the response has no readable body.
    }
  }
  return `${message} (HTTP ${response.status})`
}

function getDownloadFilename(contentDisposition) {
  if (!contentDisposition) return 'humanized.docx'
  const encoded = contentDisposition.match(/filename\*=UTF-8''([^;]+)/i)
  if (encoded?.[1]) {
    try {
      return decodeURIComponent(encoded[1].trim().replace(/^"|"$/g, ''))
    } catch {
      return encoded[1].trim().replace(/^"|"$/g, '')
    }
  }
  const regular = contentDisposition.match(/filename\s*=\s*(?:"([^"]+)"|([^;]+))/i)
  return regular?.[1] || regular?.[2]?.trim() || 'humanized.docx'
}

function triggerDownload(blob, filename) {
  const objectUrl = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = objectUrl
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
}

function WorkspaceApp() {
  const { session, authLoading, authError } = useAuth()
  const navigate = useNavigate()
  const [stage, setStage] = useState('upload')
  const [file, setFile] = useState(null)
  const [inputKey, setInputKey] = useState(0)
  const [analysis, setAnalysis] = useState(null)
  const [selectedIndices, setSelectedIndices] = useState(new Set())
  const [style, setStyle] = useState('academic')
  const [paperMode, setPaperMode] = useState(false)
  const [reportInputs, setReportInputs] = useState(null)
  const [scope, setScope] = useState('flagged')
  const [intensity, setIntensity] = useState('standard')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [errorDetails, setErrorDetails] = useState(null)
  const [successMessage, setSuccessMessage] = useState('')
  const [skippedIndices, setSkippedIndices] = useState([])
  const [skippedReasons, setSkippedReasons] = useState([])
  const [rewriteSummary, setRewriteSummary] = useState({ rewritten: 0, skipped: 0 })
  const [jobProgress, setJobProgress] = useState({ done: 0, total: 0 })
  const [resultBlob, setResultBlob] = useState(null)
  const [downloadName, setDownloadName] = useState('humanized.docx')
  const [afterAnalysis, setAfterAnalysis] = useState(null)
  const [outputFallback, setOutputFallback] = useState('')
  const [isAdmin, setIsAdmin] = useState(false)
  const { '*': tabPath = '' } = useParams()
  const requestedTab = tabPath.split('/')[0]
  const workspaceTab = NAV_ITEMS.some((item) => item.id === requestedTab && (!item.adminOnly || isAdmin)) ? requestedTab : 'analyze'
  const setWorkspaceTab = (id) => navigate(id === 'analyze' ? '/app' : `/app/${id}`)
  const activeItem = findNavItem(workspaceTab)

  useEffect(() => {
    if (!session) return undefined
    let active = true
    apiFetch('/api/admin/me')
      .then((response) => (response.ok ? response.json() : { is_admin: false }))
      .then((payload) => active && setIsAdmin(Boolean(payload.is_admin)))
      .catch(() => {})
    return () => { active = false }
  }, [session])

  useEffect(() => {
    if (authError) setError(authError)
  }, [authError])

  useEffect(() => {
    function handleSessionExpired(event) {
      setError(event.detail || 'Your session expired. Please sign in again.')
    }
    window.addEventListener('humanizer:session-expired', handleSessionExpired)
    return () => window.removeEventListener('humanizer:session-expired', handleSessionExpired)
  }, [])

  async function downloadReport(payload, format, fallbackName) {
    try {
      const response = await apiFetch(`/api/report?format=${format}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      if (!response.ok) throw new Error(await responseError(response, 'Unable to create the report.'))
      const blob = await response.blob()
      triggerDownload(blob, getDownloadFilename(response.headers.get('Content-Disposition')) || fallbackName)
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to create the report.')
    }
  }

  async function analyzeDocument(sourceFile, conference = false, matchedSources = null) {
    if (!sourceFile) return
    setError('')
    setSuccessMessage('')
    setBusy('analysis')
    const formData = new FormData()
    formData.append('file', sourceFile)
    try {
      const response = await apiFetch('/api/analyze', {
        method: 'POST',
        body: formData,
      })
      if (!response.ok) throw new Error(await responseError(response, 'Unable to analyze this document.'))
      const payload = await response.json()
      if (!Array.isArray(payload.paragraphs) || !Number.isFinite(Number(payload.document_ai_percent))) {
        throw new Error('The analysis service returned an unexpected response.')
      }

      setAnalysis(payload)
      setPaperMode(conference)
      setStyle(!conference && payload.document_type === 'business_report' ? 'formal' : 'academic')
      setSelectedIndices(new Set(payload.paragraphs.filter((paragraph) => matchedSources ? matchedSources.has(paragraph.source_index) : Number(paragraph.ai_likelihood) >= 40).map((paragraph) => paragraph.index)))
      setScope(matchedSources ? 'selected' : conference ? 'all' : payload.flagged_paragraph_count > 0 ? 'flagged' : 'all')
      setIntensity('standard')
      setStage('review')
      setSuccessMessage('Document analysis complete.')
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to analyze this document.')
    } finally {
      setBusy('')
    }
  }

  async function humanizeDocument(sourceFile = file, baseline = analysis, requestedScope = scope, requestedIndices = selectedIndices, requestedIntensity = intensity) {
    if (!sourceFile || (requestedScope === 'selected' && requestedIndices.size === 0)) return
    setError('')
    setErrorDetails(null)
    setSuccessMessage('')
    setSkippedIndices([])
    setSkippedReasons([])
    setRewriteSummary({ rewritten: 0, skipped: 0 })
    setJobProgress({ done: 0, total: 0 })
    setResultBlob(null)
    setAfterAnalysis(null)
    setOutputFallback('')
    setBusy('humanizing')
    setStage('progress')
    const formData = new FormData()
    formData.append('file', sourceFile)
    formData.append('style', style)
    if (paperMode || baseline?.document_type) formData.append('doc_type', paperMode ? 'conference_paper' : baseline.document_type)
    formData.append('scope', requestedScope)
    formData.append('intensity', requestedIntensity)
    if (requestedScope === 'selected') formData.append('target_paragraphs', JSON.stringify([...requestedIndices]))
    formData.append('output_format', 'same')
    try {
      const response = await apiFetch('/api/humanize', {
        method: 'POST',
        body: formData,
      })
      if (!response.ok) throw new Error(await responseError(response, 'Unable to rewrite the selected paragraphs.'))
      const startJob = await response.json()
      if (!startJob.job_id) throw new Error('The rewrite service did not create a job.')
      let job
      while (true) {
        await new Promise((resolve) => setTimeout(resolve, 2000))
        const statusResponse = await apiFetch(startJob.status_url)
        if (!statusResponse.ok) throw new Error(await responseError(statusResponse, 'Unable to check rewrite progress.'))
        job = await statusResponse.json()
        setRewriteSummary({
          rewritten: Number(job.progress?.done || job.rewritten_count || 0),
          skipped: Number(job.skipped_count || 0),
        })
        setJobProgress({
          done: Number(job.progress?.done || 0),
          total: Number(job.progress?.total || 0),
        })
        if (job.status === 'failed') {
          const failure = typeof job.error === 'object' ? job.error : { message: job.error }
          setErrorDetails(failure)
          throw new Error(failure.message || 'Humanization failed.')
        }
        if (job.status === 'done') break
      }
      const downloadResponse = await apiFetch(job.download_url)
      if (!downloadResponse.ok) throw new Error(await responseError(downloadResponse, 'Unable to download the humanized document.'))
      const blob = await downloadResponse.blob()
      if (!blob.size) throw new Error('The rewrite service returned an empty document.')
      const filename = getDownloadFilename(downloadResponse.headers.get('Content-Disposition'))
      const skipped = (downloadResponse.headers.get('X-Skipped-Paragraphs') || job.skipped_paragraphs || '')
        .split(',')
        .map((index) => index.trim())
        .filter(Boolean)
      let reasons = []
      try {
        reasons = JSON.parse(downloadResponse.headers.get('X-Skipped-Reasons') || JSON.stringify(job.skipped_reasons || []))
      } catch {
        reasons = []
      }
      setDownloadName(filename)
      setResultBlob(blob)
      setSkippedIndices(skipped)
      setSkippedReasons(Array.isArray(reasons) ? reasons : [])
      setRewriteSummary({
        rewritten: Number(downloadResponse.headers.get('X-Rewritten-Count') || job.rewritten_count || 0),
        skipped: Number(downloadResponse.headers.get('X-Skipped-Count') || job.skipped_count || skipped.length),
      })
      setOutputFallback(downloadResponse.headers.get('X-Output-Fallback') || '')
      if (job.warning) setError(job.warning)

      const analyzedFile = new File([blob], filename, { type: blob.type })
      const analyzeData = new FormData()
      analyzeData.append('file', analyzedFile)
      const analyzeResponse = await apiFetch(`/api/analyze?after_job=${encodeURIComponent(startJob.job_id)}`, {
        method: 'POST',
        body: analyzeData,
      })
      if (!analyzeResponse.ok) throw new Error(await responseError(analyzeResponse, 'Unable to analyze the humanized document.'))
      const nextAnalysis = await analyzeResponse.json()
      if (!Array.isArray(nextAnalysis.paragraphs) || !Number.isFinite(Number(nextAnalysis.document_ai_percent))) {
        throw new Error('The after-analysis service returned an unexpected response.')
      }
      setAfterAnalysis(nextAnalysis)
      setStage('result')
      setSuccessMessage('Your humanized preview is ready to review.')
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to rewrite the selected paragraphs.')
      setStage('review')
    } finally {
      setBusy('')
    }
  }

  function toggleParagraph(index) {
    setSelectedIndices((current) => {
      const next = new Set(current)
      if (next.has(index)) next.delete(index)
      else next.add(index)
      return next
    })
  }

  function reviewMatches(paper, sources, matches) {
    resetFlow()
    setReportInputs({ paper, sources })
    setFile(paper)
    setWorkspaceTab('analyze')
    analyzeDocument(paper, true, new Set(matches.map((match) => match.paragraph_index)))
  }

  function resetFlow() {
    setReportInputs(null)
    setPaperMode(false)
    setStage('upload')
    setFile(null)
    setInputKey((key) => key + 1)
    setAnalysis(null)
    setSelectedIndices(new Set())
    setStyle('academic')
    setScope('flagged')
    setIntensity('standard')
    setBusy('')
    setError('')
    setErrorDetails(null)
    setSuccessMessage('')
    setSkippedIndices([])
    setSkippedReasons([])
    setResultBlob(null)
    setDownloadName('humanized.docx')
    setAfterAnalysis(null)
    setOutputFallback('')
  }

  function downloadGeneratedPaper(blob, filename) {
    triggerDownload(blob, filename)
    setSuccessMessage('Your structured paper draft has been downloaded.')
  }

  async function signOut() {
    if (!supabase) return
    const { error: signOutError } = await supabase.auth.signOut()
    if (signOutError) setError(signOutError.message)
    else {
      resetFlow()
      navigate('/', { replace: true })
    }
  }

  const paragraphs = analysis?.paragraphs || []
  const profileName = (session?.user?.user_metadata?.full_name || '').trim().split(/\s+/)[0]
  return (
    <div className="app-background min-h-screen overflow-x-clip">
      <Toast message={error || successMessage} details={errorDetails} onDismiss={() => { setError(''); setErrorDetails(null); setSuccessMessage('') }} tone={error ? 'danger' : 'success'} />
      <div className="ambient-orb ambient-orb-primary" />
      <div className="ambient-orb ambient-orb-secondary" />
      <div className="mx-auto min-h-screen w-full max-w-[92rem] px-4 pb-8 pt-4 sm:px-7 sm:pt-6 xl:px-12">
        <header className="app-header mb-8 flex flex-wrap items-center justify-between gap-4 border-b border-line pb-4 sm:mb-10 sm:pb-5">
          <Link aria-label="Humanizer Pro home" className="flex min-h-11 items-center gap-3 rounded-control text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent" onClick={resetFlow} to="/">
            <span className="brand-mark"><Sparkles size={18} strokeWidth={2} /></span>
            <span>
              <span className="block font-display text-sm font-bold tracking-tight text-copy">Humanizer <span className="text-accent">Pro</span></span>
              <span className="mt-0.5 block text-[9px] font-semibold uppercase tracking-[0.17em] text-subtle">Research paper studio</span>
            </span>
          </Link>
          <div className="ml-auto flex flex-wrap items-center justify-end gap-3 sm:gap-5">
            {session && workspaceTab === 'analyze' && <ProgressStepper stage={stage} />}
            {session?.user?.email && (
              <div className="user-menu">
                <span aria-hidden="true" className="user-avatar">{session.user.email.charAt(0).toUpperCase()}</span>
                <span className="hidden max-w-44 truncate text-xs font-medium text-copy/80 sm:block">{session.user.email}</span>
                <span className="user-menu-divider hidden sm:block" />
                <Button aria-label="Sign out" className="!min-h-9 !px-2.5 text-xs" onClick={signOut} variant="ghost"><LogOut size={14} /><span className="hidden sm:inline">Sign out</span></Button>
              </div>
            )}
          </div>
        </header>

        {authLoading ? (
          <main className="mx-auto max-w-6xl"><AnalysisSkeleton restoringSession /></main>
        ) : !session ? (
          <main><AuthScreen /></main>
        ) : (
          <div className="workspace-layout">
            <Sidebar active={workspaceTab} isAdmin={isAdmin} name={profileName} onSelect={setWorkspaceTab} />
          <main className="min-w-0">
            <div className="page-bar">
              <p className="page-crumb"><span>{activeItem?.group}</span><span aria-hidden="true">/</span><strong>{activeItem?.label}</strong></p>
              <UsageChip keys={activeItem?.usage || []} />
            </div>
            <Suspense fallback={<ScreenFallback />}>
            {workspaceTab === 'paper' && <GeneratePaperScreen apiFetch={apiFetch} onDownload={downloadGeneratedPaper} onError={setError} />}
            {workspaceTab === 'history' && <HistoryScreen apiFetch={apiFetch} onNavigate={setWorkspaceTab} />}
            {workspaceTab === 'format' && <FormatCheckScreen apiFetch={apiFetch} />}
            {workspaceTab === 'report' && <PaperReportScreen apiFetch={apiFetch} initialInputs={reportInputs} onReviewMatches={reviewMatches} rewriteBusy={Boolean(busy)} />}
            {TOOL_PAGES[workspaceTab] && <ToolPage apiFetch={apiFetch} component={TOOL_PAGES[workspaceTab].component} intro={TOOL_PAGES[workspaceTab].intro} key={workspaceTab} />}
            {workspaceTab === 'admin' && isAdmin && <AdminScreen apiFetch={apiFetch} />}
            {workspaceTab === 'analyze' && <>
            {stage === 'upload' && (
              <section className="fade-slide mx-auto w-full max-w-4xl">
                <div className="mb-7 max-w-2xl">
                  <p className="eyebrow"><span className="eyebrow-line" /> Private writing analysis</p>
                  <h1 className="page-title">Bring your document into focus.</h1>
                  <p className="page-intro">Upload a Word document, text-based PDF or text file. Choose Humanize conference paper to review an academic rewrite of the paper’s prose and download it in the original file type.</p>
                </div>
                <div className="upload-panel">
                  <UploadZone file={file} inputKey={inputKey} onError={setError} onFile={setFile} />
                  <div className="mt-5 flex flex-col-reverse items-center justify-between gap-4 border-t border-line pt-5 sm:flex-row">
                    <span className="flex items-center gap-2 text-xs text-muted"><ShieldCheck size={15} className="text-accent" /> Original file remains unchanged</span>
                    <Button className="w-full sm:w-auto" disabled={!file} loading={busy === 'analysis'} onClick={() => analyzeDocument(file)} variant="primary">Analyze document</Button>
                    <Button disabled={!file || Boolean(busy)} onClick={() => analyzeDocument(file, true)} variant="primary">Humanize conference paper</Button>
                  </div>
                </div>
                <p className="mx-auto mt-5 flex max-w-xl items-start justify-center gap-2 text-center text-[11px] leading-5 text-subtle"><span className="text-accent">i</span> Scores are approximate estimates, not certified AI detection.</p>
              </section>
            )}
            {stage === 'upload' && busy === 'analysis' && <div className="fixed inset-0 z-30 grid place-items-center bg-background/80 p-4 backdrop-blur-sm"><div className="w-full max-w-2xl"><AnalysisSkeleton /></div></div>}
            {stage === 'review' && analysis && (
              <ReviewScreen
                analysis={analysis}
                file={file}
                intensity={intensity}
                onChangeDocument={resetFlow}
                onHumanize={() => humanizeDocument()}
                onDownloadReport={(format) => downloadReport(analysis, format, `document_report.${format}`)}
                onToggleParagraph={toggleParagraph}
                paragraphs={paragraphs}
                selectedIndices={selectedIndices}
                scope={scope}
                setStyle={setStyle}
                style={style}
                setIntensity={setIntensity}
                setScope={setScope}
              />
            )}
            {stage === 'progress' && <ResultScreen busy="humanizing" jobProgress={jobProgress} onStartOver={resetFlow} />}
            {stage === 'result' && (
              <ResultScreen
                afterAnalysis={afterAnalysis}
                beforeAnalysis={analysis}
                downloadName={downloadName}
                onDownload={() => resultBlob && triggerDownload(resultBlob, downloadName)}
                onStartOver={resetFlow}
                onCheckSimilarity={() => {
                  setReportInputs({ paper: new File([resultBlob], downloadName, { type: resultBlob.type }), sources: reportInputs?.sources || [] })
                  setWorkspaceTab('report')
                }}
                onRunAgain={() => humanizeDocument(new File([resultBlob], downloadName, { type: resultBlob.type }), afterAnalysis)}
                onRetrySkipped={() => humanizeDocument(new File([resultBlob], downloadName, { type: resultBlob.type }), afterAnalysis, 'selected', new Set(skippedIndices.map(Number)), 'light')}
                onDownloadReport={(format) => downloadReport({ before: analysis, after: afterAnalysis }, format, `comparison_report.${format}`)}
                outputFallback={outputFallback}
                resultBlob={resultBlob}
                originalFile={file}
                skippedIndices={skippedIndices}
                skippedReasons={skippedReasons}
                rewriteSummary={rewriteSummary}
              />
            )}
            </>}
            </Suspense>
          </main>
          </div>
        )}

        <footer className="app-footer mx-auto mt-10 flex max-w-6xl flex-col items-center justify-between gap-2 border-t border-line pt-4 text-[10px] text-subtle sm:flex-row">
          <span>HUMANIZER PRO <span className="px-1.5 text-line-strong">/</span> DOCUMENT WORKSPACE</span>
          <span>AI-likelihood scores are approximate estimates and are not certified AI detection.</span>
        </footer>
      </div>
    </div>
  )
}

export default function App() {
  return <WorkspaceApp />
}

export function NotFoundPage() {
  return (
    <main className="app-background grid min-h-screen place-items-center px-5 py-12 text-center">
      <div className="max-w-lg">
        <p className="text-xs font-bold uppercase tracking-[0.17em] text-accent">404 · Page not found</p>
        <h1 className="mt-4 font-display text-4xl font-semibold tracking-tight text-copy">This page isn’t in the document.</h1>
        <p className="mt-3 text-sm leading-6 text-muted">The link may have moved. Return to Humanizer Pro and continue from there.</p>
        <Link className="mt-7 inline-flex min-h-11 items-center justify-center rounded-control border border-accent/80 bg-accent px-5 text-sm font-semibold text-ink shadow-glow" to="/">Back to home</Link>
      </div>
    </main>
  )
}

export function AppRoute() {
  return <WorkspaceApp />
}

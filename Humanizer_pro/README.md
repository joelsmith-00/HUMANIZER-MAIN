# Humanizer Pro

AI-assisted writing support for students preparing academic papers and project reports — analyze your own writing for AI-likelihood, refine it paragraph by paragraph, and format it to IEEE, ACM, or Springer conventions.

Humanizer Pro does not generate research content, findings, or citations on a user's behalf. It structures and refines writing the user has already produced, and never fabricates references.

## What it does

**Analyze & Humanize**
Upload a `.docx`, `.pdf`, or `.txt` document. The system scores each paragraph for AI-likelihood, flags specific sentences, and detects the document type (journal article, conference paper, thesis, report). Select which paragraphs to refine, choose a tone, and download the result with headings, lists, and citations preserved exactly.

**Generate Paper**
Paste in project notes or a draft. Choose IEEE, ACM, or Springer formatting. Add authors with full affiliations, a references table (with optional volume, issue, pages and DOI, and a live preview of each formatted reference), your own keywords, an Acknowledgment with an optional AI-use disclosure, and images placed exactly where you choose. Generate a structured draft, then download it as Word or PDF. IEEE output follows the conference template: US Letter margins, two columns, bold 9 pt abstract, centered small-caps Roman-numeral headings, and 8 pt hanging-indent references.

**Format Check**
Upload a finished paper (`.docx`, `.pdf` or `.txt`) to get a 0-100 score and a checklist for IEEE, ACM or Springer: missing sections, abstract length, keyword count and order, citations without references, uncited references, citation order, reference style, figure and table captions, undefined acronyms, leftover placeholders, and estimated length against your page limit. These are fixed rules, so no AI is used. You can save the checklist as a text report.

**Paper Report**
Upload your paper (and, optionally, the sources you used) to see which sections read as AI-like, which text matches your sources and whether it is cited, sentences that need a citation, format problems and writing feedback. Download it as a PDF with a highlighted copy of your paper. The report does not rewrite anything: you revise the flagged parts yourself. Similarity covers only the sources you upload, and AI scores are estimates.

**Tools**
Citations (DOI lookup and reference check), Writing (grammar suggestions, readability, consistent terms, abstract check, figure/table mentions), Reformat a Word paper to IEEE/ACM/Springer, Compare two versions, Guide review links with comments, Slides (.pptx) and Poster (PDF) from your paper, and Team roles with a submission checklist.

**Generate Paper extras**
Conference presets, tables, numbered equations, and LaTeX (IEEEtran) export.

**Admin**
Usage counts and provider status for the emails listed in `ADMIN_EMAILS`.

**Document History**
Every generated or humanized document is saved to the signed-in user's account and can be revisited or re-downloaded later.

## Live deployment

| | |
|---|---|
| App | `https://humanizer-pro-neon.vercel.app` |
| API | `https://humanizer-pro-q69a.onrender.com` |
| Health check | `GET /api/health` |

## Architecture

```
React + Vite (Vercel)
        │  HTTPS, Bearer token
        ▼
FastAPI (Render)
  /api/analyze
  /api/humanize
  /api/generate-paper-draft
  /api/finalize-paper
  /api/check-format
  /api/paper-report
  /api/reformat, /api/compare
  /api/reviews, /api/slides, /api/poster
  /api/documents
        │                │
        ▼                ▼
   LLM router       Supabase
   (Groq →          (Auth, Postgres,
   OpenRouter →      Storage)
   Gemini)
```

- **Frontend** — React + Vite, deployed on Vercel, auto-deploys on push to `main`
- **Backend** — FastAPI, deployed on Render, auto-deploys on push to `main`
- **AI** — a provider router (`backend/llm/`) that tries Groq, OpenRouter and Gemini in a configurable order per task (`REWRITE_PROVIDERS`, `SCORING_PROVIDERS`, ...), skipping any provider without a key, with optional per-provider request/token budgets. Gemini defaults to `gemini-3.5-flash-lite`.
- **Rate limits** — per-user limits on the AI-backed endpoints (`RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_PER_DAY`)
- **Jobs and drafts** — saved to disk (`JOB_STORE_DIR`) so a restart doesn't lose them; each draft belongs to the user who created it
- **Auth** — Supabase Auth (email/password, magic link, phone OTP), with a `profiles` table for name/phone/role
- **Storage** — Supabase Storage + Postgres `documents` table for history
- **PDF export** — LibreOffice headless conversion. Render's Python runtime ignores `apt.txt`, so use `backend/Dockerfile` (Render runtime: Docker) for reliable PDF downloads

## Local development

### Backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate       # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
cp .env.example .env         # fill in real values
uvicorn main:app --reload --port 8000
```

Required environment variables (`backend/.env`):

```
GEMINI_API_KEY=            # and/or GROQ_API_KEY, OPENROUTER_API_KEY + OPENROUTER_MODEL
SUPABASE_URL=
SUPABASE_ANON_KEY=
SUPABASE_SERVICE_ROLE_KEY=
ALLOWED_ORIGINS=http://localhost:5173
```

Optional: `REWRITE_PROVIDERS`, `SCORING_PROVIDERS`, per-provider `*_RPM/*_RPD/*_TPM/*_TPD` budgets, `RATE_LIMIT_PER_MINUTE` (default 20), `RATE_LIMIT_PER_DAY` (default 300), `TOOL_LIMIT_PER_HOUR` (default 3), `TOOL_LIMIT_WINDOW_SECONDS` (default 3600) and `JOB_STORE_DIR`. See `backend/.env.example`.

Run the tests from the repository root:

```bash
pip install pytest
pytest -q backend/tests
```

### Frontend

```bash
cd frontend
npm install
cp .env.example .env         # fill in real values
npm run dev
```

Required environment variables (`frontend/.env`):

```
VITE_API_BASE_URL=http://localhost:8000
VITE_SUPABASE_URL=
VITE_SUPABASE_ANON_KEY=
```

### Supabase setup

See [`SUPABASE_SETUP.md`](./SUPABASE_SETUP.md) for creating the project, running the SQL in `backend/sql/`, creating the `user-documents` Storage bucket, and configuring auth providers.

## API reference

| Endpoint | Method | Auth | Description |
|---|---|---|---|
| `/api/health` | GET | No | Service + Gemini config status |
| `/api/analyze` | POST | Yes | Score an uploaded document |
| `/api/humanize` | POST | Yes | Rewrite selected paragraphs |
| `/api/paper-formats` | GET | No | List supported publisher formats |
| `/api/generate-paper-draft` | POST | Yes | Build a structured, un-humanized draft |
| `/api/finalize-paper` | POST | Yes | Download a draft, with or without humanizing |
| `/api/check-format` | POST | Yes | Rule-based IEEE/ACM/Springer format checklist |
| `/api/report` | POST | Yes | Download an analysis report |
| `/api/humanize/{job_id}` | GET | Yes | Humanize job status |
| `/api/humanize/{job_id}/download` | GET | Yes | Download a finished humanize job |
| `/api/providers/status` | GET | Yes | Which AI providers are configured |
| `/api/paper-report` | POST | Yes | Integrity report: AI-likeness, similarity to your sources, citations, format |
| `/api/paper-report/{id}/pdf` | GET | Yes | Report PDF with a highlighted copy |
| `/api/writing/check` | POST | Yes | Grammar, readability, terms, abstract, figures/tables |
| `/api/citations/doi` | GET | Yes | Find a reference by DOI or title (Crossref) |
| `/api/citations/verify` | POST | Yes | Check references against Crossref |
| `/api/conference-presets` | GET | No | Conference presets |
| `/api/reformat` | POST | Yes | Reformat a `.docx` paper to IEEE/ACM/Springer |
| `/api/compare` | POST | Yes | Compare two versions |
| `/api/reviews` | POST/GET | Yes | Create or list guide review links |
| `/api/review/{token}` | GET | No | Public review page data |
| `/api/review/{token}/comments` | POST | No | Add a guide comment |
| `/api/slides` | POST | Yes | Slides (.pptx) from a paper |
| `/api/poster` | POST | Yes | Poster (PDF) from a paper |
| `/api/admin/stats` | GET | Admin | Usage and provider status |
| `/api/admin/users` | GET | Admin | Everyone who has signed up: name, role, plan, last sign-in (no emails) |
| `/api/admin/users/{id}/plan` | POST | Admin | Give a user the Pro plan (no hourly limit) or move them back to Free |
| `/api/billing/config` | GET | No | Whether Razorpay is on, price and public key id |
| `/api/billing/order` | POST | Yes | Create a Razorpay order for Pro |
| `/api/billing/verify` | POST | Yes | Check the Checkout signature and give Pro |
| `/api/billing/webhook` | POST | Razorpay signature | `payment.captured` / `order.paid` |
| `/api/admin/payments` | GET | Admin | Recent Pro payments |
| `/api/usage/me` | GET | Yes | How many uses of each tool are left this hour |
| `/api/pdf/{operation}` | POST | Yes | PDF Tools: `merge`, `remove`, `extract`, `split`, `insert`, `rotate`, `reorder`, `images`, `page-numbers`, `watermark`, `compress` |
| `/api/documents` | GET | Yes | List the current user's saved documents |
| `/api/documents/{id}/download` | GET | Yes | Download a saved document |
| `/api/documents/{id}` | DELETE | Yes | Delete a saved document |

Full request/response shapes are documented in [`backend/README.md`](./backend/README.md).

## Deployment

Both services auto-deploy from `main`.

- **Render** — root directory `backend/`, build `pip install -r requirements.txt`, start `uvicorn main:app --host 0.0.0.0 --port $PORT`. Env vars set in the Render dashboard, never committed. For PDF export, switch the service to the Docker runtime so `backend/Dockerfile` installs LibreOffice.
- **Vercel** — root directory `frontend/`, standard Vite build. Env vars set in the Vercel dashboard, never committed.

Full step-by-step setup is in [`DEPLOYMENT.md`](./DEPLOYMENT.md).

## Status

- [x] Analyze & Humanize — multi-format input (.docx/.pdf/.txt), paragraph + sentence-level scoring, document-type detection
- [x] Supabase Auth — email/password, magic link, phone OTP, profiles
- [x] Generate Paper — IEEE/ACM/Springer formatting, multi-author blocks, references table, user-placed images, PDF export
- [x] Document history
- [x] Public landing page
- [x] Rate limiting on AI-backed endpoints
- [x] Jobs and drafts survive restarts; drafts are private to their owner
- [x] Format Check (IEEE/ACM/Springer checklist)
- [x] IEEE conference layout, extended reference fields, keywords, Acknowledgment and AI-use disclosure
- [x] Dockerfile with LibreOffice for PDF export
- [x] Paper Report with PDF and highlighted copy
- [x] 22 tools: citations, writing checks, reformat, compare, review links, slides, poster, team, admin, CI, ...
- [ ] Run `backend/sql/features_v2.sql` in Supabase
- [ ] Deploy the backend with the Docker runtime and confirm PDF export on Render

## Project structure

```
backend/
  main.py             FastAPI app: endpoints, scoring and rewriting
  paper_builder.py    Publisher specs, reference/keyword formatting, Word paper builder
  format_checker.py   Rule-based format checklist
  paper_report.py     Paper Report and its PDF
  similarity.py       Matching against uploaded sources
  citations.py        Crossref lookup and reference check
  writing_checks.py   Grammar, readability, terms, abstract, figures/tables
  docx_reformat.py    Reading a Word paper for Reformat
  latex_export.py     LaTeX (IEEEtran) export
  collab.py           Version compare and review links
  presentation.py     Slides and poster
  usage_stats.py      Admin usage counts
  rate_limit.py       Per-user rate limiter
  job_store.py        Disk-backed store for jobs and drafts
  document_ingest.py  Reading .docx/.pdf/.txt into paragraphs
  pdf_layout.py       Layout-preserving PDF editing
  llm/                Groq / OpenRouter / Gemini router
  sql/                Supabase tables and row-level security
  tests/              pytest suite
  Dockerfile          Backend image with LibreOffice
frontend/src/
  App.jsx             Workspace tabs and the analyze flow
  components/         Screens: Review, Result, Generate Paper, Format Check, History, ...
```

## Important notes

- **Scores are estimates.** AI-likelihood scores are approximate and not certified detection. This is stated in the product itself and should stay that way.
- **Generated drafts are not submission-ready.** Formatting approximates publisher conventions in Word; exact camera-ready requirements vary by venue and should be verified against the official template before submission.
- **No fabricated references.** When no sources are supplied, the system inserts a placeholder rather than inventing a citation.
- **Disclose AI use.** IEEE's author guidelines ask authors to name any AI tools used in preparing a paper, and where, in the Acknowledgment. Many colleges have the same rule. Generate Paper can add this sentence for you, and Format Check reminds you.

## License

Proprietary — all rights reserved.

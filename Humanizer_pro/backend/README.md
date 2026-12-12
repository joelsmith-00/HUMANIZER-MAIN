# Humanizer Pro Backend

This API analyzes paragraphs in uploaded Word, PDF, or plain-text documents and returns approximate AI-likelihood scores, or rewrites paragraphs in a chosen style after scoring them. Humanization defaults to the uploaded format.

## Setup

From this `backend` directory, create and activate a virtual environment, then install dependencies:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and set `GEMINI_API_KEY` to a key from [Google AI Studio](https://aistudio.google.com/) (a free key is available there):

```dotenv
GEMINI_API_KEY=your_api_key_here
REWRITE_PROVIDERS=groq,openrouter,gemini
SCORING_PROVIDERS=gemini,groq
GROQ_API_KEY=your_groq_api_key_here
GROQ_MODEL=openai/gpt-oss-120b
OPENROUTER_API_KEY=your_openrouter_api_key_here
OPENROUTER_MODEL=your_openrouter_model_here
SUPABASE_URL=https://your-project-id.supabase.co
SUPABASE_ANON_KEY=your-supabase-anon-key
SUPABASE_SERVICE_ROLE_KEY=your-supabase-service-role-key
```

The Supabase values are placeholders above. `SUPABASE_SERVICE_ROLE_KEY` is a server-side secret used for document-history Storage writes and must NEVER be set in the frontend or exposed to browsers. See `SUPABASE_SETUP.md` for schema, private bucket, and credential setup.

### LLM providers and fallback

Rewrite and scoring calls use separate provider orders. `REWRITE_PROVIDERS` defaults to `groq,openrouter,gemini`; `SCORING_PROVIDERS` defaults to `gemini,groq`. Groq uses `https://api.groq.com/openai/v1`, OpenRouter uses `https://openrouter.ai/api/v1`, and Gemini uses the existing Google client. Set keys only in the server environment; never commit them or place them in frontend configuration.

The router retries a provider once for rate limits, quota exhaustion, 503s, timeouts, or invalid JSON, honors `Retry-After` up to 10 seconds, then advances to the next configured provider. Responses are parsed and validated by the application, so provider-specific JSON-schema support is not required. Optional `*_RPM`, `*_RPD`, `*_TPM`, and `*_TPD` variables configure in-memory request/token budgets; zero disables that local limit. The selected provider is returned in the humanization job as `provider` and in `X-LLM-Provider`.

Check configured providers (authentication required):

```powershell
curl.exe -H "Authorization: Bearer $env:SUPABASE_ACCESS_TOKEN" http://localhost:8000/api/providers/status
```

Compare configured rewrite providers against a sample without changing production validation:

```powershell
python scripts/compare_providers.py sample.txt
```

Run the API:

```powershell
uvicorn main:app --reload --port 8000
```

### PDF conversion prerequisite

PDF downloads use LibreOffice's `soffice --headless` converter. Install LibreOffice locally to exercise PDF output:

- Linux or WSL: `sudo apt install libreoffice`
- macOS with Homebrew: `brew install --cask libreoffice`
- Windows: install LibreOffice from the official LibreOffice website and ensure its `program` directory (usually `C:\Program Files\LibreOffice\program`) is on `PATH` so `soffice` can be found.

The backend deployment includes `backend/apt.txt` with `libreoffice` for Render's native Python build. Render build-environment behavior can vary; if the native build does not install packages from `apt.txt`, PDF requests will return a clear service error and deployment may need to move to a Docker-based environment that explicitly installs LibreOffice.

## Analyze a document

Send a `.docx`, text-based `.pdf`, or `.txt` file as multipart form data:

```powershell
curl.exe -X POST http://localhost:8000/api/analyze -F "file=@sample.docx"
curl.exe -X POST http://localhost:8000/api/analyze -F "file=@sample.pdf"
curl.exe -X POST http://localhost:8000/api/analyze -F "file=@sample.txt"
```

The response includes `source_format` (`docx`, `pdf`, or `txt`), detected document type and justification, an overall document score, and a score and reason for each scored chunk. Chunks with an `ai_likelihood` at or above `FLAG_THRESHOLD` (40 by default) also include sentence-level `flagged_sentences` with zero-based indices, exact sentence text, and a reason. Scores are approximate style estimates, not certified authorship detection.

It also includes `document_ai_percent` (the integer percentage of all document words belonging to chunks scored at least `FLAG_THRESHOLD`, currently 40), `word_count`, and `flagged_paragraph_count`. Each scored chunk includes `heuristic_score`, `llm_score` (or `null`), `source` (`llm+heuristic` or `heuristic_only`), and `category` (`ai` at 60+, `mixed` from 41-59, or `human` at 40 and below). The `breakdown` object reports word-weighted percentages, word counts, and chunk counts for all three categories; percentages sum to 100. The response also reports `analysis_quality` (`full` or `degraded`), `degraded_reason`, and `llm_scored_paragraph_count`. `/api/analyze` only reads and scores the upload; it never stores or changes it.

### Document reports

`POST /api/report?format=pdf|csv|json` accepts an analysis JSON payload and requires the same Supabase bearer token. PDF reports are generated directly with ReportLab and include the file/date/page/word summary, stacked category bar, category table, highest-scoring passages and reasons, analysis quality, and the disclaimer on every page. CSV reports contain one row per chunk (`page`, `category`, `score`, `reason`). JSON returns the supplied analysis payload unchanged. For a comparison report, send `{"before": <analysis>, "after": <analysis>}`; the PDF includes before/after breakdowns and changed, unchanged, and skipped chunk counts.

PDF extraction and in-place editing use pinned PyMuPDF (`pymupdf==2.1`). PyMuPDF is AGPL-licensed; review that license and its network/service distribution obligations before deploying this backend. Layout extraction detects one- or two-column pages, and orders each horizontal band column-by-column instead of reading across the full page width. PDF analysis paragraphs include `page`, normalized `bbox`, and `kind` metadata (`header`, `heading`, `label_paragraph`, `body`, `caption`, `reference`, or `other`). Only body and label paragraphs are eligible for rewriting; captions, references, headings, tables, equations, and running furniture are preserved. Lines are joined with line-end de-hyphenation while citation markers such as `[1]` remain intact. DOCX and TXT paragraphs over 300 words are chunked the same way. All humanization chunks are normalized through one typed factory with `index`, `source_index`, `source_block_id`, `text`, `kind`, `page`, and `bbox`, preserving source-to-output mapping across DOCX, TXT, and PDF. If PyMuPDF extraction fails, analysis falls back to pdfplumber and marks `analysis_quality` as `degraded`. Scanned/image-only or corrupt PDFs with no extractable text return a JSON HTTP 400 response.

The ReportLab dependency is imported lazily only when `/api/report?format=pdf` is called, so report generation dependencies cannot prevent analysis or server startup. Unexpected API failures return JSON `error_code`, `message`, and `request_id`; the matching full traceback is logged server-side.

Both `/api/analyze` and `/api/humanize` require `Authorization: Bearer <Supabase access token>`. Configure `SUPABASE_URL` and `SUPABASE_ANON_KEY` in local `.env` or the Render dashboard; the backend validates each token through Supabase Auth's `get_user` endpoint. See the repository's `SUPABASE_SETUP.md` for credential locations and provider setup.

Generated and humanized files are saved to document history when the private `user-documents` bucket and `documents` table are configured. Storage/database history writes are best-effort: failures are logged and do not fail a successful document response.

Example response:

```json
{
	"document_type": "conference_paper",
	"document_type_justification": "The opening describes a concise research study prepared for a scholarly venue.",
	"document_score": 62,
	"paragraphs": [
		{
			"index": 0,
			"text": "The paragraph text.",
			"ai_likelihood": 72,
			"reason": "The paragraph uses consistently structured phrasing.",
			"flagged_sentences": [
				{
					"sentence_index": 0,
					"text": "The sentence text.",
					"reason": "It uses a generic transition and uniform structure."
				}
			]
		}
	]
}
```

When `/api/humanize` receives no explicit `style`, `journal_article`, `conference_paper`, and `thesis` default to `academic`, while `business_report` defaults to `formal`. `general_academic` and `other` default to `academic`, which the user can change in the frontend.

Gemini is the primary detector signal: when available, the final chunk score is `0.8 * llm_score + 0.2 * heuristic_score`. Gemini scoring uses deterministic structured JSON responses and retries a failed batch once. If both attempts fail, affected chunks are explicitly marked `heuristic_only` and the response quality is `degraded`; heuristic-only scores are not presented as full-confidence results.

To use that API default directly, omit the `style` field and send the detected type as `doc_type`; an explicit `style` always takes precedence.

## Humanize a document

Upload a `.docx`, `.pdf`, or `.txt`, select a style, and optionally pass a JSON array of chunk indices from `/api/analyze`. `scope` is `flagged` by default and rewrites chunks with `ai_likelihood >= FLAG_THRESHOLD`; `all` rewrites every eligible body paragraph; `selected` uses `target_paragraphs`. Chunks are mapped back to their source paragraphs before output. `intensity` is `standard` by default (up to two score/rewrite passes), with `light` (one pass) and `thorough` (up to three passes). Each pass re-scores rewritten chunks and only continues with chunks still at least `FLAG_THRESHOLD`. A per-request Gemini call cap prevents one upload from exhausting the quota.

`output_format` is `same` by default, or can be `docx`, `pdf`, or `txt`:

- DOCX input with `same` is edited in place, preserving headings, lists, tables, images, and citations.
- TXT input with `same` returns UTF-8 text with paragraphs joined by blank lines.
- PDF input with `same` edits eligible blocks in place, preserving the original page count, columns, graphics, and images. A block is skipped if its validated replacement cannot fit at 92% of the original font size or if it is non-Latin, mostly symbols/digits, or otherwise invalid. If in-place editing throws, the response falls back to a rebuilt DOCX with `X-Output-Fallback`. Explicit `output_format=docx` uses the same column-ordered PDF blocks.

`POST /api/humanize` queues a job and immediately returns `job_id`, `status_url`, and `download_url`. Poll `GET /api/humanize/{job_id}` until `done` or `failed`, then download the protected URL. Only one queued/running job is allowed per user; completed files expire after 30 minutes. The status includes progress, rewritten/skipped counts, skipped indices, passes used, and a warning when fewer than half of selected chunks changed. All responses use the original filename stem plus `_humanized` and the correct extension. Rewrites use structured `{id, text}` responses and recover missing chunks independently; a partial result is returned whenever at least one chunk succeeds. `X-Rewritten-Count`, `X-Skipped-Count`, `X-Skipped-Paragraphs`, and `X-Passes-Used` describe the result. `X-Output-Fallback` is present when PDF conversion falls back to DOCX. The rewrite response also logs Gemini finish reasons and skipped-chunk reasons server-side, and retries transient 429/503 failures with backoff.

Humanization failures return `error_code`, `message`, and `request_id`; the same request ID is included in server traceback logs. Codes include `LLM_RATE_LIMIT`, `LLM_UNAVAILABLE`, `LLM_BAD_OUTPUT`, `ALL_REWRITES_REJECTED`, `PDF_EDIT_FAILED`, `CONVERSION_FAILED`, `FILE_TOO_LARGE`, `TIMEOUT`, and `UNKNOWN`. The job status includes the failing stage (`extract`, `score`, `rewrite`, `validate`, `write-back`, or `convert`) so operators can correlate the failure.

```powershell
curl.exe -X POST http://localhost:8000/api/humanize -H "Authorization: Bearer YOUR_TOKEN" -F "file=@sample.docx" -F "style=academic" --output sample_humanized.docx
curl.exe -X POST http://localhost:8000/api/humanize -H "Authorization: Bearer YOUR_TOKEN" -F "file=@sample.txt" -F "scope=all" -F "intensity=light" --output sample_humanized.txt
curl.exe -X POST http://localhost:8000/api/humanize -H "Authorization: Bearer YOUR_TOKEN" -F "file=@sample.pdf" -F "output_format=same" --output sample_humanized.pdf
curl.exe -X POST http://localhost:8000/api/humanize -H "Authorization: Bearer YOUR_TOKEN" -F "file=@sample.docx" -F "scope=selected" -F "target_paragraphs=[0,2]" -F "output_format=pdf" --output sample_humanized.pdf
```

For PDF and non-DOCX output, extracted paragraphs are written into a new Word document; guessed PDF headings use Word's built-in Heading 1 style. DOCX inputs continue to be edited in place unless `output_format=txt` is requested.

### Evaluating detector samples

To compare real samples, create sibling folders named `known_human` and `known_ai` containing `.txt` or `.docx` files, then run:

```powershell
python scripts/eval_detector.py path\to\samples
```

The script prints the mean document score for each class, score overlap, and the threshold that best separates those samples. It does not tune the threshold to any particular document; the production default remains `FLAG_THRESHOLD = 40`.

### Guarantees

- Headings and titles are left untouched.
- Citations are preserved via placeholders, or the paragraph is skipped if the placeholders do not come back intact.
- Only body and list paragraph text is rewritten; paragraph styles, including list formatting, are retained.

## Deploying to Render

1. In the Render dashboard, choose **New** → **Web Service**, connect the `joelsmith-00/Humanizer_pro` GitHub repository, and select the `main` branch.
2. Set **Root Directory** to `backend`, choose the **Python** runtime and **Free** instance type.
3. Set **Build Command** to `pip install -r requirements.txt` and **Start Command** to `uvicorn main:app --host 0.0.0.0 --port $PORT`.
4. Under **Environment**, add `GEMINI_API_KEY` and paste the real key from Google AI Studio. Add `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and the backend-only `SUPABASE_SERVICE_ROLE_KEY` from Supabase Project Settings → API. The service-role key must NEVER be set in the frontend. Add `ALLOWED_ORIGINS` with `http://localhost:5173` temporarily; replace it with the Vercel deployment origin after the frontend is deployed. Set secrets and live values in the dashboard only, not in committed files.
5. Choose **Create Web Service** to deploy.

The root-level `render.yaml` is for Blueprint deployment from the repository root; it uses the equivalent commands with `backend/` paths and directory change.

### Document history API

Run `backend/sql/documents.sql` in Supabase SQL Editor and manually create the private `user-documents` bucket under **Storage → New bucket** (leave **Public bucket** disabled). Configure `SUPABASE_SERVICE_ROLE_KEY` in local backend `.env` and Render only; never use it in frontend code/configuration. Setup details are in `SUPABASE_SETUP.md`.

- `GET /api/documents` returns the authenticated user's metadata, newest first: `id`, `title`, `doc_type`, `publisher_format`, `style`, `file_format`, and `created_at`.
- `GET /api/documents/{id}/download` verifies ownership and returns a short-lived (5-minute) signed download URL, filename, and expiry.
- `DELETE /api/documents/{id}` verifies ownership and deletes the stored file and metadata row.

Paper finalizations are recorded as `generated_paper` or `humanized_paper`; `/api/humanize` outputs are recorded as `humanized_upload`. History is optional and best-effort: if a Storage or database write fails, the error is logged and the original download response still succeeds.

## Generate a structured paper draft

`GET /api/paper-formats` returns the available publisher cards (`ieee`, `acm`, and `springer`). Paper generation uses two authenticated stages. Both endpoints require `Authorization: Bearer <Supabase access token>`.

### Stage 1: generate a draft

`POST /api/generate-paper-draft` accepts multipart form data. `/api/generate-paper` is retained as an alias with the same request and response shape.

- Required: `title`, `authors`, `raw_content`, `publisher_format` (`ieee`, `acm`, or `springer`), `target_pages` (integer from 2 through 15), and `references`.
- `authors` is a JSON array of objects with string fields `name`, `department`, `university`, and `email`. Each author can have a different affiliation.
- `references` is a JSON array of objects with string fields `authors`, `title`, `venue`, and `year`, plus optional `volume`, `number`, `pages` and `doi`. An empty array is valid. IEEE output looks like `[1] A. Author, “Title,” Venue, vol. 11, no. 4, pp. 120–131, 2023, doi: 10.1109/....` These are user-provided factual references; the backend only adds citation-style punctuation/numbering and does not send them to Gemini.
- Optional: `style` (`casual`, `formal`, or `academic`, default `academic`), repeated `images` fields, repeated `image_captions` fields, and repeated `image_sections` fields. For every uploaded image, send exactly one non-empty caption and one exact body-section name in the same order as the image fields. Use the `sections` list returned by `GET /api/paper-formats`; title/author/front-matter and References sections are not valid image targets.
- Optional: `keywords` (comma- or semicolon-separated). When given, they replace the generated Index Terms/Keywords, de-duplicated and sorted alphabetically.
- Optional: `acknowledgment` (up to 3000 characters). Inserted as an unnumbered **Acknowledgment** section just before References and never rewritten. The frontend can append an AI-use disclosure sentence here, as IEEE's author guidelines ask.
- Images must be `.png`, `.jpg`, or `.jpeg`, with a combined maximum of 20MB.

`GET /api/paper-formats` includes each format's exact `sections` array, which should be used to populate image placement choices. Images are placed at the start of the body section explicitly selected for each image; Gemini does not infer image placement or generate their captions.

The response is JSON containing `draft_id`, `estimated_pages`, and `preview_text`. The draft is kept for 30 minutes, belongs to the user who generated it (other users get 404), and is saved under `JOB_STORE_DIR` so it survives a process restart on the same disk. It is not shared across instances, and a fresh deploy on an ephemeral disk clears it; if the draft expires, generate it again.

The page estimate uses rough word-count densities of about 600 words per page for IEEE/ACM two-column layouts and 475 for Springer single-column. The estimate and Gemini's target length are approximations, not an exact page guarantee; the venue template, Word pagination, figures, and final formatting affect actual page count.

```powershell
curl.exe -X POST http://localhost:8000/api/generate-paper-draft `
	-H "Authorization: Bearer $env:SUPABASE_ACCESS_TOKEN" `
	-F "title=Campus Navigation Study" `
	-F 'authors=[{"name":"Student Name","department":"Computer Science","university":"Example University","email":"student@example.edu"}]' `
	-F "raw_content=Our project evaluates a campus navigation workflow. The methodology uses a prototype and a small user review." `
	-F "publisher_format=ieee" `
	-F "style=academic" `
	-F "target_pages=6" `
	-F 'references=[{"authors":"A. Author","title":"A Study of Navigation","venue":"Example Journal","year":"2024"}]' `
	-F "images=@architecture.png" `
	-F "image_captions=System architecture diagram" `
	-F "image_sections=III. Methodology" `
	-o draft-response.json
```

For multiple images, repeat `images`, `image_captions`, and `image_sections` in matching order. For example, an IEEE request can place one image in `III. Methodology` and another in `IV. Results and Discussion`.

### Stage 2: choose whether to humanize

Send the returned `draft_id` to `POST /api/finalize-paper` as JSON. Set `humanize` to `false` to download the original Gemini-structured draft, or `true` to run its eligible body paragraphs through the selected rewrite style before downloading. The endpoint returns a `.docx` attachment named `<title>_<publisher_format>_draft.docx` or `<title>_<publisher_format>_humanized.docx`. References, headings, author details, and figure captions are not rewritten.

```powershell
curl.exe -X POST http://localhost:8000/api/finalize-paper `
	-H "Authorization: Bearer $env:SUPABASE_ACCESS_TOKEN" `
	-H "Content-Type: application/json" `
	-d '{"draft_id":"<draft-id-from-stage-1>","humanize":false}' `
	--output campus_navigation_ieee_draft.docx
```

Add `"output_format":"pdf"` to the finalization JSON body to receive an `application/pdf` attachment; it defaults to `docx`. For example:

```powershell
curl.exe -X POST http://localhost:8000/api/finalize-paper `
	-H "Authorization: Bearer $env:SUPABASE_ACCESS_TOKEN" `
	-H "Content-Type: application/json" `
	-d '{"draft_id":"<draft-id-from-stage-1>","humanize":false,"output_format":"pdf"}' `
	--output campus_navigation_ieee_draft.pdf
```

An expired or unavailable `draft_id` returns HTTP 404 with a regenerate message. The paper is structured from content supplied by the user; the model is instructed not to invent findings, data, results, claims, or citations. Figure captions are either supplied by the user or generic context-based labels; images are not visually analyzed. Generated drafts include a notice that they are not submission-ready and should be copied into the target venue's official template and checked. `/api/analyze` returns analysis JSON rather than a document and does not have a PDF download option.

## IEEE layout details

The IEEE builder follows the IEEE conference template (US Letter): 0.75" top, 1" bottom and 0.625" side margins; two columns with a 0.25" gap; 24 pt title; author blocks top-aligned side by side; the abstract and Index Terms in bold 9 pt at the top of the first column; level-1 headings centered in small caps (`I. INTRODUCTION`); an unnumbered Acknowledgment; and references in 8 pt with a hanging indent. ACM and Springer keep their own heading styles, and their abstracts stay full width above the body.

## Check a paper's format

`POST /api/check-format` (authenticated, multipart) runs rule-based checks with no AI calls, so it is not rate limited.

- `file`: `.docx`, `.pdf` or `.txt`, up to 25 MB.
- `publisher_format`: `ieee` (default), `acm` or `springer`.
- `max_pages`: optional page limit, 1-50 (defaults to 6 for IEEE, 10 for ACM, 15 for Springer).

The response has `score` (0-100), `summary` (counts of `pass`, `warn`, `fail`, `info`), `stats` (words, abstract words, keywords, references, citations, figures, tables, estimated pages) and `checks`, a list of `{id, label, status, message, details}`. The checks cover: title; required and recommended sections; section order; IEEE Roman-numeral headings; abstract length and citations in the abstract; keyword count and alphabetical order; reference numbering; citations without a matching reference; references never cited; citation order of first appearance; IEEE reference style; figure caption numbering and in-text mentions; IEEE `TABLE I` numbering; leftover placeholders such as `[citation needed]` or `TODO`; acronyms not defined on first use; estimated length against the page limit; and a reminder about disclosing AI use in the Acknowledgment.

## Paper Report

`POST /api/paper-report` (authenticated, multipart, rate limited):

- `file`: the paper (`.docx`, `.pdf` or `.txt`).
- `sources`: optional, repeatable; the sources you used. Similarity is measured only against these.
- `publisher_format`, `max_pages`, `verify_refs` (check references with Crossref).

The response has an overall estimated AI-likeness, per-section and per-paragraph scores (headings are skipped), similarity
matches (exact or paraphrase, and whether each is cited), sentences that need a citation, the format checklist, writing
feedback, figure/table checks and next steps. `GET /api/paper-report/{id}/pdf` returns the report as a PDF with a highlighted
copy of the paper. Nothing is rewritten.

## Tools

| Endpoint | What it does |
|---|---|
| `GET /api/citations/doi?q=` | Crossref lookup by DOI or title, returned as reference fields |
| `POST /api/citations/verify` | Checks a list of references against Crossref |
| `POST /api/writing/check` | Grammar (LanguageTool, `LANGUAGETOOL_URL`), readability, consistent terms, abstract, figures/tables |
| `GET /api/conference-presets` | IEEE/ACM/Springer presets with page limits |
| `POST /api/reformat` | `file` (.docx), `publisher_format`, `output_format` (`docx`, `pdf`, `latex`). Headers `X-Sections-Found`, `X-Figures-Found`, `X-Tables-Found` |
| `POST /api/compare` | `old_file`/`new_file` or `old_document_id`/`new_document_id`; returns changed/added/removed paragraphs with word-level differences |
| `POST/GET /api/reviews`, `GET/DELETE /api/reviews/{id}` | Owner's guide review links |
| `GET /api/review/{token}`, `POST /api/review/{token}/comments` | Public review page and comments (limited to 10 a minute and 200 a day per IP) |
| `POST /api/slides`, `POST /api/poster` | `.pptx` slides or a PDF poster from a `.docx`/`.pdf` paper (extractive bullets) |
| `GET /api/admin/me`, `GET /api/admin/stats` | Admin check and usage stats for `ADMIN_EMAILS` |

`/api/generate-paper-draft` also takes `tables` (JSON list of `{caption, rows, section}`) and `equations` (JSON list of
`{text, section}`, LaTeX-style text), and `/api/finalize-paper` accepts `output_format: latex` (a zip with `paper.tex` and figures).

Review links are stored in Supabase (`shared_reviews`, `review_comments` from `sql/features_v2.sql`) when the service-role key
is set, otherwise on disk under `JOB_STORE_DIR`.

## Rate limits

`/api/analyze`, `/api/humanize`, `/api/report`, `/api/generate-paper-draft` and `/api/finalize-paper` are limited per user by `RATE_LIMIT_PER_MINUTE` (default 20) and `RATE_LIMIT_PER_DAY` (default 300); set either to `0` to disable it. Over the limit, the API returns `429` with `error_code: RATE_LIMITED` and a `Retry-After` header. Limits are tracked in process memory, which suits a single instance.

## Per-tool hourly limit

Each tool can be used `TOOL_LIMIT_PER_HOUR` times (default 3) per user in a sliding window of `TOOL_LIMIT_WINDOW_SECONDS`
(default 3600). Every PDF operation counts as its own tool. The 4th use returns `429` with `error_code: TOOL_LIMIT`, a
message such as "You've used Paper Report 3 times in the last hour. Please wait 42 minutes and try again." and a
`Retry-After` header. Requests that fail (status 400 or higher) give the use back. Admins in `ADMIN_EMAILS` are exempt.
Not counted: DOI lookups, `/api/finalize-paper` downloads, `/api/report`, text extraction, and the automatic re-analysis
after a humanize job. `GET /api/usage/me` returns `{limit, window_seconds, unlimited, tools: {key: {label, used, remaining, reset_in}}}`.
Counts are kept in process memory, so they reset when the server restarts.

## PDF Tools

`POST /api/pdf/{operation}` with multipart form fields; the result file is returned directly (nothing is stored).
Up to 50 MB per file and 150 MB per request. Pages are written like `1,3-5,8-` (`8-` means 8 to the end) or `last`.

| Operation | Fields |
|---|---|
| `merge` | `files` (2-20 PDFs, in order) |
| `remove`, `extract` | `files` (one PDF), `pages` |
| `split` | `files`, `split_mode` (`every` or `ranges`), `split_value` (`2` or `1-3,4-8`) -> `.zip` |
| `insert` | `files`, `after_page` (0 = at the start), and either `insert_file` (PDF) or `blank_pages` |
| `rotate` | `files`, `pages`, `angle` (90, 180, 270) |
| `reorder` | `files`, `order` (every page exactly once, e.g. `3,1,2`) |
| `images` | `files` (JPG/PNG, up to 60), `page_size` (`a4`, `letter`, `fit`) |
| `page-numbers` | `files`, `position` (e.g. `bottom-center`), `start_number`, `skip_first`, `number_format` (`{n}`, `Page {n} of {total}`) |
| `watermark` | `files`, `watermark_text`, `opacity` |
| `compress` | `files` |

Response headers: `X-Output-Bytes`, `X-Page-Count`. Password-protected PDFs are refused with a clear message.

## Users list and Pro plan (admins)

`GET /api/admin/users` (admin only) returns
`{source, total, pro, users: [{id, name, role, plan, joined, last_active, last_sign_in, tool_uses}]}`, with names only (no
emails or phone numbers). Where the list comes from:

- `supabase-auth`: with `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` set, every account in Supabase Auth, including
  people who signed up but never used a tool, with their last sign-in time;
- `supabase`: the `profiles` table, if listing Auth users fails;
- `activity`: without the service-role key, everyone who has used this server.

`POST /api/admin/users/{id}/plan` with `{"plan": "pro"}` or `{"plan": "free"}` changes a user's plan. Pro users have no
hourly tool limit (like admins). With Supabase configured the plan is saved in the user's `app_metadata.plan`, which only
the service-role key can change, so users cannot give themselves Pro and the plan survives restarts and redeploys. If
Supabase refuses the change, the API returns `502` and nothing is changed. Without Supabase the plan is kept on disk under
`JOB_STORE_DIR`. `GET /api/usage/me` includes `plan` (`free` or `pro`) and `is_admin`.

## Razorpay payments

Students can buy Pro with Razorpay: `GET /api/billing/config`, `POST /api/billing/order`, `POST /api/billing/verify`
and the webhook `POST /api/billing/webhook`. Settings: `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`,
`RAZORPAY_WEBHOOK_SECRET`, `PRO_PRICE_INR` (default 99) and `PRO_PLAN_DAYS` (default 30). Paid Pro is stored with an end
date (`app_metadata.pro_until`) and returns to Free when it ends. Step-by-step setup: [`RAZORPAY_SETUP.md`](../RAZORPAY_SETUP.md).

## Job and draft persistence

Humanize jobs and paper drafts are written to `JOB_STORE_DIR` (default `<system temp>/humanizer-store`) and reloaded on startup. Jobs that were still running when the server stopped are marked failed with `error_code: SERVER_RESTARTED` so the user can start them again. Finished jobs and drafts are removed 30 minutes after completion.

## PDF export with Docker

Render's native Python runtime does not install packages from `apt.txt`, so `soffice` may be missing and PDF downloads return 503. `backend/Dockerfile` installs LibreOffice Writer and the bundled fonts. To use it on Render, set the service runtime to Docker with root directory `backend`. Locally:

```bash
docker build -t humanizer-backend backend
docker run --env-file backend/.env -p 8000:8000 humanizer-backend
```

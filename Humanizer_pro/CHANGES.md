# Changes in this update (v2.6)

- **Razorpay payments**: a new **Go Pro** tab where students pay (UPI, card, netbanking or wallet) and get Pro for
  `PRO_PLAN_DAYS` days (default 30) at `PRO_PRICE_INR` rupees (default 99). Paying again adds another period. Pro ends by
  itself; the student goes back to Free. A webhook makes sure students who close the tab still get Pro, and a payment is
  never counted twice. Setup steps: `RAZORPAY_SETUP.md`.
- When a tool's limit is reached, the tab shows a **Go Pro: no limit** link; the sidebar has a Go Pro link too.
- **Admin**: Pro users show "paid · until <date>" or "given by admin", and a new **Pro payments** list shows who paid,
  how much and when.
- Fixed `backend/requirements.txt`: `httpx` and `python-pptx` had been joined on one line, which would break a fresh
  install.

# Changes in v2.5

- **New intro (no video)**: the 4.8 MB intro video is gone. The intro is now drawn in code (about 4 seconds): particles
  stream in, a paper is drawn and scanned, result chips pop up (AI-like, Sources, Format, Citations), "Humanizer Pro" appears
  letter by letter with a loading bar, then the intro opens like a lens onto the landing page. Skip with the button, Esc or
  Enter. It plays once per browser session; add `?intro` to the address (for example `https://your-site/?intro`) to play
  it again, which is handy for a demo.
- **Scrolling**: a section navigator on the right edge of wide screens (hover a dot to see its name, click to jump), a
  soft background glow that drifts and moves as you scroll, headings that wipe in, and glowing lines between sections that
  draw themselves.
- **Something alive in every section**: feature tiles have a light sweep and floating icons, the fair-use section has a
  live usage meter that counts down and refills, the FAQ has drifting glows, and the footer has a moving light line and an
  "All tools running" pulse. All motion turns off when the device asks for reduced motion.

# Changes in v2.4

- **Pro plan**: in the Admin tab, every user has a **Give Pro** / **Remove Pro** button. Pro users can use every tool as
  often as they like (no 3-per-hour limit). Their workspace shows "Pro plan · unlimited". You can filter the list by
  All, Pro or Free.
- **Every signed-up user**: with `SUPABASE_SERVICE_ROLE_KEY` set on the server, the admin list shows every account in
  Supabase (also people who signed up but never used a tool), with role, plan, join date and when they were last seen.
  Still names only, no emails or phone numbers.
- The plan is stored in Supabase (`app_metadata.plan`), which users cannot edit themselves, so it survives restarts.

# Changes in v2.3

- **One tab per tool**: the workspace now has a sidebar grouped into Check, Create, Collaborate and Account, and every tool
  has its own tab and URL (for example `/app/pdf`, `/app/report`). On phones and tablets the sidebar becomes a dropdown menu.
- **PDF Tools tab** (new): merge, remove pages, extract pages, split (as a .zip), add pages (from another PDF or blank),
  rotate, reorder (drag and drop), images to PDF, page numbers, watermark and compress. Page thumbnails let you click the pages
  to remove, extract or rotate.
- **Hourly limit**: each tool can be used 3 times an hour per user (each PDF operation counts separately). After that the
  tool shows "Limit reached · try again in N min". Failed attempts are not counted and admins have no limit. Set with
  `TOOL_LIMIT_PER_HOUR` and `TOOL_LIMIT_WINDOW_SECONDS`.
- **Admin users list**: the Admin tab lists every user by name, with role, join date, last active and tool uses. Emails are
  not shown. To list everyone who signed up (not only people who used the app since the last restart), set
  `SUPABASE_SERVICE_ROLE_KEY` on the server.
- **Indian mobile numbers**: sign-up and phone sign-in use a fixed +91 field that accepts 10-digit numbers starting with 6-9
  and formats them as "98765 43210". Pasting "+91 98765 43210" or "098765 43210" also works.
- **Landing page**: a "Every tool has its own tab" section with a live preview of the workspace, a PDF Tools feature tile,
  a fair-use section, an FAQ entry about the hourly limit, and a row of supported formats in the hero.

# Changes in v2.2

- **Scroll design**: a progress bar at the top of the page, an animated "Scroll" cue and a light parallax in the hero, and a
  sticky "How it works" section where the picture changes as each step scrolls past (on phones each step shows its own picture).
- **Fonts**: Plus Jakarta Sans for headings, Inter for text and JetBrains Mono for labels and numbers, across the landing page
  and the app. Small text on the landing page is larger and easier to read.
- **Layout fixes**: the feature grid has no gaps on tablets, the hero tag fits on one line on phones, and the footer uses two
  columns on phones. Checked at 1440, 1024, 768 and 390 px wide.

# Changes in v2.1

- **New landing page**: a live neural-network background, an animated demo of a paper being checked section by section,
  feature tiles, an animated Paper Report preview, an updated FAQ and footer.
- **New sign-in page**: an animated showcase that cycles through the main tools beside the sign-in form.
- **Workspace**: a welcome line, a scrollable tab bar with a clear active tab, and a header accent line.
- Admin email set to `js96292006@gmail.com` (`ADMIN_EMAILS` in `render.yaml` and `backend/.env.example`).

# Changes in v2

## Paper Report (integrity report)

- **Paper Report tab** (`/api/paper-report`, `PaperReportScreen.jsx`). Upload your paper and, optionally, the sources you used.
  You get: an estimated AI-likeness score per paragraph and per section (headings are skipped), a similarity score against the
  sources you uploaded (exact and paraphrase matches, and whether each match is credited with a citation), sentences that state a
  fact with no citation, the format checklist, writing feedback and a reference check.
- **Download PDF** (`/api/paper-report/{id}/pdf`): a clean report with a summary page, section bars, a "what to fix" list and a
  highlighted copy of your paper (AI-like paragraphs, matched text and uncited sentences marked). The tool **does not rewrite**
  flagged text: you revise it yourself using the highlighted copy, then run the report again.
- Similarity only covers the sources you upload, so it is not a substitute for your college's plagiarism checker. AI scores are
  estimates.

## 22 new features

1. **Plagiarism check against your sources** (part of Paper Report).
2. **DOI helper** (Tools → Citations, and "Fill from DOI/search" in Generate Paper): looks up Crossref and formats the reference.
3. **Reference checker**: checks each reference against Crossref and flags ones that can't be found or have wrong details.
4. **Missing-citation finder**: sentences with numbers, "studies show", etc. and no citation.
5. **Readability**: grade level, long sentences and passive voice per section.
6. **Grammar** (LanguageTool) with suggestions you accept or dismiss one by one.
7. **Consistent terms**: spelling variants used for the same term (e.g. "data set" / "dataset").
8. **Abstract checker**: length, citations, and whether it covers problem, method, result and conclusion.
9. **Figures and tables**: tables (paste rows) in Generate Paper; checks that every figure/table has a caption, is mentioned in
   the text, and is numbered in order.
10. **Numbered equations** in Generate Paper, right-aligned "(n)" as in IEEE.
11. **LaTeX export** (IEEEtran `.tex` + figures, as a zip) from Generate Paper and Reformat.
12. **Reformat a Word paper** (`/api/reformat`): upload your `.docx` and get it back in IEEE/ACM/Springer layout (Word, PDF or LaTeX).
    Your text is kept as written.
13. **Conference presets**: IEEE 4/6/8 pages, ACM, Springer LNCS; sets the format and page limit.
14. **Version compare** (`/api/compare`): word-level differences between two versions.
15. **Guide review links** (`/api/reviews`): share a read-only link; your guide comments on paragraphs without an account.
16. **Team roles**: assign sections to team members and track status (saved in the browser).
17. **Submission checklist** (13 items).
18. **Slides** (`/api/slides`): a `.pptx` outline made from your paper (bullets are taken from your own sentences).
19. **Poster** (`/api/poster`): a 48x36 in PDF poster from your paper.
20. **Code splitting**: screens and pdf.js load on demand, so the first load is much smaller.
21. **Admin page** (`/api/admin/stats`): request counts, AI provider status and jobs; only for emails in `ADMIN_EMAILS`.
22. **GitHub Actions CI** (`.github/workflows/ci.yml`): runs the backend tests and the frontend build on every push and PR.

## Setup needed

- Run `backend/sql/features_v2.sql` in the Supabase SQL editor (new document types, `zip`/`pptx` files, and the review tables).
- Set `ADMIN_EMAILS` in Render to see the Admin tab. Optional: `CROSSREF_MAILTO`, `LANGUAGETOOL_URL`.
- New Python dependency: `python-pptx` (in `requirements.txt`).
- Tests: 76 passed, 1 skipped.

# Changes in the previous update

## New features

- **Format Check tab** (`/api/check-format`, `FormatCheckScreen.jsx`). Upload a `.docx`, `.pdf` or `.txt` paper and get a 0-100 score plus a checklist for IEEE, ACM or Springer:
  title, required/recommended sections, section order, IEEE Roman-numeral headings, abstract length (IEEE 150-250 words),
  citations in the abstract, keyword count and alphabetical order, reference numbering, citations with no matching reference,
  uncited references, citation order of first appearance, IEEE reference style, figure caption numbering and in-text mentions,
  `TABLE I` numbering, leftover placeholders (`[citation needed]`, `TODO`, `XX`), undefined acronyms, estimated length against
  a page limit, and an AI-use disclosure reminder. Rule-based, with no AI calls. The checklist can be saved as a text report.
- **Better IEEE output** in Generate Paper: IEEE conference margins (US Letter, 0.75"/1"/0.625"), 0.25" column gap,
  abstract and Index Terms in bold 9 pt at the top of the first column, centered small-caps headings, top-aligned author
  blocks, and 8 pt references with hanging indents.
- **Extended references**: optional volume, issue, pages and DOI, formatted per style (IEEE, ACM, Springer), with a live
  preview in the form.
- **Keywords field**: your keywords replace the generated Index Terms, de-duplicated and sorted alphabetically.
- **Acknowledgment section** with an optional **AI-use disclosure** sentence, as IEEE's author guidelines ask.

## Fixes

- **Security**: paper drafts were not tied to a user, so anyone logged in with a draft ID could download another user's
  draft. Drafts now store their owner, and other users get 404.
- **Jobs and drafts survive restarts**: they are saved to `JOB_STORE_DIR`. Jobs interrupted by a restart are marked
  `SERVER_RESTARTED` instead of disappearing. Finished jobs are now removed after 30 minutes (before, their output stayed
  in memory forever).
- **Rate limiting** on analyze, humanize, report, generate-paper-draft and finalize-paper (`RATE_LIMIT_PER_MINUTE`,
  `RATE_LIMIT_PER_DAY`). Returns HTTP 429 with `Retry-After`; the frontend shows the message.
- **PDF export**: added `backend/Dockerfile` with LibreOffice, because Render's Python runtime ignores `apt.txt`.
- Error responses now keep headers such as `Retry-After`.
- Replaced the deprecated `textstat.avg_sentence_length` call.

## Cleanup

- The 169 MB Windows `backend/.venv/` and `__pycache__/` folders are not included. `.gitignore` now covers them, plus
  `.env` and build output. If they are committed in your GitHub repo, untrack them once:
  `git rm -r --cached backend/.venv backend/__pycache__` and commit.
- Removed the two empty `package-lock.json` files (repo root and `backend/`).
- Moved publisher specs, reference formatting and the Word builder from `main.py` to `backend/paper_builder.py`, and put
  the new code in its own modules (`format_checker.py`, `rate_limit.py`, `job_store.py`). Scoring and rewriting stay in
  `main.py` because the existing tests patch those functions there.
- Updated `README.md`, `backend/README.md`, `DEPLOYMENT.md`, `render.yaml` and `backend/.env.example`.

## Tests

`pytest -q backend/tests`: 34 passed, 1 skipped (the live end-to-end test runs only with a real `GEMINI_API_KEY`).
New tests: `test_paper_builder.py`, `test_format_checker.py`, `test_platform.py`.

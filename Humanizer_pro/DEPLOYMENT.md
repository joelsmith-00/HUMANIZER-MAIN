# Deployment

1. **Push to GitHub.** The app is already on `main`; commit and push these deployment configuration changes before creating the hosted services.
2. **Create the Render backend.** In the Render dashboard, create a new Web Service from `joelsmith-00/Humanizer_pro`, select `main`, set the root directory to `backend`, use the Python runtime and Free plan, and set the build command to `pip install -r requirements.txt` and the start command to `uvicorn main:app --host 0.0.0.0 --port $PORT`. Under **Environment**, set `GEMINI_API_KEY`, `SUPABASE_URL`, and `SUPABASE_ANON_KEY` from their provider dashboards and set `ALLOWED_ORIGINS` temporarily to `http://localhost:5173`. Keep real values in Render, not in the repository.
3. **Create the Vercel frontend.** Import the same GitHub repository into Vercel, set the root directory to `frontend`, and use build command `npm run build` with output directory `dist`. Under **Environment Variables**, set `VITE_API_BASE_URL` to `https://<your-render-service>.onrender.com`, `VITE_SUPABASE_URL` to your Supabase Project URL, and `VITE_SUPABASE_ANON_KEY` to your Supabase public anon key. Replace all placeholders with dashboard values; do not commit live URLs or keys.
4. **Allow the deployed frontend in Render.** Copy the Vercel production origin and replace the temporary `ALLOWED_ORIGINS` value with `https://<your-vercel-deployment-domain>` in Render's Environment settings. For multiple allowed origins, separate them with commas. A trailing slash and surrounding quotes are removed automatically. To accept Vercel preview or branch addresses, set `ALLOWED_ORIGIN_REGEX` to a regex that full-matches the allowed Origin header; leave it empty when not needed.
5. **Redeploy both services.** Redeploy the Vercel project so its build uses the Render URL, then redeploy the Render service so CORS uses the Vercel origin.

The example values above are placeholders or local-development origins. Enter live service URLs and secrets only in the respective provider dashboards.
## PDF export (recommended)

Render's Python runtime does not install LibreOffice from `apt.txt`, so PDF downloads can fail with HTTP 503. To fix this, change the Render service to **Runtime: Docker** with **Root Directory: `backend`**. Render then builds `backend/Dockerfile`, which installs LibreOffice Writer and the bundled fonts. All environment variables stay the same.

## Optional settings

- `RATE_LIMIT_PER_MINUTE` / `RATE_LIMIT_PER_DAY`: per-user limits on AI-backed endpoints (defaults 20 and 300; `0` disables).
- `JOB_STORE_DIR`: where humanize jobs and paper drafts are saved. If you attach a Render persistent disk, point this at a folder on it so jobs and drafts also survive redeploys.
- `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `REWRITE_PROVIDERS`, `SCORING_PROVIDERS`: extra AI providers and their order. Providers without a key are skipped.

## New in v2

- Run `backend/sql/features_v2.sql` in the Supabase SQL editor once (after `documents.sql`).
- `ADMIN_EMAILS`: comma-separated emails that can open the Admin tab.
- `CROSSREF_MAILTO` (optional): contact email for Crossref lookups.
- `LANGUAGETOOL_URL` (optional): your own LanguageTool server; the public API is used by default.
- `SUPABASE_SERVICE_ROLE_KEY` is needed for guide review links to be stored in Supabase (without it they are kept on the server's disk).

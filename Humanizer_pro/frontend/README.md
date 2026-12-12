# Humanizer Pro Frontend

## Setup

From this `frontend` directory, install dependencies and start the Vite development server:

```bash
npm install
npm run dev
```

The app expects the FastAPI backend at `http://localhost:8000` by default. Copy `.env.example` to `.env` and set `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, and `VITE_SUPABASE_ANON_KEY` from your project settings:

```dotenv
VITE_API_BASE_URL=http://localhost:8000
VITE_SUPABASE_URL=https://your-project-id.supabase.co
VITE_SUPABASE_ANON_KEY=your-supabase-anon-key
```

These are placeholders: obtain the URL and anon key from Supabase Project Settings → API; never paste real credentials into committed files. Restart the Vite server after changing environment values. The backend must allow the frontend origin through CORS.

## Routes

- `/` — public marketing home; signed-in users see an **Open app** button.
- `/app` — existing authenticated upload, review, humanize, and download workflow. Signed-out visitors see the sign-in screen. Password sign-in and magic-link callbacks continue here.
- Any other path — a simple not-found page with a link home.

`vercel.json` keeps the Vite build command and `dist` output directory, and rewrites all paths to `/index.html` so direct visits and refreshes on `/app` load the client-side router.

## Design system

The premium dark document-studio theme is defined with CSS variables in `src/index.css` and Tailwind extensions in `tailwind.config.js`. Tokens cover background/surface/elevated surface, borders, copy/muted text, lime accent, success/warning/danger, radii, spacing, and control/panel/dock/glow shadows. Manrope is used for display headings and DM Sans for interface text, with system fallbacks.

Reusable components live under `src/components/`: `UI.jsx` provides Button, Card, Badge, Toast, Skeleton, and ProgressStepper; `AuthScreen.jsx` handles the visual auth screen; `DocumentParts.jsx` contains upload, score, paragraph, style, skipped-info, and analysis-loading pieces; `ReviewScreen.jsx` and `ResultScreen.jsx` compose the document workflow screens. API, Supabase auth, and workflow state remain in `src/App.jsx`.

## Deploying to Vercel

1. In the Vercel dashboard, choose **Add New** → **Project**, import `joelsmith-00/Humanizer_pro`, and select the `main` branch.
2. Set **Root Directory** to `frontend` and confirm the Vite framework, build command `npm run build`, and output directory `dist`.
3. Under **Environment Variables**, add `VITE_API_BASE_URL` with the Render service URL, `VITE_SUPABASE_URL` with the Supabase Project URL, and `VITE_SUPABASE_ANON_KEY` with the Supabase public anon key. Set real values in Vercel only; do not commit live URLs or keys.
4. Choose **Deploy**. After deployment, copy the Vercel production origin and add it to the Render `ALLOWED_ORIGINS` setting as described in the deployment checklist.
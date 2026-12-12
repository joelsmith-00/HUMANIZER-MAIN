# Supabase Setup

## Create a project

1. Create a free project at [supabase.com](https://supabase.com/).
2. Open the project dashboard and wait for provisioning to finish.

## Find project credentials

Open **Project Settings → API** (some dashboard versions label this **API Keys**):

- **Project URL** is used as `VITE_SUPABASE_URL` in Vercel and `SUPABASE_URL` in Render.
- The public **anon** key (sometimes labeled `anon` or `publishable`) is used as `VITE_SUPABASE_ANON_KEY` in Vercel and `SUPABASE_ANON_KEY` in Render.
- The legacy **JWT Secret** is shown under **Project Settings → API → JWT Settings**. This backend uses Supabase Auth's `get_user(token)` endpoint and does not need the JWT secret.

Only use the public anon/publishable key in browser configuration; never put a Supabase service-role/secret key in the frontend. Set real values directly in the provider dashboards, not in committed `.env.example` files.

## Enable email authentication

Email/password and magic-link sign-in use the Supabase **Email** provider, which is enabled by default. To check it, open **Authentication → Sign In / Providers → Email** and make sure it is enabled. For faster local testing only, open **Authentication → Settings → User Signups** and disable **Confirm email**; re-enable confirmation for production if it is part of your account policy.

Magic links and password recovery must redirect to allowed URLs. In **Authentication → URL Configuration**, set the Site URL and add redirect URLs for local development (`http://localhost:5173`, `http://localhost:5173/app`, and `http://localhost:5173/reset-password`) plus the corresponding deployed Vercel origin and `/reset-password` path (or an appropriate Vercel wildcard redirect entry).

## Create the profiles table

Run [`backend/sql/profiles.sql`](backend/sql/profiles.sql) once in **Supabase Dashboard → SQL Editor → New query → Run**. It creates `public.profiles`, enables Row Level Security, grants authenticated users select/update access subject to `id = auth.uid()` policies, and installs an `auth.users` insert trigger.

Profile creation uses a database trigger rather than a browser insert. Signup sends `full_name`, `phone`, and `role` in Supabase Auth user metadata; the trigger copies those fields and the email into `public.profiles`. This also works when email confirmation is enabled and signup has not yet produced an authenticated client session.

## Enable document history

Run [`backend/sql/documents.sql`](backend/sql/documents.sql) in **Supabase Dashboard → SQL Editor → New query → Run**. It creates the `public.documents` metadata table, enables RLS, and allows authenticated users to select, insert, and delete only rows belonging to their own `auth.uid()`.

Then run [`backend/sql/features_v2.sql`](backend/sql/features_v2.sql) the same way. It allows the new document types (Paper Report, reformatted paper, slides, poster) and file types (`zip`, `pptx`), and creates the `shared_reviews` and `review_comments` tables used by guide review links. Those two tables have RLS on with no policies, so only the backend (service role) can read or write them.

Create the private Storage bucket manually because bucket provisioning is not included in the SQL file:

1. Open **Storage → New bucket** in the Supabase dashboard.
2. Set the bucket name to `user-documents`.
3. Keep **Public bucket** disabled, then create it.

The backend uses the Supabase service-role key to upload, sign downloads, and remove stored files. Add `SUPABASE_SERVICE_ROLE_KEY` to the backend's local `backend/.env` and the Render service's environment, using the service-role/secret key from **Project Settings → API Keys** (or the legacy `service_role` key under **Project Settings → API**). This key bypasses RLS and is a server secret: it must NEVER be placed in Vercel/frontend environment variables, browser code, or committed files. The frontend continues to use only the public anon/publishable key.

## Enable phone OTP (optional)

Phone OTP UI is included, but sending real SMS requires a provider configured in the Supabase dashboard. Open **Authentication → Providers → Phone**, enable Phone, then configure the provider with its **Account SID**, **Auth Token**, and a sending phone number or **Messaging Service SID**. For Twilio, use credentials and a sender you control. These are dashboard-only secrets and must not be added to this repository. Until a provider is configured, phone sign-in reports Supabase's setup error in the UI; no SMS will arrive.

See the [Supabase Phone Login documentation](https://supabase.com/docs/guides/auth/phone-login) for current provider setup and SMS details.

## Configure deployment variables

In the Vercel project, open **Settings → Environment Variables** and set:

- `VITE_SUPABASE_URL` to the Supabase Project URL.
- `VITE_SUPABASE_ANON_KEY` to the Supabase public anon key.
- `VITE_API_BASE_URL` to the live Render backend URL.

In the Render service, open **Environment** and set:

- `SUPABASE_URL` to the same Supabase Project URL.
- `SUPABASE_ANON_KEY` to the same Supabase public anon key.
- `GEMINI_API_KEY` to the key from Google AI Studio.
- `ALLOWED_ORIGINS` to the Vercel origin, with no trailing slash.
- `SUPABASE_SERVICE_ROLE_KEY` to the Supabase service-role/secret key. This is backend-only and must NEVER be configured in the frontend.

Use dashboard values only for live credentials and service URLs. Example files contain placeholders and local-development defaults only.
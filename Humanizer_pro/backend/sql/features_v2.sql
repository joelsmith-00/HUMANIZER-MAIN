-- Run once in the Supabase SQL editor after documents.sql and profiles.sql.
-- Safe to run again: every statement is idempotent.

-- 1. History can now hold integrity reports, reformatted papers, LaTeX zips and slides.
alter table public.documents drop constraint if exists documents_doc_type_check;
alter table public.documents add constraint documents_doc_type_check
  check (doc_type in (
    'generated_paper', 'humanized_paper', 'humanized_upload',
    'integrity_report', 'reformatted_paper', 'slides', 'poster'
  ));

alter table public.documents drop constraint if exists documents_publisher_format_check;
alter table public.documents add constraint documents_publisher_format_check
  check (publisher_format is null or publisher_format in ('ieee', 'acm', 'springer'));

alter table public.documents drop constraint if exists documents_file_format_check;
alter table public.documents add constraint documents_file_format_check
  check (file_format in ('docx', 'pdf', 'zip', 'pptx'));

-- 2. Guide review links. Only the backend (service-role key) touches these tables:
--    RLS is enabled with no policies, so browsers cannot read or write them directly.
create table if not exists public.shared_reviews (
  id uuid primary key default gen_random_uuid(),
  token text not null unique,
  owner_id uuid not null references auth.users (id) on delete cascade,
  title text not null,
  paragraphs jsonb not null,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null
);
create index if not exists shared_reviews_owner_idx on public.shared_reviews (owner_id, created_at desc);
alter table public.shared_reviews enable row level security;

create table if not exists public.review_comments (
  id uuid primary key default gen_random_uuid(),
  review_id uuid not null references public.shared_reviews (id) on delete cascade,
  paragraph_index integer not null check (paragraph_index >= 0),
  author_name text not null check (char_length(author_name) between 1 and 80),
  body text not null check (char_length(body) between 1 and 2000),
  created_at timestamptz not null default now()
);
create index if not exists review_comments_review_idx on public.review_comments (review_id, created_at);
alter table public.review_comments enable row level security;

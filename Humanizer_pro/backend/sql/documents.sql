create table if not exists public.documents (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  title text not null,
  doc_type text not null check (doc_type in ('generated_paper', 'humanized_paper', 'humanized_upload')),
  publisher_format text check (
    publisher_format is null
    or (doc_type in ('generated_paper', 'humanized_paper') and publisher_format in ('ieee', 'acm', 'springer'))
  ),
  style text,
  storage_path text not null,
  file_format text not null check (file_format in ('docx', 'pdf')),
  created_at timestamptz not null default now()
);

create index if not exists documents_user_created_at_idx
  on public.documents (user_id, created_at desc);

alter table public.documents enable row level security;

grant select, insert, delete on public.documents to authenticated;

drop policy if exists "Users can read their own documents" on public.documents;
create policy "Users can read their own documents"
  on public.documents
  for select
  to authenticated
  using (user_id = (select auth.uid()));

drop policy if exists "Users can insert their own documents" on public.documents;
create policy "Users can insert their own documents"
  on public.documents
  for insert
  to authenticated
  with check (user_id = (select auth.uid()));

drop policy if exists "Users can delete their own documents" on public.documents;
create policy "Users can delete their own documents"
  on public.documents
  for delete
  to authenticated
  using (user_id = (select auth.uid()));

-- Create the private "user-documents" Storage bucket manually in the Supabase dashboard.
-- See SUPABASE_SETUP.md; bucket creation is intentionally not performed by this SQL.

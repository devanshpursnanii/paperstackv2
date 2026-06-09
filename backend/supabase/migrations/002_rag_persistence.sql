-- Phase 1: persistent RAG storage + session expiry
create extension if not exists vector;

alter table sessions
  add column if not exists expires_at timestamptz;

update sessions
set expires_at = coalesce(expires_at, created_at + interval '15 minutes');

alter table sessions
  alter column expires_at set default (now() + interval '15 minutes');

create table if not exists paper_chunks (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  session_id uuid not null references sessions(id) on delete cascade,
  paper_id uuid references papers(id) on delete cascade,
  chunk_index int not null,
  chunk_text text not null,
  source text,
  page int,
  section text,
  embedding vector(384),
  embedding_json jsonb,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default (now() + interval '15 minutes')
);

create index if not exists idx_paper_chunks_user_id on paper_chunks(user_id);
create index if not exists idx_paper_chunks_session_id on paper_chunks(session_id);
create index if not exists idx_paper_chunks_paper_id on paper_chunks(paper_id);
create index if not exists idx_paper_chunks_expires_at on paper_chunks(expires_at);

-- Optional vector index (ivfflat). Requires analyze and enough rows to be useful.
create index if not exists idx_paper_chunks_embedding_ivfflat
  on paper_chunks using ivfflat (embedding vector_cosine_ops)
  with (lists = 100);

alter table paper_chunks enable row level security;

drop policy if exists paper_chunks_select_own on paper_chunks;
drop policy if exists paper_chunks_insert_own on paper_chunks;
drop policy if exists paper_chunks_update_own on paper_chunks;
drop policy if exists paper_chunks_delete_own on paper_chunks;

create policy paper_chunks_select_own on paper_chunks
for select using (user_id = auth.uid());

create policy paper_chunks_insert_own on paper_chunks
for insert with check (user_id = auth.uid());

create policy paper_chunks_update_own on paper_chunks
for update using (user_id = auth.uid()) with check (user_id = auth.uid());

create policy paper_chunks_delete_own on paper_chunks
for delete using (user_id = auth.uid());

-- Enforce max 2 papers per session at DB level.
create or replace function enforce_max_two_papers_per_session()
returns trigger
language plpgsql
as $$
declare
  paper_count int;
begin
  select count(*) into paper_count
  from papers
  where session_id = new.session_id;

  if paper_count >= 2 then
    raise exception 'max 2 papers allowed per session';
  end if;

  return new;
end;
$$;

drop trigger if exists trg_max_two_papers_per_session on papers;
create trigger trg_max_two_papers_per_session
before insert on papers
for each row execute function enforce_max_two_papers_per_session();

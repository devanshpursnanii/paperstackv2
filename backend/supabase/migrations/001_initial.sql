-- Paperstack initial schema
-- Requires pgcrypto extension for gen_random_uuid()
create extension if not exists pgcrypto;

-- User profile extension (auth.users is managed by Supabase Auth)
create table if not exists profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  email text,
  created_at timestamptz not null default now()
);

create table if not exists rag_configs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  chunk_size int not null default 256,
  chunk_overlap int not null default 50,
  top_k int not null default 5,
  bm25_weight float not null default 0.4,
  semantic_weight float not null default 0.6,
  reranker_enabled boolean not null default false,
  created_at timestamptz not null default now()
);

create table if not exists sessions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  query text not null,
  refined_query text,
  status text not null default 'pending',
  rag_config_id uuid references rag_configs(id) on delete set null,
  created_at timestamptz not null default now()
);

create table if not exists papers (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  session_id uuid not null references sessions(id) on delete cascade,
  arxiv_id text not null,
  title text not null,
  authors jsonb not null,
  pdf_url text not null,
  published_date date,
  similarity_score float,
  created_at timestamptz not null default now()
);

create table if not exists llm_logs (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references sessions(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  model text not null,
  prompt_tokens int not null default 0,
  completion_tokens int not null default 0,
  rag_latency_ms float not null default 0,
  llm_latency_ms float not null default 0,
  rag_config_id uuid references rag_configs(id) on delete set null,
  timestamp timestamptz not null default now()
);

create table if not exists eval_questions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  paper_id uuid references papers(id) on delete cascade,
  session_id uuid not null references sessions(id) on delete cascade,
  question text not null,
  ground_truth_answer text not null,
  source_chunk_snippet text,
  created_at timestamptz not null default now()
);

create table if not exists eval_results (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  session_id uuid not null references sessions(id) on delete cascade,
  rag_config_id uuid references rag_configs(id) on delete set null,
  faithfulness float,
  answer_relevancy float,
  context_precision float,
  context_recall float,
  created_at timestamptz not null default now()
);

-- Indexes
create index if not exists idx_profiles_id on profiles(id);

create index if not exists idx_rag_configs_user_id on rag_configs(user_id);
create index if not exists idx_sessions_user_id on sessions(user_id);
create index if not exists idx_sessions_rag_config_id on sessions(rag_config_id);
create index if not exists idx_papers_user_id on papers(user_id);
create index if not exists idx_papers_session_id on papers(session_id);
create index if not exists idx_llm_logs_user_id on llm_logs(user_id);
create index if not exists idx_llm_logs_session_id on llm_logs(session_id);
create index if not exists idx_llm_logs_timestamp on llm_logs(timestamp);
create index if not exists idx_eval_questions_user_id on eval_questions(user_id);
create index if not exists idx_eval_questions_session_id on eval_questions(session_id);
create index if not exists idx_eval_questions_paper_id on eval_questions(paper_id);
create index if not exists idx_eval_results_user_id on eval_results(user_id);
create index if not exists idx_eval_results_session_id on eval_results(session_id);
create index if not exists idx_eval_results_rag_config_id on eval_results(rag_config_id);

-- RLS enablement
alter table profiles enable row level security;
alter table rag_configs enable row level security;
alter table sessions enable row level security;
alter table papers enable row level security;
alter table llm_logs enable row level security;
alter table eval_questions enable row level security;
alter table eval_results enable row level security;

-- RLS policies: enforce user_id = auth.uid() (or id=auth.uid() for profiles)
drop policy if exists profiles_select_own on profiles;
drop policy if exists profiles_insert_own on profiles;
drop policy if exists profiles_update_own on profiles;
create policy profiles_select_own on profiles for select using (id = auth.uid());
create policy profiles_insert_own on profiles for insert with check (id = auth.uid());
create policy profiles_update_own on profiles for update using (id = auth.uid()) with check (id = auth.uid());

drop policy if exists rag_configs_select_own on rag_configs;
drop policy if exists rag_configs_insert_own on rag_configs;
drop policy if exists rag_configs_update_own on rag_configs;
create policy rag_configs_select_own on rag_configs for select using (user_id = auth.uid());
create policy rag_configs_insert_own on rag_configs for insert with check (user_id = auth.uid());
create policy rag_configs_update_own on rag_configs for update using (user_id = auth.uid()) with check (user_id = auth.uid());

drop policy if exists sessions_select_own on sessions;
drop policy if exists sessions_insert_own on sessions;
drop policy if exists sessions_update_own on sessions;
create policy sessions_select_own on sessions for select using (user_id = auth.uid());
create policy sessions_insert_own on sessions for insert with check (user_id = auth.uid());
create policy sessions_update_own on sessions for update using (user_id = auth.uid()) with check (user_id = auth.uid());

drop policy if exists papers_select_own on papers;
drop policy if exists papers_insert_own on papers;
drop policy if exists papers_update_own on papers;
create policy papers_select_own on papers for select using (user_id = auth.uid());
create policy papers_insert_own on papers for insert with check (user_id = auth.uid());
create policy papers_update_own on papers for update using (user_id = auth.uid()) with check (user_id = auth.uid());

drop policy if exists llm_logs_select_own on llm_logs;
drop policy if exists llm_logs_insert_own on llm_logs;
create policy llm_logs_select_own on llm_logs for select using (user_id = auth.uid());
create policy llm_logs_insert_own on llm_logs for insert with check (user_id = auth.uid());

drop policy if exists eval_questions_select_own on eval_questions;
drop policy if exists eval_questions_insert_own on eval_questions;
drop policy if exists eval_questions_update_own on eval_questions;
create policy eval_questions_select_own on eval_questions for select using (user_id = auth.uid());
create policy eval_questions_insert_own on eval_questions for insert with check (user_id = auth.uid());
create policy eval_questions_update_own on eval_questions for update using (user_id = auth.uid()) with check (user_id = auth.uid());

drop policy if exists eval_results_select_own on eval_results;
drop policy if exists eval_results_insert_own on eval_results;
drop policy if exists eval_results_update_own on eval_results;
create policy eval_results_select_own on eval_results for select using (user_id = auth.uid());
create policy eval_results_insert_own on eval_results for insert with check (user_id = auth.uid());
create policy eval_results_update_own on eval_results for update using (user_id = auth.uid()) with check (user_id = auth.uid());

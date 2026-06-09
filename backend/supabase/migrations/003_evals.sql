-- Async per-message evals table for Paperstack

create table if not exists eval_results (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references sessions(id) on delete cascade,
  rag_config_id uuid references rag_configs(id) on delete set null,
  message_index int not null,
  intent text not null,
  query text not null,
  response text not null,
  groundedness float,
  citation_accuracy float,
  intent_fulfillment float,
  retrieval_answer_overlap float not null default 0,
  context_utilisation float not null default 0,
  created_at timestamptz not null default now()
);

-- If eval_results already exists from prior migrations, ensure required columns exist.
alter table eval_results add column if not exists message_index int;
alter table eval_results add column if not exists intent text;
alter table eval_results add column if not exists query text;
alter table eval_results add column if not exists response text;
alter table eval_results add column if not exists groundedness float;
alter table eval_results add column if not exists citation_accuracy float;
alter table eval_results add column if not exists intent_fulfillment float;
alter table eval_results add column if not exists retrieval_answer_overlap float default 0;
alter table eval_results add column if not exists context_utilisation float default 0;
alter table eval_results add column if not exists created_at timestamptz default now();

create index if not exists idx_eval_results_session_id on eval_results(session_id);
create index if not exists idx_eval_results_rag_config_id on eval_results(rag_config_id);

alter table eval_results enable row level security;

-- Join-based ownership policy: eval row is readable/writable only if its session belongs to auth.uid().
drop policy if exists eval_results_owner_select on eval_results;
drop policy if exists eval_results_owner_insert on eval_results;
drop policy if exists eval_results_owner_update on eval_results;
drop policy if exists eval_results_owner_delete on eval_results;

create policy eval_results_owner_select on eval_results
for select
using (
  exists (
    select 1
    from sessions s
    where s.id = eval_results.session_id
      and s.user_id = auth.uid()
  )
);

create policy eval_results_owner_insert on eval_results
for insert
with check (
  exists (
    select 1
    from sessions s
    where s.id = eval_results.session_id
      and s.user_id = auth.uid()
  )
);

create policy eval_results_owner_update on eval_results
for update
using (
  exists (
    select 1
    from sessions s
    where s.id = eval_results.session_id
      and s.user_id = auth.uid()
  )
)
with check (
  exists (
    select 1
    from sessions s
    where s.id = eval_results.session_id
      and s.user_id = auth.uid()
  )
);

create policy eval_results_owner_delete on eval_results
for delete
using (
  exists (
    select 1
    from sessions s
    where s.id = eval_results.session_id
      and s.user_id = auth.uid()
  )
);

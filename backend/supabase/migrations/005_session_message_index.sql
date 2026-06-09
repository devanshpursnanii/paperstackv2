-- Add per-turn indexing for chat logs so metrics and evals stay session-scoped and pairable.

alter table if exists llm_logs
  add column if not exists message_index int;

update llm_logs
set message_index = coalesce(message_index, 0)
where message_index is null;

alter table if exists llm_logs
  alter column message_index set default 0;

create index if not exists idx_llm_logs_session_message_index
  on llm_logs(session_id, message_index);


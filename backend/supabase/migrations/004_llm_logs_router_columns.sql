-- Add missing llm_logs columns required by current backend logging payload.
-- Safe to run multiple times.

alter table if exists llm_logs
  add column if not exists intent text;

alter table if exists llm_logs
  add column if not exists router_model text;

alter table if exists llm_logs
  add column if not exists router_latency_ms float;

-- Optional index for intent analytics/filtering.
create index if not exists idx_llm_logs_intent on llm_logs(intent);

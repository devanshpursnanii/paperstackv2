-- Normalize session TTLs to 15 minutes so cleanup and frontend behavior match the current product contract.

alter table if exists sessions
  add column if not exists expires_at timestamptz;

update sessions
set expires_at = coalesce(expires_at, created_at + interval '15 minutes');

alter table sessions
  alter column expires_at set default (now() + interval '15 minutes');

update paper_chunks
set expires_at = coalesce(expires_at, created_at + interval '15 minutes')
where expires_at is null
   or expires_at < created_at + interval '15 minutes';

alter table paper_chunks
  alter column expires_at set default (now() + interval '15 minutes');


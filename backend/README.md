# Paperstack Backend

This folder contains the full backend runtime: API, async jobs, AI pipelines, database layer, and migrations.

## Files in this folder

- `.env` - local environment values (developer-specific, not committed in production workflows).
- `.env.example` - canonical env template for all required keys and defaults.
- `requirements.txt` - Python dependencies for API, workers, AI, and DB clients.
- `render.yaml` - deployment scaffold (currently minimal).
- `test_evals.py` - isolated local test entrypoint for eval logic.
- `README.md` - this guide.

## Subfolders

- `app/` - executable Python application package.
- `logs/` - runtime debug artifacts (for example raw LLM responses).
- `supabase/` - SQL migrations and DB schema evolution.

## `app/` module map

- `app/main.py` - FastAPI entrypoint, auth, middleware, routes, and job enqueue endpoints.
- `app/jobs.py` - ARQ job orchestrators; delegates AI-heavy work to `app.ai.*` and persists job outputs.
- `app/worker.py` - ARQ WorkerSettings, cron cleanup, Redis wiring.
- `app/database.py` - async Supabase data-access layer used by API/jobs/AI code.
- `app/env.py` - environment-backed secrets/URLs/tracing settings.
- `app/config.py` - non-secret runtime tunables (limits, model names, retrieval knobs).
- `app/schemas.py` - shared Pydantic models and enums.
- `app/exceptions.py` - typed exception hierarchy.
- `app/ai/` - all AI concerns (LLMs, prompts, retrieval, routing, evals). See `app/ai/README.md`.

## Compatibility shims kept intentionally

To avoid breaking older imports and scripts while code is now AI-separated:

- `app/paperbrain.py` re-exports from `app.ai.paperbrain`
- `app/paperchat.py` re-exports from `app.ai.paperchat`
- `app/router.py` re-exports from `app.ai.router`
- `app/evals.py` re-exports from `app.ai.evals`
- `app/prompts.py` re-exports from `app.ai.prompts`

These can be removed later once all callers import `app.ai.*` directly.

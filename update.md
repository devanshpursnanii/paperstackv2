# Paperstack v2 - Codebase Update Report

## Executive summary
- Backend is a FastAPI + ARQ worker system that orchestrates three AI flows: search (Paperbrain), ingest + embedding (Paperchat ingest), and chat RAG (Paperchat query).
- LLM calls are centralized in `backend/app/ai/*` and are split across Groq (query refinement, intent routing, eval judging) and Gemini (chat generation, synthetic eval question generation).
- Storage is Supabase Postgres with RLS; Redis/ARQ backs background jobs; LangGraph is used for the search pipeline.
- There is schema drift between `supabase/migrations/001_initial.sql` and current runtime expectations (see Schema drift section).

## Architecture (runtime components)
- FastAPI app: request validation, auth, job enqueue, and basic health checks.
- ARQ worker: executes ingest, chat, and eval jobs against Redis.
- Supabase Postgres: persistence for sessions, papers, chunks, configs, logs, and evals.
- External services: arXiv (search + PDF download), Groq (router, refinement, eval judge), Gemini (chat + eval question generation), LangSmith (tracing).

```mermaid
flowchart LR
  client[Client] --> api[FastAPI /search /ingest /chat /job]
  api -->|enqueue| redis[(Redis/ARQ)]
  redis --> worker[ARQ Worker]
  worker --> supabase[(Supabase Postgres)]
  worker --> arxiv[arXiv API + PDFs]
  worker --> groq[Groq LLM APIs]
  worker --> gemini[Gemini LLM APIs]
  api --> supabase
  api --> langsmith[LangSmith Traces]
```

## API surface (backend)
- `POST /search` -> synchronous search; returns list of papers.
  - Uses Groq refinement + arXiv search + embedding similarity.
- `POST /ingest` -> async ingest job; returns job_id + session_id.
  - Creates session, saves RAG config, saves papers, enqueues ingest job.
- `POST /chat` -> async chat job; returns job_id.
  - Enqueues chat job for RAG and Gemini generation.
- `GET /job/{job_id}` -> async result retrieval from Redis.

Authentication
- All API routes use HTTP Bearer and verify Supabase JWT (`verify_jwt`).

## Data model (Supabase)
Schema in `supabase/migrations/001_initial.sql`:
- `profiles`: Supabase user profile mirror.
- `rag_configs`: chunking + retrieval weights.
- `sessions`: query, refined_query, status, rag_config_id.
- `papers`: per-session paper metadata.
- `llm_logs`: per-call logging for chat generation (model, tokens, latency, config).
- `eval_questions`: synthetic eval prompts per paper.
- `eval_results`: evaluation rows (schema differs from runtime, see drift).

RLS policies: all tables enforce `user_id = auth.uid()` (or `profiles.id = auth.uid()`).

### Schema drift vs runtime
Runtime expects additional fields/tables not present in 001 migration:
- `sessions.expires_at` is read/updated by `database.py` for TTL.
- `paper_chunks` table is used for chunk storage and retrieval.
- `llm_logs` is written with optional fields like `intent`, `router_model`, `router_latency_ms`.
- `eval_results` in code uses `EvalResult` fields like `groundedness`, `citation_accuracy`, `intent_fulfillment`, `retrieval_answer_overlap`, `context_utilisation` rather than the initial `faithfulness` / `answer_relevancy` / `context_precision` / `context_recall`.

Note: `database.log_llm_call()` explicitly retries inserts when optional columns are missing, which makes this drift non-fatal but observable.

## LLM usage and call counts
LLM calls are centralized in `backend/app/ai/*`.

### Search (Paperbrain, LangGraph)
- Groq call(s): query refinement (`_call_groq_with_rotation`).
- Count: 1 per graph iteration; up to 4 total if the graph retries (initial + 3 retries).
- No Gemini calls in search.

### Chat (Paperchat)
- Groq call: intent routing (`router.classify_intent`) if router keys are configured.
  - Count: 1 per chat turn when Groq router clients are available.
- Gemini call: answer generation (`_call_gemini_with_rotation`).
  - Count: 1 per chat turn.
- Eval Groq calls: per-turn eval uses 3 Groq judge calls (groundedness, citation accuracy, intent fulfillment).
  - Count: 3 per chat turn (async, fire-and-forget).
- RAGAS eval job: `run_ragas_eval_job` runs eval against first eval question.
  - Count: 3 Groq judge calls per chat turn (async), if eval questions exist.

### Ingest
- Gemini call: synthetic eval question generation (per paper).
  - Count: 1 call per paper during `generate_eval_questions_job`.

Summary table (per user action)
| Action | Groq calls | Gemini calls |
| --- | --- | --- |
| Search | 1 to 4 | 0 |
| Ingest (per paper) | 0 | 1 |
| Chat (per turn) | 1 (router) + 3 (eval) + 3 (ragas) | 1 |

Notes:
- Router Groq calls are skipped if no Groq keys are configured for routing.
- Eval and RAGAS calls are asynchronous; they do not block chat response.

## Rate limits and quotas
From `backend/app/config.py`:
- `ARXIV_RATE_LIMIT = 3` (semaphore for concurrent arXiv requests).
- `GEMINI_RPM_LIMIT = 15` (configured, not directly enforced in code).
- `MAX_CHAT_MESSAGES_PER_DAY = 3` (checked in `paperchat.query_papers`).
- `MAX_INGEST_PAPERS_PER_SESSION = 2`.
- `SESSION_TTL_MINUTES = 10` (session expiry window).

## LangGraph graph (Paperbrain)
Graph in `backend/app/ai/paperbrain.py`:
- Nodes: `refine_query` -> `fetch_and_score` -> `check_threshold`.
- Conditional edge: if fewer than 8 papers and retry_count < 3, loop back to `refine_query`.

```mermaid
flowchart TD
  A[refine_query] --> B[fetch_and_score]
  B --> C[check_threshold]
  C -->|retry| A
  C -->|done| D[END]
```

## Pipelines

### 1) Search pipeline (Paperbrain)
- Input: query string.
- Steps:
  1. Groq refinement produces a single refined query string.
  2. arXiv search across refined, original, and fallback keyword query.
  3. Embed query and each paper (title + abstract) via sentence-transformers.
  4. Compute cosine similarity, rank, and return top papers.
- Output: list of `PaperResult`.

### 2) Ingestion pipeline (Paperchat ingest)
- Input: `pdf_urls`, `rag_config`, `session_id`.
- Steps:
  1. Download each PDF and extract pages via `pypdf`.
  2. Chunk each page text (word-based, size + overlap).
  3. Embed each chunk with sentence-transformers.
  4. Insert rows into `paper_chunks`.
  5. Enqueue synthetic eval question generation.
- Output: session with persisted chunks and eval questions.

### 3) Chat RAG pipeline (Paperchat query)
- Input: `session_id`, `query`, `message_history`, `user_id`.
- Steps:
  1. Session TTL and daily chat quota checks.
  2. Fetch chunks + session papers.
  3. Intent classification via Groq router (summary/compare/explain).
  4. Hybrid retrieval: semantic cosine + lexical overlap, weighted by config.
  5. Context assembly and Gemini JSON generation (answer + citations).
  6. Normalize citations to title + page; fallback to retrieved chunks if missing.
  7. Persist `llm_logs` and enqueue async eval jobs.
- Output: `ChatResponse` JSON with answer, citations, tokens, latency, intent, and retrieval strategy.

## RAG retrieval behavior
- Retrieval uses a hybrid scoring: $score = w_s * cosine + w_l * lexical$.
- For summary/explain: top-K across all chunks.
- For compare: per-paper retrieval merged across target papers.
- Target paper IDs are resolved by matching user-referenced titles to session papers.

## Observability and logging
- LangSmith tracing wraps search and chat generation/retrieval.
- Per-turn chat logs are stored in `llm_logs` with token counts and latency.
- Raw Gemini outputs are appended to `backend/app/logs/gemini_chat_raw.txt` and `gemini_eval_raw.txt`.

## Key files of record
- AI core: `backend/app/ai/*`.
- API and orchestration: `backend/app/main.py`, `backend/app/jobs.py`, `backend/app/worker.py`.
- Data access: `backend/app/database.py`.
- Schema: `backend/supabase/migrations/001_initial.sql`.

## Open issues / risks
- Supabase migration is missing tables/columns required by runtime (`paper_chunks`, `sessions.expires_at`, newer `eval_results` fields). This will cause runtime errors unless the DB has been manually updated.
- `GEMINI_RPM_LIMIT` is configured but not enforced, so RPM compliance depends on provider-side limits.
- Router and eval calls are not logged in `llm_logs`; only Gemini chat logs are persisted.

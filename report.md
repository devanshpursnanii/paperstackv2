# Paperstack Final Technical Report

## Executive Summary

Paperstack is an AI-assisted academic literature workflow split into two user-facing phases: PaperBrain for paper discovery and ranking, and PaperChat for ingesting selected papers into a session-scoped RAG chat experience with inline citations. The system is built as a full-stack app with a Next.js frontend on Vercel, a FastAPI backend on Render, Supabase for auth and Postgres persistence, and Redis/ARQ for async jobs. The codebase now builds cleanly on the frontend and compiles on the backend, so it is functionally close to deployable.

Deployment verdict: the application code is ready enough to deploy, but the infrastructure is not yet fully turnkey because `backend/render.yaml` is empty and the platform environment variables still need to be set deliberately in Vercel and Render. In other words, code readiness is good; operational readiness still requires final platform wiring.

## System Architecture

```mermaid
flowchart LR
  U[User / Browser] --> F[Next.js Frontend on Vercel]
  F -->|Bearer JWT| B[FastAPI Backend on Render]
  B --> S[Supabase Auth + Postgres]
  B --> R[Upstash Redis]
  R --> W[ARQ Worker on Render]
  W --> S
  W --> A[arXiv API]
  W --> G[Groq / Gemini]
  B --> L[LangSmith Tracing]
  F -->|REST API| B
```

The backend is the control plane for all app state. The frontend is a stateful client shell that keeps session state in React during runtime and now also persists it per user in localStorage so refreshes do not wipe the active session view. The backend owns the durable session, chunk, paper, metrics, and eval records in Supabase.

## Tech Stack

| Layer | Current Implementation |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS v4, Supabase JS |
| Backend API | FastAPI, Pydantic v2, structlog |
| Async jobs | ARQ worker + Redis queue |
| Database | Supabase Postgres + Auth + RLS |
| Search / Discovery | arXiv API, query refinement, similarity scoring |
| RAG | Session-scoped chunking, hybrid retrieval, inline citation generation |
| LLMs | Groq for router/refinement/judging, Gemini for answer generation and synthetic QA |
| Embeddings | SentenceTransformers with `BAAI/bge-small-en-v1.5` |
| Observability | LangSmith tracing + structured logs |
| Deployment | Frontend on Vercel, backend on Render, Redis on Upstash |

Note: the original project spec mentions a few earlier target abstractions, but the live implementation is more custom and session-scoped. The report below describes the current codebase behavior.

## User Flow

1. The user signs in through Supabase Auth on the frontend.
2. The user searches for a topic in PaperBrain.
3. The backend refines the query and searches arXiv.
4. Matching papers are ranked, returned, and displayed for selection.
5. The user selects papers and triggers ingestion.
6. The backend creates a session, saves papers and chunks, and enqueues async ingestion jobs.
7. After ingestion, the user asks questions in PaperChat.
8. Each answer is generated from retrieved chunks and includes inline citations in the answer text, with a citations drawer retained in the UI.
9. The Metrics view shows session-scoped token, latency, and eval data.
10. Session state now survives browser refresh and close until the Supabase session TTL or an explicit clear/sign-out action removes it.

## Backend Architecture

The backend is organized around a few core modules:

- `backend/app/main.py` exposes the HTTP API, auth middleware, error handlers, and job polling endpoints.
- `backend/app/jobs.py` defines ARQ jobs for ingest, chat, eval generation, and cleanup.
- `backend/app/worker.py` registers ARQ functions and cron cleanup jobs.
- `backend/app/database.py` wraps all Supabase persistence operations.
- `backend/app/ai/paperbrain.py` handles query refinement and paper search.
- `backend/app/ai/paperchat.py` handles ingest, retrieval, answer generation, and post-processing.
- `backend/app/ai/router.py` classifies intent and selects retrieval strategy.
- `backend/app/ai/evals.py` generates synthetic QA and scores responses.
- `backend/app/ai/prompts.py` centralizes all prompt strings.
- `backend/app/schemas.py` defines all request, response, and internal payload models.
- `backend/app/config.py` and `backend/app/env.py` split constants from secrets.

### Request/Job lifecycle

The FastAPI layer is thin and mainly orchestrates jobs:

- search requests are synchronous
- ingest requests create a session, save initial records, and enqueue an ARQ ingest job
- chat requests enqueue an ARQ chat job
- job polling is done through `/job/{job_id}`
- metrics and eval views are session-scoped reads from Supabase

### Main API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/search` | PaperBrain search / query refinement result |
| POST | `/ingest` | Create a session and enqueue ingestion |
| POST | `/chat` | Enqueue a chat generation job |
| GET | `/job/{job_id}` | Poll ARQ job status / result |
| GET | `/metrics?session_id=...` | Fetch session LLM metric rows |
| GET | `/evals/{session_id}` | Fetch session eval rows |
| POST | `/config` | Save a RAG config |
| GET | `/config` | Get recent user configs |

All protected endpoints use Supabase JWT bearer auth.

## PaperBrain Pipeline

PaperBrain is the discovery phase. The user query is refined into a more arXiv-friendly search string, then the system queries arXiv, scores results, and returns ranked candidates.

### Core behavior

- Query refinement uses a Groq-hosted model.
- The pipeline is implemented as a LangGraph flow.
- arXiv results are normalized into `PaperResult` payloads.
- Search results carry the refined query used for traceability.
- LangSmith traces are emitted around the search graph invocation.

### Search scoring

The ranking signal is effectively a weighted hybrid score derived from lexical and semantic match terms.

```text
similarity_score = semantic_weight * semantic_similarity + bm25_weight * bm25_score
```

The live defaults are:

- `top_k = 5`
- `bm25_weight = 0.4`
- `semantic_weight = 0.6`
- `reranker_enabled = false`

The final ranking is then sorted by the computed score and truncated to `top_k`.

## PaperChat Pipeline

PaperChat is the ingest-and-chat phase. It is session-scoped and the selected papers are turned into chunks that are later retrieved for answer generation.

### Ingestion

The ingest flow does the following:

1. Create a session row in Supabase.
2. Persist the selected papers.
3. Chunk paper text into retrievable units.
4. Persist chunk rows and embeddings.
5. Enqueue follow-up jobs for eval generation.

The system uses session TTL and cleanup logic so old sessions and their chunks are evicted automatically.

### Chat generation

The chat pipeline:

1. Validates the session and ingest status.
2. Routes the intent to summary, compare, or explain.
3. Retrieves relevant chunks according to the selected strategy.
4. Calls Gemini to generate the answer.
5. Parses and normalizes citations.
6. Appends inline citations into the answer text.
7. Stores the chat metrics and schedules evals.

The UI keeps the citations drawer, but the answer itself now contains inline citation markers.

### LLM calls per chat turn

One user message can trigger the following model calls:

- 1 Groq call for intent routing, unless the keyword fast-path resolves it without the model
- 1 Gemini answer generation call
- 3 Groq judge calls during eval scoring after the response is produced

That means a typical chat turn is one generation call plus several evaluation calls, not counting retries or failures.

## Router Configuration

The router supports three intents:

- `summary`
- `compare`
- `explain`

The intent is first handled by keyword fast-path logic. If the fast-path does not resolve the request, Groq is called with a JSON classification prompt.

### Router knobs

- `GROQ_ROUTER_MODEL_SUMMARY = llama-3.1-8b-instant`
- `GROQ_ROUTER_MODEL_COMPARE = llama-3.1-8b-instant`
- `GROQ_ROUTER_MODEL_EXPLAIN = llama-3.1-8b-instant`
- `ROUTER_TIMEOUT_SECONDS = 5`
- `ROUTER_TOP_K_SUMMARY = 8`
- `ROUTER_TOP_K_COMPARE = 10`
- `ROUTER_TOP_K_EXPLAIN = 5`
- `ROUTER_PER_PAPER_K_SUMMARY = 4`
- `ROUTER_PER_PAPER_K_COMPARE = 5`
- `ROUTER_PER_PAPER_K_EXPLAIN = 0`

The router also resolves referenced paper IDs when the user asks comparative questions and feeds the downstream retriever a more constrained candidate set.

## Evaluation System

The eval stack is hybrid: synthetic QA generation plus judge-based scoring.

### Synthetic QA generation

After ingestion, the system samples chunks and uses Gemini to generate question/answer pairs that are stored per session. These are used as eval material, not as user-facing chat input.

### Eval scoring signals

The current eval record stores these fields:

- `groundedness`
- `citation_accuracy`
- `intent_fulfillment`
- `retrieval_answer_overlap`
- `context_utilisation`

The first three are judge-driven scores normalized to the 0 to 1 range. The last two are deterministic retrieval/utilization signals stored alongside the judge outputs.

### Practical formulas

The repo does not expose a single monolithic composite score. Instead, it stores the component metrics directly.

- retrieval-answer overlap is a ratio-like score comparing the answer to retrieved context or cited content
- context utilisation is a coverage-style ratio for how much of the available context was actually used
- groundedness and citation accuracy come from judge scoring
- intent fulfillment checks whether the response satisfied the requested task type

### Metrics aggregation

Backend metrics shown in the UI are read from `llm_logs` and summarized by:

- sum of `prompt_tokens`
- sum of `completion_tokens`
- session-scoped latency values for RAG and LLM time
- per-message eval rows from `eval_results`

## Database Schema

The schema is Supabase Postgres with row-level security. The main tables currently in use are:

### `profiles`

- `id uuid primary key references auth.users(id)`
- `email text`
- `created_at timestamptz`

### `rag_configs`

- `id uuid primary key`
- `user_id uuid references auth.users(id)`
- `chunk_size int`
- `chunk_overlap int`
- `top_k int`
- `bm25_weight float`
- `semantic_weight float`
- `reranker_enabled boolean`
- `created_at timestamptz`

### `sessions`

- `id uuid primary key`
- `user_id uuid references auth.users(id)`
- `query text`
- `refined_query text`
- `status text`
- `rag_config_id uuid references rag_configs(id)`
- `created_at timestamptz`
- `expires_at timestamptz`

### `papers`

- `id uuid primary key`
- `user_id uuid references auth.users(id)`
- `session_id uuid references sessions(id)`
- `arxiv_id text`
- `title text`
- `authors jsonb`
- `pdf_url text`
- `published_date date`
- `similarity_score float`
- `created_at timestamptz`

### `paper_chunks`

- `id uuid primary key`
- `user_id uuid references auth.users(id)`
- `session_id uuid references sessions(id)`
- `paper_id uuid references papers(id)`
- `chunk_index int`
- `chunk_text text`
- `source text`
- `page int`
- `section text`
- `embedding vector(384)`
- `embedding_json jsonb`
- `created_at timestamptz`
- `expires_at timestamptz`

### `llm_logs`

- `id uuid primary key`
- `session_id uuid references sessions(id)`
- `user_id uuid references auth.users(id)`
- `model text`
- `prompt_tokens int`
- `completion_tokens int`
- `rag_latency_ms float`
- `llm_latency_ms float`
- `rag_config_id uuid references rag_configs(id)`
- `timestamp timestamptz`
- `message_index int`
- `intent text`
- `router_model text`
- `router_latency_ms float`

### `eval_questions`

- `id uuid primary key`
- `user_id uuid references auth.users(id)`
- `paper_id uuid references papers(id)`
- `session_id uuid references sessions(id)`
- `question text`
- `ground_truth_answer text`
- `source_chunk_snippet text`
- `created_at timestamptz`

### `eval_results`

- `id uuid primary key`
- `user_id uuid references auth.users(id)`
- `session_id uuid references sessions(id)`
- `rag_config_id uuid references rag_configs(id)`
- `message_index int`
- `intent text`
- `query text`
- `response text`
- `groundedness float`
- `citation_accuracy float`
- `intent_fulfillment float`
- `retrieval_answer_overlap float`
- `context_utilisation float`
- `created_at timestamptz`

### Row-level security

RLS is enabled on all main tables. Access is locked to the authenticated user through `auth.uid()` or a session-to-user ownership join for the eval table. The migration set also enforces a maximum of 2 papers per session at the database level.

## Frontend Architecture

The frontend is a Next.js App Router application. The main state lives in `frontend/contexts/SessionContext.tsx`, which now handles:

- Supabase auth session state
- active session metadata
- loaded papers and paper selection
- message history and inline citations
- local query metrics
- backend metric rows
- eval rows
- refresh-safe persistence keyed by user id

The main visible app is built from three panels:

- PaperChat
- PaperBrain
- Session Activity / Metrics

The layout is intentionally constrained to a fixed viewport with internal scrolling panes instead of page-level scrolling.

### Frontend env variables

- `NEXT_PUBLIC_SUPABASE_URL`
- `NEXT_PUBLIC_SUPABASE_ANON_KEY`
- `NEXT_PUBLIC_API_BASE_URL`

The API client in `frontend/lib/api.ts` uses `NEXT_PUBLIC_API_BASE_URL` and defaults to `http://localhost:8000` locally.

## Observability

LangSmith tracing is wired into the backend for search and chat execution paths. Structured logging is handled by structlog. The system also stores per-call usage rows in Supabase, which means you can inspect both operational logs and product metrics from the database side.

## Deployment Readiness

Short answer: almost ready, but not fully one-click ready.

What is already good:

- frontend production build passes
- backend Python package compiles cleanly
- session state is now resilient to refresh
- auth, metrics, evals, and ingest all share the same session model
- session TTL and cleanup are implemented

What still needs care:

- `backend/render.yaml` is empty, so Render is not yet codified in repo
- Vercel and Render environment variables still need to be set explicitly
- Supabase migrations must be applied before first production use
- Upstash Redis must be the single queue/broker URL used by both backend web and worker

## Clean Deployment Steps

1. Apply the Supabase migrations in order, especially the session TTL, rag persistence, llm log indexing, and eval schema updates.
2. Provision Upstash Redis and copy the Redis URL into the backend Render web service and worker service.
3. Deploy the backend to Render as two processes: one web service for FastAPI and one worker service for ARQ.
4. Set backend env vars on Render: `SUPABASE_URL`, `SUPABASE_KEY`, `REDIS_URL`, `LANGSMITH_TRACING`, `LANGSMITH_ENDPOINT`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`, and Groq/Gemini API keys.
5. Deploy the frontend to Vercel and set `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, and `NEXT_PUBLIC_API_BASE_URL` to the Render backend URL.
6. Update Supabase Auth redirect/origin settings so Vercel can sign in cleanly.
7. Smoke test in this order: sign in, search papers, ingest, chat, refresh page, open metrics, sign out.
8. Watch the first production session for Redis queue health, Render worker startup, and any 404/401 patterns from metrics or eval polling.

## Final Assessment

The codebase is technically deployable now. The remaining work is platform wiring and final environment management, not core application debugging. If you want the safest rollout, deploy backend first, verify ingest/chat end-to-end against a staging Supabase project, and only then point Vercel at the production backend URL.
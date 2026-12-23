# PaperStack technical facts

This document records values directly present in the implementation and distinguishes source declarations from the current local environment. The application files are authoritative; older specs and setup reports contain stale or simulated claims.

## Runtime and dependency evidence

| Area | Declared in repository | Local evidence |
|---|---|---|
| Python | `backend/runtime.txt`: Python 3.11.11 | `.venv` is Python 3.11 |
| Backend packages | `backend/requirements.txt` uses mostly unpinned names; constraints include `pydantic>=2,<3`, `numpy<2`, `torch==2.2.2`, `transformers<4.44`, `sentence-transformers<3.0` | The current local `.venv` reported FastAPI 0.136.1, ARQ 0.28.0, Groq 1.2.0, LangChain 1.3.1, LangChain Google GenAI 4.2.2, LangGraph 1.2.0, LangSmith 0.8.5, Langfuse 4.12.0, LlamaIndex 0.14.22, pypdf 6.11.0, sentence-transformers 2.7.0, Supabase 2.30.0, redis-py 5.3.1, PyTorch 2.2.2, Transformers 4.43.4, ChromaDB 1.5.9 | 
| Frontend | `frontend/package.json`; `package-lock.json` lockfile v3 | Locked direct versions include Next.js 16.1.1, React/React DOM 19.2.0, `@supabase/supabase-js` 2.108.0, lucide-react 0.562.0, TypeScript 5.9.3, Tailwind CSS 4.3.0, ESLint 9.39.4 |

Local Python package versions describe this workstation’s `.venv`, not a reproducible production lock. Other relevant local versions include arxiv 4.0.0, HTTPX 0.28.1, NumPy 1.26.4, pydantic 2.13.4, structlog 25.5.0, and uvicorn 0.47.0. LlamaIndex component versions are `llama-index-retrievers-bm25` 0.7.1, `llama-index-embeddings-huggingface` 0.7.0, `llama-index-vector-stores-chroma` 0.5.5, and `llama-index-readers-file` 0.6.0. `requirements.txt` does not pin FastAPI, ARQ, Groq, LangChain, LangGraph, Supabase, or most other dependencies. `ragas` appears in the local environment but is not declared in `requirements.txt` and is not imported by application code. `langfuse` is declared but not used by runtime code. The Redis server version is not pinned; the user-shared local worker log reported Redis 8.6.3.

## Models, providers, keys

| Function | Provider / client | Exact model in `backend/app/config.py` | Call details |
|---|---|---|---|
| PaperBrain fallback query rewrite | Groq Chat Completions over HTTPX | `openai/gpt-oss-120b` | temperature 0.2, max_tokens 128, HTTP timeout 45 s; rotates `GROQ_API_KEYS` / `GROQ_API_KEY`; one retry after timeout and key rotation on 429 |
| Intent classification | Groq Python `AsyncGroq` | `openai/gpt-oss-20b` for summary, compare, explain | temperature 0, JSON-object response format, timeout 5 s; separate per-lane clients/keys; keyword lane first; failure returns lane default |
| Chat answer | Google Gemini through `ChatGoogleGenerativeAI` | `gemini-2.5-flash-lite` | temperature 0.2, timeout 45 s; rotates indexed `GEMINI_API_KEY_n` keys or single fallback |
| Per-turn judge calls | Groq Python `AsyncGroq` | `openai/gpt-oss-20b` | temperature 0, JSON-object response format, timeout 8 s; one judge key; three calls in parallel; failure becomes null |
| Embeddings | Local SentenceTransformer / Hugging Face model repository | `BAAI/bge-small-en-v1.5` | Loaded lazily, `encode(..., normalize_embeddings=True)`; the DB migration declares vector dimension 384, but runtime writes vectors to JSONB `embedding_json` |

Other configured model constant: `HF_LLM_MODEL="Qwen/Qwen2.5-72B-Instruct"` is unused. No model revision/commit hash is set for the embedding model or hosted LLMs.

Groq values were updated in `config.py` after the previous audit found the former model IDs had been decommissioned. They are code constants, not environment-overridable model settings. Gemini key rotation stops on non-rate-limit failure; router and judge do not rotate keys. Environment key parsing is in `backend/app/env.py`.

## Search behavior

Active API path: `main.search_papers()` → `paperbrain.run_search()` → `run_search_with_mode()` → `_fetch_arxiv_results_sync()` → `_convert_results_to_papers()`.

- `arxiv.Client(page_size=10, delay_seconds=1.0, num_retries=2)`; `arxiv.Search(max_results=10, sort_by=Relevance)`.
- Search modes build raw, `ti:"query"`, or `au:"query"` query strings.
- An arXiv semaphore is configured with `ARXIV_RATE_LIMIT=3`; direct call does not call the embedding model.
- For poor queries only, the fallback calls Groq to rewrite, then performs another arXiv search.
- `_convert_results_to_papers()` assigns `similarity_score = 1 - (index / max(result_count, 1))`. This is a rank-shaped value, not a similarity calculation. The current UI displays array rank instead.
- `build_graph()` and nodes `refine_query`, `fetch_and_score`, `check_threshold` exist but are not reached by `run_search_with_mode()`. That alternate graph embeds title+abstract and retries if fewer than eight papers, up to three retries.

## Ingestion and retrieval parameters

| Parameter | Default / behavior | Source |
|---|---|---|
| Max papers/session | 2 | `config.MAX_INGEST_PAPERS_PER_SESSION`, API validation, worker validation, migration trigger |
| Session TTL | 15 minutes from creation; chat does not extend it | `config.SESSION_TTL_MINUTES`, migration 006, `database.create_session()` |
| Chunk size | 256 words by default; clamped to minimum 64 in `_chunk_text()` | `config.CHUNK_SIZE`, `RagConfig` |
| Chunk overlap | 50 words by default; clamped below chunk size | `config.CHUNK_OVERLAP` |
| Chunk step | `chunk_size - overlap` words | `_chunk_text()` |
| Chunk boundary | Per extracted PDF page; no section detector; `section` is null | `ingest_papers()` |
| Embedding normalization | Enabled | `SentenceTransformer.encode()` calls |
| Storage | `paper_chunks.embedding_json` JSONB is populated; `embedding vector(384)` exists but is not populated by runtime | migration 002, `database.save_chunks()` |
| Retrieval top-k | 5 default; strategy overrides to 8 summary, 10 compare, 5 explain | `config.py`, `router._strategy_for()` |
| Score weights | semantic 0.6, lexical 0.4; `RagConfig` accepts values from 0 to 1 independently | `config.py`, `schemas.RagConfig` |
| Lexical score | unique lowercase whitespace token intersection / number of unique query tokens | `paperchat._lexical_score()` |
| Hybrid score | semantic weight × cosine + BM25 weight × lexical score | `paperchat._enrich_scored_rows()` |
| BM25 / RRF / cross-encoder | Not implemented in the active retrieval path | Search of `backend/app/ai/` |
| Reranker flag | `reranker_enabled=False` is accepted and persisted, but unused in retrieval | `schemas.RagConfig`, `database.save_rag_config()` |

Additional active constants in `backend/app/config.py`: `MAX_PAPERS=10`, `MAX_CHAT_MESSAGES_PER_DAY=3`, `SESSION_TTL_MINUTES=15`, `ARXIV_RATE_LIMIT=3`, `GEMINI_RPM_LIMIT=15`, `SIMILARITY_THRESHOLD=0.78`, `GROQ_LLM_MODEL="openai/gpt-oss-120b"`, and router top-k/per-paper settings of summary 8/4, compare 10/5, explain 5/0. `GEMINI_RPM_LIMIT` is not enforced. `SIMILARITY_THRESHOLD` is only used in the inactive alternate PaperBrain graph. `prefer_contiguous` is returned by the router but is not consumed by retrieval.

`ARXIV_RATE_LIMIT=3` sizes an `asyncio.Semaphore` (maximum concurrent guarded operations), not a global requests-per-second token bucket. `arxiv.Client` is separately constructed with `delay_seconds=1.0` for the active search call.

Ingested chunk columns from migrations and runtime: `id` UUID, `user_id`, `session_id`, nullable `paper_id`, `chunk_index`, `chunk_text`, `source`, `page`, `section`, `embedding` vector(384), `embedding_json`, `created_at`, and `expires_at`. Retrieval enriches chunk rows with paper title, authors, and arXiv ID from the separate `papers` table.

The UI does not enforce a two-paper selection ceiling in `BrainSidebar`; `/ingest` rejects a request containing more than two PDF URLs, and the ARQ job checks the same limit again.

The frontend sends `DEFAULT_RAG_CONFIG` on ingestion. The API stores it and sets `sessions.rag_config_id`. The active chat function later creates a new `RagConfig` from global defaults, rather than loading that stored config. The UI currently sends defaults, so this mismatch is mainly visible for custom API callers.

## Output and citations

- `ChatResponse`: `answer`, `citations`, `prompt_tokens`, `completion_tokens`, `rag_latency_ms`, `llm_latency_ms`, optional `intent`, optional `retrieval_strategy` (`backend/app/schemas.py`).
- `Citation`: only `title` and optional `page`; no author, section, or snippet fields.
- The LLM is asked for JSON, parsed by `_extract_json_object()`, citation titles are mapped/filtered to loaded papers, and invalid/empty citations fall back to selected retrieved chunks.
- `_strip_model_citation_text()` removes model-written Sources and bracketed page/year references; `_inject_inline_citations()` appends the backend-normalized `Sources:` line.
- Frontend formatter supports Markdown headings (one or two `#` levels), ordered/unordered lists, bold, inline code, and a styled Sources block. It preserves `$...$`, `$$...$$`, `\(...\)`, `\[...\]` as text; it does not typeset LaTeX.
- Raw Gemini output is appended to `backend/app/logs/gemini_chat_raw.txt`; this file can contain response content and has no rotation in the inspected code.

## Conversation and limits

- `ChatRequest`: `session_id`, nonempty `query`, `message_history` array of dicts.
- Browser history is passed as `{role, content}` and interpolated into the Gemini user prompt. The server has no conversation/messages transcript table; each successful eval row does persist the current turn’s query and response.
- Retrieval embeds only the current query; conversation history is used at generation, not for query reformulation or retrieval.
- Daily cap: 3 chat log rows per user in the last 24 hours, based on `llm_logs`; no atomic reservation is made before concurrent requests.
- Frontend localStorage state key: `paperstack_app_state:{user_id}`; version 1, 15-minute expiry based on `last_activity`; includes papers, messages, selected IDs, local metrics, backend metrics, and eval rows.

## Metrics: exact fields and formulas

| Metric | Calculation / origin | Persistence |
|---|---|---|
| `prompt_tokens` | Gemini `usage_metadata` (`input_tokens` / `prompt_token_count`) or parsed response value | `llm_logs.prompt_tokens`; returned in ChatResponse |
| `completion_tokens` | Gemini usage (`output_tokens` / `candidates_token_count`) or parsed response value | `llm_logs.completion_tokens`; returned in ChatResponse |
| `rag_latency_ms` | Wall clock around `retrieve_with_strategy()` only | `llm_logs.rag_latency_ms`; returned in ChatResponse |
| `llm_latency_ms` | Wall clock around `_call_gemini_with_rotation()` including client construction, provider invocation, raw-output append, JSON extraction, and response validation | `llm_logs.llm_latency_ms`; returned in ChatResponse |
| `groundedness` | Groq judge compares factual response claims with serialized retrieved chunk text; anchored 0, .25, .5, .75, 1; returned score is clamped and snapped to nearest anchor | `eval_results.groundedness` |
| `citation_accuracy` | Groq judge compares response citations, extracted cited chunk IDs, and retrieved chunk IDs; same anchors/clamping | `eval_results.citation_accuracy` |
| `intent_fulfillment` | Groq judge scores fit to `summary`/`compare`/`explain` request; same anchors/clamping | `eval_results.intent_fulfillment` |
| `retrieval_answer_overlap` | Unique non-stopword lowercase alphanumeric tokens in answer (before `Sources:`) intersected with tokens in retrieved chunk text, divided by unique answer tokens | `eval_results.retrieval_answer_overlap` |
| `context_utilisation` | Unique cited retrieved chunk IDs / retrieved chunk count; zero if none | `eval_results.context_utilisation` |

Judge scores are model estimates, not deterministic truth or calibrated human labels. The deterministic overlap is lexical, so paraphrases and synonyms can score low despite semantic support. The LLM-log token/latency metrics apply to chat generation only; `/search`, routing, embeddings, ingestion, eval latency, and queue wait are not persisted in `llm_logs`.

The Metrics UI gets at most 20 newest LLM rows from `/metrics?session_id=...` and eval rows from `/evals/{session_id}`. The three judge values and two deterministic values are stored as one `eval_results` row per message, keyed by session and message index. `get_metrics()` joins eval rows in memory by `message_index`; `get_eval_results()` returns evaluation rows directly. Existing saved rows are not recomputed when formulas change.

## API routes and schemas

All endpoints except `/health` use `HTTPBearer` and `database.verify_jwt()`.

| Route | Input → output | Behavior |
|---|---|---|
| `GET /health` | none → status/timestamp | Public health response |
| `POST /search` | `QueryRequest(query, search_mode)` → list[`PaperResult`] | Synchronous arXiv path |
| `POST /ingest` | `IngestRequest(pdf_urls, rag_config, query, papers)` → `job_id`, `status`, `session_id` | Creates session/config/paper rows, queues ingestion |
| `POST /chat` | `ChatRequest` → `job_id`, `status` | Queues chat |
| `GET /job/{job_id}` | optional `session_id` → status/result | Reads `chat_result:{job_id}` in Redis; otherwise may read session status |
| `GET /metrics?session_id=` | session → list of LLM log rows with optional attached eval | Owner checked |
| `GET /evals/{session_id}` | session → eval rows | Owner checked |
| `POST /config` | `RagConfig` → config ID | Saves user config |
| `GET /config` | none → latest five user configs | User scoped |

There is no standalone `POST /sessions` route; ingestion creates sessions. Core schemas: `QueryRequest`, `PaperResult`, `RagConfig`, `ChatRequest`, `ChatResponse`, `Citation`, `JobStatus`, `LLMLog`, `RetrievalStrategy`, and `EvalResult` in `backend/app/schemas.py`.

Schema fields: `PaperResult(arxiv_id, title, authors, pdf_url, published_date, similarity_score, refined_query_used)`; `RagConfig(chunk_size, chunk_overlap, top_k, bm25_weight, semantic_weight, reranker_enabled)`; `ChatRequest(session_id, query, message_history)`; `ChatResponse(answer, citations, prompt_tokens, completion_tokens, rag_latency_ms, llm_latency_ms, intent, retrieval_strategy)`; `Citation(title, page)`. `IngestRequest(pdf_urls, rag_config, query, papers)` is defined locally in `main.py`. `SessionCreate` and `JobStatus` are declared schemas but are not used as endpoint request/response models.

The database is evolved by `001_initial.sql` through `006_session_ttl_15_minutes.sql`. Migration 002 adds session expiry and `paper_chunks` (including both `embedding vector(384)` and `embedding_json`). Migration 003 adds the per-message judge and retrieval fields to `eval_results`; because 001 may have already created that table, legacy columns such as `faithfulness`, `answer_relevancy`, `context_precision`, and `context_recall` can coexist. Migrations 004–005 add router log fields and message index; 006 normalizes session/chunk TTL defaults to 15 minutes.

## Jobs, retries, and observability

- Worker functions: `ingest_papers_job`, `chat_job`, `cleanup_expired_sessions_job`, `run_eval_job` (`backend/app/jobs.py`).
- Worker settings: `max_jobs=2`, `job_timeout=300`, Redis DSN from `REDIS_URL`; cron cleanup at every 5-minute mark (`backend/app/worker.py`). The local ARQ 0.28.0 `Worker` default is `max_tries=5`, `retry_jobs=True`; these aren’t explicitly set in `WorkerSettings`, and dependency version is unpinned.
- Frontend polling: 2 s interval; 180 attempts for ingest/chat (up to 6 minutes). Chat/ingest result Redis keys use `SETEX 600`. There is no poll-progress event stream.
- Frontend API fetch timeout defaults to 120 s; each job-status fetch uses 30 s (`frontend/lib/api.ts`).
- Ingest/chat job handlers write a failed result and re-raise exceptions; ARQ may retry the job. Result handling in `/job` wraps a found payload with outer status `ready` even if its inner payload says `failed`.
- PaperBrain Groq refinement: 429 rotates to next key; timeout waits 10 s and retries the same key once. Gemini: rotates only for rate-limit-like errors. Router returns fallback on exceptions; judge returns `None`.
- LangSmith: `LANGSMITH_TRACING` defaults to `false`; endpoint defaults to `https://api.smith.langchain.com`; `LANGCHAIN_PROJECT` defaults to `paperstack`. The API startup copies settings from `app.env`; `langsmith.trace` contexts wrap direct/rewrite search and retrieval/generation. No explicit `traceable` wrapper around worker jobs.
- Langfuse: dependency and env variables exist; no runtime import/client/capture call found.
- structlog configures JSON logs and HTTP middleware records request duration/status in process logs. No centralized latency store or SLO exporter.

Environment defaults: backend `REDIS_URL=redis://localhost:6379`; CORS origins default to `http://localhost:3000,http://localhost:5173`; Langfuse host defaults to `https://cloud.langfuse.com`. Frontend API base defaults to `http://localhost:8000`; browser auth requires `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY`. Backend Supabase URL/key are required at module import. Secrets themselves are not documented here.

## Storage and security facts

- Supabase client is constructed at module import from `SUPABASE_URL` and `SUPABASE_KEY`; missing values raise `RuntimeError`. Backend env template says to use service role key on backend. JWT user identity comes from `supabase.auth.get_user(token)`.
- Tables from migrations: `profiles`, `rag_configs`, `sessions`, `papers`, `llm_logs`, `eval_questions`, `eval_results`, `paper_chunks`; RLS is enabled and policies are defined. Runtime generally uses a backend Supabase client and explicit owner checks on chat, metrics, eval reads.
- `/job/{job_id}` reads a Redis result and returns it before an owner check; the handler receives an authenticated user but does not bind that Redis key to a user/session. Job IDs are random ARQ IDs, but authorization is not enforced on that result path.
- Request middleware currently labels all requests as `dev-user`, even when a bearer token exists; it does not decode the user ID for logs.
- `ALLOWED_ORIGINS` defaults to localhost ports 3000 and 5173. `backend/render.yaml` is empty. `run.sh` is macOS-oriented (Terminal via AppleScript), and starts API, frontend, Redis, and ARQ in separate Terminal sessions.

## Performance evidence and benchmark caveats

The user-shared local ARQ output showed one `ingest_papers_job` at 26.02 s for a single PDF and one `chat_job` at 7.54 s for one summary query. These are single-run local worker timings and include no distribution or controlled baseline.

`backend/benchmarks/results/METRICS_REPORT.md` claims 138.1 ms versus 193.1 ms retrieval means, 3.08 s P50, 4.84 s P95, and other improvements. The benchmark scripts call `random.uniform()` / `random.randint()` in simulation functions; they do not call PaperStack retrieval, Gemini, or Groq for these measurements. The result JSON files referenced by the report are not present. Treat all generated benchmark numbers and their resume statements as simulated/unverified, not measured performance.

## Important implementation gaps versus older project documents

- `PAPERSTACK_SPEC.md`, `spec2.md`, `update.md`, `FINAL_SUMMARY.md`, and benchmark writeups describe intended or earlier architecture. Some claim LangGraph search is active, BM25/RRF/reranking, RAGAS, generated eval questions, LangFuse tracking, or measured benchmarks. Those claims do not match current active functions.
- BM25/LlamaIndex/Chroma packages are dependencies, but active ingestion and retrieval use custom word chunking, SentenceTransformer embeddings, Supabase JSONB storage, cosine, and lexical overlap.
- `eval_questions` exists in SQL but no app function writes or reads it. `random_chunks_for_paper/session` helpers are not called by registered jobs. There is no RAGAS evaluation job.
- The alternate PaperBrain LangGraph flow exists in code but current `/search` bypasses it.
- `GEMINI_RPM_LIMIT=15`, `ARXIV_RATE_LIMIT=3`, `MAX_PAPERS=10`, and several prompt constants exist; not all represent an enforced runtime rate limiter. There is no Redis token bucket in active code.

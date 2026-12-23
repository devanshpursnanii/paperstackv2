# PaperStack architecture

PaperStack is a small, session-scoped research-paper assistant. A signed-in user searches arXiv, selects papers, ingests their PDFs, and asks questions in PaperChat. The backend rejects ingestion requests with more than two PDF URLs (the current UI itself does not cap selection). The browser holds the chat history; the backend holds session data, extracted chunks, model-call metrics, and asynchronous evaluation rows.

The diagram is in [architecture.mmd](architecture.mmd). Exact values, package-version evidence, metric definitions, and known mismatches are collected in [technical-facts.md](technical-facts.md).

## Lifecycle

### 1. Search and ingestion

The browser calls `POST /search` directly. The active endpoint calls `app.ai.paperbrain.run_search_with_mode`: it builds an arXiv query (`ti:` or `au:` for the optional modes), requests up to 10 results, and maps arXiv metadata to `PaperResult`. The result score in this path is an order-derived placeholder, not a semantic similarity score. A separate LangGraph query-refinement and embedding-scoring implementation exists in `paperbrain.py`, but `run_search()` delegates to the direct-search path, so that graph is not the API path.

When the user loads selected papers, the browser calls `POST /ingest`. FastAPI creates a 15-minute session, stores its RAG config and paper metadata in Supabase, then enqueues `ingest_papers_job`. The ARQ worker downloads each PDF with HTTPX, parses pages with pypdf, extracts text, and stops before pages classified by a heuristic as references. It chunks each page by words (default 256 words, 50-word overlap; minimum size 64), embeds the chunks with a locally loaded SentenceTransformer model, and inserts rows in `paper_chunks`. Stored metadata includes user/session/paper IDs, chunk index/text, PDF URL, 1-based page number, `section=None`, and JSON-encoded normalized embedding. See `ingest_papers()` and `_load_pdf_pages()` in `backend/app/ai/paperchat.py`.

### 2. Chat request and retrieval

The browser sends `POST /chat` with session ID, current question, and the prior browser-held message history. FastAPI enqueues `chat_job`; the browser polls `GET /job/{job_id}`. The worker checks session ownership and expiry, then `query_papers()` checks the daily chat quota and loads chunks and paper metadata.

Intent routing uses keyword fast paths for summary and compare, then a Groq JSON classification request when a lane key is configured. It selects `summary`, `compare`, or `explain` retrieval parameters and tries to map referenced titles to arXiv IDs. Routing errors fall back to the keyword lane.

Retrieval embeds the current question, computes cosine similarity against stored embeddings, computes a lexical token-overlap score, then combines them as `semantic_weight × cosine + bm25_weight × lexical_score`. Explain and summary select globally ranked chunks, first preferring one chunk per paper; compare takes per-paper ranked lists and interleaves them. It assembles up to the strategy’s `top_k` chunks with ID, score, source URL, page, section, and text.

The implemented lexical term is a simple whitespace-token set overlap, not the BM25 retriever installed as a dependency. There is no reciprocal-rank fusion (RRF) or cross-encoder stage in the active retrieval function. The `reranker_enabled` setting is stored but not used there. More exact values and formulas are in [technical-facts.md](technical-facts.md).

### 3. Generation and citations

`_call_gemini_with_rotation()` sends the context, question, history, and system prompt to `gemini-2.5-flash-lite` through LangChain’s `ChatGoogleGenerativeAI` integration. It asks for JSON containing an answer and citations. The response parser strips a code fence if present, attempts full JSON parsing, then attempts to extract a JSON object. Pydantic validates the answer as `ChatResponse`.

Citation titles are resolved against session paper URLs/titles, normalized, and filtered to allowed session titles. If no usable citation remains, the backend creates citations from retrieved rows. It then removes model-written inline/source citations from the answer and appends a `Sources:` line from the normalized citations. The response includes token counts, retrieval and LLM timings, intent, and retrieval strategy. Citation schema is intentionally narrow: title and page only.

The browser stores the response and renders it with `FormattedAnswer`, a small safe Markdown renderer for headings, lists, bold/code, and sources. LaTeX delimiters are preserved as literal text; this code does not load KaTeX or render math. Plain long summary answers receive a simple summary/key-points layout in the UI.

### 4. Conversation and session lifetime

Message history is held in React `SessionContext` and user-keyed localStorage. It is sent on each chat turn and interpolated into the Gemini prompt, but is not stored as a backend conversation/messages transcript. Each completed turn’s query and response are also stored in `eval_results` when the eval job succeeds. Retrieval embeds only the current question, not a rewritten query that incorporates prior turns. Follow-ups that depend on pronouns or earlier context can therefore have weaker retrieval even though the history is visible to generation.

The session expiry is set at creation to 15 minutes. Chat checks the existing expiry but does not extend it. A worker cron deletes expired sessions every five minutes; cascading foreign keys remove dependent data. The frontend independently clears its local session state after its 15-minute inactivity window. The backend caps ingestion at two papers per session and chat at three logged calls per user in the preceding 24 hours.

### 5. Metrics and evaluation

After a successful chat response, the worker writes one `llm_logs` row and tries to enqueue `run_eval_job`; enqueue failures are swallowed so they do not fail chat. The eval worker runs three parallel Groq model-as-judge calls for groundedness, citation accuracy, and intent fulfillment. Judge failures are nullable and fail open. It also calculates answer/context lexical overlap and the fraction of retrieved chunks cited. Eval rows are saved to `eval_results` and later fetched by the Metrics page.

The UI reads token and latency rows from `llm_logs` through `/metrics`, and eval rows through `/evals/{session_id}`. There is no aggregate/composite score and no RAGAS execution path. The repository has `eval_questions` schema and random-chunk helpers, but no active synthetic-question generation or RAGAS job. See the metric formulas and caveats in [technical-facts.md](technical-facts.md).

## Backend and frontend boundaries

FastAPI routes, request validation, auth verification, and Redis enqueueing live in `backend/app/main.py`. `jobs.py` contains ARQ job functions; `worker.py` registers them and the cleanup cron. `database.py` wraps synchronous Supabase client calls in `asyncio.to_thread`. `app/ai/` contains the active search, chat, router, prompt, and eval logic; top-level `paperbrain.py`, `paperchat.py`, `router.py`, `evals.py`, and `prompts.py` are compatibility re-exports.

The Next.js App Router UI is assembled by `frontend/app/page.tsx` from `Header`, `ChatMain`, `BrainSidebar`, and `MetricsSidebar`. `SessionContext` owns auth and app state; `lib/api.ts` adds the bearer token and calls FastAPI. `lib/supabase.ts` uses the public anon key for browser auth. The `/metrics` and `/about` pages are separate routes.

## Infrastructure, observability, and reliability

Redis is both the ARQ broker and a short-lived result store. Worker settings set `max_jobs=2` and `job_timeout=300`; the installed local ARQ 0.28.0 defaults to five tries and retries exceptions, but `requirements.txt` does not pin ARQ, so that default is not locked for deployment. The browser polls every two seconds (up to 180 attempts for ingest/chat). Result payloads are stored under `chat_result:{job_id}` for 600 seconds. Cleanup runs at minutes 0, 5, 10, …, 55.

LangSmith trace contexts are used around direct search, fallback search, retrieval, and generation. The API startup copies LangSmith environment settings. LangFuse is present in dependency and environment setup, but there is no LangFuse client or instrumentation in runtime code. `structlog` configures JSON request logs in the API; request latency is logged but not aggregated as a stored metric.

## Performance and limitations

The only source-controlled benchmark reports in `backend/benchmarks/results/` contain values such as 3.08 s P50 and 4.84 s P95, but the benchmark scripts generate random simulated timings and synthetic quality values. The report’s JSON files are absent. These are not measured PaperStack application timings and should not be presented as such. In a user-shared local worker log, one PDF ingestion took 26.02 s and one chat job took 7.54 s; those are single observations, not a benchmark.

Other limitations for a demo: local CPU/memory is needed for the embedding model; image-only/scanned PDFs have no OCR fallback; reference-page detection is heuristic; there is no full server-side conversation transcript (only a query/response pair per successfully saved eval); RAG settings passed during ingestion are persisted, but `query_papers()` constructs retrieval settings from global defaults rather than loading the saved per-session config; poll responses can report outer `ready` even when an inner job result says `failed`; and `/job/{job_id}` returns a Redis result before checking session ownership. `backend/render.yaml` is empty, so this repository does not define a Render service/worker deployment.

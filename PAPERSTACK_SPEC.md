# PAPERSTACK — Complete Project Specification
# This is the single source of truth.

---

## Project overview

Paperstack is an AI-powered academic literature survey assistant with two phases:
- **PaperBrain**: user enters a topic → LLM refines the query → arXiv API fetches papers → papers are scored by similarity → user sees ranked results and selects papers to study
- **PaperChat**: selected papers are ingested into a hybrid RAG pipeline → user chats with the papers → responses include precise citations with page, section, and author

---

## Tech stack — no deviations

| Layer | Technology |
|---|---|
| Backend framework | FastAPI (Python 3.11) |
| Agentic loop | LangGraph |
| LLM orchestration | LangChain |
| RAG framework | LlamaIndex |
| PaperBrain LLM | openai/gpt-oss-120b via GroqCloud Inference API |
| PaperChat LLM | gemini-2.5-flash-lite via LangChain ChatGoogleGenerativeAI |
| Embedding model | BAAI/bge-small-en-v1.5 via HuggingFace (local SentenceTransformer) |
| Vector store | ChromaDB in-memory, per session, never persisted to disk |
| BM25 | BM25Retriever from llama-index-retrievers-bm25 |
| Chunking | SentenceWindowNodeParser (LlamaIndex), window_size=3 |
| Database | Supabase (Postgres + Auth) |
| Job queue | ARQ (async Redis queue) |
| Cache / queue broker | Redis (Render free add-on) |
| Observability | LangSmith (tracing) + structlog (JSON logs) |
| Evals | RAGAS library + LangSmith evaluators |
| Math rendering | KaTeX (frontend CDN) |
| Frontend | React + Antigravity + Stitch component library (done in the end)|
| Frontend host | Vercel |
| Backend host | Render (web service + worker service) |

---

## Global file structure

```
paperstack/
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI app, all routes, middleware
│   │   ├── worker.py        # ARQ WorkerSettings
│   │   ├── jobs.py          # ARQ job functions
│   │   ├── config.py        # ALL global constants — single source of truth
│   │   ├── prompts.py       # ALL prompt strings — no prompt string anywhere else
│   │   ├── schemas.py       # ALL Pydantic v2 models
│   │   ├── exceptions.py    # Typed exception classes
│   │   ├── paperbrain.py    # PaperBrain search pipeline
│   │   ├── paperchat.py     # PaperChat RAG pipeline
│   │   ├── database.py      # Supabase client + all query helpers
│   │   └── evals.py         # RAGAS evaluation + synthetic QA generation
│   ├── supabase/
│   │   └── migrations/
│   │       └── 001_initial.sql
│   ├── .env                 # never committed
│   ├── .env.example         # always committed — shows all required keys
│   ├── requirements.txt
│   └── render.yaml
├── frontend/                # React app
└── RESEARCH.md
```

---

## config.py — all constants

```python
import os
from dotenv import load_dotenv
load_dotenv()

# Model selection
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
HF_LLM_MODEL = os.getenv("HF_LLM_MODEL", "Qwen/Qwen2.5-72B-Instruct")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash-lite")

# RAG defaults (all overridable per session via RagConfig)
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 256))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 50))
TOP_K = int(os.getenv("TOP_K", 5))
SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", 0.78))
BM25_WEIGHT = float(os.getenv("BM25_WEIGHT", 0.4))
SEMANTIC_WEIGHT = float(os.getenv("SEMANTIC_WEIGHT", 0.6))
SENTENCE_WINDOW_SIZE = int(os.getenv("SENTENCE_WINDOW_SIZE", 3))

# Limits
MAX_PAPERS = int(os.getenv("MAX_PAPERS", 10))
MAX_CHAT_MESSAGES_PER_DAY = int(os.getenv("MAX_CHAT_MESSAGES_PER_DAY", 3))
MAX_INGESTION_RETRIES = int(os.getenv("MAX_INGESTION_RETRIES", 3))
MAX_SEARCH_RETRIES = int(os.getenv("MAX_SEARCH_RETRIES", 3))
MIN_PAPERS_THRESHOLD = int(os.getenv("MIN_PAPERS_THRESHOLD", 5))

# Rate limits
ARXIV_RATE_LIMIT = int(os.getenv("ARXIV_RATE_LIMIT", 3))   # requests per second
GEMINI_RPM_LIMIT = int(os.getenv("GEMINI_RPM_LIMIT", 15))  # requests per minute
HF_DAILY_LIMIT = int(os.getenv("HF_DAILY_LIMIT", 1000))    # requests per day per key

# API keys (support multiple for rotation)
GEMINI_API_KEYS = [v for k, v in os.environ.items() if k.startswith("GEMINI_API_KEY_") and v]
HF_API_KEYS = [v for k, v in os.environ.items() if k.startswith("HF_API_KEY_") and v]

# Infrastructure
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
LANGCHAIN_API_KEY = os.getenv("LANGCHAIN_API_KEY")
LANGCHAIN_PROJECT = os.getenv("LANGCHAIN_PROJECT", "paperstack")

# Job settings
ARQ_JOB_TIMEOUT = int(os.getenv("ARQ_JOB_TIMEOUT", 300))
CHAT_RESULT_TTL = int(os.getenv("CHAT_RESULT_TTL", 600))   # seconds Redis TTL
WORKER_MAX_JOBS = int(os.getenv("WORKER_MAX_JOBS", 2))

# Environment
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:5173").split(",")
```

---

## prompts.py — all prompts

### QUERY_REFINEMENT_PROMPT
Used in PaperBrain to refine the raw user query into an arXiv-optimised academic search query.
Format slots: `{user_query}`, `{feedback}` (empty string on first call, previous attempt feedback on retries)

### SIMILARITY_EVAL_PROMPT
Not used for LLM calls — similarity is computed via cosine distance. This prompt is reserved for future use.

### PAPERCHAT_SYSTEM_PROMPT
Used in PaperChat as the LLM system message.
Must instruct the model to:
- Respond ONLY in valid JSON matching the ChatResponse schema
- Preserve all LaTeX delimiters verbatim ($...$ and $$...$$) — never paraphrase equations
- Ground every claim in retrieved chunks
- Not invent citations
Format slots: `{paper_titles_and_authors}` (comma-separated list of paper metadata for the session)

### CITATION_FORMAT_INSTRUCTIONS
Appended to PAPERCHAT_SYSTEM_PROMPT.
Instructs the model to populate the citations array with objects containing:
title, authors (list), page (int or null), section (string or null), chunk_text_snippet (≤50 words verbatim from chunk)

### SYNTHETIC_QA_GENERATION_PROMPT
Used in eval question generation job.
Format slots: `{chunk_texts}` (3 randomly sampled chunks joined with ---), `{paper_title}`
Must instruct the model to respond ONLY in JSON: list of 5 objects each with `question` and `ground_truth_answer`.

---

## schemas.py — all Pydantic v2 models

```
Citation:         title, authors: list[str], page: int|None, section: str|None, chunk_text_snippet: str
PaperResult:      arxiv_id, title, authors: list[str], pdf_url, published_date, similarity_score: float, refined_query_used: str
QueryRequest:     query: str
SessionCreate:    pdf_urls: list[str], rag_config: RagConfig
RagConfig:        chunk_size: int=256, chunk_overlap: int=50, top_k: int=5,
                  bm25_weight: float=0.4, semantic_weight: float=0.6, reranker_enabled: bool=False
ChatRequest:      session_id: str, query: str, message_history: list[dict]
ChatResponse:     answer: str, citations: list[Citation], prompt_tokens: int, completion_tokens: int,
                  rag_latency_ms: float, llm_latency_ms: float
JobStatus:        job_id: str, status: Literal["processing","ready","failed","expired"], result: dict|None
LLMLog:           session_id, user_id, model, prompt_tokens: int, completion_tokens: int,
                  rag_latency_ms: float, llm_latency_ms: float, rag_config_id: str|None
EvalResult:       session_id, rag_config_id: str|None, faithfulness: float,
                  answer_relevancy: float, context_precision: float, context_recall: float
```

---

## exceptions.py — typed exceptions

```
ArxivError(message: str, retry_after: int = 5)
LLMError(message: str, retry_after: int = 10)
EmbeddingError(message: str)
RateLimitError(message: str, retry_after: int = 60)
JobError(message: str)
```
All inherit from a base `PaperstackError`. FastAPI global handler catches `PaperstackError` and returns `{error_code, message, retry_after}`.

---

## Rate limits — locked in

| API | Limit | Implementation |
|---|---|---|
| arXiv search API | 3 req/sec | asyncio.Semaphore(3) + 1s sleep between calls |
| arXiv PDF CDN | 3 req/sec (conservative) | same semaphore |
| HF Inference API | 1000 req/day per key | Redis counter hf:{key_hash}:daily, rotate on 429 or >900 |
| Gemini Flash-Lite | 1500 req/day, 15 req/min | Redis token bucket per minute + daily counter per key |
| Supabase | No hard limit at this scale | no throttling needed |
| RAGAS evals | consumes Gemini quota | run once per completed session (3 messages), not real-time |

---

## Database schema — Supabase Postgres

### sessions
```sql
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
user_id uuid REFERENCES auth.users(id),
query text NOT NULL,
refined_query text,
status text DEFAULT 'pending',  -- pending | processing | ready | failed | expired
created_at timestamptz DEFAULT now()
```

### papers
```sql
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
session_id uuid REFERENCES sessions(id),
arxiv_id text NOT NULL,
title text NOT NULL,
authors jsonb NOT NULL,       -- ["Author One", "Author Two"]
pdf_url text NOT NULL,
published_date date,
similarity_score float,
created_at timestamptz DEFAULT now()
```

### llm_logs
```sql
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
session_id uuid REFERENCES sessions(id),
user_id uuid REFERENCES auth.users(id),
model text NOT NULL,
prompt_tokens int,
completion_tokens int,
rag_latency_ms float,
llm_latency_ms float,
rag_config_id uuid REFERENCES rag_configs(id),
timestamp timestamptz DEFAULT now()
```

### rag_configs
```sql
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
user_id uuid REFERENCES auth.users(id),
chunk_size int DEFAULT 256,
chunk_overlap int DEFAULT 50,
top_k int DEFAULT 5,
bm25_weight float DEFAULT 0.4,
semantic_weight float DEFAULT 0.6,
reranker_enabled boolean DEFAULT false,
created_at timestamptz DEFAULT now()
```

### eval_questions
```sql
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
paper_id uuid REFERENCES papers(id),
session_id uuid REFERENCES sessions(id),
question text NOT NULL,
ground_truth_answer text NOT NULL,
source_chunk_snippet text,
created_at timestamptz DEFAULT now()
```

### eval_results
```sql
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
session_id uuid REFERENCES sessions(id),
rag_config_id uuid REFERENCES rag_configs(id),
faithfulness float,
answer_relevancy float,
context_precision float,
context_recall float,
created_at timestamptz DEFAULT now()
```

Row-level security on ALL tables: `user_id = auth.uid()`.
Indexes on: `sessions(user_id)`, `papers(session_id)`, `llm_logs(user_id, timestamp)`, `llm_logs(session_id)`.

---

## paperbrain.py — PaperBrain search pipeline

### What it does
Accepts a raw user query. Uses a LangGraph graph to refine the query, fetch arXiv papers, score them by cosine similarity against the refined query, and retry if fewer than MIN_PAPERS_THRESHOLD papers exceed SIMILARITY_THRESHOLD.

### LangGraph nodes
1. **refine_query**: calls Qwen2.5-72B via HF Inference API with QUERY_REFINEMENT_PROMPT. Implements HF key rotation and 45-second timeout with one cold-start retry.
2. **fetch_and_score**: uses `arxiv` Python library under `asyncio.Semaphore(ARXIV_RATE_LIMIT)` with 1-second delay between requests. Fetches top 20 results. Embeds each title+abstract with BGE-small SentenceTransformer. Computes cosine similarity against embedded refined query. Returns list of PaperResult sorted descending by score.
3. **check_threshold**: filters results >= SIMILARITY_THRESHOLD. If count < MIN_PAPERS_THRESHOLD and retry_count < MAX_SEARCH_RETRIES, appends feedback to state and returns to refine_query. Otherwise returns final list capped at MAX_PAPERS.

### LangGraph state
```python
class BrainState(TypedDict):
    original_query: str
    refined_query: str
    feedback: str
    retry_count: int
    results: list[PaperResult]
```

### Key behaviours
- Similarity computed with cosine distance, NOT an LLM call (saves quota)
- All LLM calls wrapped in LangSmith trace
- HF key rotation: module-level list of keys, Redis counter per key hash, rotate on 429 or when >900/day used
- Exponential backoff (1s, 2s, 4s) on ArxivError
- Entry point: `async def run_search(query: str) -> list[PaperResult]`

---

## paperchat.py — PaperChat RAG pipeline

### Module-level state
```python
# Both dicts keyed by session_id (UUID string)
_chroma_collections: dict[str, chromadb.Collection] = {}
_bm25_retrievers: dict[str, BM25Retriever] = {}
_rag_configs: dict[str, RagConfig] = {}
_in_memory_logs: list[dict] = []  # last 50 LLM call records for /metrics
```

### ingest_papers(pdf_urls, rag_config) -> str
1. Generate UUID session_id
2. For each URL: fetch PDF bytes in-memory using httpx (not to disk). Parse with LlamaIndex SimpleDirectoryReader from bytes or use ArxivReader if URL is arxiv format.
3. Apply SentenceWindowNodeParser(window_size=SENTENCE_WINDOW_SIZE)
4. Embed all nodes with HuggingFaceEmbedding(EMBEDDING_MODEL)
5. Create ChromaDB in-memory client, create collection named session_id
6. Insert all nodes with embeddings and metadata (source, page_label, file_name, window)
7. Build BM25Retriever from same nodes
8. Store collection, retriever, and rag_config in module-level dicts
9. Return session_id

### query_papers(session_id, query, message_history) -> ChatResponse
1. Check _chroma_collections has session_id — raise JobError if not
2. Build QueryFusionRetriever with bm25_weight and semantic_weight from stored rag_config
3. Retrieve top_k nodes — record rag_latency_ms
4. Build context string: for each node include source file, page_label, section (if available), text
5. Build messages: system prompt (PAPERCHAT_SYSTEM_PROMPT + CITATION_FORMAT_INSTRUCTIONS), formatted with paper metadata; then message_history; then user query with context
6. Call Gemini via ChatGoogleGenerativeAI with JSON mode — record llm_latency_ms
7. Parse JSON response into ChatResponse
8. Append to _in_memory_logs (cap at 50 entries)
9. Return ChatResponse

### check_session_alive(session_id) -> bool
Returns True if session_id in _chroma_collections and collection.count() > 0

### Key behaviours
- PDF bytes never written to disk
- Gemini key rotation: same pattern as HF, using Redis token bucket for per-minute limit
- LaTeX preservation: enforced via system prompt instruction
- All equations passed through verbatim from chunk to LLM context to response
- LangSmith: separate trace spans for retrieval and generation so latencies are distinct
- check_daily_limit called before every Gemini call — raises RateLimitError if >= MAX_CHAT_MESSAGES_PER_DAY

---

## jobs.py — ARQ job functions

### ingest_papers_job(ctx, session_id, pdf_urls, rag_config_dict, user_id)
1. Update session status to "processing" in Supabase
2. Call paperchat.ingest_papers(pdf_urls, RagConfig(**rag_config_dict))
3. On success: update session status to "ready"
4. Enqueue generate_eval_questions_job for the session
5. On any exception: update status to "failed", re-raise

### chat_job(ctx, session_id, query, message_history, user_id)
1. Call paperchat.check_session_alive(session_id)
2. If False: update Supabase session status to "expired", write {error: "session_expired", status: "expired"} to Redis key chat_result:{job_id}, return
3. Call paperchat.query_papers(session_id, query, message_history)
4. Write ChatResponse JSON to Redis key chat_result:{job_id} with TTL=CHAT_RESULT_TTL
5. Call database.log_llm_call(LLMLog(...))
6. Check if this is the 3rd message for session — if so, enqueue run_ragas_eval_job

### generate_eval_questions_job(ctx, session_id)
1. Fetch papers for session from Supabase
2. For each paper: retrieve 3 random chunks from ChromaDB collection (if still alive)
3. Call Gemini with SYNTHETIC_QA_GENERATION_PROMPT
4. Parse JSON response, insert 5 rows into eval_questions table

### run_ragas_eval_job(ctx, session_id, rag_config_id)
1. Fetch eval_questions for session from Supabase
2. Fetch corresponding LLM responses from llm_logs
3. Build RAGAS dataset
4. Run ragas.evaluate() with Gemini as judge LLM
5. Insert EvalResult into eval_results table

---

## main.py — FastAPI routes

### Middleware
- structlog JSON middleware: logs user_id (from JWT or "anonymous"), session_id (from request body if present), latency_ms, status_code on every request
- CORS: allow origins from config.ALLOWED_ORIGINS

### Auth dependency
`get_current_user(authorization: str = Header(...)) -> dict`
Verifies Supabase JWT, returns user dict with id and email. Raises HTTP 401 if invalid.

### Routes

```
GET  /health              → {status: "ok", timestamp}  [no auth]
POST /search              → list[PaperResult]           [auth required]
POST /session             → {session_id: str}           [auth required]
POST /ingest              → {job_id: str, status: "processing"}  [auth required]
POST /chat                → {job_id: str, status: "processing"}  [auth required]
GET  /job/{job_id}        → JobStatus                   [auth required]
GET  /metrics             → list[dict]                  [auth required]
POST /config              → {config_id: str}            [auth required]
GET  /config              → list[RagConfig]             [auth required]
```

### POST /search flow
Call paperbrain.run_search(request.query). Does NOT enqueue as job — fast enough to be synchronous (10–30 seconds max). Returns list of PaperResult.

### POST /ingest flow
Create session in Supabase. Save papers to Supabase. Enqueue ingest_papers_job via ARQ. Return job_id.

### POST /chat flow
Check daily LLM count in Supabase — return 429 if at limit. Enqueue chat_job. Return job_id.

### GET /job/{job_id} flow
For chat jobs: check Redis key chat_result:{job_id}. If present: return {status: "ready", result: parsed_json}. If absent: return {status: "processing"}.
For ingest jobs: check session status in Supabase.

---

## database.py — Supabase functions

All functions async. Supabase client initialised once at module level.

```python
create_session(user_id, query) -> str
update_session_status(session_id, status) -> None
save_papers(session_id, papers: list[PaperResult]) -> None
log_llm_call(log: LLMLog) -> None
get_daily_llm_count(user_id) -> int       # COUNT rows in llm_logs last 24h
save_rag_config(user_id, config: RagConfig) -> str
get_user_configs(user_id) -> list[dict]
get_metrics(user_id) -> list[dict]        # last 20 llm_logs with rag_config joined
get_session_papers(session_id) -> list[dict]
save_eval_questions(questions: list[dict]) -> None
save_eval_result(result: EvalResult) -> None
get_session_message_count(session_id) -> int
```

---

## evals.py

### run_ragas_evaluation(session_id, rag_config_id) -> EvalResult
Fetches eval_questions from Supabase. Builds ragas Dataset with columns: question, answer, contexts, ground_truth. Calls ragas.evaluate() with metrics=[faithfulness, answer_relevancy, context_precision, context_recall] using Gemini as the LLM judge. Returns EvalResult.

---

## worker.py — ARQ settings

```python
class WorkerSettings:
    functions = [ingest_papers_job, chat_job, generate_eval_questions_job, run_ragas_eval_job]
    redis_settings = RedisSettings.from_dsn(config.REDIS_URL)
    max_jobs = WORKER_MAX_JOBS        # = 2
    job_timeout = ARQ_JOB_TIMEOUT     # = 300 seconds
    on_startup = startup              # loads BGE-small model into memory once
    on_shutdown = shutdown
```

The `startup` function pre-loads the SentenceTransformer model so it is not loaded per-job.

---

## Frontend — 5 pages

### / Landing
Project name "Paperstack", tagline "AI-powered literature survey assistant", sign-in button (Supabase Auth UI). No auth required to view.

### /about
Technical pipeline description. Link to RESEARCH.md on GitHub. Diagrams optional.

### /profile
Requires auth. Shows: user email, total sessions, total papers processed, messages used today / MAX_CHAT_MESSAGES_PER_DAY. Data from GET /metrics.

### /chat — three phases

**Phase 1 — Search**
- Search input, submits to POST /search
- Loading state: "Finding papers..."
- Results: 10 paper cards showing title, authors list, published date, similarity score badge (color coded: green ≥0.9, yellow ≥0.78, grey below)
- Checkbox selection (max MAX_PAPERS)
- RagConfig knobs panel: chunk_size (radio: 128/256/512), chunk_overlap (slider 0–100), top_k (slider 3–10), BM25/semantic weight (single slider, BM25 left, semantic right)
- "Process Papers" button → POST /ingest → begin polling GET /job/{job_id} every 2 seconds
- Progress text: "Reading paper 1 of N...", "Building search index..."

**Phase 2 — Chat**
- Message input with send button
- "N messages remaining today" counter
- Each AI message: prose with citation superscripts¹ ², expandable footnote list below
- KaTeX rendering: call renderMathInElement on message container after each new message renders
- Polling: useInterval(2000) on chat job, clear interval when status=ready
- Loading state: "Thinking..."

### /dashboard
- Token chart: prompt vs completion tokens per session (bar or line)
- Latency chart: RAG latency vs LLM latency per session
- RAGAS scores table: session | faithfulness | answer_relevancy | context_precision | context_recall | config
- Config comparison: side-by-side diff of rag_config values with corresponding RAGAS scores

### Auth
Supabase client initialised from VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY. JWT attached as Authorization: Bearer header on all API calls. useAuth hook wraps Supabase session management.

### KaTeX
Loaded from CDN in index.html. Called as:
```javascript
renderMathInElement(messageElement, {
  delimiters: [
    {left: '$$', right: '$$', display: true},
    {left: '$', right: '$', display: false}
  ],
  throwOnError: false
})
```

### Polling hook
```javascript
function useInterval(callback, delay) {
  const savedCallback = useRef(callback)
  useEffect(() => { savedCallback.current = callback }, [callback])
  useEffect(() => {
    if (delay === null) return
    const id = setInterval(() => savedCallback.current(), delay)
    return () => clearInterval(id)
  }, [delay])
}
```

---

## Good practices — enforced everywhere

1. All secrets in .env, loaded via python-dotenv. Never hardcoded. Never committed.
2. All constants in config.py. No magic numbers anywhere else in the codebase.
3. All prompts in prompts.py. No prompt string in any other file.
4. All Pydantic models in schemas.py. No inline dict shapes in routes.
5. All typed exceptions in exceptions.py. No bare `raise Exception(...)` anywhere.
6. Every external API call has: try/except, exponential backoff (1s/2s/4s), typed exception on failure.
7. structlog on every request: user_id, session_id, latency_ms, status_code.
8. LangSmith LANGCHAIN_TRACING_V2=true in env. Warning logged on startup if missing but app continues.
9. ARQ max_jobs=2 to prevent OOM on Render 512MB worker.
10. PDF bytes never written to disk. Ever.
11. ChromaDB in-memory only. Never persisted. Session expiry handled via check_session_alive.
12. After every git commit, run the isolation test for that component before proceeding.

---

## .env.example — all required keys

```
GEMINI_API_KEY_1=
GEMINI_API_KEY_2=
HF_API_KEY_1=
HF_API_KEY_2=
SUPABASE_URL=
SUPABASE_KEY=
REDIS_URL=redis://localhost:6379
LANGCHAIN_API_KEY=
LANGCHAIN_PROJECT=paperstack
ENVIRONMENT=development
ALLOWED_ORIGINS=http://localhost:3000,http://localhost:5173
VITE_SUPABASE_URL=
VITE_SUPABASE_ANON_KEY=
VITE_API_BASE_URL=http://localhost:8000
```

---

## Deployment — Render + Vercel

### render.yaml services
1. Web service: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, Python 3.11, env group: paperstack-env
2. Worker service: `arq app.worker.WorkerSettings`, Python 3.11, same env group
3. Redis: free plan, name paperstack-redis

### Vercel
Framework: Vite. Output: dist. Environment: VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY, VITE_API_BASE_URL (Render web service URL).

### Uptime
Cron-Job.org free tier: GET https://your-app.onrender.com/health every 10 minutes to prevent cold starts.

---

## RESEARCH.md structure (fill in after experiments)

```markdown
# Paperstack — Research Notes

## Pipeline Architecture
[Brief description]

## Ablation Studies

### Experiment 1: Chunk size effect on faithfulness
| chunk_size | chunk_overlap | top_k | faithfulness | answer_relevancy | context_precision | context_recall | notes |
|---|---|---|---|---|---|---|---|
| 128 | 20 | 5 | | | | | |
| 256 | 50 | 5 | | | | | |
| 512 | 100 | 5 | | | | | |

### Experiment 2: BM25 vs semantic weight
| bm25_weight | semantic_weight | faithfulness | context_precision | notes |
|---|---|---|---|---|

## Known Limitations
- LaTeX in scanned/older arXiv PDFs may not extract correctly (rendered as images in source)
- HF Inference API cold start: up to 45 seconds on first request
- ChromaDB session expires if Render worker cold-starts — session is automatically re-queued
- RAGAS evaluation consumes Gemini API quota — counted against daily limit

## Future Work
- MCP integration for multi-source search (Semantic Scholar, Google Scholar)
- Persistent ChromaDB sessions using Supabase binary storage
- Cross-encoder reranker for improved retrieval precision
```

---

*End of spec.*

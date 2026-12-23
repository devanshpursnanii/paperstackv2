# PaperStack
**An AI-powered research paper assistant**

PaperStack helps readers discover research papers, load their PDFs, and ask questions grounded in the selected papers. It brings paper search, asynchronous ingestion, cited answers, and per-session metrics into one workflow.

<!-- Add a screenshot showing a loaded paper, a user query, and a generated response with citations. -->
![PaperStack application screenshot](docs/assets/paperstack-demo.png)

## The problem and solution

Finding relevant papers, reading them closely, and extracting specific information often means moving between separate tools. PaperStack connects arXiv search, PDF ingestion, and paper-grounded question-answering so a reader can ask about selected papers and follow citations back to a page.

## How it works

1. Search arXiv by a query, title, or author.
2. Select papers and start ingestion; the backend accepts at most two papers per session.
3. The backend downloads each PDF and extracts its page text.
4. Text is divided into overlapping chunks and embedded for retrieval.
5. Ask a question in PaperChat; the browser submits it with the current conversation history.
6. The backend retrieves relevant chunks, generates an answer, and maps citations to paper titles and pages.
7. Review token and latency metrics and the per-turn evaluation results.

## Technical architecture

```mermaid
flowchart LR
  subgraph Browser[Next.js browser app]
    UI[PaperBrain · PaperChat · Metrics]
    State[SessionContext · localStorage]
    Auth[Supabase Auth]
    UI <--> State
    State <--> Auth
  end

  subgraph API[FastAPI]
    Search[POST /search]
    Ingest[POST /ingest]
    Chat[POST /chat]
    Poll[GET /job/id]
    Metrics[GET /metrics · GET /evals]
  end

  subgraph Jobs[Redis + ARQ]
    Redis[(Queue + job results)]
    Worker[ARQ worker]
    IngestJob[ingest_papers_job]
    ChatJob[chat_job]
    EvalJob[run_eval_job]
    Cleanup[Session cleanup cron]
  end

  Arxiv[arXiv API / PDF URLs]
  Parser[pypdf]
  Embed[SentenceTransformer · BAAI/bge-small-en-v1.5]
  Router[Groq intent classifier]
  Gemini[Gemini · gemini-2.5-flash-lite]
  Judge[Groq evaluation judges]
  DB[(Supabase Postgres)]
  Smith[LangSmith]

  UI --> Search --> Arxiv
  UI --> Ingest --> DB
  Ingest --> Redis
  UI --> Chat --> Redis
  Redis --> Worker
  Worker --> IngestJob
  Worker --> ChatJob
  Worker --> EvalJob
  Worker --> Cleanup
  IngestJob --> Arxiv --> Parser --> Embed --> DB
  ChatJob --> DB
  ChatJob --> Router
  ChatJob --> Embed
  ChatJob --> Gemini
  ChatJob --> Redis
  ChatJob -->|enqueue after answer| EvalJob
  EvalJob --> Judge --> DB
  Cleanup --> DB
  UI -->|poll| Poll --> Redis
  UI --> Metrics --> DB
  Search -. optional traces .-> Smith
  ChatJob -. retrieval and generation traces .-> Smith
```

### Components

- **Frontend:** The Next.js App Router uses React and TypeScript. `SessionContext` holds authentication and active app state, persists user-keyed state in localStorage, and coordinates API calls and job polling. Supabase Auth provides browser sign-in; `lib/api.ts` sends the bearer token to FastAPI.
- **Backend:** FastAPI validates bearer tokens and request schemas. It runs search synchronously, creates sessions and enqueues ingestion/chat work, exposes job polling, and serves metrics, evaluations, and saved RAG configurations.
- **Background processing:** Redis backs ARQ jobs and short-lived job result keys. The worker handles ingestion, chat, evaluation, and expired-session cleanup; its configured concurrency is two jobs.
- **Ingestion:** HTTPX downloads PDFs, and pypdf extracts page text. A heuristic stops extraction around reference pages; chunks are word-based with a 256-word default and 50-word overlap, then embedded locally.
- **Retrieval:** The active path uses cosine similarity plus a simple lexical token-overlap score (default weights 0.6 and 0.4). Intent-specific strategies vary chunk counts and paper balancing for summary, compare, and explain requests. The lexical score is not BM25; the active path does not use RRF or a cross-encoder reranker.
- **Generation:** Gemini `gemini-2.5-flash-lite` receives retrieved context, the current question, and browser-supplied message history. The response is parsed and validated, then citations are mapped to the loaded paper titles and page numbers.
- **Storage:** Supabase/PostgreSQL stores `sessions`, `papers`, `paper_chunks`, `rag_configs`, `llm_logs`, and `eval_results`. Although the schema includes a pgvector column, the current ingestion path writes normalized embeddings to `paper_chunks.embedding_json` (JSONB).
- **Evaluation:** After a successful chat response, an ARQ job runs three Groq model-as-judge checks in parallel: groundedness, citation accuracy, and intent fulfillment. It also stores deterministic answer/context lexical overlap and context utilisation. Judge scores are model estimates; a failed judge can leave its score null.
- **Observability:** LangSmith trace contexts exist for search and retrieval/generation when tracing is configured. `structlog` emits structured application logs.

### Technical highlights

| Area | Implementation |
| --- | --- |
| Paper parsing | `pypdf` page extraction; HTTPX downloads the PDF |
| Chunking | Word chunks, 256 words by default with 50-word overlap; configured chunk size is clamped to at least 64 words |
| Embeddings | `BAAI/bge-small-en-v1.5`, Sentence Transformers, normalized vectors |
| Retrieval | Weighted cosine similarity (0.6) plus unique-token overlap (0.4); summary/compare/explain strategies |
| Intent routing | Keyword fast path followed by Groq JSON classification with `openai/gpt-oss-20b` |
| Generation | Google Gemini `gemini-2.5-flash-lite` |
| Queue | Redis + ARQ; worker concurrency 2 and job timeout 300 seconds |
| Evaluation | Groq `openai/gpt-oss-20b` judges for groundedness, citation accuracy, intent fulfillment; deterministic overlap and utilisation metrics |
| Observability | Optional LangSmith traces and structured `structlog` logs; no active LangFuse instrumentation |

## Tech stack

- **Frontend:** Next.js 16, React 19, TypeScript, Tailwind CSS 4
- **Backend:** Python 3.11, FastAPI, Pydantic
- **AI/ML:** Sentence Transformers, BAAI/bge-small-en-v1.5, Groq, Google Gemini, LangChain
- **Database and storage:** Supabase Auth, Supabase Postgres, JSONB embeddings; 
- **Background jobs:** Redis, ARQ
- **Monitoring and evaluation:** LangSmith, structlog, Groq LLM judges, deterministic evaluation metrics

## Demo

[Watch the PaperStack walkthrough](YOUTUBE_LINK_PLACEHOLDER)

<!-- Replace YOUTUBE_LINK_PLACEHOLDER with the published YouTube URL. -->

## Run locally

### Prerequisites

- Python 3.11.11 (see `backend/runtime.txt`)
- Node.js 20.9 or newer and npm
- Redis server
- A Supabase project, a Gemini API key, and a Groq API key

### 1. Clone and configure

```bash
git clone <repository-url>
cd paperstackv2
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env.local
```

Fill in the environment files. Required values:

- `backend/.env`: `SUPABASE_URL`, `SUPABASE_KEY`, and either `GEMINI_API_KEY` or one or more `GEMINI_API_KEY_*` values; provide `GROQ_API_KEY` or role-specific Groq keys for routing and evaluation.
- `frontend/.env.local`: `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY` for browser authentication. `NEXT_PUBLIC_API_BASE_URL` defaults to `http://localhost:8000`.

Get the Supabase URL and keys from the project’s API settings. Use the Supabase anon key in the frontend and a server-side key in the backend; do not put the backend key in `frontend/.env.local`. Redis defaults to `redis://localhost:6379`. LangSmith variables are optional; tracing is disabled by the backend default unless enabled and configured.

### 2. Create the database schema

In the Supabase SQL Editor, apply the migrations in order:

```text
backend/supabase/migrations/001_initial.sql
backend/supabase/migrations/002_rag_persistence.sql
backend/supabase/migrations/003_evals.sql
backend/supabase/migrations/004_llm_logs_router_columns.sql
backend/supabase/migrations/005_session_message_index.sql
backend/supabase/migrations/006_session_ttl_15_minutes.sql
```

Enable email/password authentication in Supabase Auth for the sign-in and sign-up UI.

### 3. Install dependencies

From the repository root:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r backend/requirements.txt
cd frontend
npm install
```

### 4. Start Redis

Install Redis with your operating system’s package manager. On macOS with Homebrew:

```bash
brew install redis
redis-server
```

Keep Redis running in its own terminal (default port `6379`).

### 5. Start the API

In a new terminal from the repository root:

```bash
cd backend
set -a
source .env
set +a
source ../.venv/bin/activate
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 6. Start the ARQ worker

In another terminal from the repository root:

```bash
cd backend
set -a
source .env
set +a
source ../.venv/bin/activate
arq app.worker.WorkerSettings
```

### 7. Start the frontend

In another terminal from the repository root:

```bash
cd frontend
npm run dev
```

Open `http://localhost:3000`, create an account, and sign in. The frontend calls the API at `http://localhost:8000` by default.

## Current limitations

- A session accepts up to two papers, expires after 15 minutes, and allows three logged chat calls per user per 24 hours.
- There is no OCR fallback for scanned/image-only PDFs, and reference-page detection is heuristic.
- Evaluation judge values are model estimates, not human labels; a failed judge may leave a metric unavailable.

## Repository structure

```text
paperstackv2/
├── frontend/
│   ├── app/                  # Next.js routes
│   ├── components/           # PaperBrain, PaperChat, metrics UI
│   ├── contexts/             # Authentication and app state
│   ├── lib/                  # API and Supabase clients
│   └── .env.example
├── backend/
│   ├── app/                  # FastAPI, ARQ jobs, AI pipelines
│   ├── supabase/migrations/  # PostgreSQL schema migrations
│   ├── requirements.txt
│   └── .env.example
├── docs/                     # Architecture audit and technical facts
└── run.sh                    # macOS Terminal launcher
```



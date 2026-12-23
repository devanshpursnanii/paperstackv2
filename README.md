# PaperStack

**Research papers in. Answers with sources out.**

PaperStack is an AI-powered research assistant that brings paper
discovery, PDF ingestion and document-grounded question answering into
one workspace.

Search for research papers, load them into a session, and ask questions
across their contents. PaperStack retrieves relevant passages and
generates answers with references to the original papers and page
numbers.

{=html}
<!-- Replace with a screenshot showing a loaded paper, a user question and an answer with citations. -->

{=html}
<p align="center">

<img src="docs/assets/paperstack-demo.png" alt="PaperStack application showing a loaded research paper and cited answer" width="100%" />`{=html}
{=html}
</p>
![PaperStack application](docs/assets/paperstack-demo.png)
## The workflow

1.  **Discover** - Search arXiv by topic, title or author.
2.  **Select** - Load up to two papers into a research session.
3.  **Ingest** - Download PDFs, extract text, split it into chunks and
    generate embeddings.
4.  **Retrieve** - Ask questions and retrieve relevant passages using
    semantic and lexical scoring.
5.  **Understand** - Generate answers using retrieved context, with
    references to source papers and pages.
6.  **Evaluate** - Inspect response latency, token usage and
    per-answer evaluation results.

## How it's built

PaperStack uses a decoupled frontend and backend, with Redis-backed
background processing for ingestion, chat and evaluation.

### Architecture

``` mermaid
flowchart TD
    A[Next.js Frontend] --> B[FastAPI Backend]
    B --> C[Paper Search]
    C --> D[arXiv API]
    B --> E[Ingestion Job]
    E --> F[Redis / ARQ Worker]
    F --> G[PDF Download and Parsing]
    G --> H[Chunking]
    H --> I[SentenceTransformer Embeddings]
    I --> J[(Supabase PostgreSQL)]
    B --> K[Chat Job]
    K --> F
    F --> L[Intent Routing]
    L --> M[Hybrid Retrieval]
    M --> N[Context Construction]
    N --> O[Gemini Generation]
    O --> P[Citation Mapping]
    P --> A
    O --> Q[Evaluation Job]
    Q --> R[Groq LLM Judges]
    R --> J
    A --> S[Metrics and Evaluations]
    S --> J
```

### Core components

**Paper ingestion** - Paper discovery through the arXiv API. - PDF
downloading with HTTPX. - Page-level text extraction using pypdf. -
Word-based chunking with configurable size and overlap. - Local
embedding generation using Sentence Transformers. - Chunk text,
embeddings and source metadata stored in Supabase PostgreSQL.

**Retrieval pipeline** - Semantic similarity using cosine similarity. -
Lexical scoring using token overlap. - Weighted combination of semantic
and lexical scores. - Intent-specific retrieval strategies for
summarisation, comparison and explanation. - Paper-aware chunk selection
for comparison queries.

**Answer generation** - Google Gemini `gemini-2.5-flash-lite` for
response generation. - Retrieved passages and conversation history
supplied as context. - Structured JSON response parsing and Pydantic
validation. - Citation mapping to loaded paper titles and page
numbers. - Markdown-based response rendering in the frontend.

**Background processing** - Redis as the job broker and temporary result
store. - ARQ workers for asynchronous ingestion, chat and evaluation. -
Job-status polling from the frontend. - Scheduled cleanup of expired
sessions.

**Evaluation and observability** - Three parallel Groq LLM-as-a-judge
checks: groundedness, citation accuracy and intent fulfillment. -
Deterministic lexical overlap and context utilisation checks. - Token
and latency logging. - LangSmith tracing and structured application
logs.

## Technical stack

  Layer                           Technologies
  ------------------------------- -----------------------------------------------
  Frontend                        Next.js, React, TypeScript, Tailwind CSS
  Backend                         Python, FastAPI, Pydantic
  Embeddings                      Sentence Transformers, BAAI/bge-small-en-v1.5
  LLM generation                  Google Gemini
  Intent routing and evaluation   Groq, openai/gpt-oss-20b
  Retrieval                       Cosine similarity, lexical token overlap
  Database                        Supabase PostgreSQL
  Background jobs                 Redis, ARQ
  Observability                   LangSmith, structlog

## Selected implementation details

  Component                   Configuration
  --------------------------- --------------------------
  Chunk size                  256 words by default
  Chunk overlap               50 words
  Minimum chunk size          64 words
  Embedding model             `BAAI/bge-small-en-v1.5`
  Semantic retrieval weight   0.6
  Lexical retrieval weight    0.4
  Generation model            `gemini-2.5-flash-lite`
  Intent/evaluation model     `openai/gpt-oss-20b`
  Worker concurrency          2 jobs
  Job timeout                 300 seconds

## Demo

**See PaperStack in action:** [Watch the project
walkthrough](YOUTUBE_LINK_PLACEHOLDER)

```{=html}
<!-- Replace the placeholder with the published YouTube URL. -->
```
## Run locally

### Prerequisites

-   Python 3.11
-   Node.js 20.9+
-   Redis
-   Supabase project
-   Gemini API key
-   Groq API key

### 1. Clone the repository

``` bash
git clone <repository-url>
cd paperstackv2
```

### 2. Configure environment variables

``` bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env.local
```

Configure the required credentials:

**Backend (`backend/.env`)** - `SUPABASE_URL` - `SUPABASE_KEY` -
`GEMINI_API_KEY` (or supported key variants) - `GROQ_API_KEY` (or
role-specific keys)

**Frontend (`frontend/.env.local`)** - `NEXT_PUBLIC_SUPABASE_URL` -
`NEXT_PUBLIC_SUPABASE_ANON_KEY` - `NEXT_PUBLIC_API_BASE_URL` (defaults
to `http://localhost:8000`)

Keep server-side credentials out of the frontend environment.

### 3. Initialise Supabase

Apply the SQL migrations in `backend/supabase/migrations/` in numerical
order using the Supabase SQL Editor.

Enable email/password authentication in Supabase Auth.

### 4. Install dependencies

From the repository root:

``` bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt

cd frontend
npm install
```

### 5. Start Redis

On macOS:

``` bash
brew install redis
redis-server
```

### 6. Start the backend

In a new terminal:

``` bash
cd backend
set -a
source .env
set +a
source ../.venv/bin/activate

uvicorn app.main:app --reload --port 8000
```

### 7. Start the ARQ worker

In another terminal:

``` bash
cd backend
set -a
source .env
set +a
source ../.venv/bin/activate

arq app.worker.WorkerSettings
```

### 8. Start the frontend

In another terminal:

``` bash
cd frontend
npm run dev
```

Open <http://localhost:3000> and sign in to start using PaperStack.

## Current limitations

-   A research session supports up to two papers and expires after 15
    minutes.
-   Scanned PDFs do not currently have an OCR fallback.
-   Follow-up retrieval uses the current query rather than rewriting it
    using conversation history.
-   Evaluation judge scores are model-generated estimates, not
    human-annotated ground truth.

## Project structure

``` text
paperstackv2/
├── frontend/
│   ├── app/                  # Next.js routes
│   ├── components/           # UI components
│   ├── contexts/             # Session and application state
│   └── lib/                  # API and Supabase clients
├── backend/
│   ├── app/
│   │   ├── ai/               # Search, retrieval, generation and evaluation
│   │   ├── main.py           # FastAPI application
│   │   ├── jobs.py           # Background job functions
│   │   └── worker.py         # ARQ worker configuration
│   └── supabase/
│       └── migrations/       # Database schema
└── docs/                     # Architecture documentation
```

## Contact

**Developer:** \[Your Name\]

-   GitHub: [GitHub Profile](GITHUB_URL)
-   LinkedIn: [LinkedIn Profile](LINKEDIN_URL)
-   Email: [Contact Email](mailto:EMAIL_ADDRESS)

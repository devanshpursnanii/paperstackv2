# Paperstack — Evals + Query Routing
## Component Plan & Codex Prompts

---

## Decisions locked in

| Decision | Choice |
|---|---|
| Intent router model | Llama-3.1-8B-Instant (fast, low latency, routing is simple classification) |
| Judge model | Llama-3.3-70B-Versatile (best rubric-following, runs async so latency doesn't matter) |
| Router API keys | 3 separate Groq API keys — GROQ_KEY_SUMMARY, GROQ_KEY_COMPARE, GROQ_KEY_EXPLAIN |
| Judge API key | GROQ_KEY_JUDGE (separate, 4th key) |
| Intents | summary, compare, explain (exactly 3, extensible later) |
| Eval trigger | Async, after every completed chat response — never blocks the user |
| LangGraph for routing | No — routing is a single fast classification call, not a multi-step loop. LangGraph adds overhead for zero benefit here. A plain async function is correct. |
| Non-LLM metrics | Yes — retrieval-answer overlap and context utilisation computed from metadata, no extra API calls |

---

## What we are building

### Component A — Query Router (`router.py`)

A single async function that classifies every incoming user query into one of three intents before retrieval runs. The classification result is a `RetrievalStrategy` object that the RAG pipeline consumes to modify how it queries ChromaDB.

Each intent has its own Groq client initialised from its own API key. This means:
- You can rotate keys independently per intent if one hits rate limits
- You can swap the model per intent in config without touching code
- Rate limit pressure from heavy compare usage doesn't affect summary routing

**Intent → retrieval behaviour mapping:**

| Intent | Retrieval strategy | top_k behaviour |
|---|---|---|
| `explain` | Standard hybrid retrieval, prefer section-contiguous chunks | `EXPLAIN_TOP_K` (default 7) |
| `compare` | Per-paper retrieval, fixed N chunks per paper, merged | `COMPARE_CHUNKS_PER_PAPER` × number of papers (default 3 per paper) |
| `summary` | Global retrieval, higher top_k, pull across all sections | `SUMMARY_TOP_K` (default 10) |

For `compare`, the router also extracts which papers the user is comparing — by matching query text against the session's paper titles. This goes into `RetrievalStrategy.target_paper_ids`. If it can't resolve paper references, it falls back to balanced retrieval across all session papers.

**Why not LangGraph here:** LangGraph is the right tool when you have conditional branching, state that accumulates across steps, and retry logic. Intent classification is a single stateless function call — one input, one output, no loops, no state. Adding LangGraph would mean wrapping a 3-line function in a graph with one node. That's the wrong tool. Keep it a plain `async def classify_intent(...)`.

---

### Component B — Eval System (`evals.py`)

Two layers of evaluation, both async, both non-blocking to the user.

**Layer 1 — LLM-as-judge (Llama-3.3-70B-Versatile via Groq)**

Three rubrics, each a structured Groq call that scores 0.0–1.0:

- **Groundedness**: "Given these retrieved chunks and this response, does the response make any claim not directly supported by the chunks? Score 1.0 if fully grounded, 0.0 if hallucinating." Independent of intent.
- **Citation accuracy**: "Does every citation in the response reference a chunk that appears in the provided context? Score 1.0 if all citations are accurate, 0.0 if any are invented." Works for all intents.
- **Intent fulfillment**: Intent-aware rubric. For `compare` — "Does the response address both/all papers being compared with balanced depth?" For `summary` — "Does the response cover the key contributions, methodology, and findings?" For `explain` — "Does the response clearly explain the concept with appropriate depth?" Score 0.0–1.0.

Each rubric is a separate Groq call. All three fire in parallel via `asyncio.gather`. Total eval latency ~1–2 seconds since it's async and 70B on Groq is fast enough.

**Layer 2 — Retrieval metrics (no LLM, no extra API calls)**

Computed purely from metadata already in the system:

- **Retrieval-answer overlap**: what fraction of chunks cited in the LLM response actually appeared in the retrieved top-k? Computed by comparing `cited_chunk_ids` (parsed from the response) against `retrieved_chunk_ids` (logged before the LLM call). If the LLM cites something not in context, overlap drops — this catches hallucinated citations structurally, not via a judge.
- **Context utilisation**: what fraction of retrieved chunks made it into any citation? Low number = retrieving irrelevant chunks. High number = tight retrieval. Computed as `len(cited_chunk_ids) / len(retrieved_chunk_ids)`.

These two numbers cost zero API calls and are computed in the eval job immediately from logged metadata.

**Eval storage** — one table, `eval_results`:
```
session_id, message_index, intent,
groundedness (float), citation_accuracy (float), intent_fulfillment (float),
retrieval_answer_overlap (float), context_utilisation (float),
rag_config_id, retrieved_chunk_count, cited_chunk_count,
created_at
```

**What this gives you on the dashboard and resume:**
- Per-intent quality breakdown (compare queries are harder → lower scores → fix retrieval strategy)
- Per-config ablation (changing chunk_size from 256→512 dropped groundedness 0.84→0.71 on summary queries)
- Structural retrieval health visible without any LLM calls
- A defensible, upgradable eval system — not a RAGAS black box

---

## Files changing

| File | Change |
|---|---|
| `router.py` | New file |
| `evals.py` | New file |
| `paperchat.py` | Import router, call classify_intent before retrieval, pass strategy to retrieval, log retrieved_chunk_ids and cited_chunk_ids, enqueue eval job after response |
| `jobs.py` | Add run_eval_job |
| `config.py` | Add all new constants |
| `prompts.py` | Add INTENT_CLASSIFICATION_PROMPT, three JUDGE rubric prompts |
| `schemas.py` | Add RetrievalStrategy, EvalResult, update ChatResponse and LLMLog |
| `database.py` | Add save_eval_result, get_eval_results |
| `main.py` | Add GET /evals/{session_id} endpoint |
| `supabase/migrations/002_evals.sql` | New migration for eval_results table |
| `.env.example` | Add GROQ_KEY_SUMMARY, GROQ_KEY_COMPARE, GROQ_KEY_EXPLAIN, GROQ_KEY_JUDGE |

---

## New constants for config.py

```python
# Groq router keys (one per intent)
GROQ_KEY_SUMMARY = os.getenv("GROQ_KEY_SUMMARY")
GROQ_KEY_COMPARE = os.getenv("GROQ_KEY_COMPARE")
GROQ_KEY_EXPLAIN = os.getenv("GROQ_KEY_EXPLAIN")
GROQ_KEY_JUDGE = os.getenv("GROQ_KEY_JUDGE")

# Router model (same for all 3 intents — swappable per intent via config)
GROQ_ROUTER_MODEL_SUMMARY = os.getenv("GROQ_ROUTER_MODEL_SUMMARY", "llama-3.1-8b-instant")
GROQ_ROUTER_MODEL_COMPARE = os.getenv("GROQ_ROUTER_MODEL_COMPARE", "llama-3.1-8b-instant")
GROQ_ROUTER_MODEL_EXPLAIN = os.getenv("GROQ_ROUTER_MODEL_EXPLAIN", "llama-3.1-8b-instant")

# Judge model
GROQ_JUDGE_MODEL = os.getenv("GROQ_JUDGE_MODEL", "llama-3.3-70b-versatile")

# Retrieval strategy params
EXPLAIN_TOP_K = int(os.getenv("EXPLAIN_TOP_K", 7))
COMPARE_CHUNKS_PER_PAPER = int(os.getenv("COMPARE_CHUNKS_PER_PAPER", 3))
SUMMARY_TOP_K = int(os.getenv("SUMMARY_TOP_K", 10))
```

---

## New schemas

```python
class IntentType(str, Enum):
    explain = "explain"
    compare = "compare"
    summary = "summary"

class RetrievalStrategy(BaseModel):
    intent: IntentType
    top_k: int
    per_paper_k: int | None = None          # set for compare, else None
    target_paper_ids: list[str] = []        # arxiv_ids for compare, empty = all papers
    prefer_contiguous: bool = False         # for explain, boost same-section chunks

class EvalResult(BaseModel):
    session_id: str
    message_index: int
    intent: IntentType
    groundedness: float
    citation_accuracy: float
    intent_fulfillment: float
    retrieval_answer_overlap: float
    context_utilisation: float
    rag_config_id: str | None
    retrieved_chunk_count: int
    cited_chunk_count: int

# Updates to existing schemas:
# ChatResponse: add intent: IntentType field
# LLMLog: add intent: IntentType, retrieved_chunk_ids: list[str], cited_chunk_ids: list[str]
```

---

## Prompts to add to prompts.py

### INTENT_CLASSIFICATION_PROMPT
Short, few-shot, returns JSON. The router needs to be fast — keep the prompt under 300 tokens.

```
You are a query intent classifier for an academic paper assistant.
Classify the user query into exactly one of: explain, compare, summary.

Definitions:
- explain: user wants to understand a concept, method, or finding from one paper
- compare: user wants to contrast or compare content across two or more papers
- summary: user wants an overview or summary of a paper or set of papers

If compare, also extract the paper titles or identifiers mentioned.
Session papers: {paper_titles}

Respond ONLY in JSON: {{"intent": "explain"|"compare"|"summary", "referenced_papers": ["title1", "title2"]}}
No explanation. No preamble. JSON only.

Query: {query}
```

### GROUNDEDNESS_JUDGE_PROMPT
```
You are an evaluation judge. Your job is to assess whether an AI response is grounded in the provided source chunks.

Source chunks:
{chunks}

AI response:
{response}

Score the response on groundedness: does it make any claim not directly supported by the chunks above?
1.0 = fully grounded, every claim traceable to the chunks
0.5 = mostly grounded, minor unsupported elaboration
0.0 = contains hallucinated or invented claims

Respond ONLY in JSON: {{"score": float, "reason": "one sentence"}}
```

### CITATION_ACCURACY_JUDGE_PROMPT
```
You are an evaluation judge assessing citation accuracy.

Retrieved chunks with IDs:
{chunks_with_ids}

AI response with citations:
{response}

Do all citations in the response reference chunks that appear in the retrieved context above?
1.0 = all citations accurate
0.5 = most accurate, one or two imprecise
0.0 = citations reference non-existent or wrong sources

Respond ONLY in JSON: {{"score": float, "reason": "one sentence"}}
```

### INTENT_FULFILLMENT_JUDGE_PROMPT
```
You are an evaluation judge assessing whether the AI response fulfills the user's intent.

Intent: {intent}
User query: {query}
AI response: {response}

Scoring rubric:
- If intent is "compare": does the response address all papers mentioned with balanced depth? 
- If intent is "summary": does the response cover key contributions, methodology, and findings?
- If intent is "explain": does the response clearly explain the concept with appropriate depth and examples?

1.0 = fully fulfills the intent
0.5 = partially fulfills
0.0 = does not fulfill the intent

Respond ONLY in JSON: {{"score": float, "reason": "one sentence"}}
```

---

## Codex Prompt A — router.py + config/schema/prompt updates

---

**Paste the full PAPERSTACK_SPEC.md first, then this:**

---

> You are extending Paperstack with a query intent router. This is a focused task — you are building `router.py` as a new standalone module and making targeted additions to `config.py`, `prompts.py`, and `schemas.py`. Do not touch `paperchat.py`, `main.py`, `jobs.py`, or any other file yet — those come in the next prompt.
>
> **Your deliverables:**
> 1. `backend/app/router.py` — complete implementation
> 2. Additions to `backend/app/config.py` — new constants only, do not rewrite the file
> 3. Additions to `backend/app/schemas.py` — new models only, plus show the diffs to ChatResponse and LLMLog
> 4. Additions to `backend/app/prompts.py` — four new prompt strings only
>
> **router.py requirements:**
>
> Build `classify_intent(query: str, session_papers: list[PaperResult]) -> RetrievalStrategy`.
>
> Internals: Three Groq async clients, one per intent, initialised at module level from `config.GROQ_KEY_SUMMARY`, `config.GROQ_KEY_COMPARE`, `config.GROQ_KEY_EXPLAIN`. Each client uses its corresponding model from config (`GROQ_ROUTER_MODEL_SUMMARY` etc). All three are `AsyncGroq` clients from the `groq` Python library.
>
> The function should: pick the right Groq client based on a preliminary keyword scan (fast path — if "summarise", "overview", "key findings" in query → probably summary, use that client; if "compare", "versus", "difference between" → probably compare; else explain). Then make the Groq API call with `INTENT_CLASSIFICATION_PROMPT` formatted with the query and session paper titles. Parse the JSON response. Resolve `referenced_papers` back to arxiv_ids by fuzzy substring matching against `session_papers`. Build and return a `RetrievalStrategy` with correct `top_k`, `per_paper_k`, `target_paper_ids`, `prefer_contiguous` based on the classified intent and config constants.
>
> Add a fallback: if the Groq call fails for any reason (timeout, rate limit, parse error), default to `RetrievalStrategy(intent=IntentType.explain, top_k=config.TOP_K)` and log a warning — never block the chat pipeline on a routing failure.
>
> Add a timeout of 5 seconds to the Groq call. This is a fast model for a simple task — if it takes more than 5 seconds something is wrong.
>
> At the bottom, add `if __name__ == "__main__"` isolation test: classify three hardcoded queries against two fake PaperResult objects — one explain query, one compare query, one summary query. Print the resulting RetrievalStrategy for each. The test should run without any database or Redis connection.
>
> **Design freedom:** You have latitude on how you structure the module-level Groq client initialisation and the keyword fast-path logic. The requirements above define what the function must do and what it must return — how you organise the internals is your call. If you see a cleaner architecture than what's described, implement it and add a comment explaining why.

---

**Isolation test after this prompt:**
```bash
cd backend
python -m app.router
# Should print 3 RetrievalStrategy objects with correct intents and top_k values
# No DB, no Redis needed
```

---

## Codex Prompt B — evals.py + jobs.py + database.py + migration

---

**Paste the full PAPERSTACK_SPEC.md first, then this:**

---

> You are extending Paperstack with an async evaluation system. `router.py` already exists. Your deliverables in this prompt are:
> 1. `backend/app/evals.py` — complete implementation
> 2. Additions to `backend/app/jobs.py` — one new job function, show diff only
> 3. Additions to `backend/app/database.py` — two new functions, show diff only
> 4. `backend/supabase/migrations/002_evals.sql` — new migration
>
> **evals.py requirements:**
>
> Build `run_eval(session_id, message_index, query, response, retrieved_chunks, cited_chunk_ids, intent, rag_config_id) -> EvalResult`.
>
> This function runs two layers of evaluation in parallel:
>
> *Layer 1 — LLM judge (3 parallel Groq calls):*
> One `AsyncGroq` client using `config.GROQ_KEY_JUDGE` and `config.GROQ_JUDGE_MODEL`. Run all three rubric calls concurrently with `asyncio.gather`. Each call uses its corresponding prompt from `prompts.py`, formatted with the relevant context. Parse each JSON response to extract the score float. If any judge call fails, score that rubric as `None` (nullable float in the schema) and log a warning — never let a judge failure crash the eval.
>
> *Layer 2 — Retrieval metrics (no API calls):*
> - `retrieval_answer_overlap`: `len(set(cited_chunk_ids) & set([c.node_id for c in retrieved_chunks])) / max(len(cited_chunk_ids), 1)`
> - `context_utilisation`: `len(set(cited_chunk_ids)) / max(len(retrieved_chunks), 1)`
>
> Construct and return a complete `EvalResult`.
>
> Also build a helper `extract_cited_chunk_ids(response_text: str, retrieved_chunks) -> list[str]` that parses the LLM response to find which chunk IDs were actually referenced. Strategy: look for citation markers in the response (chunk node_ids, or title+page combinations), cross-reference against retrieved_chunks metadata. This is best-effort — return whatever can be confidently matched, empty list if nothing matches.
>
> **jobs.py addition:**
> Add `run_eval_job(ctx, session_id, message_index, query, response, retrieved_chunks_serialised, cited_chunk_ids, intent, rag_config_id)`. This job: deserialises retrieved_chunks from the serialised form (design this serialisation format yourself — keep it simple), calls `evals.run_eval(...)`, calls `database.save_eval_result(result)`. Add it to `WorkerSettings.functions` in `worker.py`.
>
> **database.py additions:**
> - `save_eval_result(result: EvalResult) -> None`: insert into eval_results
> - `get_eval_results(session_id: str) -> list[dict]`: fetch all eval rows for session
>
> **002_evals.sql:**
> Create `eval_results` table with all fields from `EvalResult` schema plus nullable floats for all three judge scores. Add `message_index int` and `intent text`. Row-level security: `session_id` must belong to a session owned by `auth.uid()` — implement this as a join-based RLS policy. Add index on `session_id` and `rag_config_id`.
>
> **Design freedom:** The serialisation format for `retrieved_chunks` in the job payload is yours to decide. The `extract_cited_chunk_ids` heuristic is yours to design — document your approach in a docstring. If you think there's a better way to structure the parallel judge calls than `asyncio.gather`, implement it. The constraint is: judge failures must never propagate to the caller.

---

**Isolation test after this prompt:**
```python
# backend/test_evals.py — run with: python test_evals.py
import asyncio
from app.evals import run_eval, extract_cited_chunk_ids
from app.schemas import IntentType

# Mock data - no DB or Redis needed
result = asyncio.run(run_eval(
    session_id="test-session",
    message_index=0,
    query="Explain the attention mechanism",
    response="The attention mechanism works by computing queries, keys and values [cite: chunk_001, p.3]",
    retrieved_chunks=[],   # empty for isolation - metrics will be 0
    cited_chunk_ids=["chunk_001"],
    intent=IntentType.explain,
    rag_config_id=None
))
print(result)
# Should print EvalResult with groundedness, citation_accuracy, intent_fulfillment scores
# Layer 2 metrics will be 0.0 with empty chunks — that's expected
```

---

## Codex Prompt C — wire everything into paperchat.py and main.py

---

**Paste the full PAPERSTACK_SPEC.md first, then this:**

---

> `router.py` and `evals.py` are complete and tested. Now wire them into the existing pipeline. Your deliverables are diffs only — do not rewrite entire files, show only what changes and where.
>
> **paperchat.py changes:**
>
> In `query_papers(session_id, query, message_history, user_id)`:
> 1. Before retrieval: call `router.classify_intent(query, session_papers)` to get a `RetrievalStrategy`. Pass `session_papers` — you'll need to fetch or cache them; design this however makes sense given the existing module structure.
> 2. Replace the current flat top-k retrieval with `retrieve_with_strategy(session_id, query, strategy)` — a new internal function you'll add to this file.
> 3. `retrieve_with_strategy`: for `explain` and `summary` — standard hybrid retrieval using strategy.top_k. For `compare` — run one ChromaDB query per `target_paper_id` in strategy.target_paper_ids filtered by source metadata, each fetching `strategy.per_paper_k` chunks, then merge the lists. If `target_paper_ids` is empty, split top_k evenly across all session papers.
> 4. After retrieval, before the LLM call: log `retrieved_chunk_ids = [node.node_id for node in retrieved_nodes]` to a local variable.
> 5. After the LLM response: call `evals.extract_cited_chunk_ids(response_text, retrieved_nodes)` to get `cited_chunk_ids`.
> 6. After returning the response to the job: enqueue `run_eval_job` via ARQ with all necessary params. This must be fire-and-forget — do not await the job result.
> 7. Add `intent` field to the returned `ChatResponse`.
>
> **main.py changes:**
> Add one new endpoint: `GET /evals/{session_id}` — auth required, calls `database.get_eval_results(session_id)`, returns list. Add this to the existing routes, do not touch anything else.
>
> **Design freedom:** How you cache or pass session paper metadata into `classify_intent` is your call — you can store it in the module-level session dict alongside the ChromaDB collection, or fetch it from Supabase, whichever fits the existing architecture better. How you implement the per-paper filtered ChromaDB query depends on how metadata was stored during ingestion — inspect the existing `ingest_papers` function and implement the filter accordingly. If the metadata structure makes per-paper filtering impractical in a clean way, document that in a TODO comment and fall back to global retrieval for compare intent.

---

**End-to-end test after this prompt:**
```bash
# Start Redis and the worker, then:
uvicorn app.main:app --reload

# 1. POST /search with a query
# 2. POST /ingest with 2 paper URLs
# 3. Poll /job/{id} until ready
# 4. POST /chat with an explain query → poll → get response with intent field
# 5. POST /chat with "compare these two papers" → poll → get response
# 6. Wait ~5 seconds for eval job to complete
# 7. GET /evals/{session_id} → should return eval rows with scores
```

---

## Budget check

| Prompt | Codex % used | What it produces |
|---|---|---|
| Prompt A | 6% | router.py + config/schema/prompt additions |
| Prompt B | 6% | evals.py + jobs diff + database diff + migration |
| Prompt C | 6% | paperchat diff + main diff |
| **Total** | **18%** | Both components fully wired |

Revision budget: 3 revision prompts (18%) if any component needs a fix before moving to Copilot.

---

## .env.example additions

```
# Query router (one key per intent — can be the same physical key, but kept separate for rate limit independence)
GROQ_KEY_SUMMARY=
GROQ_KEY_COMPARE=
GROQ_KEY_EXPLAIN=

# LLM judge (separate key, separate quota)
GROQ_KEY_JUDGE=

# Router model per intent (defaults to llama-3.1-8b-instant — change per intent if needed)
GROQ_ROUTER_MODEL_SUMMARY=llama-3.1-8b-instant
GROQ_ROUTER_MODEL_COMPARE=llama-3.1-8b-instant
GROQ_ROUTER_MODEL_EXPLAIN=llama-3.1-8b-instant

# Judge model
GROQ_JUDGE_MODEL=llama-3.3-70b-versatile
```

---

## What this looks like on the dashboard

After these two components are wired in, your `/evals/{session_id}` endpoint returns rows you can render as:

- A score card per chat message: groundedness / citation accuracy / intent fulfillment / retrieval overlap / context utilisation
- A config comparison table: sort by `rag_config_id`, compare average scores across configs
- An intent breakdown: compare scores grouped by intent — compare queries should show lower context_utilisation than summary queries (by design), but if groundedness is also lower you know the LLM is struggling with the comparison format

The RESEARCH.md entry writes itself: "Intent-aware retrieval improved context utilisation for comparison queries from 34% to 61% by enforcing per-paper balanced chunk retrieval. Groundedness scores (LLM-as-judge, Llama-3.3-70B) averaged 0.87 on explain queries and 0.79 on compare queries, confirming that cross-paper synthesis is the hardest task for the pipeline."

---

## Upgrade path (don't build now, just know it exists)

- Add a 4th intent `debate` — "which paper makes a stronger argument" — requires opinion synthesis, different system prompt
- Swap the keyword fast-path in router.py for a proper embedding-based intent classifier once you have enough logged intents to train on
- Add RAGAS back selectively for factual/explain queries only, now that you have intent labels to filter on
- LangGraph becomes relevant if you add a self-correction loop: judge scores below 0.5 → retry with different retrieval strategy → re-evaluate
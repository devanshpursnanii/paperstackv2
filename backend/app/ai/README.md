# Paperstack AI Module (`app.ai`)

This module contains all AI-specific logic: prompts, LLM provider calls, retrieval logic, intent routing, and evaluations.

## Files in this folder

- `__init__.py`
  - Exposes the AI submodules (`paperbrain`, `paperchat`, `router`, `evals`, `prompts`) as a single package surface.

- `prompts.py`
  - Stores all prompt templates used by AI flows:
    - query refinement
    - chat/system/citation formatting
    - synthetic QA generation
    - router intent classification
    - eval rubrics

- `paperbrain.py`
  - Search-phase pipeline.
  - Builds the LangGraph flow (`refine_query -> fetch_and_score -> check_threshold`).
  - Uses Groq for query refinement, arXiv for retrieval, sentence-transformers for embeddings and similarity scoring.
  - Applies top-paper selection logic for user-facing search results.

- `paperchat.py`
  - Chat-phase RAG pipeline.
  - Ingests PDFs into chunk embeddings and persists chunk rows.
  - Runs intent classification (`router.classify_intent`) then strategy-based retrieval.
  - Calls Gemini for grounded answer generation in structured JSON.
  - Extracts cited chunk IDs and fire-and-forget enqueues per-turn eval jobs.

- `router.py`
  - Intent router for user queries.
  - Uses keyword fast-path + Groq JSON classification.
  - Returns a `RetrievalStrategy` used by `paperchat` to alter retrieval behavior for explain/summary/compare intents.

- `evals.py`
  - Evaluation utilities and execution.
  - Implements citation extraction heuristics.
  - Runs per-turn eval (`run_eval`) with parallel judge calls and retrieval metrics.
  - Contains synthetic eval-question generation used by async jobs.

## Design intent

- `app.ai` is the only place where LLM calls and prompt execution happen.
- Non-AI modules (`main.py`, `jobs.py`, `worker.py`) orchestrate and persist but avoid embedding model logic.
- This separation keeps future frontend/backend boundaries cleaner and makes AI iteration independent.

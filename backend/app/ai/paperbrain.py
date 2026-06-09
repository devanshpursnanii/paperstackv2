"""Paperbrain retrieval graph for Paperstack.

Nodes:
1. refine_query
2. fetch_and_score
3. check_threshold
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Literal, TypedDict

import arxiv
import httpx
from langgraph.graph import END, StateGraph
from langsmith import trace
from sentence_transformers import SentenceTransformer

from app import config, env
from app.exceptions import ArxivError, EmbeddingError, JobError, LLMError, RateLimitError
from app.ai.prompts import QUERY_REFINEMENT_PROMPT
from app.schemas import PaperResult


_GROQ_MODEL = config.GROQ_LLM_MODEL
_GROQ_KEYS: list[str] = list(env.GROQ_API_KEYS)

_GROQ_KEY_USAGE: dict[str, int] = {k: 0 for k in _GROQ_KEYS}
_GROQ_KEY_CURSOR = 0
_GROQ_TIMEOUT_SECONDS = 45

_ARXIV_RATE_LIMIT = config.ARXIV_RATE_LIMIT
_SIMILARITY_THRESHOLD = config.SIMILARITY_THRESHOLD
_MAX_PAPERS = config.MAX_PAPERS
_MIN_DISPLAY_PAPERS = 8
_EMBEDDING_MODEL = config.EMBEDDING_MODEL

_ARXIV_SEMAPHORE = asyncio.Semaphore(_ARXIV_RATE_LIMIT)
_PDF_DELAY_SECONDS = 1.0
_PDF_DELAY_LOCK = asyncio.Lock()
_PDF_LAST_REQUEST_AT = 0.0

_EMBEDDER: SentenceTransformer | None = None


class PaperbrainState(TypedDict):
    original_query: str
    refined_query: str
    feedback: str
    retry_count: int
    papers: list[PaperResult]
    passing_papers: list[PaperResult]


def _get_next_groq_key() -> str:
    global _GROQ_KEY_CURSOR
    if not _GROQ_KEYS:
        raise LLMError("No Groq API key configured in GROQ_API_KEYS or GROQ_API_KEY.")
    key = _GROQ_KEYS[_GROQ_KEY_CURSOR % len(_GROQ_KEYS)]
    _GROQ_KEY_CURSOR = (_GROQ_KEY_CURSOR + 1) % len(_GROQ_KEYS)
    return key


def _increment_groq_key_usage(key: str) -> None:
    _GROQ_KEY_USAGE[key] = _GROQ_KEY_USAGE.get(key, 0) + 1


def _extract_response_text(payload: Any) -> str:
    try:
        choices = payload.get("choices", [])
        if not choices:
            raise LLMError("Groq response had no choices.")
        content = choices[0].get("message", {}).get("content", "")
        if not isinstance(content, str) or not content.strip():
            raise LLMError("Groq response content was empty.")
        return content.strip()
    except AttributeError as exc:
        raise LLMError("Unexpected Groq response format.") from exc


async def _groq_request(prompt: str, api_key: str) -> str:
    url = "https://api.groq.com/openai/v1/chat/completions"
    payload = {
        "model": _GROQ_MODEL,
        "messages": [
            {"role": "system", "content": "Refine academic search queries with concise output."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "max_tokens": 128,
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=_GROQ_TIMEOUT_SECONDS) as client:
            response = await client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise LLMError("Groq request timed out.", retry_after=10) from exc
    except httpx.HTTPError as exc:
        raise LLMError(f"Groq request failed: {exc}") from exc

    if response.status_code == 429:
        raise RateLimitError("Groq rate limited request.", retry_after=5)
    if response.status_code >= 400:
        raise LLMError(f"Groq HTTP error {response.status_code}: {response.text}")

    data = response.json()
    return _extract_response_text(data)


async def _call_groq_with_rotation(prompt: str) -> str:
    attempts = max(len(_GROQ_KEYS), 1)
    last_error: Exception | None = None

    for _ in range(attempts):
        key = _get_next_groq_key()
        _increment_groq_key_usage(key)

        try:
            return await _groq_request(prompt, key)
        except RateLimitError as exc:
            last_error = exc
            continue
        except LLMError as exc:
            if "timed out" in str(exc).lower():
                await asyncio.sleep(10)
                try:
                    return await _groq_request(prompt, key)
                except Exception as second_exc:
                    last_error = second_exc
                    continue
            last_error = exc
            break

    if isinstance(last_error, RateLimitError):
        raise RateLimitError("All Groq keys were rate limited.", retry_after=10) from last_error
    if last_error:
        raise LLMError(f"Groq refinement failed: {last_error}") from last_error
    raise LLMError("Groq refinement failed with unknown error.")


def _get_embedder() -> SentenceTransformer:
    global _EMBEDDER
    if _EMBEDDER is None:
        try:
            _EMBEDDER = SentenceTransformer(_EMBEDDING_MODEL)
        except Exception as exc:
            raise EmbeddingError(f"Failed to load embedding model: {exc}") from exc
    return _EMBEDDER


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    try:
        import math

        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a))
        nb = math.sqrt(sum(y * y for y in b))
        if na == 0.0 or nb == 0.0:
            return 0.0
        return dot / (na * nb)
    except Exception as exc:
        raise EmbeddingError(f"Cosine similarity computation failed: {exc}") from exc


def _fallback_keyword_query(query: str) -> str:
    tokens = []
    for token in query.lower().replace("-", " ").split():
        cleaned = "".join(ch for ch in token if ch.isalnum())
        if len(cleaned) >= 4 and cleaned not in {"with", "from", "that", "this", "into", "using"}:
            tokens.append(cleaned)
    unique = []
    seen = set()
    for t in tokens:
        if t not in seen:
            seen.add(t)
            unique.append(t)
    if not unique:
        return query
    return " OR ".join(unique[:6])


async def _touch_pdf_cdn(pdf_url: str) -> None:
    global _PDF_LAST_REQUEST_AT
    async with _ARXIV_SEMAPHORE:
        async with _PDF_DELAY_LOCK:
            now = time.monotonic()
            wait_for = _PDF_DELAY_SECONDS - (now - _PDF_LAST_REQUEST_AT)
            if wait_for > 0:
                await asyncio.sleep(wait_for)
            _PDF_LAST_REQUEST_AT = time.monotonic()

        try:
            async with httpx.AsyncClient(timeout=15) as client:
                await client.head(pdf_url)
        except Exception:
            return


async def refine_query(state: PaperbrainState) -> PaperbrainState:
    try:
        prompt = QUERY_REFINEMENT_PROMPT.format(
            user_query=state["original_query"],
            conversation_context=state.get("feedback", ""),
            domain_hint="scientific research papers",
        )
        refined = await _call_groq_with_rotation(prompt)
        refined_lines = [line.strip() for line in refined.splitlines() if line.strip()]
        refined = refined_lines[0] if refined_lines else ""
        if refined.lower() == "<think>":
            refined = ""
        refined = refined.strip("\"'` ") if refined else state["original_query"]
        return {**state, "refined_query": refined}
    except (LLMError, RateLimitError):
        raise
    except Exception as exc:
        raise LLMError(f"Query refinement failed: {exc}") from exc


async def fetch_and_score(state: PaperbrainState) -> PaperbrainState:
    try:
        refined_query = state["refined_query"] or state["original_query"]
        original_query = state["original_query"]

        def _fetch_results(query_text: str) -> list[arxiv.Result]:
            client = arxiv.Client(page_size=20, delay_seconds=1.0, num_retries=2)
            search = arxiv.Search(
                query=query_text,
                max_results=20,
                sort_by=arxiv.SortCriterion.Relevance,
            )
            return list(client.results(search))

        fallback_query = _fallback_keyword_query(original_query)
        candidate_queries: list[str] = [refined_query]
        if original_query not in candidate_queries:
            candidate_queries.append(original_query)
        if fallback_query not in candidate_queries:
            candidate_queries.append(fallback_query)

        results: list[arxiv.Result] = []
        selected_query = refined_query
        async with _ARXIV_SEMAPHORE:
            for candidate in candidate_queries:
                results = await asyncio.to_thread(_fetch_results, candidate)
                if results:
                    selected_query = candidate
                    break
        refined_query = selected_query

        if not results:
            raise ArxivError("No arXiv results found for refined, original, or fallback keyword query.")

        embedder = _get_embedder()
        query_vec = await asyncio.to_thread(
            lambda: embedder.encode(refined_query, normalize_embeddings=True).tolist()
        )

        async def _score_one(result: arxiv.Result) -> PaperResult:
            text = f"{result.title}\n\n{result.summary}"
            vec = await asyncio.to_thread(
                lambda: embedder.encode(text, normalize_embeddings=True).tolist()
            )
            score = _cosine_similarity(query_vec, vec)

            published = result.published.date().isoformat() if result.published else ""
            paper = PaperResult(
                arxiv_id=result.get_short_id(),
                title=result.title,
                authors=[a.name for a in result.authors],
                pdf_url=result.pdf_url or "",
                published_date=published,
                similarity_score=float(score),
                refined_query_used=refined_query,
            )

            if paper.pdf_url:
                await _touch_pdf_cdn(paper.pdf_url)

            return paper

        scored = await asyncio.gather(*[_score_one(r) for r in results])
        scored.sort(key=lambda p: p.similarity_score, reverse=True)

        return {**state, "papers": scored}
    except EmbeddingError:
        raise
    except Exception as exc:
        if isinstance(exc, ArxivError):
            raise
        raise ArxivError(f"Failed to fetch and score arXiv papers: {exc}") from exc


def check_threshold(state: PaperbrainState) -> PaperbrainState:
    try:
        papers = state.get("papers", [])
        passing = [p for p in papers if p.similarity_score >= _SIMILARITY_THRESHOLD]

        feedback = state.get("feedback", "")
        retry_count = state.get("retry_count", 0)

        # Retry only when retrieval itself is too sparse; final display is always top-N by score.
        if len(papers) < _MIN_DISPLAY_PAPERS and retry_count < 3:
            retry_count += 1
            feedback_line = (
                f"\nRetry {retry_count}: Only {len(papers)} papers retrieved. "
                "Refine for broader recall."
            )
            return {
                **state,
                "retry_count": retry_count,
                "feedback": (feedback + feedback_line).strip(),
                "passing_papers": passing,
            }

        # Product requirement: always show top papers by similarity regardless of threshold.
        final_list = papers[:_MAX_PAPERS]
        return {**state, "passing_papers": final_list}
    except Exception as exc:
        raise JobError(f"Threshold check failed: {exc}") from exc


def _should_retry(state: PaperbrainState) -> str:
    papers = state.get("papers", [])
    if len(papers) < _MIN_DISPLAY_PAPERS and state.get("retry_count", 0) < 3:
        return "retry"
    return "done"


def build_graph() -> Any:
    graph = StateGraph(PaperbrainState)
    graph.add_node("refine_query", refine_query)
    graph.add_node("fetch_and_score", fetch_and_score)
    graph.add_node("check_threshold", check_threshold)

    graph.set_entry_point("refine_query")
    graph.add_edge("refine_query", "fetch_and_score")
    graph.add_edge("fetch_and_score", "check_threshold")
    graph.add_conditional_edges(
        "check_threshold",
        _should_retry,
        {
            "retry": "refine_query",
            "done": END,
        },
    )

    return graph.compile()


async def run_search(
    query: str,
    search_mode: Literal["all", "title", "author"] = "all",
) -> list[PaperResult]:
    return await run_search_with_mode(query=query, search_mode=search_mode)


def _build_arxiv_query(raw_query: str, search_mode: Literal["all", "title", "author"]) -> str:
    q = raw_query.strip()
    if search_mode == "title":
        return f'ti:"{q}"'
    if search_mode == "author":
        return f'au:"{q}"'
    return q


def _looks_poor_query(query: str) -> bool:
    q = query.strip()
    if len(q) < 3:
        return True
    alnum = "".join(ch for ch in q if ch.isalnum())
    return len(alnum) < 3


def _convert_results_to_papers(results: list[arxiv.Result], refined_query_used: str) -> list[PaperResult]:
    papers: list[PaperResult] = []
    total = max(len(results), 1)
    for idx, result in enumerate(results[:_MAX_PAPERS]):
        published = result.published.date().isoformat() if result.published else ""
        # Keep arXiv order exactly as returned while satisfying schema.
        order_score = 1.0 - (idx / total)
        papers.append(
            PaperResult(
                arxiv_id=result.get_short_id(),
                title=result.title,
                authors=[a.name for a in result.authors],
                pdf_url=result.pdf_url or "",
                published_date=published,
                similarity_score=float(order_score),
                refined_query_used=refined_query_used,
            )
        )
    return papers


def _fetch_arxiv_results_sync(query_text: str) -> list[arxiv.Result]:
    client = arxiv.Client(page_size=10, delay_seconds=1.0, num_retries=2)
    search = arxiv.Search(
        query=query_text,
        max_results=10,
        sort_by=arxiv.SortCriterion.Relevance,
    )
    return list(client.results(search))


async def run_search_with_mode(
    query: str,
    search_mode: Literal["all", "title", "author"] = "all",
) -> list[PaperResult]:
    original_query = query.strip()
    if not original_query:
        return []

    direct_query = _build_arxiv_query(original_query, search_mode)

    # Primary path: pass the user query directly to arXiv and return top results as-is.
    try:
        with trace("paperbrain_direct_arxiv_search"):
            async with _ARXIV_SEMAPHORE:
                results = await asyncio.to_thread(_fetch_arxiv_results_sync, direct_query)
        if results:
            return _convert_results_to_papers(results, refined_query_used=direct_query)
    except Exception:
        # Fall back below when direct query fails.
        pass

    # Minimal fallback: only rewrite when direct search fails or query quality is poor.
    if not _looks_poor_query(original_query):
        return []

    try:
        prompt = QUERY_REFINEMENT_PROMPT.format(
            user_query=original_query,
            conversation_context="",
            domain_hint="scientific research papers",
        )
        rewritten = await _call_groq_with_rotation(prompt)
        rewritten_line = next((line.strip() for line in rewritten.splitlines() if line.strip()), "")
        rewritten_query = rewritten_line.strip("\"'` ") or original_query

        with trace("paperbrain_rewrite_fallback_search"):
            async with _ARXIV_SEMAPHORE:
                rewritten_results = await asyncio.to_thread(_fetch_arxiv_results_sync, rewritten_query)
        return _convert_results_to_papers(rewritten_results, refined_query_used=rewritten_query)
    except Exception:
        return []


# Backward-compatible alias for previously used entrypoint name.
run_pipeline = run_search


if __name__ == "__main__":
    test_query = "transformer attention mechanisms for long sequences"

    async def _main() -> None:
        state: PaperbrainState = {
            "original_query": test_query,
            "refined_query": "",
            "feedback": "",
            "retry_count": 0,
            "papers": [],
            "passing_papers": [],
        }

        papers = await run_search(test_query)
        fetched = papers

        print(f"Results for query: {test_query}")
        print(f"Total papers fetched: {len(fetched)}")
        print(f"Total papers returned: {len(papers)}")
        if fetched:
            top_scores = [f"{p.similarity_score:.4f}" for p in fetched[:20]]
            print("Top scores:", ", ".join(top_scores))
        for idx, paper in enumerate(papers[:10], start=1):
            print(f"{idx:02d}. {paper.title} | similarity={paper.similarity_score:.4f}")

    asyncio.run(_main())

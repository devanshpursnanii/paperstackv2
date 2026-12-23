"""Intent router for Paperstack query planning.

Design note:
We keep three pre-initialized Groq clients (one per intent lane) so the hot path
avoids per-call client construction overhead. A lightweight keyword fast-path
selects the lane first, then a constrained LLM JSON classification finalizes intent.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

from groq import AsyncGroq

from app import config, env
from app.ai.prompts import INTENT_CLASSIFICATION_PROMPT
from app.schemas import IntentType, PaperResult, RetrievalStrategy

logger = logging.getLogger(__name__)


_SUMMARY_CLIENT = AsyncGroq(api_key=env.GROQ_KEY_SUMMARY) if env.GROQ_KEY_SUMMARY else None
_COMPARE_CLIENT = AsyncGroq(api_key=env.GROQ_KEY_COMPARE) if env.GROQ_KEY_COMPARE else None
_EXPLAIN_CLIENT = AsyncGroq(api_key=env.GROQ_KEY_EXPLAIN) if env.GROQ_KEY_EXPLAIN else None


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", text.lower())).strip()


def _keyword_lane(query: str) -> IntentType:
    q = query.lower()
    summary_hits = ("summarise", "summarize", "overview", "key findings")
    compare_hits = ("compare", "versus", "vs", "difference between")
    if any(k in q for k in summary_hits):
        return IntentType.summary
    if any(k in q for k in compare_hits):
        return IntentType.compare
    return IntentType.explain


def _client_for(intent: IntentType) -> tuple[AsyncGroq | None, str]:
    if intent == IntentType.summary:
        return _SUMMARY_CLIENT, config.GROQ_ROUTER_MODEL_SUMMARY
    if intent == IntentType.compare:
        return _COMPARE_CLIENT, config.GROQ_ROUTER_MODEL_COMPARE
    return _EXPLAIN_CLIENT, config.GROQ_ROUTER_MODEL_EXPLAIN


def _map_intent(raw: str, fallback: IntentType) -> IntentType:
    val = (raw or "").strip().lower()
    if val == IntentType.summary.value:
        return IntentType.summary
    if val == IntentType.compare.value:
        return IntentType.compare
    if val == IntentType.explain.value:
        return IntentType.explain
    return fallback


def _resolve_referenced_papers(refs: list[str], session_papers: list[PaperResult]) -> list[str]:
    if not refs:
        return []

    scored: dict[str, float] = {}
    norm_titles = [(p.arxiv_id, p.title, _normalize(p.title)) for p in session_papers]

    for ref in refs:
        r = _normalize(str(ref))
        if not r:
            continue
        r_tokens = set(r.split())
        for arxiv_id, _title, norm_t in norm_titles:
            if not norm_t:
                continue
            score = 0.0
            if r in norm_t or norm_t in r:
                score += 2.0
            t_tokens = set(norm_t.split())
            if r_tokens and t_tokens:
                overlap = len(r_tokens & t_tokens) / max(len(r_tokens), 1)
                score += overlap
            if score > 0:
                scored[arxiv_id] = max(scored.get(arxiv_id, 0.0), score)

    return [k for k, _ in sorted(scored.items(), key=lambda kv: kv[1], reverse=True)]


def _strategy_for(intent: IntentType, target_ids: list[str]) -> RetrievalStrategy:
    if intent == IntentType.summary:
        return RetrievalStrategy(
            intent=intent,
            top_k=config.ROUTER_TOP_K_SUMMARY,
            per_paper_k=config.ROUTER_PER_PAPER_K_SUMMARY,
            target_paper_ids=target_ids,
            prefer_contiguous=True,
        )
    if intent == IntentType.compare:
        return RetrievalStrategy(
            intent=intent,
            top_k=config.ROUTER_TOP_K_COMPARE,
            per_paper_k=config.ROUTER_PER_PAPER_K_COMPARE,
            target_paper_ids=target_ids,
            prefer_contiguous=False,
        )
    return RetrievalStrategy(
        intent=IntentType.explain,
        top_k=config.ROUTER_TOP_K_EXPLAIN,
        per_paper_k=config.ROUTER_PER_PAPER_K_EXPLAIN,
        target_paper_ids=target_ids,
        prefer_contiguous=True,
    )


async def _groq_classify(
    query: str,
    lane_intent: IntentType,
    session_papers: list[PaperResult],
) -> dict[str, Any]:
    client, model = _client_for(lane_intent)
    if client is None:
        raise RuntimeError("Groq router client not configured for lane")

    session_titles = ", ".join([p.title for p in session_papers]) if session_papers else "No session papers"
    prompt = INTENT_CLASSIFICATION_PROMPT.format(query=query, session_titles=session_titles)

    async def _call() -> Any:
        return await client.chat.completions.create(
            model=model,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": "Classify query intent and return strict JSON."},
                {"role": "user", "content": prompt},
            ],
        )

    resp = await asyncio.wait_for(_call(), timeout=config.ROUTER_TIMEOUT_SECONDS)
    content = (resp.choices[0].message.content or "").strip()
    return json.loads(content)


async def classify_intent(query: str, session_papers: list[PaperResult]) -> RetrievalStrategy:
    """Classify query intent and return retrieval strategy.

    Never raises on routing failure: returns explain fallback strategy.
    """
    lane = _keyword_lane(query)
    lane_default = _strategy_for(lane, [])
    client, model = _client_for(lane)
    if client is None:
        # Keep router non-blocking and testable even when keys are not configured.
        return lane_default

    try:
        payload = await _groq_classify(query=query, lane_intent=lane, session_papers=session_papers)

        intent = _map_intent(str(payload.get("intent", "")), lane)
        refs = payload.get("referenced_papers") or []
        if not isinstance(refs, list):
            refs = []

        target_ids = _resolve_referenced_papers([str(r) for r in refs], session_papers)
        return _strategy_for(intent, target_ids)
    except Exception as exc:
        logger.exception(
            "intent_router_fallback",
            extra={"model": model, "lane": lane.value, "error": str(exc)},
        )
        return lane_default


if __name__ == "__main__":
    import asyncio as _asyncio

    fake_papers = [
        PaperResult(
            arxiv_id="1706.03762",
            title="Attention Is All You Need",
            authors=["A"],
            pdf_url="https://arxiv.org/pdf/1706.03762",
            published_date="2017-06-12",
            similarity_score=0.9,
            refined_query_used="test",
        ),
        PaperResult(
            arxiv_id="2005.11401",
            title="Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
            authors=["B"],
            pdf_url="https://arxiv.org/pdf/2005.11401",
            published_date="2020-05-22",
            similarity_score=0.88,
            refined_query_used="test",
        ),
    ]

    queries = [
        "Explain cross-attention in simple terms",
        "Compare Attention Is All You Need versus RAG paper",
        "Give me an overview and key findings from these papers",
    ]

    async def _main() -> None:
        for q in queries:
            strat = await classify_intent(q, fake_papers)
            print(q)
            print(strat.model_dump())
            print("-")

    _asyncio.run(_main())

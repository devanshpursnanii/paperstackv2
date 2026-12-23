"""Async evaluation system for Paperstack."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

from groq import AsyncGroq

from app import config, env
from app.ai.prompts import (
    EVAL_CITATION_ACCURACY_PROMPT,
    EVAL_GROUNDEDNESS_PROMPT,
    EVAL_INTENT_FULFILLMENT_PROMPT,
)
from app.schemas import EvalResult, IntentType

logger = logging.getLogger(__name__)

_OVERLAP_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "for", "from",
    "has", "have", "in", "into", "is", "it", "its", "of", "on", "or", "that", "the",
    "their", "this", "to", "was", "were", "with",
}


def _content_tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9][a-z0-9_+-]*", (text or "").lower())
        if token not in _OVERLAP_STOPWORDS
    }


_JUDGE_CLIENT = AsyncGroq(api_key=env.GROQ_KEY_JUDGE) if env.GROQ_KEY_JUDGE else None


def _clamp01(value: float | None) -> float | None:
    if value is None:
        return None
    return max(0.0, min(1.0, float(value)))


def _to_chunk_dict(chunk: Any) -> dict[str, Any]:
    if isinstance(chunk, dict):
        return chunk

    out: dict[str, Any] = {}
    node_id = getattr(chunk, "node_id", None)
    if node_id:
        out["node_id"] = str(node_id)

    metadata = getattr(chunk, "metadata", None)
    if isinstance(metadata, dict):
        out["metadata"] = metadata

    text = getattr(chunk, "text", None)
    if text is not None:
        out["text"] = str(text)

    if hasattr(chunk, "node"):
        node = getattr(chunk, "node")
        nid = getattr(node, "node_id", None)
        if nid and "node_id" not in out:
            out["node_id"] = str(nid)
        nmeta = getattr(node, "metadata", None)
        if isinstance(nmeta, dict) and "metadata" not in out:
            out["metadata"] = nmeta

    return out


def extract_cited_chunk_ids(response_text: str, retrieved_chunks) -> list[str]:
    """Best-effort citation extraction from model response.

    Heuristic strategy:
    1. Direct chunk id matching: if response contains explicit node_id/cite markers.
    2. Title+page matching: if response mentions a retrieved title fragment and page number.
    3. Returns only confidently matched chunk ids; empty list if nothing reliable found.
    """
    text = response_text or ""
    lower = text.lower()

    norm_chunks = [_to_chunk_dict(c) for c in (retrieved_chunks or [])]
    matched: list[str] = []

    # 1) Direct chunk-id matching.
    for c in norm_chunks:
        cid = str(c.get("node_id") or "").strip()
        if cid and cid.lower() in lower:
            matched.append(cid)

    # Also detect patterns like [cite: chunk_001, chunk_003]
    for m in re.findall(r"chunk[_\-:]?\d+", lower):
        for c in norm_chunks:
            cid = str(c.get("node_id") or "").strip().lower()
            if cid and m in cid:
                matched.append(str(c.get("node_id")))

    # 2) Title+page matching.
    page_mentions = {int(p) for p in re.findall(r"(?:p\.?|page)\s*(\d+)", lower)}
    for c in norm_chunks:
        metadata = c.get("metadata") or {}
        title = str(metadata.get("title") or metadata.get("paper_title") or "").strip().lower()
        page = metadata.get("page")
        cid = str(c.get("node_id") or "").strip()
        if not cid:
            continue

        title_hit = bool(title and title in lower)
        page_hit = False
        try:
            if page is not None:
                page_hit = int(page) in page_mentions
        except Exception:
            page_hit = False

        if title_hit and page_hit:
            matched.append(cid)

    # Deduplicate, preserve order.
    seen = set()
    out = []
    for cid in matched:
        if cid not in seen:
            seen.add(cid)
            out.append(cid)
    return out


async def _judge_score(prompt: str) -> float | None:
    if _JUDGE_CLIENT is None:
        logger.warning("eval_judge_missing_key")
        return None

    async def _call() -> Any:
        return await _JUDGE_CLIENT.chat.completions.create(
            model=config.GROQ_JUDGE_MODEL,
            temperature=0.0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": "Return strict JSON with key score."},
                {"role": "user", "content": prompt},
            ],
        )

    try:
        response = await asyncio.wait_for(_call(), timeout=config.EVAL_JUDGE_TIMEOUT_SECONDS)
        content = (response.choices[0].message.content or "").strip()
        data = json.loads(content)
        score = data.get("score")
        if score is None:
            return None
        bounded = _clamp01(float(score))
        if bounded is None:
            return None
        # Keep model-as-judge values aligned with the anchored rubric and avoid
        # displaying unsupported decimal precision in the metrics UI.
        return min((0.0, 0.25, 0.5, 0.75, 1.0), key=lambda anchor: abs(anchor - bounded))
    except Exception as exc:
        logger.exception(
            "eval_judge_failed",
            extra={"model": config.GROQ_JUDGE_MODEL, "error": str(exc)},
        )
        return None


async def run_eval(
    session_id: str,
    message_index: int,
    query: str,
    response: str,
    retrieved_chunks,
    cited_chunk_ids: list[str],
    intent: IntentType,
    rag_config_id: str | None,
) -> EvalResult:
    """Run two-layer async eval.

    Layer 1: 3 parallel Groq rubric judges (fail-open to None).
    Layer 2: deterministic retrieval metrics with no API calls.
    """
    chunk_dicts = [_to_chunk_dict(c) for c in (retrieved_chunks or [])]
    retrieved_ids = [str(c.get("node_id")) for c in chunk_dicts if c.get("node_id")]

    # If caller did not provide cited ids, try extraction from response text.
    effective_cited_ids = list(cited_chunk_ids or [])
    if not effective_cited_ids:
        effective_cited_ids = extract_cited_chunk_ids(response, chunk_dicts)

    retrieved_chunks_text = "\n\n".join(
        [f"[{c.get('node_id','')}] {str(c.get('text') or '')[:500]}" for c in chunk_dicts]
    )

    groundedness_prompt = EVAL_GROUNDEDNESS_PROMPT.format(
        query=query,
        response=response,
        retrieved_chunks=retrieved_chunks_text,
    )
    citation_accuracy_prompt = EVAL_CITATION_ACCURACY_PROMPT.format(
        response=response,
        cited_chunk_ids=effective_cited_ids,
        retrieved_chunk_ids=retrieved_ids,
    )
    intent_fulfillment_prompt = EVAL_INTENT_FULFILLMENT_PROMPT.format(
        intent=intent.value if isinstance(intent, IntentType) else str(intent),
        query=query,
        response=response,
    )

    g_task = _judge_score(groundedness_prompt)
    c_task = _judge_score(citation_accuracy_prompt)
    i_task = _judge_score(intent_fulfillment_prompt)
    groundedness, citation_accuracy, intent_fulfillment = await asyncio.gather(g_task, c_task, i_task)

    context_text = "\n".join(str(c.get("text") or "") for c in chunk_dicts)
    answer_text = re.split(r"(?im)^Sources:\s*", response or "", maxsplit=1)[0]
    answer_tokens = _content_tokens(answer_text)
    context_tokens = _content_tokens(context_text)
    overlap = len(answer_tokens & context_tokens) / max(len(answer_tokens), 1)
    utilisation = len(set(effective_cited_ids) & set(retrieved_ids)) / max(len(chunk_dicts), 1)

    return EvalResult(
        session_id=session_id,
        message_index=message_index,
        query=query,
        response=response,
        intent=intent,
        rag_config_id=rag_config_id,
        groundedness=groundedness,
        citation_accuracy=citation_accuracy,
        intent_fulfillment=intent_fulfillment,
        retrieval_answer_overlap=_clamp01(overlap) or 0.0,
        context_utilisation=_clamp01(utilisation) or 0.0,
    )

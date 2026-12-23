"""PaperChat RAG pipeline using Supabase-persisted chunks with intent routing and async evals."""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import uuid
from io import BytesIO
from time import perf_counter
from typing import Any

import httpx
from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from langchain_google_genai import ChatGoogleGenerativeAI
from langsmith import trace
from pydantic import ValidationError
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer

from app import config, database, env
from app.ai import evals, router
from app.exceptions import JobError, LLMError, RateLimitError
from app.ai.prompts import CITATION_FORMAT_INSTRUCTIONS, PAPERCHAT_SYSTEM_PROMPT
from app.schemas import ChatResponse, IntentType, LLMLog, PaperResult, RagConfig, RetrievalStrategy


_embedder: SentenceTransformer | None = None
_redis_pool: ArqRedis | None = None


def _get_embedder() -> SentenceTransformer:
    global _embedder
    if _embedder is None:
        _embedder = SentenceTransformer(config.EMBEDDING_MODEL)
    return _embedder


async def _get_redis_pool() -> ArqRedis:
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = await create_pool(RedisSettings.from_dsn(env.REDIS_URL))
    return _redis_pool


def _gemini_keys() -> list[str]:
    return list(env.GEMINI_API_KEYS)


_GEMINI_KEYS: list[str] = _gemini_keys()
_GEMINI_KEY_USAGE: dict[str, int] = {k: 0 for k in _GEMINI_KEYS}
_GEMINI_KEY_CURSOR = 0


def _next_gemini_key() -> str:
    global _GEMINI_KEY_CURSOR
    if not _GEMINI_KEYS:
        raise LLMError("No Gemini API key configured.")
    key = _GEMINI_KEYS[_GEMINI_KEY_CURSOR % len(_GEMINI_KEYS)]
    _GEMINI_KEY_CURSOR = (_GEMINI_KEY_CURSOR + 1) % len(_GEMINI_KEYS)
    return key


def _increment_key_usage(key: str) -> None:
    _GEMINI_KEY_USAGE[key] = _GEMINI_KEY_USAGE.get(key, 0) + 1


async def _load_pdf_pages(pdf_url: str) -> list[dict[str, Any]]:
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.get(pdf_url)
            resp.raise_for_status()
            pdf_bytes = resp.content
    except Exception as exc:
        raise JobError(f"Failed to download PDF {pdf_url}: {exc}") from exc

    try:
        reader = PdfReader(BytesIO(pdf_bytes))
        pages: list[dict[str, Any]] = []
        for idx, page in enumerate(reader.pages, start=1):
            text = _sanitize_text((page.extract_text() or "")).strip()
            if _looks_like_reference_page(text):
                break
            if text:
                pages.append({"page": idx, "text": text})
        return pages
    except Exception as exc:
        raise JobError(f"Failed to parse PDF {pdf_url}: {exc}") from exc


def _chunk_text(text: str, chunk_size: int, overlap: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    chunk_size = max(64, chunk_size)
    overlap = min(max(0, overlap), chunk_size - 1)
    step = chunk_size - overlap
    chunks: list[str] = []
    i = 0
    while i < len(words):
        part = words[i : i + chunk_size]
        if part:
            chunks.append(" ".join(part))
        i += step
    return chunks


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _lexical_score(query: str, text: str) -> float:
    q = {t.lower() for t in query.split() if t.strip()}
    if not q:
        return 0.0
    d = {t.lower() for t in text.split() if t.strip()}
    if not d:
        return 0.0
    inter = len(q & d)
    return inter / max(len(q), 1)


def _sanitize_text(value: str) -> str:
    # Postgres rejects NUL bytes in text; strip them from extracted PDF text.
    return value.replace("\x00", "")


def _normalize_for_match(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", value.lower())).strip()


def _looks_like_reference_page(text: str) -> bool:
    lower = _sanitize_text(text).lower()
    head = lower[:800]
    if re.search(r"(^|\n)\s*(references|bibliography)\s*(\n|$)", head):
        return True
    citation_like = len(re.findall(r"\[[0-9]{1,3}\]", lower))
    author_year = len(re.findall(r"\([a-z][a-z\-]+(?: et al\.)?,\s*(?:19|20)\d{2}\)", lower))
    if "references" in head and (citation_like > 8 or author_year > 8):
        return True
    if "bibliography" in head and (citation_like > 8 or author_year > 8):
        return True
    return False


def _strip_model_citation_text(answer: str) -> str:
    cleaned = re.sub(r"\n\s*Sources:\s*[\s\S]*$", "", answer, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"\s*\[[^\[\]]*(?:\b(?:19|20)\d{2}\b|p\.\s*\d+)[^\[\]]*\]",
        "",
        cleaned,
    )
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _strip_code_fences(text: str) -> str:
    if text.startswith("```"):
        parts = text.split("```", 2)
        if len(parts) >= 2:
            return parts[1].strip()
    return text


def _extract_json_object(text: str) -> dict[str, Any] | None:
    raw = _strip_code_fences(text.strip())
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass

    match = re.search(r"\{[\s\S]*\}", raw)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        return None
    return None


def _append_llm_debug(kind: str, model: str, response_text: str) -> None:
    log_dir = os.path.join(os.path.dirname(__file__), "..", "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, f"gemini_{kind}_raw.txt")
    with open(log_path, "a", encoding="utf-8") as handle:
        handle.write("=== GEMINI RESPONSE ===\n")
        handle.write(f"model: {model}\n")
        handle.write(response_text.strip() + "\n\n")


def _normalize_arxiv_id(value: str) -> str:
    raw = value.strip()
    if not raw:
        return ""
    raw = raw.split("/")[-1].replace(".pdf", "")
    match = re.match(r"^(\d{4}\.\d{4,5})(v\d+)?$", raw)
    if match:
        return match.group(1)
    return raw


def _enforce_citation_constraints(citations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in citations:
        item = dict(c)
        page = item.get("page")
        if isinstance(page, str) and page.isdigit():
            item["page"] = int(page)
        elif page is None:
            item["page"] = None
        out.append(item)
    return out


def _normalize_citations(
    citations: list[dict[str, Any]],
    source_to_title: dict[str, str],
) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for c in citations:
        item = dict(c)
        title = item.get("title") or item.get("paper_title") or ""
        if not title:
            source = str(item.get("source") or "")
            title = source_to_title.get(source, "")
        item["title"] = title or "Unknown"

        page = item.get("page")
        if isinstance(page, str) and page.isdigit():
            item["page"] = int(page)
        elif page is None:
            item["page"] = None

        normalized.append(item)
    return normalized


def _filter_citations_to_allowed_titles(
    citations: list[dict[str, Any]],
    allowed_titles: set[str],
) -> list[dict[str, Any]]:
    filtered: list[dict[str, Any]] = []
    seen = set()
    for citation in citations:
        title = _normalize_for_match(str(citation.get("title") or ""))
        if not title or title not in allowed_titles:
            continue
        page = citation.get("page")
        key = (title, page)
        if key in seen:
            continue
        seen.add(key)
        filtered.append(citation)
    return filtered


def _format_inline_citation(item: dict[str, Any]) -> str:
    title = str(item.get("title") or "Unknown")
    page = item.get("page")
    if page is None:
        return f"[{title}]"
    return f"[{title}, p. {page}]"


def _inject_inline_citations(answer: str, citations: list[dict[str, Any]]) -> str:
    if not answer or not citations:
        return answer

    inline_refs = [_format_inline_citation(c) for c in citations]
    if any(ref in answer for ref in inline_refs):
        return answer

    unique_refs = []
    seen = set()
    for ref in inline_refs:
        if ref in seen:
            continue
        seen.add(ref)
        unique_refs.append(ref)

    if not unique_refs:
        return answer

    return f"{answer}\n\nSources: {', '.join(unique_refs)}"


def _fallback_citations_from_rows(
    rows: list[dict[str, Any]],
    source_to_title: dict[str, str],
    limit: int,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen = set()
    for row in rows:
        source = str(row.get("source") or "")
        title = source_to_title.get(source, source or "Unknown")
        page = row.get("page")
        if isinstance(page, str) and page.isdigit():
            page = int(page)
        key = (title, page)
        if key in seen:
            continue
        seen.add(key)
        out.append({"title": title, "page": page if page is not None else None})
        if len(out) >= limit:
            break
    return out


def _to_strategy_dict(strategy: RetrievalStrategy) -> dict[str, Any]:
    payload = strategy.model_dump()
    payload["intent"] = strategy.intent.value
    return payload


def _chunk_identifier(row: dict[str, Any]) -> str:
    # Supabase rows use `id`; `node_id` is only present on LlamaIndex-style rows.
    node_id = row.get("node_id") or row.get("id")
    if not node_id:
        node_id = f"{row.get('paper_id', 'paper')}:{row.get('chunk_index', 'chunk')}"
    return str(node_id)


def _serialize_retrieved_chunk(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "node_id": _chunk_identifier(row),
        "text": str(row.get("chunk_text") or ""),
        "metadata": {
            "title": row.get("title"),
            "paper_title": row.get("title"),
            "page": row.get("page"),
            "section": row.get("section"),
            "source": row.get("source"),
            "paper_id": row.get("paper_id"),
            "arxiv_id": row.get("arxiv_id"),
        },
    }


def _enrich_scored_rows(
    chunks: list[dict[str, Any]],
    papers_by_id: dict[str, dict[str, Any]],
    query_vec: list[float],
    semantic_weight: float,
    bm25_weight: float,
    query: str,
) -> list[dict[str, Any]]:
    scored: list[dict[str, Any]] = []
    for row in chunks:
        vec = row.get("embedding_json") or []
        if not isinstance(vec, list):
            vec = []
        sem = _cosine(query_vec, vec)
        lex = _lexical_score(query, str(row.get("chunk_text") or ""))
        total = semantic_weight * sem + bm25_weight * lex
        paper_id = str(row.get("paper_id") or "")
        paper = papers_by_id.get(paper_id, {})
        scored.append(
            {
                **row,
                "score": total,
                "paper_id": paper_id,
                "arxiv_id": str(paper.get("arxiv_id") or ""),
                "title": str(paper.get("title") or ""),
                "authors": list(paper.get("authors") or []),
            }
        )
    scored.sort(key=lambda r: float(r.get("score") or 0.0), reverse=True)
    return scored


def _choose_standard_rows(scored: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    seen_papers: set[str] = set()
    for row in scored:
        pid = str(row.get("paper_id") or "")
        if pid and pid not in seen_papers:
            seen_papers.add(pid)
            selected.append(row)
        if len(selected) >= top_k:
            break

    if len(selected) < top_k:
        for row in scored:
            if row in selected:
                continue
            selected.append(row)
            if len(selected) >= top_k:
                break
    return selected


def _interleave_ranked_lists(ranked_lists: list[list[dict[str, Any]]], top_k: int) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    idx = 0
    while len(merged) < top_k:
        progressed = False
        for lst in ranked_lists:
            if idx < len(lst):
                merged.append(lst[idx])
                progressed = True
                if len(merged) >= top_k:
                    break
        if not progressed:
            break
        idx += 1
    return merged


async def retrieve_with_strategy(
    session_id: str,
    query: str,
    strategy: RetrievalStrategy,
    rag_config: RagConfig,
    chunks: list[dict[str, Any]],
    papers: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Retrieve chunks based on intent strategy.

    explain/summary: global hybrid retrieval using strategy.top_k.
    compare: per-paper retrieval merged across target papers.
    """
    if not chunks:
        return []

    papers_by_id = {str(p.get("id")): p for p in papers}
    arxiv_to_paper_id = {_normalize_arxiv_id(str(p.get("arxiv_id") or "")): str(p.get("id")) for p in papers}

    embedder = _get_embedder()
    qvec = await asyncio.to_thread(lambda: embedder.encode(query, normalize_embeddings=True).tolist())
    scored = _enrich_scored_rows(
        chunks=chunks,
        papers_by_id=papers_by_id,
        query_vec=qvec,
        semantic_weight=rag_config.semantic_weight,
        bm25_weight=rag_config.bm25_weight,
        query=query,
    )

    if strategy.intent in (IntentType.explain, IntentType.summary):
        return _choose_standard_rows(scored, strategy.top_k)

    # compare strategy
    target_ids = [arxiv_to_paper_id.get(_normalize_arxiv_id(aid), "") for aid in strategy.target_paper_ids]
    target_ids = [pid for pid in target_ids if pid]

    if not target_ids:
        # If router did not map targets, compare across all papers in the session.
        target_ids = [str(p.get("id")) for p in papers if p.get("id")]

    if not target_ids:
        return _choose_standard_rows(scored, strategy.top_k)

    per_paper_k = strategy.per_paper_k or max(1, math.ceil(strategy.top_k / max(len(target_ids), 1)))

    ranked_lists: list[list[dict[str, Any]]] = []
    for pid in target_ids:
        per_rows = [r for r in scored if str(r.get("paper_id") or "") == pid]
        if per_rows:
            ranked_lists.append(per_rows[:per_paper_k])

    if not ranked_lists:
        return _choose_standard_rows(scored, strategy.top_k)

    merged = _interleave_ranked_lists(ranked_lists, strategy.top_k)
    if len(merged) < strategy.top_k:
        seen_ids = {str(r.get("node_id") or "") for r in merged}
        for row in scored:
            rid = str(row.get("node_id") or "")
            if rid in seen_ids:
                continue
            merged.append(row)
            seen_ids.add(rid)
            if len(merged) >= strategy.top_k:
                break
    return merged


async def ingest_papers(
    pdf_urls: list[str],
    rag_config: RagConfig,
    session_id: str | None = None,
) -> str:
    if not pdf_urls:
        raise JobError("pdf_urls cannot be empty.")
    if len(pdf_urls) > config.MAX_INGEST_PAPERS_PER_SESSION:
        raise JobError(f"At most {config.MAX_INGEST_PAPERS_PER_SESSION} papers are allowed per session.")

    session_id = session_id or str(uuid.uuid4())
    user_id = await database.get_session_user_id(session_id)

    papers = await database.get_papers_for_session(session_id)
    paper_id_by_url: dict[str, str] = {}
    paper_id_by_arxiv: dict[str, str] = {}
    for p in papers:
        url = str(p.get("pdf_url") or "")
        if url:
            paper_id_by_url[url] = str(p["id"])
        arxiv_id = _normalize_arxiv_id(str(p.get("arxiv_id") or ""))
        if arxiv_id:
            paper_id_by_arxiv[arxiv_id] = str(p["id"])

    embedder = _get_embedder()
    chunk_rows: list[dict[str, Any]] = []

    for url in pdf_urls:
        pages = await _load_pdf_pages(url)
        arxiv_id = _normalize_arxiv_id(url)
        paper_id = paper_id_by_url.get(url) or paper_id_by_arxiv.get(arxiv_id)
        if not paper_id and len(papers) == 1:
            paper_id = str(papers[0].get("id"))
        chunk_idx = 0

        for page_obj in pages:
            page_text = page_obj["text"]
            page = int(page_obj["page"])
            chunks = _chunk_text(page_text, rag_config.chunk_size, rag_config.chunk_overlap)
            if not chunks:
                continue

            vectors = await asyncio.to_thread(lambda: embedder.encode(chunks, normalize_embeddings=True).tolist())
            for chunk_text, vec in zip(chunks, vectors):
                chunk_text = _sanitize_text(chunk_text)
                chunk_rows.append(
                    {
                        "user_id": user_id,
                        "session_id": session_id,
                        "paper_id": paper_id,
                        "chunk_index": chunk_idx,
                        "chunk_text": chunk_text,
                        "source": url,
                        "page": page,
                        "section": None,
                        "embedding_json": vec,
                    }
                )
                chunk_idx += 1

    if not chunk_rows:
        raise JobError("No chunks extracted from PDFs.")

    await database.save_chunks(session_id, chunk_rows)
    return session_id


async def _call_gemini_with_rotation(
    messages: list[tuple[str, str]],
    source_to_title: dict[str, str] | None = None,
) -> tuple[ChatResponse, dict[str, Any], str]:
    if not _GEMINI_KEYS:
        raise LLMError("No Gemini keys available for generation.")

    model_name = config.GEMINI_MODEL
    last_error: Exception | None = None

    for _ in range(len(_GEMINI_KEYS)):
        key = _next_gemini_key()
        _increment_key_usage(key)
        try:
            llm = ChatGoogleGenerativeAI(
                model=model_name,
                google_api_key=key,
                temperature=0.2,
                timeout=45,
            )
            response = await llm.ainvoke(messages)
            usage = getattr(response, "usage_metadata", {}) or {}
            raw_text = getattr(response, "content", "")
            if not isinstance(raw_text, str) or not raw_text.strip():
                raise LLMError("Gemini returned empty content.")
            _append_llm_debug("chat", model_name, raw_text)
            parsed = _extract_json_object(raw_text)
            if parsed is None:
                raise LLMError("Gemini response was not valid JSON.")
            citations = parsed.get("citations", []) if isinstance(parsed.get("citations"), list) else []
            citations = _normalize_citations(citations, source_to_title or {})
            parsed["citations"] = _enforce_citation_constraints(citations)
            response_obj = ChatResponse.model_validate(parsed)
            return response_obj, usage, model_name
        except Exception as exc:
            msg = str(exc).lower()
            if "429" in msg or "rate" in msg:
                last_error = RateLimitError("Gemini rate limited.", retry_after=60)
                continue
            last_error = LLMError(f"Gemini generation failed: {exc}")
            break

    if isinstance(last_error, RateLimitError):
        raise last_error
    if last_error:
        raise last_error
    raise LLMError("Gemini generation failed with unknown error.")


async def query_papers(
    session_id: str,
    query: str,
    message_history: list[dict],
    user_id: str,
) -> ChatResponse:
    await database.ensure_session_owner(session_id, user_id)

    if await database.is_session_expired(session_id):
        await database.expire_session(session_id)
        raise JobError("session_expired")

    chunks = await database.get_chunks_for_session(session_id)
    if not chunks:
        raise JobError(f"Session not found or empty: {session_id}")

    daily_count = await database.get_daily_llm_count(user_id)
    if daily_count >= config.MAX_CHAT_MESSAGES_PER_DAY:
        raise RateLimitError(
            f"Daily chat limit reached ({config.MAX_CHAT_MESSAGES_PER_DAY}).",
            retry_after=60,
        )

    rag_config = RagConfig(
        top_k=config.TOP_K,
        bm25_weight=config.BM25_WEIGHT,
        semantic_weight=config.SEMANTIC_WEIGHT,
        chunk_size=config.CHUNK_SIZE,
        chunk_overlap=config.CHUNK_OVERLAP,
    )

    papers = await database.get_papers_for_session(session_id)
    session_papers: list[PaperResult] = []
    for p in papers:
        session_papers.append(
            PaperResult(
                arxiv_id=str(p.get("arxiv_id") or "unknown"),
                title=str(p.get("title") or "Unknown"),
                authors=list(p.get("authors") or []),
                pdf_url=str(p.get("pdf_url") or ""),
                published_date=str(p.get("published_date") or ""),
                similarity_score=float(p.get("similarity_score") or 0.0),
                refined_query_used=query,
            )
        )

    # Intent-aware retrieval strategy.
    strategy = await router.classify_intent(query, session_papers)

    with trace("paperchat_retrieval"):
        t0 = perf_counter()
        selected = await retrieve_with_strategy(
            session_id=session_id,
            query=query,
            strategy=strategy,
            rag_config=rag_config,
            chunks=chunks,
            papers=papers,
        )
        rag_latency_ms = (perf_counter() - t0) * 1000.0

    source_to_title: dict[str, str] = {}
    paper_titles = []
    for p in papers:
        title = str(p.get("title") or "")
        source = str(p.get("pdf_url") or "")
        if title and source:
            source_to_title[source] = title
        paper_titles.append(f"{title} (arxiv_id: {p.get('arxiv_id')})")
    paper_meta = ", ".join(paper_titles) if paper_titles else "Unknown papers"
    allowed_titles = {_normalize_for_match(title) for title in source_to_title.values() if title}

    context_lines = []
    for row in selected[: strategy.top_k]:
        context_lines.append(
            f"[chunk_id={_chunk_identifier(row)}] "
            f"[score={float(row.get('score') or 0.0):.4f}] "
            f"[source={row.get('source')}] [page={row.get('page')}] [section={row.get('section') or 'unknown_section'}]\n"
            f"{row.get('chunk_text', '')}"
        )
    context = "\n\n---\n\n".join(context_lines)

    system_prompt = PAPERCHAT_SYSTEM_PROMPT.format(
        session_id=session_id,
        user_query=query,
        context_chunks=context,
        paper_titles_and_authors=paper_meta,
        citation_policy="Use only the loaded session papers and the provided chunk evidence. Never cite bibliography entries or external papers.",
    )
    system_prompt = f"{system_prompt}\n\n" + CITATION_FORMAT_INSTRUCTIONS.format(
        style="JSON",
        paper_title="contextual",
        page="unknown",
    )

    history_lines: list[str] = []
    for m in message_history:
        role = str(m.get("role", "user"))
        content = str(m.get("content", ""))
        history_lines.append(f"{role}: {content}")
    history_blob = "\n".join(history_lines)

    user_prompt = (
        f"Question: {query}\n\n"
        f"Conversation history:\n{history_blob}\n\n"
        f"Retrieved context:\n{context}\n\n"
        "Return ONLY valid JSON with keys: answer, citations, prompt_tokens, completion_tokens, rag_latency_ms, llm_latency_ms."
        " The answer must include inline citations in the form [Title, p. 7]."
        " Each citation should include title and page where available."
    )

    with trace("paperchat_generation"):
        t1 = perf_counter()
        response_obj, usage, model_name = await _call_gemini_with_rotation(
            [
                ("system", system_prompt),
                ("human", user_prompt),
            ],
            source_to_title,
        )
        llm_latency_ms = (perf_counter() - t1) * 1000.0

    parsed = response_obj.model_dump()
    citations = parsed.get("citations", []) if isinstance(parsed.get("citations"), list) else []
    citations = _normalize_citations(citations, source_to_title)
    citations = _filter_citations_to_allowed_titles(citations, allowed_titles)
    if not citations:
        citations = _fallback_citations_from_rows(selected, source_to_title, strategy.top_k)
    parsed["citations"] = _enforce_citation_constraints(citations)
    parsed["answer"] = _inject_inline_citations(
        _strip_model_citation_text(parsed.get("answer", "")),
        parsed["citations"],
    )
    parsed["prompt_tokens"] = int(
        parsed.get("prompt_tokens")
        or usage.get("input_tokens")
        or usage.get("prompt_token_count")
        or 0
    )
    parsed["completion_tokens"] = int(
        parsed.get("completion_tokens")
        or usage.get("output_tokens")
        or usage.get("candidates_token_count")
        or 0
    )
    parsed["rag_latency_ms"] = float(rag_latency_ms)
    parsed["llm_latency_ms"] = float(llm_latency_ms)
    parsed["intent"] = strategy.intent.value
    parsed["retrieval_strategy"] = _to_strategy_dict(strategy)

    try:
        final_response = ChatResponse.model_validate(parsed)
    except ValidationError as exc:
        raise LLMError(f"Failed to validate ChatResponse: {exc}") from exc

    message_index = await database.get_session_message_count(session_id)

    await database.log_llm_call(
        LLMLog(
            session_id=session_id,
            user_id=user_id,
            model=model_name,
            message_index=message_index,
            prompt_tokens=final_response.prompt_tokens,
            completion_tokens=final_response.completion_tokens,
            rag_latency_ms=final_response.rag_latency_ms,
            llm_latency_ms=final_response.llm_latency_ms,
            rag_config_id=None,
            intent=strategy.intent.value,
            router_model=getattr(config, "GROQ_ROUTER_MODEL_EXPLAIN", None),
            router_latency_ms=None,
        )
    )

    # Prepare async eval payload.
    retrieved_nodes = [_serialize_retrieved_chunk(r) for r in selected]
    retrieved_chunk_ids = [str(n.get("node_id") or "") for n in retrieved_nodes]
    _ = retrieved_chunk_ids  # retained as explicit local variable for observability/debug parity.
    cited_chunk_ids = evals.extract_cited_chunk_ids(final_response.answer, retrieved_nodes)

    session = await database.get_session(session_id)
    rag_config_id = str(session.get("rag_config_id")) if session and session.get("rag_config_id") else None
    # Fire-and-forget eval job enqueue. Router/eval issues must not block chat response.
    try:
        redis = await _get_redis_pool()
        await redis.enqueue_job(
            "run_eval_job",
            session_id,
            message_index,
            query,
            final_response.answer,
            retrieved_nodes,
            cited_chunk_ids,
            strategy.intent.value,
            rag_config_id,
        )
    except Exception:
        pass

    return final_response


async def check_session_alive(session_id: str) -> bool:
    session = await database.get_session(session_id)
    if not session:
        return False
    return not await database.is_session_expired(session_id)

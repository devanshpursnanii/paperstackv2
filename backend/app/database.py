"""Supabase database helpers for Paperstack."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

from supabase import Client, create_client

from app import config, env
from app.schemas import LLMLog, PaperResult, RagConfig


SUPABASE_URL = env.SUPABASE_URL
SUPABASE_KEY = env.SUPABASE_KEY

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("SUPABASE_URL and SUPABASE_KEY must be set.")

_supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)


def _execute_sync(builder):
    return builder.execute()


async def _run_query(builder):
    return await asyncio.to_thread(_execute_sync, builder)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _expiry_iso(minutes: int = config.SESSION_TTL_MINUTES) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


async def verify_jwt(token: str) -> dict[str, Any]:
    def _verify() -> Any:
        return _supabase.auth.get_user(token)

    response = await asyncio.to_thread(_verify)
    user = getattr(response, "user", None)
    if user is None:
        raise ValueError("Invalid JWT")
    user_id = getattr(user, "id", None)
    if not user_id:
        raise ValueError("JWT missing user id")
    return {"id": str(user_id), "email": getattr(user, "email", None)}


async def create_session(user_id: str, query: str) -> str:
    payload = {
        "user_id": user_id,
        "query": query,
        "status": "pending",
        "expires_at": _expiry_iso(config.SESSION_TTL_MINUTES),
    }
    res = await _run_query(_supabase.table("sessions").insert(payload).select("id"))
    row = (res.data or [None])[0]
    if not row or "id" not in row:
        raise RuntimeError("Failed to create session")
    return str(row["id"])


async def update_session_status(session_id: str, status: str) -> None:
    await _run_query(
        _supabase.table("sessions").update({"status": status}).eq("id", session_id)
    )


async def get_session(session_id: str) -> dict[str, Any] | None:
    res = await _run_query(
        _supabase.table("sessions").select("*").eq("id", session_id).limit(1)
    )
    row = (res.data or [None])[0]
    return row


async def ensure_session_owner(session_id: str, user_id: str) -> dict[str, Any]:
    row = await get_session(session_id)
    if not row:
        raise RuntimeError(f"Session not found: {session_id}")
    if str(row.get("user_id") or "") != str(user_id):
        raise RuntimeError("Session does not belong to the authenticated user")
    return row


async def set_session_expiry(session_id: str, minutes: int = config.SESSION_TTL_MINUTES) -> None:
    await _run_query(
        _supabase.table("sessions")
        .update({"expires_at": _expiry_iso(minutes)})
        .eq("id", session_id)
    )


async def get_session_user_id(session_id: str) -> str:
    row = await get_session(session_id)
    if not row or not row.get("user_id"):
        raise RuntimeError(f"Session not found or missing user_id: {session_id}")
    return str(row["user_id"])


async def is_session_expired(session_id: str) -> bool:
    row = await get_session(session_id)
    if not row:
        return True
    expires_at = row.get("expires_at")
    if not expires_at:
        return False
    try:
        expiry = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
        return datetime.now(timezone.utc) >= expiry
    except Exception:
        return False


async def save_papers(session_id: str, papers: list[PaperResult]) -> None:
    user_id = await get_session_user_id(session_id)
    rows = [
        {
            "user_id": user_id,
            "session_id": session_id,
            "arxiv_id": p.arxiv_id,
            "title": p.title,
            "authors": p.authors,
            "pdf_url": p.pdf_url,
            "published_date": p.published_date or None,
            "similarity_score": p.similarity_score,
        }
        for p in papers
    ]
    if not rows:
        return
    await _run_query(_supabase.table("papers").insert(rows))


async def get_papers_for_session(session_id: str) -> list[dict[str, Any]]:
    res = await _run_query(
        _supabase.table("papers")
        .select("id,title,arxiv_id,user_id,pdf_url,authors,published_date,similarity_score")
        .eq("session_id", session_id)
        .order("created_at", desc=False)
    )
    return list(res.data or [])


async def save_chunks(session_id: str, chunks: list[dict[str, Any]]) -> None:
    if not chunks:
        return
    await _run_query(_supabase.table("paper_chunks").insert(chunks))


async def get_chunks_for_session(session_id: str) -> list[dict[str, Any]]:
    res = await _run_query(
        _supabase.table("paper_chunks")
        .select("*")
        .eq("session_id", session_id)
        .order("created_at", desc=False)
    )
    return list(res.data or [])


async def random_chunks_for_paper(session_id: str, paper_id: str, limit: int = 3) -> list[dict[str, Any]]:
    res = await _run_query(
        _supabase.table("paper_chunks")
        .select("*")
        .eq("session_id", session_id)
        .eq("paper_id", paper_id)
        .limit(100)
    )
    rows = list(res.data or [])
    if len(rows) <= limit:
        return rows
    import random

    return random.sample(rows, k=limit)


async def random_chunks_for_session(session_id: str, limit: int = 3) -> list[dict[str, Any]]:
    res = await _run_query(
        _supabase.table("paper_chunks")
        .select("*")
        .eq("session_id", session_id)
        .limit(100)
    )
    rows = list(res.data or [])
    if len(rows) <= limit:
        return rows
    import random

    return random.sample(rows, k=limit)


async def expire_session(session_id: str) -> None:
    await _run_query(_supabase.table("sessions").delete().eq("id", session_id))


async def cleanup_expired_sessions() -> int:
    now_iso = _now_iso()
    res = await _run_query(
        _supabase.table("sessions").select("id").lt("expires_at", now_iso)
    )
    rows = list(res.data or [])
    session_ids = [str(r["id"]) for r in rows if r.get("id")]
    if not session_ids:
        return 0

    await _run_query(_supabase.table("sessions").delete().in_("id", session_ids))

    return len(session_ids)


async def log_llm_call(log: LLMLog) -> None:
    payload = log.model_dump()
    payload["timestamp"] = _now_iso()

    await _run_query(_supabase.table("llm_logs").insert(payload))


async def get_daily_llm_count(user_id: str) -> int:
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    res = await _run_query(
        _supabase.table("llm_logs")
        .select("id", count="exact")
        .eq("user_id", user_id)
        .gte("timestamp", since)
    )
    return int(res.count or 0)


async def get_session_message_count(session_id: str) -> int:
    res = await _run_query(
        _supabase.table("llm_logs")
        .select("id", count="exact")
        .eq("session_id", session_id)
    )
    return int(res.count or 0)


async def save_rag_config(user_id: str, config: RagConfig) -> str:
    payload = {
        "user_id": user_id,
        "chunk_size": config.chunk_size,
        "chunk_overlap": config.chunk_overlap,
        "top_k": config.top_k,
        "bm25_weight": config.bm25_weight,
        "semantic_weight": config.semantic_weight,
        "reranker_enabled": config.reranker_enabled,
    }
    res = await _run_query(_supabase.table("rag_configs").insert(payload).select("id"))
    row = (res.data or [None])[0]
    if not row or "id" not in row:
        raise RuntimeError("Failed to save rag config")
    return str(row["id"])


async def set_session_rag_config(session_id: str, rag_config_id: str) -> None:
    await _run_query(
        _supabase.table("sessions")
        .update({"rag_config_id": rag_config_id})
        .eq("id", session_id)
    )


async def get_metrics(session_id: str, user_id: str | None = None) -> list[dict[str, Any]]:
    if user_id is not None:
        await ensure_session_owner(session_id, user_id)

    logs_res = await _run_query(
        _supabase.table("llm_logs")
        .select("*, rag_configs(*)")
        .eq("session_id", session_id)
        .order("timestamp", desc=True)
        .limit(20)
    )
    rows = list(logs_res.data or [])
    if not rows:
        return []

    eval_res = await _run_query(
        _supabase.table("eval_results")
        .select("*")
        .eq("session_id", session_id)
        .order("created_at", desc=True)
    )
    eval_by_message = {
        int(e["message_index"]): e
        for e in list(eval_res.data or [])
        if e.get("message_index") is not None
    }
    for row in rows:
        message_index = row.get("message_index")
        if message_index is not None:
            row["eval_result"] = eval_by_message.get(int(message_index))

    return rows


async def get_user_configs(user_id: str, limit: int = 5) -> list[dict[str, Any]]:
    res = await _run_query(
        _supabase.table("rag_configs")
        .select("*")
        .eq("user_id", user_id)
        .order("created_at", desc=True)
        .limit(limit)
    )
    return list(res.data or [])


async def save_eval_result(result: dict[str, Any]) -> None:
    payload = dict(result)
    if not payload.get("user_id") and payload.get("session_id"):
        payload["user_id"] = await get_session_user_id(str(payload["session_id"]))
    await _run_query(_supabase.table("eval_results").insert(payload))


async def save_eval_result_model(result) -> None:
    """Persist EvalResult model (or compatible object with model_dump)."""
    payload = result.model_dump() if hasattr(result, "model_dump") else dict(result)
    if not payload.get("user_id") and payload.get("session_id"):
        payload["user_id"] = await get_session_user_id(str(payload["session_id"]))
    await _run_query(_supabase.table("eval_results").insert(payload))


async def get_eval_results(session_id: str, user_id: str | None = None) -> list[dict[str, Any]]:
    if user_id is not None:
        await ensure_session_owner(session_id, user_id)
    res = await _run_query(
        _supabase.table("eval_results")
        .select("*")
        .eq("session_id", session_id)
        .order("created_at", desc=False)
    )
    return list(res.data or [])

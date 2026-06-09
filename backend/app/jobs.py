"""ARQ job functions for Paperstack."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from app import config, database
from app.ai import evals, paperchat
from app.exceptions import JobError
from app.schemas import IntentType, RagConfig


async def ingest_papers_job(
    ctx: dict[str, Any],
    session_id: str,
    pdf_urls: list[str],
    rag_config_dict: dict[str, Any],
) -> dict[str, str]:
    """Ingest papers in background and mark session status."""
    redis = ctx["redis"]
    job_id = ctx.get("job_id")
    result_key = f"chat_result:{job_id}" if job_id else None

    try:
        if len(pdf_urls) > config.MAX_INGEST_PAPERS_PER_SESSION:
            raise JobError(f"At most {config.MAX_INGEST_PAPERS_PER_SESSION} papers are allowed per session.")

        rag_config = RagConfig(**rag_config_dict)
        await paperchat.ingest_papers(pdf_urls, rag_config, session_id=session_id)
        await database.update_session_status(session_id, "ready")

        payload = {"status": "ready", "session_id": session_id}
        if result_key:
            await redis.setex(result_key, 600, json.dumps(payload))
        return payload
    except Exception as exc:
        await database.update_session_status(session_id, "failed")
        payload = {"status": "failed", "session_id": session_id, "error": str(exc)}
        if result_key:
            await redis.setex(result_key, 600, json.dumps(payload))
        raise


async def chat_job(
    ctx: dict[str, Any],
    session_id: str,
    query: str,
    message_history: list[dict[str, Any]],
    user_id: str,
) -> dict[str, Any]:
    """Run chat query in background and store result in Redis."""
    redis = ctx["redis"]
    job_id = ctx.get("job_id")
    result_key = f"chat_result:{job_id}" if job_id else None

    try:
        UUID(session_id)
    except Exception:
        payload = {"error": "invalid_session_id", "status": "failed"}
        if result_key:
            await redis.setex(result_key, 600, json.dumps(payload))
        return payload

    if not await paperchat.check_session_alive(session_id):
        await database.expire_session(session_id)
        payload = {"error": "session_expired", "status": "expired"}
        if result_key:
            await redis.setex(result_key, 600, json.dumps(payload))
        return payload

    try:
        response = await paperchat.query_papers(
            session_id=session_id,
            query=query,
            message_history=message_history,
            user_id=user_id,
        )
    except Exception as exc:
        payload = {"error": "chat_failed", "status": "failed", "message": str(exc)}
        if result_key:
            await redis.setex(result_key, 600, json.dumps(payload))
        raise

    payload = response.model_dump()
    if result_key:
        await redis.setex(result_key, 600, json.dumps(payload))

    return {"status": "ready", "job_id": job_id}


async def cleanup_expired_sessions_job(ctx: dict[str, Any]) -> dict[str, Any]:
    _ = ctx
    cleaned = await database.cleanup_expired_sessions()
    return {"status": "ok", "cleaned_sessions": cleaned}


async def run_eval_job(
    ctx: dict[str, Any],
    session_id: str,
    message_index: int,
    query: str,
    response: str,
    retrieved_chunks_serialised: list[dict[str, Any]],
    cited_chunk_ids: list[str],
    intent: str,
    rag_config_id: str | None,
) -> dict[str, Any]:
    """Run async per-message eval and persist result.

    Serialization format:
    retrieved_chunks_serialised is a list of dicts:
    {"node_id": str, "text": str, "metadata": dict}
    """
    _ = ctx
    eval_result = await evals.run_eval(
        session_id=session_id,
        message_index=message_index,
        query=query,
        response=response,
        retrieved_chunks=retrieved_chunks_serialised,
        cited_chunk_ids=cited_chunk_ids,
        intent=IntentType(intent) if intent in [i.value for i in IntentType] else IntentType.explain,
        rag_config_id=rag_config_id,
    )
    await database.save_eval_result_model(eval_result)
    return {"status": "ok", "session_id": session_id, "message_index": message_index, **eval_result.model_dump()}

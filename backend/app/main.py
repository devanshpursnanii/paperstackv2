"""FastAPI entrypoint for Paperstack backend."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from typing import Any

import arxiv
import structlog
from arq import create_pool
from arq.connections import RedisSettings
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app import config, database, env
from app.ai import paperbrain, paperchat
from app.exceptions import (
    ArxivError,
    EmbeddingError,
    JobError,
    LLMError,
    PaperstackError,
    RateLimitError,
)
from app.schemas import ChatRequest, PaperResult, QueryRequest, RagConfig


structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.add_log_level,
        structlog.processors.JSONRenderer(),
    ]
)
logger = structlog.get_logger(__name__)

app = FastAPI(title="Paperstack API", version="0.1.0")
security = HTTPBearer()

app.add_middleware(
    CORSMiddleware,
    allow_origins=env.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class IngestRequest(BaseModel):
    pdf_urls: list[str] = Field(default_factory=list)
    rag_config: RagConfig
    query: str = "paper_ingest"
    papers: list[PaperResult] = Field(default_factory=list)


@app.on_event("startup")
async def _startup() -> None:
    os.environ["LANGSMITH_TRACING"] = str(env.LANGSMITH_TRACING)
    os.environ["LANGSMITH_ENDPOINT"] = str(env.LANGSMITH_ENDPOINT)
    if env.LANGSMITH_API_KEY:
        os.environ["LANGSMITH_API_KEY"] = str(env.LANGSMITH_API_KEY)
    if env.LANGSMITH_PROJECT:
        os.environ["LANGSMITH_PROJECT"] = str(env.LANGSMITH_PROJECT)
    os.environ["LANGCHAIN_PROJECT"] = str(env.LANGCHAIN_PROJECT)

    # LangFuse integration
    if env.LANGFUSE_PUBLIC_KEY and env.LANGFUSE_SECRET_KEY:
        os.environ["LANGFUSE_PUBLIC_KEY"] = env.LANGFUSE_PUBLIC_KEY
        os.environ["LANGFUSE_SECRET_KEY"] = env.LANGFUSE_SECRET_KEY
        os.environ["LANGFUSE_HOST"] = env.LANGFUSE_HOST
        logger.info(
            "langfuse_env_loaded",
            host=env.LANGFUSE_HOST,
        )
    else:
        logger.warning("langfuse_keys_missing", msg="LangFuse keys not configured, skipping observability integration")

    missing = [k for k in ("LANGSMITH_API_KEY", "LANGCHAIN_PROJECT") if not getattr(env, k, "")]
    if missing:
        logger.warning("langsmith_env_missing", missing_keys=missing)
    else:
        logger.info(
            "langsmith_env_loaded",
            project=env.LANGCHAIN_PROJECT,
            endpoint=env.LANGSMITH_ENDPOINT,
            tracing=env.LANGSMITH_TRACING,
        )


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    start = time.perf_counter()
    user_id = "dev-user"
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer ") and auth[7:].strip():
        user_id = "dev-user"

    session_id = None
    if request.method in {"POST", "PUT", "PATCH"}:
        try:
            body = await request.json()
            if isinstance(body, dict):
                session_id = body.get("session_id")
        except Exception:
            session_id = None

    response = await call_next(request)
    latency_ms = (time.perf_counter() - start) * 1000.0
    logger.info(
        "request_complete",
        path=request.url.path,
        method=request.method,
        session_id=session_id,
        user_id=user_id,
        latency_ms=round(latency_ms, 2),
        status_code=response.status_code,
    )
    return response


async def require_bearer_auth(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> dict[str, str]:
    token = credentials.credentials
    if not token:
        raise HTTPException(status_code=401, detail="Empty bearer token")
    try:
        user = await database.verify_jwt(token)
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Invalid Supabase JWT: {exc}") from exc
    return {"user_id": str(user["id"]), "token": token, "email": user.get("email")}


@app.exception_handler(PaperstackError)
async def paperstack_exception_handler(_: Request, exc: PaperstackError) -> JSONResponse:
    code = exc.__class__.__name__.replace("Error", "").upper() or "PAPERSTACK"
    retry_after = getattr(exc, "retry_after", None)
    status = 429 if isinstance(exc, RateLimitError) else 500
    return JSONResponse(
        status_code=status,
        content={
            "error_code": code,
            "message": str(exc),
            "retry_after": retry_after,
        },
    )


@app.exception_handler(ArxivError)
async def arxiv_exception_handler(req: Request, exc: ArxivError) -> JSONResponse:
    return await paperstack_exception_handler(req, exc)


@app.exception_handler(LLMError)
async def llm_exception_handler(req: Request, exc: LLMError) -> JSONResponse:
    return await paperstack_exception_handler(req, exc)


@app.exception_handler(EmbeddingError)
async def embedding_exception_handler(req: Request, exc: EmbeddingError) -> JSONResponse:
    return await paperstack_exception_handler(req, exc)


@app.exception_handler(JobError)
async def job_exception_handler(req: Request, exc: JobError) -> JSONResponse:
    return await paperstack_exception_handler(req, exc)


@app.exception_handler(RateLimitError)
async def ratelimit_exception_handler(req: Request, exc: RateLimitError) -> JSONResponse:
    return await paperstack_exception_handler(req, exc)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


@app.post("/search", response_model=list[PaperResult])
async def search_papers(
    request: QueryRequest,
    _: dict[str, str] = Depends(require_bearer_auth),
) -> list[PaperResult]:
    results = await paperbrain.run_search(request.query, request.search_mode)
    return [PaperResult.model_validate(r) for r in results]


@app.post("/ingest")
async def ingest_papers(
    request: IngestRequest,
    user: dict[str, str] = Depends(require_bearer_auth),
) -> dict[str, str]:
    if len(request.pdf_urls) > config.MAX_INGEST_PAPERS_PER_SESSION:
        raise JobError(f"At most {config.MAX_INGEST_PAPERS_PER_SESSION} papers allowed per session.")

    session_id = await database.create_session(user["user_id"], request.query)
    await database.update_session_status(session_id, "processing")

    rag_config_id = await database.save_rag_config(user["user_id"], request.rag_config)
    await database.set_session_rag_config(session_id, rag_config_id)

    papers_to_save = request.papers
    if not papers_to_save:
        papers_to_save = await _derive_papers_from_urls(request.pdf_urls, request.query)
    await database.save_papers(session_id, papers_to_save)

    redis = await create_pool(RedisSettings.from_dsn(env.REDIS_URL))
    job = await redis.enqueue_job(
        "ingest_papers_job",
        session_id,
        request.pdf_urls,
        request.rag_config.model_dump(),
    )
    return {"job_id": job.job_id, "status": "processing", "session_id": session_id}


@app.post("/chat")
async def chat_with_papers(
    request: ChatRequest,
    user: dict[str, str] = Depends(require_bearer_auth),
) -> dict[str, str]:
    redis = await create_pool(RedisSettings.from_dsn(env.REDIS_URL))
    job = await redis.enqueue_job(
        "chat_job",
        request.session_id,
        request.query,
        request.message_history,
        user["user_id"],
    )
    return {"job_id": job.job_id, "status": "processing"}


@app.get("/job/{job_id}")
async def get_job_status(
    job_id: str,
    session_id: str | None = None,
    user: dict[str, str] = Depends(require_bearer_auth),
) -> dict[str, Any]:
    redis = await create_pool(RedisSettings.from_dsn(env.REDIS_URL))
    raw = await redis.get(f"chat_result:{job_id}")
    if raw:
        try:
            parsed = json.loads(raw.decode() if isinstance(raw, (bytes, bytearray)) else raw)
        except Exception:
            parsed = {"result": raw.decode() if isinstance(raw, (bytes, bytearray)) else str(raw)}
        return {"status": "ready", "result": parsed}

    if session_id:
        try:
            row = await database.ensure_session_owner(session_id, user["user_id"])
        except Exception:
            return {"status": "expired"}
        if row and row.get("status"):
            return {"status": row["status"]}

    return {"status": "processing"}


@app.get("/metrics")
async def metrics(
    session_id: str | None = None,
    user: dict[str, str] = Depends(require_bearer_auth),
) -> list[dict[str, Any]]:
    if not session_id:
        return []
    try:
        return await database.get_metrics(session_id, user["user_id"])
    except RuntimeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/evals/{session_id}")
async def get_evals(
    session_id: str,
    user: dict[str, str] = Depends(require_bearer_auth),
) -> list[dict[str, Any]]:
    try:
        return await database.get_eval_results(session_id, user["user_id"])
    except RuntimeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/config")
async def save_config(
    rag_config: RagConfig,
    user: dict[str, str] = Depends(require_bearer_auth),
) -> dict[str, str]:
    config_id = await database.save_rag_config(user["user_id"], rag_config)
    return {"config_id": config_id}


@app.get("/config")
async def get_configs(user: dict[str, str] = Depends(require_bearer_auth)) -> list[dict[str, Any]]:
    return await database.get_user_configs(user["user_id"], limit=5)


async def _derive_papers_from_urls(pdf_urls: list[str], query: str) -> list[PaperResult]:
    out: list[PaperResult] = []

    for url in pdf_urls:
        arxiv_id = ""
        try:
            arxiv_id = url.rstrip("/").split("/")[-1].replace(".pdf", "")
            if arxiv_id.endswith(".pdf"):
                arxiv_id = arxiv_id[:-4]
            search = arxiv.Search(id_list=[arxiv_id], max_results=1)
            client = arxiv.Client(page_size=1, num_retries=1, delay_seconds=0.0)
            results = list(client.results(search))
            if results:
                r = results[0]
                out.append(
                    PaperResult(
                        arxiv_id=r.get_short_id(),
                        title=r.title,
                        authors=[a.name for a in r.authors],
                        pdf_url=r.pdf_url or url,
                        published_date=r.published.date().isoformat() if r.published else "",
                        similarity_score=0.0,
                        refined_query_used=query,
                    )
                )
                continue
        except Exception:
            pass

        out.append(
            PaperResult(
                arxiv_id=arxiv_id or "unknown",
                title=url,
                authors=[],
                pdf_url=url,
                published_date="",
                similarity_score=0.0,
                refined_query_used=query,
            )
        )

    return out

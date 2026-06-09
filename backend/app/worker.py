"""ARQ worker settings for Paperstack."""

from __future__ import annotations

import os

from arq.cron import cron
from arq.connections import RedisSettings

from app import env
from app.jobs import (
    chat_job,
    cleanup_expired_sessions_job,
    ingest_papers_job,
    run_eval_job,
)


async def startup(ctx) -> None:
    # Avoid tokenizer fork-parallelism warnings/deadlock risk in worker process.
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


async def shutdown(ctx) -> None:
    _ = ctx


class WorkerSettings:
    functions = [
        ingest_papers_job,
        chat_job,
        cleanup_expired_sessions_job,
        run_eval_job,
    ]
    cron_jobs = [cron(cleanup_expired_sessions_job, minute={0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55})]
    redis_settings = RedisSettings.from_dsn(env.REDIS_URL)
    max_jobs = 2
    job_timeout = 300
    on_startup = startup
    on_shutdown = shutdown

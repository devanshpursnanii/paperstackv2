"""Environment-sourced runtime values for secrets, URLs, and tracing.

This module is the single source of truth for environment variables.
Keep non-secret tuning constants in app.config.
"""

from __future__ import annotations

import os


SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
ALLOWED_ORIGINS = os.getenv(
    "ALLOWED_ORIGINS",
    "http://localhost:3000,http://localhost:5173",
).split(",")

LANGSMITH_TRACING = os.getenv("LANGSMITH_TRACING", "false")
LANGSMITH_ENDPOINT = os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com")
LANGSMITH_API_KEY = os.getenv("LANGSMITH_API_KEY", "")
LANGSMITH_PROJECT = os.getenv("LANGSMITH_PROJECT", "")
LANGCHAIN_PROJECT = os.getenv("LANGCHAIN_PROJECT", LANGSMITH_PROJECT or "paperstack")

GEMINI_API_KEYS = [v for k, v in os.environ.items() if k.startswith("GEMINI_API_KEY_") and v]
if not GEMINI_API_KEYS and os.getenv("GEMINI_API_KEY"):
    GEMINI_API_KEYS = [os.getenv("GEMINI_API_KEY", "")]

GROQ_API_KEYS = [v for k, v in os.environ.items() if k.startswith("GROQ_API_KEY_") and v]
if not GROQ_API_KEYS and os.getenv("GROQ_API_KEYS"):
    GROQ_API_KEYS = [k.strip() for k in os.getenv("GROQ_API_KEYS", "").split(",") if k.strip()]
if not GROQ_API_KEYS and os.getenv("GROQ_API_KEY"):
    GROQ_API_KEYS = [os.getenv("GROQ_API_KEY", "")]

GROQ_KEY_SUMMARY = os.getenv("GROQ_KEY_SUMMARY", os.getenv("GROQ_API_KEY", ""))
GROQ_KEY_COMPARE = os.getenv("GROQ_KEY_COMPARE", os.getenv("GROQ_API_KEY", ""))
GROQ_KEY_EXPLAIN = os.getenv("GROQ_KEY_EXPLAIN", os.getenv("GROQ_API_KEY", ""))
GROQ_KEY_JUDGE = os.getenv("GROQ_KEY_JUDGE", os.getenv("GROQ_API_KEY", ""))

# LangFuse observability
LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY", "")
LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY", "")
LANGFUSE_HOST = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")

__all__ = [
    "SUPABASE_URL",
    "SUPABASE_KEY",
    "REDIS_URL",
    "ALLOWED_ORIGINS",
    "LANGSMITH_TRACING",
    "LANGSMITH_ENDPOINT",
    "LANGSMITH_API_KEY",
    "LANGSMITH_PROJECT",
    "LANGCHAIN_PROJECT",
    "GEMINI_API_KEYS",
    "GROQ_API_KEYS",
    "GROQ_KEY_SUMMARY",
    "GROQ_KEY_COMPARE",
    "GROQ_KEY_EXPLAIN",
    "GROQ_KEY_JUDGE",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_HOST",
]

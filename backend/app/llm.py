"""Builds the real chat model. Used by the API and by the answer eval, so both run exactly the same model."""
from __future__ import annotations

from .config import Settings


def make_llm(settings: Settings):
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not set. Put it in backend/.env or the host's environment variables.")
    from langchain_openai import ChatOpenAI

    kwargs = {
        "model": settings.openai_model,
        "temperature": 0,  # the same question should give the same answer
        "api_key": settings.openai_api_key,
        "timeout": 60,     # a hung model call must not hang a request forever
        "max_retries": 2,
    }
    if settings.openai_base_url:
        kwargs["base_url"] = settings.openai_base_url
    return ChatOpenAI(**kwargs)

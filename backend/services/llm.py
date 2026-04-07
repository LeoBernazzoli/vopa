"""LLM client wrapper — OpenRouter API with retry and streaming."""

import asyncio
import json
from collections.abc import AsyncGenerator

import httpx
import structlog

from backend.config import get_settings

logger = structlog.get_logger(__name__)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MAX_RETRIES = 3
INITIAL_BACKOFF = 1.0  # seconds


async def call_llm(
    messages: list[dict],
    model: str | None = None,
    temperature: float = 0.3,
    max_tokens: int = 4096,
) -> str:
    """Send a chat completion request and return the response text.

    Uses exponential backoff on 429 rate-limit responses.
    *model* defaults to ``settings.generation_model`` (Sonnet 4.6).
    Pass ``settings.analysis_model`` explicitly for cheaper Haiku calls.
    """
    settings = get_settings()
    model = model or settings.generation_model
    headers = {
        "Authorization": f"Bearer {settings.openrouter_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    for attempt in range(MAX_RETRIES):
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{OPENROUTER_BASE_URL}/chat/completions",
                headers=headers,
                json=payload,
            )

        if resp.status_code == 429:
            if attempt == MAX_RETRIES - 1:
                resp.raise_for_status()
            backoff = INITIAL_BACKOFF * (2**attempt)
            logger.warning("llm_rate_limited", attempt=attempt, backoff=backoff, model=model)
            await asyncio.sleep(backoff)
            continue

        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]

    raise RuntimeError(f"LLM call failed after {MAX_RETRIES} retries")


async def call_llm_stream(
    messages: list[dict],
    model: str | None = None,
    temperature: float = 0.3,
) -> AsyncGenerator[str, None]:
    """Async generator that yields tokens from a streaming LLM response."""
    settings = get_settings()
    model = model or settings.generation_model
    headers = {
        "Authorization": f"Bearer {settings.openrouter_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "stream": True,
    }

    async with httpx.AsyncClient(timeout=300) as client:
        async with client.stream(
            "POST",
            f"{OPENROUTER_BASE_URL}/chat/completions",
            headers=headers,
            json=payload,
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data = line[6:]
                if data == "[DONE]":
                    break
                chunk = json.loads(data)
                content = chunk["choices"][0].get("delta", {}).get("content")
                if content:
                    yield content

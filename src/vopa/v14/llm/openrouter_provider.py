"""OpenRouter LLM provider implementing the V14 protocol."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from openai import OpenAI

logger = logging.getLogger(__name__)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class OpenRouterLLMProvider:
    """Protocol-compatible LLM provider backed by OpenRouter."""

    def __init__(
        self,
        api_key: str,
        model: str,
        max_retries: int = 3,
        retry_base_delay: float = 0.5,
        timeout: float = 90.0,
    ) -> None:
        if not api_key:
            raise ValueError("OpenRouter API key is required")
        self.model = model
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay
        self.client = OpenAI(
            base_url=OPENROUTER_BASE_URL,
            api_key=api_key,
            timeout=timeout,
        )

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
        temperature: float = 0.3,
    ) -> str:
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                )
                return response.choices[0].message.content or ""
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                error_text = str(exc).lower()
                retryable = any(
                    marker in error_text
                    for marker in (
                        "rate",
                        "timeout",
                        "temporar",
                        "overload",
                        "429",
                        "500",
                        "502",
                        "503",
                        "504",
                    )
                )
                if retryable and attempt < self.max_retries - 1:
                    delay = self.retry_base_delay * (2**attempt)
                    logger.warning(
                        "OpenRouter error for model %s (attempt %d/%d), retrying in %.2fs: %s",
                        self.model,
                        attempt + 1,
                        self.max_retries,
                        delay,
                        exc,
                    )
                    time.sleep(delay)
                    continue
                raise
        raise last_error if last_error else RuntimeError("OpenRouter generate failed")

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        raw = self.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return self._extract_json(raw)

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
        if match:
            text = match.group(1)
        payload = text.strip()
        result = json.loads(payload)
        if isinstance(result, list):
            return {"items": result}
        if not isinstance(result, dict):
            raise ValueError(f"Expected dict/list JSON, got {type(result).__name__}")
        return result

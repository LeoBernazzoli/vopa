"""Claude LLM provider implementation using Anthropic API."""

import json
import logging
import re
import time
from typing import Any

logger = logging.getLogger(__name__)

# Default retry config
MAX_RETRIES = 3
RETRY_BASE_DELAY = 1.0
DEFAULT_TIMEOUT = 120.0  # 120 seconds timeout for API calls


class ClaudeLLMProvider:
    """LLM provider using Anthropic Claude API.

    Implements LLMProviderProtocol with retry logic and JSON extraction.
    """

    def __init__(
        self,
        client: Any,  # anthropic.Anthropic — typed as Any to avoid hard dependency
        model: str = "claude-sonnet-4-5-20250929",
        max_retries: int = MAX_RETRIES,
        retry_base_delay: float = RETRY_BASE_DELAY,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self.client = client
        self.model = model
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay
        self.timeout = timeout

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
        temperature: float = 0.3,
    ) -> str:
        """Generate text from Claude.

        Retries on transient errors with exponential backoff.
        """
        return self._call_api(system_prompt, user_prompt, max_tokens, temperature)

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        """Generate structured JSON from Claude.

        Extracts JSON from the response, handling markdown code blocks.
        Raises ValueError if response is not valid JSON.
        """
        raw = self._call_api(system_prompt, user_prompt, max_tokens, temperature)
        return self._extract_json(raw)

    def _call_api(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
        temperature: float,
    ) -> str:
        """Call Anthropic API with retry logic."""
        last_error: Exception | None = None

        for attempt in range(self.max_retries):
            try:
                # Build kwargs - only include timeout if client supports it
                create_kwargs = {
                    "model": self.model,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_prompt}],
                }

                # Try to include timeout - gracefully handle if not supported
                try:
                    response = self.client.messages.create(
                        **create_kwargs,
                        timeout=self.timeout,
                    )
                except TypeError as e:
                    if "timeout" in str(e):
                        # Client doesn't support timeout parameter (e.g., OpenRouter)
                        logger.debug(
                            "Client doesn't support timeout parameter, proceeding without it"
                        )
                        response = self.client.messages.create(**create_kwargs)
                    else:
                        raise
                # Extract text from response
                text = ""
                for block in response.content:
                    if hasattr(block, "text"):
                        text += block.text
                return text

            except Exception as e:
                last_error = e
                error_str = str(e).lower()
                # Retry on rate limit or server errors
                if (
                    "rate" in error_str
                    or "overloaded" in error_str
                    or "529" in error_str
                    or "500" in error_str
                ):
                    delay = self.retry_base_delay * (2**attempt)
                    logger.warning(
                        "Anthropic API error (attempt %d/%d), retrying in %.1fs: %s",
                        attempt + 1,
                        self.max_retries,
                        delay,
                        e,
                    )
                    time.sleep(delay)
                    continue
                # Non-retryable error
                raise

        raise last_error  # type: ignore[misc]

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        """Extract JSON from LLM response, handling code blocks."""
        # Try to find JSON in markdown code blocks
        json_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
        if json_match:
            text = json_match.group(1)

        # Strip leading/trailing whitespace
        text = text.strip()

        try:
            result = json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(
                f"Failed to parse JSON from LLM response: {e}\nResponse: {text[:500]}"
            ) from e

        if not isinstance(result, dict):
            # If it's a list, wrap it
            if isinstance(result, list):
                return {"items": result}
            raise ValueError(f"Expected dict from JSON response, got {type(result).__name__}")

        return result

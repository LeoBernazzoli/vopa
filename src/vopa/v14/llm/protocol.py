"""Unified LLM provider protocol for V14 pipeline.

Used by BlueprintGenerator, SkeletonGenerator, PackageAssembler,
and reconciliation (Gate 4).
"""

from typing import Any, Protocol


class LLMProviderProtocol(Protocol):
    """Protocol for LLM calls across the generation pipeline."""

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
        temperature: float = 0.3,
    ) -> str:
        """Generate text from LLM.

        Returns: raw text response from the model.
        """
        ...

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        """Generate structured JSON from LLM.

        Returns: parsed dict from JSON response.
        Raises: ValueError if response is not valid JSON.
        """
        ...

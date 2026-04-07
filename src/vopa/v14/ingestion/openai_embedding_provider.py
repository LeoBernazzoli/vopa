"""OpenAI embedding provider for V14 pipeline."""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

logger = logging.getLogger(__name__)

# Default batch size for OpenAI embedding API
MAX_BATCH_SIZE = 2048


class OpenAIEmbeddingProvider:
    """Embedding generation using OpenAI text-embedding-3-large.

    Implements EmbeddingProviderProtocol with batch support.
    """

    def __init__(
        self,
        client: Any,  # openai.OpenAI — typed as Any to avoid hard dependency
        model: str = "text-embedding-3-large",
    ) -> None:
        self.client = client
        self.model = model

    def embed(self, text: str) -> list[float]:
        """Generate embedding for a single text.

        Returns 3072-dim vector for text-embedding-3-large.
        """
        response = self.client.embeddings.create(
            input=[text],
            model=self.model,
        )
        return response.data[0].embedding

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for multiple texts, parallelizing batch calls.

        Splits into batches of MAX_BATCH_SIZE and fires all batches in parallel.
        No rate limits — maximum throughput.
        """
        if not texts:
            return []

        # Single batch — no threading overhead needed
        if len(texts) <= MAX_BATCH_SIZE:
            response = self.client.embeddings.create(
                input=texts, model=self.model,
            )
            sorted_data = sorted(response.data, key=lambda x: x.index)
            return [d.embedding for d in sorted_data]

        # Multiple batches — fire all in parallel
        batches = [
            (i, texts[i : i + MAX_BATCH_SIZE])
            for i in range(0, len(texts), MAX_BATCH_SIZE)
        ]

        results: dict[int, list[list[float]]] = {}

        def _embed_one_batch(idx: int, batch: list[str]) -> tuple[int, list[list[float]]]:
            response = self.client.embeddings.create(
                input=batch, model=self.model,
            )
            sorted_data = sorted(response.data, key=lambda x: x.index)
            return idx, [d.embedding for d in sorted_data]

        with ThreadPoolExecutor(max_workers=len(batches)) as pool:
            futures = [pool.submit(_embed_one_batch, idx, batch) for idx, batch in batches]
            for future in as_completed(futures):
                idx, embs = future.result()
                results[idx] = embs

        # Reassemble in original order
        all_embeddings: list[list[float]] = []
        for idx, _ in batches:
            all_embeddings.extend(results[idx])

        return all_embeddings

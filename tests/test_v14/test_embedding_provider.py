"""Tests for OpenAI Embedding Provider."""

from unittest.mock import MagicMock

import pytest

from vopa.v14.ingestion.openai_embedding_provider import OpenAIEmbeddingProvider


class MockEmbeddingData:
    def __init__(self, embedding: list[float], index: int = 0):
        self.embedding = embedding
        self.index = index


class MockEmbeddingResponse:
    def __init__(self, embeddings: list[list[float]]):
        self.data = [MockEmbeddingData(e, i) for i, e in enumerate(embeddings)]


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.embeddings.create.return_value = MockEmbeddingResponse([[0.1, 0.2, 0.3]])
    return client


@pytest.fixture
def provider(mock_client):
    return OpenAIEmbeddingProvider(client=mock_client)


class TestEmbed:
    def test_embed_returns_vector(self, provider):
        result = provider.embed("hello")
        assert result == [0.1, 0.2, 0.3]

    def test_embed_passes_model(self, provider, mock_client):
        provider.embed("test")
        call = mock_client.embeddings.create.call_args
        assert call.kwargs["model"] == "text-embedding-3-large"
        assert call.kwargs["input"] == ["test"]

    def test_embed_custom_model(self, mock_client):
        provider = OpenAIEmbeddingProvider(client=mock_client, model="text-embedding-3-small")
        provider.embed("test")
        call = mock_client.embeddings.create.call_args
        assert call.kwargs["model"] == "text-embedding-3-small"


class TestEmbedBatch:
    def test_embed_batch_returns_list(self, mock_client):
        mock_client.embeddings.create.return_value = MockEmbeddingResponse(
            [
                [0.1, 0.2],
                [0.3, 0.4],
            ]
        )
        provider = OpenAIEmbeddingProvider(client=mock_client)
        result = provider.embed_batch(["hello", "world"])
        assert len(result) == 2
        assert result[0] == [0.1, 0.2]
        assert result[1] == [0.3, 0.4]

    def test_embed_batch_empty(self, provider):
        result = provider.embed_batch([])
        assert result == []

    def test_embed_batch_single(self, mock_client):
        mock_client.embeddings.create.return_value = MockEmbeddingResponse([[0.5, 0.6]])
        provider = OpenAIEmbeddingProvider(client=mock_client)
        result = provider.embed_batch(["single"])
        assert result == [[0.5, 0.6]]

    def test_embed_batch_preserves_order(self, mock_client):
        """Verify that out-of-order API responses get sorted correctly."""
        response = MockEmbeddingResponse([[0.0], [0.0], [0.0]])
        # Shuffle the index order
        response.data[0] = MockEmbeddingData([0.3, 0.3], index=2)
        response.data[1] = MockEmbeddingData([0.1, 0.1], index=0)
        response.data[2] = MockEmbeddingData([0.2, 0.2], index=1)
        mock_client.embeddings.create.return_value = response
        provider = OpenAIEmbeddingProvider(client=mock_client)
        result = provider.embed_batch(["a", "b", "c"])
        assert result == [[0.1, 0.1], [0.2, 0.2], [0.3, 0.3]]

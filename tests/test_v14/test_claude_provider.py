"""Tests for ClaudeLLMProvider."""

import json
import pytest
from unittest.mock import MagicMock, patch
from vopa.v14.llm.claude_provider import ClaudeLLMProvider


class MockTextBlock:
    def __init__(self, text: str):
        self.text = text


class MockResponse:
    def __init__(self, text: str):
        self.content = [MockTextBlock(text)]


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.messages.create.return_value = MockResponse("Hello world")
    return client


@pytest.fixture
def provider(mock_client):
    return ClaudeLLMProvider(client=mock_client, model="test-model", max_retries=2, retry_base_delay=0.01)


class TestGenerate:
    def test_generate_returns_text(self, provider, mock_client):
        result = provider.generate("system", "user")
        assert result == "Hello world"
        mock_client.messages.create.assert_called_once()

    def test_generate_passes_params(self, provider, mock_client):
        provider.generate("sys prompt", "user prompt", max_tokens=100, temperature=0.5)
        call = mock_client.messages.create.call_args
        assert call.kwargs["system"] == "sys prompt"
        assert call.kwargs["messages"] == [{"role": "user", "content": "user prompt"}]
        assert call.kwargs["max_tokens"] == 100
        assert call.kwargs["temperature"] == 0.5
        assert call.kwargs["model"] == "test-model"

    def test_generate_concatenates_blocks(self, mock_client):
        mock_client.messages.create.return_value = MockResponse("")
        mock_client.messages.create.return_value.content = [
            MockTextBlock("Hello "),
            MockTextBlock("world"),
        ]
        provider = ClaudeLLMProvider(client=mock_client)
        assert provider.generate("s", "u") == "Hello world"

    def test_generate_retries_on_rate_limit(self, mock_client):
        mock_client.messages.create.side_effect = [
            Exception("rate limit exceeded"),
            MockResponse("Success"),
        ]
        provider = ClaudeLLMProvider(client=mock_client, max_retries=3, retry_base_delay=0.01)
        result = provider.generate("s", "u")
        assert result == "Success"
        assert mock_client.messages.create.call_count == 2

    def test_generate_retries_on_overloaded(self, mock_client):
        mock_client.messages.create.side_effect = [
            Exception("overloaded"),
            MockResponse("OK"),
        ]
        provider = ClaudeLLMProvider(client=mock_client, max_retries=3, retry_base_delay=0.01)
        result = provider.generate("s", "u")
        assert result == "OK"

    def test_generate_raises_non_retryable(self, mock_client):
        mock_client.messages.create.side_effect = ValueError("invalid request")
        provider = ClaudeLLMProvider(client=mock_client, max_retries=3, retry_base_delay=0.01)
        with pytest.raises(ValueError, match="invalid request"):
            provider.generate("s", "u")
        assert mock_client.messages.create.call_count == 1

    def test_generate_raises_after_max_retries(self, mock_client):
        mock_client.messages.create.side_effect = Exception("rate limit exceeded")
        provider = ClaudeLLMProvider(client=mock_client, max_retries=2, retry_base_delay=0.01)
        with pytest.raises(Exception, match="rate limit"):
            provider.generate("s", "u")
        assert mock_client.messages.create.call_count == 2


class TestGenerateJson:
    def test_generate_json_parses_dict(self, mock_client):
        mock_client.messages.create.return_value = MockResponse('{"key": "value"}')
        provider = ClaudeLLMProvider(client=mock_client)
        result = provider.generate_json("s", "u")
        assert result == {"key": "value"}

    def test_generate_json_extracts_from_code_block(self, mock_client):
        response = '```json\n{"key": "value"}\n```'
        mock_client.messages.create.return_value = MockResponse(response)
        provider = ClaudeLLMProvider(client=mock_client)
        result = provider.generate_json("s", "u")
        assert result == {"key": "value"}

    def test_generate_json_wraps_list(self, mock_client):
        mock_client.messages.create.return_value = MockResponse('[{"a": 1}]')
        provider = ClaudeLLMProvider(client=mock_client)
        result = provider.generate_json("s", "u")
        assert result == {"items": [{"a": 1}]}

    def test_generate_json_raises_on_invalid(self, mock_client):
        mock_client.messages.create.return_value = MockResponse("not json at all")
        provider = ClaudeLLMProvider(client=mock_client)
        with pytest.raises(ValueError, match="Failed to parse JSON"):
            provider.generate_json("s", "u")

    def test_generate_json_uses_low_temperature(self, mock_client):
        mock_client.messages.create.return_value = MockResponse('{"k": "v"}')
        provider = ClaudeLLMProvider(client=mock_client)
        provider.generate_json("s", "u")
        call = mock_client.messages.create.call_args
        assert call.kwargs["temperature"] == 0.1

    def test_generate_json_nested_code_block(self, mock_client):
        response = 'Here is the result:\n```\n{"nested": {"key": [1, 2, 3]}}\n```\nDone.'
        mock_client.messages.create.return_value = MockResponse(response)
        provider = ClaudeLLMProvider(client=mock_client)
        result = provider.generate_json("s", "u")
        assert result == {"nested": {"key": [1, 2, 3]}}


class TestProtocolCompliance:
    def test_implements_generate(self, provider):
        assert hasattr(provider, "generate")
        assert callable(provider.generate)

    def test_implements_generate_json(self, provider):
        assert hasattr(provider, "generate_json")
        assert callable(provider.generate_json)

"""Robustness tests for LiteLLMClient fallback, logging, and trace metadata."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel

from jobpilot.core.llm.cache import LLMCache
from jobpilot.core.llm.client import AllModelsFailedError, LiteLLMClient


class _DummyResponse(BaseModel):
    answer: str


def _make_completion(content: str, finish_reason: str = "stop") -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason=finish_reason,
                message=SimpleNamespace(content=content),
            )
        ]
    )


def _make_client(tmp_path: Path, max_retries: int = 1) -> LiteLLMClient:
    return LiteLLMClient(
        model="primary-model",
        fallback_models=["fallback-model"],
        cache=LLMCache(db_path=tmp_path / "llm_cache.sqlite"),
        temperature=0.0,
        max_tokens=256,
        max_retries=max_retries,
        validate_on_init=False,
    )


def test_fallback_on_429_rate_limit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """E01-REQ-04: Primary 429 error logs failure, increments retries, and falls back."""
    class RateLimitErr(Exception):
        status_code = 429

    mock_completion = MagicMock(
        side_effect=[
            RateLimitErr("429 rate limit exceeded"),
            _make_completion('{"answer": "ok-from-fallback"}'),
        ]
    )
    monkeypatch.setattr("jobpilot.core.llm.client.litellm.completion", mock_completion)

    client = _make_client(tmp_path)
    with caplog.at_level("WARNING"):
        result = client.complete_structured("sys", "usr", _DummyResponse)

    assert result.answer == "ok-from-fallback"
    assert client.last_used_model == "fallback-model"
    assert len(client.call_logs) == 2
    assert client.call_logs[0]["model_used"] == "primary-model"
    assert client.call_logs[0]["finish_reason"] == "error"

    trace = client.last_call_trace
    assert trace is not None
    assert trace["model_used"] == "fallback-model"
    assert trace["finish_reason"] == "stop"
    assert trace["retries"] == 1
    assert trace["cache_hit"] is False
    assert trace["latency_ms"] >= 0.0
    assert "llm_provider_error" in caplog.text


def test_fallback_on_timeout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """E01-REQ-04: Primary timeout error triggers fallback model."""
    mock_completion = MagicMock(
        side_effect=[
            RuntimeError("Request timeout after 10s"),
            _make_completion('{"answer": "ok-after-timeout"}'),
        ]
    )
    monkeypatch.setattr("jobpilot.core.llm.client.litellm.completion", mock_completion)

    client = _make_client(tmp_path)
    result = client.complete_structured("sys", "usr", _DummyResponse)

    assert result.answer == "ok-after-timeout"
    trace = client.last_call_trace
    assert trace is not None
    assert trace["model_used"] == "fallback-model"
    assert trace["retries"] == 1


def test_fallback_on_length_truncation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """E01-REQ-04: finish_reason='length' logs truncation and falls back to next model."""
    mock_completion = MagicMock(
        side_effect=[
            _make_completion('{"answer": "trunc', finish_reason="length"),
            _make_completion('{"answer": "complete"}', finish_reason="stop"),
        ]
    )
    monkeypatch.setattr("jobpilot.core.llm.client.litellm.completion", mock_completion)

    client = _make_client(tmp_path)
    with caplog.at_level("WARNING"):
        result = client.complete_structured("sys", "usr", _DummyResponse)

    assert result.answer == "complete"
    trace = client.last_call_trace
    assert trace is not None
    assert trace["model_used"] == "fallback-model"
    assert trace["finish_reason"] == "stop"
    assert trace["retries"] == 1
    assert "llm_truncated" in caplog.text


def test_fallback_on_malformed_json_and_validation_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """E01-REQ-04: Malformed JSON / ValidationError retries primary then falls back."""
    mock_completion = MagicMock(
        side_effect=[
            _make_completion("{not-valid-json"),
            _make_completion('{"wrong_field": 123}'),
            _make_completion('{"answer": "valid-fallback"}'),
        ]
    )
    monkeypatch.setattr("jobpilot.core.llm.client.litellm.completion", mock_completion)

    client = _make_client(tmp_path, max_retries=1)
    with caplog.at_level("WARNING"):
        result = client.complete_structured("sys", "usr", _DummyResponse)

    assert result.answer == "valid-fallback"
    trace = client.last_call_trace
    assert trace is not None
    assert trace["model_used"] == "fallback-model"
    assert trace["retries"] == 2
    assert "llm_parse_failure" in caplog.text


def test_all_models_failed_raises(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """E01-REQ-04: Raises AllModelsFailedError only when primary and all fallbacks fail."""
    mock_completion = MagicMock(
        side_effect=[
            RuntimeError("429 rate limit"),
            _make_completion('{"answer": "trunc', finish_reason="length"),
        ]
    )
    monkeypatch.setattr("jobpilot.core.llm.client.litellm.completion", mock_completion)

    client = _make_client(tmp_path)
    with pytest.raises(AllModelsFailedError):
        client.complete_structured("sys", "usr", _DummyResponse)


def test_cache_hit_records_trace_metadata(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Cache hits append a 5-field trace entry to call_logs and expose last_call_trace."""
    mock_completion = MagicMock(
        return_value=_make_completion('{"answer": "cached-val"}')
    )
    monkeypatch.setattr("jobpilot.core.llm.client.litellm.completion", mock_completion)

    client = _make_client(tmp_path)
    first = client.complete_structured("sys", "usr", _DummyResponse)
    second = client.complete_structured("sys", "usr", _DummyResponse)

    assert first.answer == "cached-val"
    assert second.answer == "cached-val"
    assert mock_completion.call_count == 1
    assert len(client.call_logs) == 2

    trace = client.last_call_trace
    assert trace is not None
    assert trace["model_used"] == "primary-model"
    assert trace["cache_hit"] is True
    assert trace["retries"] == 0
    assert trace["latency_ms"] >= 0.0

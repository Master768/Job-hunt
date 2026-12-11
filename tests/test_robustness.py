"""Tests for model robustness: call logging, length truncation, JD keyword backstop, and parse_suspect."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from jobpilot.llm.cache import LLMCache
from jobpilot.llm.client import LiteLLMClient
from jobpilot.parser import backfill_jd_keywords
from jobpilot.schemas import ParsedJD, Verdict
from jobpilot.scorer import check_parse_sanity


def test_litellm_client_fails_loudly_on_finish_reason_length(monkeypatch) -> None:
    def fake_completion(**kwargs):
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="length",
                    message=SimpleNamespace(content='{"title": "Truncated'),
                )
            ]
        )

    monkeypatch.setattr("jobpilot.llm.client.litellm.completion", fake_completion)
    client = LiteLLMClient(
        model="openrouter/test-model",
        cache=LLMCache(":memory:"),
        max_tokens=128,
    )
    with pytest.raises(RuntimeError, match="finish_reason='length'"):
        client.complete_structured("sys", "user", ParsedJD)

    assert len(client.call_logs) == 1
    assert client.call_logs[0]["model"] == "openrouter/test-model"
    assert client.call_logs[0]["finish_reason"] == "length"
    assert client.call_logs[0]["max_tokens"] == 128


def test_litellm_client_logs_and_retries_on_bad_json(monkeypatch) -> None:
    calls = {"n": 0}

    def fake_completion(**kwargs):
        calls["n"] += 1
        content = (
            "not valid json"
            if calls["n"] == 1
            else '{"title": "AI Intern", "must_have_skills": ["Python"]}'
        )
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(content=content),
                )
            ]
        )

    monkeypatch.setattr("jobpilot.llm.client.litellm.completion", fake_completion)
    client = LiteLLMClient(model="openrouter/test-model", cache=LLMCache(":memory:"))
    out = client.complete_structured("sys", "user", ParsedJD)
    assert out.title == "AI Intern"
    assert len(client.call_logs) == 2
    assert client.call_logs[1]["retries"] == 1
    assert client.call_logs[1]["parse_failures"] == 1


def test_backfill_jd_keywords_recovers_dropped_skills() -> None:
    raw_jd = (
        "Required: Python and RAG experience.\n"
        "Preferred: familiarity with pandas and scikit-learn."
    )
    sparse = ParsedJD(title="AI/ML Intern", must_have_skills=[], nice_to_have_skills=[])
    master_path = Path(__file__).resolve().parents[1] / "master_resume.yaml"
    filled = backfill_jd_keywords(sparse, raw_jd, master_resume_path=master_path)

    must_low = {s.lower() for s in filled.must_have_skills}
    nice_low = {s.lower() for s in filled.nice_to_have_skills}
    assert "python" in must_low
    assert "rag" in must_low
    assert "pandas" in nice_low
    assert "scikit-learn" in nice_low


def test_parse_sanity_returns_suspect_on_few_reqs_or_zero_coverage_with_overlap() -> None:
    warn_few = check_parse_sanity(total_requirements=3, must_have_coverage=0.5, keyword_overlap_ratio=0.5)
    assert warn_few is not None and "Parse suspect" in warn_few

    warn_zero = check_parse_sanity(total_requirements=8, must_have_coverage=0.0, keyword_overlap_ratio=0.5)
    assert warn_zero is not None and "0%" in warn_zero

    assert check_parse_sanity(total_requirements=8, must_have_coverage=0.75, keyword_overlap_ratio=0.5) is None
    assert Verdict.PARSE_SUSPECT.value == "parse suspect"

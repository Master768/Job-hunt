"""Tests for model robustness: call logging, length truncation, JD keyword backstop, and parse_suspect."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from eval_harness.run_eval import _offline_embed
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.evidence_judge.pipeline import evaluate_resume_vs_jd
from jobpilot.agents.evidence_judge.scorer import check_parse_sanity
from jobpilot.agents.jd_analyst.parser import backfill_jd_keywords
from jobpilot.core.llm.cache import LLMCache
from jobpilot.core.llm.client import (
    AllModelsFailedError,
    LiteLLMClient,
    validate_openrouter_models,
)
from jobpilot.core.schemas import ParsedJD, Verdict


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

    monkeypatch.setattr("jobpilot.core.llm.client.litellm.completion", fake_completion)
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

    monkeypatch.setattr("jobpilot.core.llm.client.litellm.completion", fake_completion)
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


def test_fallback_model_used_and_recorded_on_not_found(monkeypatch) -> None:
    class NotFoundError(Exception):
        status_code = 404

    def fake_completion(**kwargs):
        model = kwargs["model"]
        if model == "openrouter/retired-model":
            raise NotFoundError("Model retired")
        schema_prompt = kwargs["messages"][0]["content"]
        if "ParsedJD" in schema_prompt:
            payload = (
                '{"title": "AI Intern", "must_have_skills": ["Python", "ML"], '
                '"nice_to_have_skills": ["Pandas"], "responsibilities": ["Analyze data", "Test models"], '
                '"seniority": "intern"}'
            )
        else:
            payload = '{"status": "supported", "supported": true, "evidence_quote": "Python", "reasoning": "Found."}'
        return SimpleNamespace(
            choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=payload))]
        )

    monkeypatch.setattr("jobpilot.core.llm.client.litellm.completion", fake_completion)
    cache = LLMCache(":memory:")
    client = LiteLLMClient(
        model="openrouter/retired-model",
        fallback_models=["openrouter/google/gemini-2.5-flash"],
        cache=cache,
    )
    master_path = Path(__file__).resolve().parents[1] / "master_resume.yaml"
    report = evaluate_resume_vs_jd(
        resume_source=master_path,
        jd_source="Title: AI Intern\nMust-have: Python, ML\nResponsibilities: Analyze data; Test models",
        llm=client,
        semantic_matcher=SemanticMatcher(embed_fn=_offline_embed),
    )
    assert client.last_used_model == "openrouter/google/gemini-2.5-flash"
    assert report.model_name == "openrouter/google/gemini-2.5-flash"


def test_all_models_fail_raises_error_and_produces_no_score(monkeypatch) -> None:
    class NotFoundError(Exception):
        status_code = 404

    def always_fail(**kwargs):
        raise NotFoundError("Unavailable")

    monkeypatch.setattr("jobpilot.core.llm.client.litellm.completion", always_fail)
    client = LiteLLMClient(
        model="openrouter/retired-1",
        fallback_models=["openrouter/retired-2"],
        cache=LLMCache(":memory:"),
    )
    master_path = Path(__file__).resolve().parents[1] / "master_resume.yaml"
    produced_report = None
    with pytest.raises(AllModelsFailedError):
        produced_report = evaluate_resume_vs_jd(
            resume_source=master_path,
            jd_source="Title: AI Intern\nMust-have: Python",
            llm=client,
            semantic_matcher=SemanticMatcher(embed_fn=_offline_embed),
        )
    assert produced_report is None


def test_openrouter_startup_check_lists_alternatives_on_retired_slug(monkeypatch) -> None:
    def fake_get(url, timeout=10.0):
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {
                "data": [
                    {"id": "google/gemini-2.5-flash", "supported_parameters": ["structured_outputs"]},
                    {"id": "openai/gpt-4o-mini", "supported_parameters": ["response_format"]},
                ]
            },
        )

    monkeypatch.setattr("jobpilot.core.llm.client.httpx.get", fake_get)
    # Valid slug passes
    assert validate_openrouter_models(["openrouter/google/gemini-2.5-flash"]) == [
        "openrouter/google/gemini-2.5-flash"
    ]
    # Retired slug fails loudly with alternatives
    with pytest.raises(RuntimeError, match="openrouter/google/gemini-2.5-flash"):
        validate_openrouter_models(["openrouter/google/gemini-2.0-flash-001"])

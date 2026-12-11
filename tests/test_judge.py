"""Unit tests for the evidence judge and exact-substring verification guardrail."""

from typing import TypeVar

from pydantic import BaseModel

from jobpilot.agents.evidence_judge.judge import (
    apply_evidence_guardrail,
    judge_jd_requirements,
    verify_evidence_quote,
)
from jobpilot.core.schemas import (
    LLMEvidenceOutput,
    ParsedJD,
    ResumeBullet,
    ResumeDocument,
)

T = TypeVar("T", bound=BaseModel)

SAMPLE_RESUME = (
    "Built a production RAG pipeline using Python, FastAPI, and PostgreSQL "
    "that reduced query latency by 40%."
)


def test_verify_evidence_quote_exact_match() -> None:
    assert verify_evidence_quote("Built a production RAG pipeline", SAMPLE_RESUME) is True
    assert verify_evidence_quote("Built a production rag pipeline", SAMPLE_RESUME) is False
    assert verify_evidence_quote("   ", SAMPLE_RESUME) is False
    assert verify_evidence_quote("", SAMPLE_RESUME) is False


def test_guardrail_accepts_exact_substring() -> None:
    llm_out = LLMEvidenceOutput(
        status="supported",
        supported=True,
        evidence_quote="using Python, FastAPI, and PostgreSQL",
        reasoning="Directly lists Python and FastAPI.",
    )
    judgment = apply_evidence_guardrail("FastAPI", "must_have", llm_out, SAMPLE_RESUME)
    assert judgment.status == "supported"
    assert judgment.supported is True
    assert judgment.credit == 1.0
    assert judgment.rejected_unverified_quote is False
    assert judgment.evidence_quote == "using Python, FastAPI, and PostgreSQL"


def test_keyword_only_must_have_downgraded_to_partial() -> None:
    llm_out = LLMEvidenceOutput(
        status="supported",
        supported=True,
        evidence_quote="RAG",
        reasoning="Single-word keyword match.",
    )
    judgment = apply_evidence_guardrail("RAG", "must_have", llm_out, SAMPLE_RESUME)
    assert judgment.status == "partial"
    assert judgment.supported is False
    assert judgment.credit == 0.5
    assert judgment.keyword_only_downgrade is True


def test_partial_status_requires_exact_substring() -> None:
    llm_out = LLMEvidenceOutput(
        status="partial",
        supported=False,
        evidence_quote="Nonexistent bullet text",
        reasoning="Fabricated partial quote.",
    )
    judgment = apply_evidence_guardrail("Regression testing", "responsibility", llm_out, SAMPLE_RESUME)
    assert judgment.status == "unsupported"
    assert judgment.credit == 0.0
    assert judgment.rejected_unverified_quote is True


def test_guardrail_rejects_paraphrased_quote() -> None:
    llm_out = LLMEvidenceOutput(
        supported=True,
        evidence_quote="Created a RAG service with FastAPI and Postgres",
        reasoning="Paraphrased from resume.",
    )
    judgment = apply_evidence_guardrail("FastAPI", "must_have", llm_out, SAMPLE_RESUME)
    assert judgment.supported is False
    assert judgment.rejected_unverified_quote is True
    assert judgment.evidence_quote == ""
    assert "not an exact substring" in judgment.reasoning


def test_guardrail_rejects_empty_quote_when_supported_true() -> None:
    llm_out = LLMEvidenceOutput(
        supported=True,
        evidence_quote="",
        reasoning="Claimed supported without quote.",
    )
    judgment = apply_evidence_guardrail("Python", "must_have", llm_out, SAMPLE_RESUME)
    assert judgment.supported is False
    assert judgment.rejected_unverified_quote is True


def test_judge_jd_requirements_with_mock_llm() -> None:
    class MockLLM:
        def complete_structured(
            self, system_prompt: str, user_prompt: str, response_model: type[T]
        ) -> T:
            if "Kubernetes" in user_prompt:
                return response_model.model_validate(
                    {
                        "supported": True,
                        "evidence_quote": "Deployed on Kubernetes cluster",  # fabricated!
                        "reasoning": "Hallucinated quote.",
                    }
                )
            return response_model.model_validate(
                {
                    "supported": True,
                    "evidence_quote": "Built a production RAG pipeline",
                    "reasoning": "Exact match.",
                }
            )

    resume = ResumeDocument(
        raw_text=SAMPLE_RESUME,
        bullets=[ResumeBullet(id="b1", section="experience", text=SAMPLE_RESUME)],
    )
    jd = ParsedJD(
        title="AI Engineer",
        must_have_skills=["RAG", "Kubernetes"],
    )

    judgments = judge_jd_requirements(jd, resume, MockLLM())
    by_req = {j.requirement: j for j in judgments}

    assert by_req["RAG"].supported is True
    assert by_req["RAG"].rejected_unverified_quote is False
    assert by_req["Kubernetes"].supported is False
    assert by_req["Kubernetes"].rejected_unverified_quote is True

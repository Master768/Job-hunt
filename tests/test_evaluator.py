"""End-to-end tests for determinism, unrelated JDs, and planted requirements."""

from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from eval_harness.run_eval import OfflineHeuristicLLM, _offline_embed
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.evidence_judge.pipeline import evaluate_resume_vs_jd
from jobpilot.core.loaders import load_resume
from jobpilot.core.schemas import Verdict

T = TypeVar("T", bound=BaseModel)

RESUME_PATH = Path(__file__).resolve().parents[1] / "master_resume.yaml"


def _run_offline(jd_text: str):
    resume_doc = load_resume(RESUME_PATH)
    llm = OfflineHeuristicLLM(resume_doc.raw_text)
    sem = SemanticMatcher(embed_fn=_offline_embed)
    return evaluate_resume_vs_jd(
        resume_source=RESUME_PATH,
        jd_source=jd_text,
        llm=llm,
        semantic_matcher=sem,
    )


def test_determinism_same_inputs_identical_report() -> None:
    jd = (
        "Title: AI Engineer\n"
        "Seniority: intern\n"
        "Must-have: Python, RAG, FastAPI\n"
        "Nice-to-have: SQL\n"
        "Responsibilities: Build hybrid RAG system; Evaluate retrieval benchmarks\n"
    )
    r1 = _run_offline(jd)
    r2 = _run_offline(jd)
    assert r1.model_dump() == r2.model_dump()


def test_unrelated_jd_scores_below_15_and_skips() -> None:
    jd = (
        "Title: Principal iOS Firmware Architect\n"
        "Seniority: principal\n"
        "Must-have: Swift, Objective-C, Xcode, Metal, CoreData\n"
        "Nice-to-have: RTOS, ARM\n"
        "Responsibilities: Architect iOS mobile apps; Optimize Metal shaders\n"
    )
    report = _run_offline(jd)
    assert report.overall_score < 15.0
    assert report.verdict == Verdict.SKIP


def test_planted_missing_requirement_in_real_gaps() -> None:
    jd = (
        "Title: Platform AI Engineer\n"
        "Seniority: intern\n"
        "Must-have: Python, Kubernetes\n"
        "Responsibilities: Build hybrid RAG system\n"
    )
    report = _run_offline(jd)
    real_gap_names = {item.requirement for item in report.missing_real_gaps}
    assert "Kubernetes" in real_gap_names


def test_planted_satisfied_requirement_matches_full_bullet() -> None:
    jd = (
        "Title: RAG Engineer\n"
        "Seniority: intern\n"
        "Must-have: Qdrant\n"
        "Responsibilities: Build hybrid RAG system\n"
    )
    report = _run_offline(jd)
    by_req = {m.requirement: m for m in report.matched_items}
    assert "Qdrant" in by_req
    assert by_req["Qdrant"].status == "supported"
    assert len(by_req["Qdrant"].evidence_quote.split()) >= 4

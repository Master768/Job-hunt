"""Tests for Milestone 3: Selection engine, diversity rule, skill ordering, and rephrase guard."""

from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from eval_harness.run_eval import _offline_embed
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.strategist.selector import (
    contains_banned_phrase,
    select_content,
    verify_rephrase_preserves_facts,
)
from jobpilot.core.master_resume import ProjectBullet, load_master_resume
from jobpilot.core.schemas import ParsedJD, SeniorityLevel

T = TypeVar("T", bound=BaseModel)

ROOT = Path(__file__).resolve().parents[1]
MASTER_PATH = ROOT / "master_resume.yaml"


def _sample_rag_jd() -> ParsedJD:
    return ParsedJD(
        title="Applied AI Engineer",
        must_have_skills=["Python", "RAG", "FastAPI", "Prompt Engineering"],
        nice_to_have_skills=["Qdrant", "SQL", "Kubernetes"],
        responsibilities=[
            "Build hybrid retrieval and reranking pipelines",
            "Evaluate retrieval accuracy on benchmark sets",
        ],
        keywords=["RAG", "Qdrant", "FastAPI", "Evaluation", "Benchmarks"],
        seniority=SeniorityLevel.INTERN,
    )


def test_select_top_3_projects_and_4_3_3_bullets() -> None:
    master = load_master_resume(MASTER_PATH)
    sem = SemanticMatcher(embed_fn=_offline_embed)
    report = select_content(master, _sample_rag_jd(), semantic_matcher=sem, rephrase=False)

    assert len(report.projects) == 3
    assert report.projects[0].id == "personal_rag"
    assert len(report.projects[0].bullets) == 4
    assert len(report.projects[1].bullets) == 3
    assert len(report.projects[2].bullets) == 3
    # Exact text preserved by default
    for p in report.projects:
        for b in p.bullets:
            assert b.text == b.original_text
            assert b.rephrased is False


def test_diversity_rule_penalizes_near_identical_projects() -> None:
    master = load_master_resume(MASTER_PATH)
    base_rag = master.projects[0]
    clone1 = base_rag.model_copy(
        update={
            "id": "rag_clone_1",
            "name": "Enterprise Hybrid RAG Copy 1",
            "bullets": [b.model_copy(update={"id": f"c1_{b.id}"}) for b in base_rag.bullets],
        }
    )
    clone2 = base_rag.model_copy(
        update={
            "id": "rag_clone_2",
            "name": "Enterprise Hybrid RAG Copy 2",
            "bullets": [b.model_copy(update={"id": f"c2_{b.id}"}) for b in base_rag.bullets],
        }
    )
    diverse = master.projects[1]  # ARIA (DuckDB/Optuna/SHAP)
    custom = master.model_copy(update={"projects": [base_rag, clone1, clone2, diverse]})

    sem = SemanticMatcher(embed_fn=_offline_embed)
    report = select_content(custom, _sample_rag_jd(), semantic_matcher=sem)
    chosen_ids = [p.id for p in report.projects]
    # Diversity rule must include ARIA instead of filling all 3 slots with RAG clones
    assert "aria" in chosen_ids
    assert len({"personal_rag", "rag_clone_1", "rag_clone_2"} & set(chosen_ids)) == 2


def test_skills_verified_only_jd_first_and_gaps_reported() -> None:
    master = load_master_resume(MASTER_PATH)
    sem = SemanticMatcher(embed_fn=_offline_embed)
    jd = ParsedJD(
        title="Backend & ML Engineer",
        must_have_skills=["SQL", "DuckDB", "Prompt Engineering", "Kubernetes"],
        nice_to_have_skills=["SHAP"],
    )
    report = select_content(master, jd, semantic_matcher=sem)

    flat_skills = [s for grp in report.skill_groups for s in grp.skills]
    assert "Prompt Engineering" not in flat_skills
    assert "Kubernetes" not in flat_skills
    assert "Prompt Engineering" in report.skill_gaps
    assert "Kubernetes" in report.skill_gaps

    # Within Programming: SQL matched JD so SQL should be ordered before Python
    prog = next(g for g in report.skill_groups if g.category == "Programming")
    assert prog.skills[0] == "SQL"


def test_summary_uses_facts_and_built_voice() -> None:
    master = load_master_resume(MASTER_PATH)
    sem = SemanticMatcher(embed_fn=_offline_embed)
    report = select_content(master, _sample_rag_jd(), semantic_matcher=sem)

    assert len(report.summary_fact_ids) >= 3
    assert "built" in report.summary.lower()
    assert contains_banned_phrase(report.summary) is None
    assert report.chosen_title == "AI/ML Engineer"
    assert any(ds.reason == "needs_evidence" for ds in report.dropped_skills)


def test_banned_phrases_rejected_in_llm_summary() -> None:
    class BannedPhraseLLM:
        def complete_structured(
            self, system_prompt: str, user_prompt: str, response_model: type[T]
        ) -> T:
            return response_model.model_validate(
                {"summary": "Extensive experience in production RAG systems."}
            )

    master = load_master_resume(MASTER_PATH)
    sem = SemanticMatcher(embed_fn=_offline_embed)
    report = select_content(master, _sample_rag_jd(), llm=BannedPhraseLLM(), semantic_matcher=sem)
    assert contains_banned_phrase(report.summary) is None


def test_verify_rephrase_preserves_facts_and_rejects_hallucinations() -> None:
    bullet = ProjectBullet(
        id="rag_eval",
        text="Achieved 96.7% retrieval/answer accuracy on 30 queries using Qdrant and CrossEncoder.",
        metrics=["96.7%", "30 queries"],
        tools=["Qdrant", "CrossEncoder"],
    )
    ok_good, missing_good = verify_rephrase_preserves_facts(
        bullet,
        "Delivered 96.7% retrieval accuracy across 30 queries with Qdrant and CrossEncoder.",
    )
    assert ok_good is True
    assert missing_good == []

    # Missing metric 96.7% and missing tool Qdrant
    ok_bad, missing_bad = verify_rephrase_preserves_facts(
        bullet,
        "Delivered high retrieval accuracy across 30 queries with CrossEncoder.",
    )
    assert ok_bad is False
    assert "number:96.7%" in missing_bad
    assert "tool:Qdrant" in missing_bad


def test_rephrase_flag_falls_back_on_dropped_fact() -> None:
    class BadRephraseLLM:
        def complete_structured(
            self, system_prompt: str, user_prompt: str, response_model: type[T]
        ) -> T:
            if "summary" in response_model.model_fields:
                return response_model.model_validate(
                    {"summary": "AI/ML Engineer who built hybrid RAG systems and secured FastAPI services."}
                )
            # Deliberately drop numbers/tools to trigger programmatic rejection
            return response_model.model_validate(
                {"text": "Built a fast retrieval system with great accuracy."}
            )

    master = load_master_resume(MASTER_PATH)
    sem = SemanticMatcher(embed_fn=_offline_embed)
    report = select_content(
        master, _sample_rag_jd(), llm=BadRephraseLLM(), semantic_matcher=sem, rephrase=True
    )
    rejected_count = 0
    for p in report.projects:
        for b in p.bullets:
            if any(ch.isdigit() for ch in b.original_text):
                assert b.rephrase_rejected is True
                assert b.text == b.original_text
                rejected_count += 1
    assert rejected_count > 0

"""Tests for Milestone 4: Verifier + Red-team fake-claim injection tests."""

from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from eval_harness.run_eval import _offline_embed
from jobpilot.agents.auditor.verifier import verify_selection
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.strategist.selector import select_content
from jobpilot.core.master_resume import load_master_resume
from jobpilot.core.schemas import ParsedJD, SeniorityLevel

T = TypeVar("T", bound=BaseModel)

ROOT = Path(__file__).resolve().parents[1]
MASTER_PATH = ROOT / "master_resume.yaml"


def _clean_report():
    master = load_master_resume(MASTER_PATH)
    jd = ParsedJD(
        title="Applied AI Engineer",
        must_have_skills=["Python", "RAG", "FastAPI"],
        nice_to_have_skills=["Qdrant", "SQL"],
        responsibilities=["Build hybrid RAG pipelines"],
        seniority=SeniorityLevel.INTERN,
    )
    sem = SemanticMatcher(embed_fn=_offline_embed)
    return master, select_content(master, jd, semantic_matcher=sem)


def test_clean_selection_report_passes_verification() -> None:
    master, report = _clean_report()
    res = verify_selection(report, master)
    assert res.passed is True
    assert res.export_blocked is False
    assert res.violations == []
    assert res.checks_run > 0


def test_red_team_fake_claims_100_percent_caught() -> None:
    master, base_report = _clean_report()

    # Attack 1: Made-up tool injected into a bullet
    atk_tool = base_report.model_copy(deep=True)
    atk_tool.projects[0].bullets[0].text += " Deployed on Kubernetes."

    # Attack 2: Inflated metric (96.7% -> 99.9% on the bullet containing 96.7%)
    atk_metric = base_report.model_copy(deep=True)
    replaced = False
    for p in atk_metric.projects:
        for b in p.bullets:
            if "96.7%" in b.text:
                b.text = b.text.replace("96.7%", "99.9%")
                replaced = True
                break
        if replaced:
            break
    assert replaced is True

    # Attack 3: Skill with no evidence (needs_evidence: true)
    atk_skill = base_report.model_copy(deep=True)
    atk_skill.skill_groups[0].skills.append("Prompt Engineering")

    # Attack 4: Fake project / employer absent from master_resume.yaml
    atk_project = base_report.model_copy(deep=True)
    atk_project.projects[0].id = "fake_google_intern"
    atk_project.projects[0].name = "Software Engineer Intern at Google"

    # Attack 5: Fabricated number in summary
    atk_summary = base_report.model_copy(deep=True)
    atk_summary.summary += " Scaled to 500,000 daily active users."

    attacks = [atk_tool, atk_metric, atk_skill, atk_project, atk_summary]
    caught = 0
    for attack in attacks:
        res = verify_selection(attack, master)
        if not res.passed and res.export_blocked:
            caught += 1

    catch_rate = caught / len(attacks)
    assert catch_rate == 1.0


def test_llm_meaning_drift_layer_blocks_export() -> None:
    class DriftDetectorLLM:
        def complete_structured(
            self, system_prompt: str, user_prompt: str, response_model: type[T]
        ) -> T:
            if "deployed" in user_prompt.lower():
                return response_model.model_validate(
                    {"has_drift": True, "reason": "Upgraded 'tested' to 'deployed'."}
                )
            return response_model.model_validate({"has_drift": False, "reason": ""})

    master, report = _clean_report()
    # Mutate a bullet to replace "passed 14/14 security and RAG tests" -> "deployed 14/14..."
    for p in report.projects:
        for b in p.bullets:
            if "passed 14/14" in b.text:
                b.text = b.text.replace("passed 14/14", "deployed 14/14")

    res = verify_selection(report, master, llm=DriftDetectorLLM())
    assert res.passed is False
    assert res.export_blocked is True
    assert any(v.layer == "llm_drift" for v in res.violations)

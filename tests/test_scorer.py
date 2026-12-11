"""Unit tests for the pure-Python scorer."""

from jobpilot.agents.evidence_judge.scorer import compute_scores, score_level_fit
from jobpilot.core.config import ScoringConfig
from jobpilot.core.schemas import (
    EvidenceJudgment,
    SemanticMatch,
    SeniorityLevel,
    Verdict,
)


def _judgment(req: str, cat: str, status: str) -> EvidenceJudgment:
    return EvidenceJudgment(
        requirement=req,
        category=cat,  # type: ignore[arg-type]
        status=status,  # type: ignore[arg-type]
        supported=(status == "supported"),
        evidence_quote="exact" if status != "unsupported" else "",
    )


def test_full_score_and_apply_verdict() -> None:
    judgments = [
        _judgment("Python", "must_have", "supported"),
        _judgment("Kubernetes", "must_have", "supported"),
        _judgment("GraphQL", "nice_to_have", "supported"),
        _judgment("Build APIs", "responsibility", "supported"),
    ]
    sem = [SemanticMatch(requirement="Build APIs", similarity=1.0)]

    overall, areas, verdict = compute_scores(
        judgments=judgments,
        semantic_matches=sem,
        resume_level=SeniorityLevel.SENIOR,
        jd_level=SeniorityLevel.SENIOR,
        config=ScoringConfig(),
    )

    assert areas.must_haves == 45.0
    assert areas.nice_to_haves == 15.0
    assert areas.project_relevance == 25.0
    assert areas.level_fit == 15.0
    assert overall == 100.0
    assert verdict == Verdict.APPLY


def test_tailor_first_verdict_on_partial_match() -> None:
    judgments = [
        _judgment("Python", "must_have", "supported"),
        _judgment("Rust", "must_have", "unsupported"),
        _judgment("Docker", "nice_to_have", "supported"),
        _judgment("Design pipelines", "responsibility", "supported"),
    ]
    sem = [SemanticMatch(requirement="Design pipelines", similarity=0.5)]

    overall, areas, verdict = compute_scores(
        judgments=judgments,
        semantic_matches=sem,
        resume_level=SeniorityLevel.MID,
        jd_level=SeniorityLevel.SENIOR,
        config=ScoringConfig(),
    )

    # must_ratio=0.5 -> multiplier=0.5+0.5*0.5=0.75 -> must=22.5, nice=15.0, proj=20.0*0.75=15.0, lvl=9.75*0.75=7.31
    assert areas.must_haves == 22.5
    assert areas.nice_to_haves == 15.0
    assert areas.project_relevance == 15.0
    assert areas.level_fit == 7.31
    assert overall == 59.81
    assert verdict == Verdict.TAILOR_FIRST


def test_skip_verdict_on_low_match() -> None:
    judgments = [
        _judgment("Go", "must_have", "unsupported"),
        _judgment("Kubernetes", "must_have", "unsupported"),
        _judgment("Terraform", "nice_to_have", "unsupported"),
        _judgment("Lead infra", "responsibility", "unsupported"),
    ]
    sem = [SemanticMatch(requirement="Lead infra", similarity=0.1)]

    overall, areas, verdict = compute_scores(
        judgments=judgments,
        semantic_matches=sem,
        resume_level=SeniorityLevel.INTERN,
        jd_level=SeniorityLevel.STAFF,
        config=ScoringConfig(),
    )

    assert areas.must_haves == 0.0
    assert areas.nice_to_haves == 0.0
    assert areas.project_relevance == 0.5
    assert areas.level_fit == 0.75
    assert overall == 1.25
    assert verdict == Verdict.SKIP


def test_hard_skip_rule_below_one_third_must_haves() -> None:
    # 1 of 4 must-haves matched (0.25 < 1/3) -> must be SKIP even if other areas are maxed
    judgments = [
        _judgment("Python", "must_have", "supported"),
        _judgment("Java", "must_have", "unsupported"),
        _judgment("Kotlin", "must_have", "unsupported"),
        _judgment("Android", "must_have", "unsupported"),
        _judgment("Git", "nice_to_have", "supported"),
        _judgment("Build features", "responsibility", "supported"),
    ]
    sem = [SemanticMatch(requirement="Build features", similarity=1.0)]
    overall, _, verdict = compute_scores(
        judgments=judgments,
        semantic_matches=sem,
        resume_level=SeniorityLevel.SENIOR,
        jd_level=SeniorityLevel.SENIOR,
        config=ScoringConfig(),
    )
    assert overall >= 50.0
    assert verdict == Verdict.SKIP


def test_partial_judgment_gives_half_credit() -> None:
    judgments = [
        _judgment("RAG", "must_have", "partial"),
        _judgment("Python", "must_have", "supported"),
    ]
    overall, areas, _ = compute_scores(
        judgments=judgments,
        semantic_matches=[],
        resume_level=SeniorityLevel.SENIOR,
        jd_level=SeniorityLevel.SENIOR,
        config=ScoringConfig(),
    )
    # must_ratio = (0.5 + 1.0) / 2 = 0.75 -> must_haves = 33.75
    assert areas.must_haves == 33.75
    assert overall > 0.0


def test_weights_must_sum_to_100() -> None:
    cfg = ScoringConfig()
    assert cfg.weights.total == 100.0


def test_requirement_importance_weighting() -> None:
    j_req = EvidenceJudgment(
        requirement="Python",
        category="must_have",
        status="supported",
        supported=True,
        evidence_quote="Built Python services",
        importance_weight=1.0,
    )
    j_soft = EvidenceJudgment(
        requirement="Docker",
        category="must_have",
        status="unsupported",
        supported=False,
        importance_weight=0.5,
    )
    _, areas, _ = compute_scores(
        judgments=[j_req, j_soft],
        semantic_matches=[],
        resume_level=SeniorityLevel.SENIOR,
        jd_level=SeniorityLevel.SENIOR,
        config=ScoringConfig(),
    )
    # earned = 1.0 / (1.0 + 0.5) = 2/3 -> 30.0 / 45.0
    assert areas.must_haves == 30.0


def test_level_fit_symmetry_and_unknown() -> None:
    assert score_level_fit(SeniorityLevel.SENIOR, SeniorityLevel.SENIOR) == 15.0
    assert score_level_fit(SeniorityLevel.STAFF, SeniorityLevel.SENIOR) == 12.75
    assert score_level_fit(SeniorityLevel.MID, SeniorityLevel.SENIOR) == 9.75
    assert score_level_fit(SeniorityLevel.UNKNOWN, SeniorityLevel.SENIOR) == 11.25

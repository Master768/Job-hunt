"""Step 6: Pure-Python weighted scorer with configurable coverage scaling and hard skip rule."""

from dataclasses import dataclass

from jobpilot.core.config import ScoringConfig, load_scoring_config
from jobpilot.core.schemas import (
    AreaScores,
    EvidenceJudgment,
    SemanticMatch,
    SeniorityLevel,
    Verdict,
)

_LEVEL_ORDER: dict[SeniorityLevel, int] = {
    SeniorityLevel.INTERN: 0,
    SeniorityLevel.JUNIOR: 1,
    SeniorityLevel.MID: 2,
    SeniorityLevel.SENIOR: 3,
    SeniorityLevel.STAFF: 4,
    SeniorityLevel.MANAGER: 4,
    SeniorityLevel.PRINCIPAL: 5,
}


@dataclass(frozen=True)
class ScoreDetails:
    overall_score: float
    area_scores: AreaScores
    unscaled_area_scores: AreaScores
    coverage_multiplier: float
    must_have_coverage: float
    verdict: Verdict


def score_level_fit(
    resume_level: SeniorityLevel,
    jd_level: SeniorityLevel,
    max_weight: float = 15.0,
) -> float:
    """Compute deterministic seniority fit score in [0, max_weight]."""
    if resume_level == SeniorityLevel.UNKNOWN or jd_level == SeniorityLevel.UNKNOWN:
        return round(0.75 * max_weight, 2)
    if resume_level == jd_level:
        return round(max_weight, 2)

    r_rank = _LEVEL_ORDER[resume_level]
    j_rank = _LEVEL_ORDER[jd_level]
    diff = r_rank - j_rank

    if diff == 1:
        ratio = 0.85
    elif diff == -1:
        ratio = 0.65
    elif abs(diff) == 2:
        ratio = 0.35
    else:
        ratio = 0.10
    return round(ratio * max_weight, 2)


def _weighted_ratio(items: list[EvidenceJudgment]) -> float:
    if not items:
        return 1.0
    total_w = sum(max(0.0, j.importance_weight) for j in items)
    if total_w == 0.0:
        return 1.0
    earned = sum(j.credit * max(0.0, j.importance_weight) for j in items)
    return earned / total_w


def compute_detailed_scores(
    judgments: list[EvidenceJudgment],
    semantic_matches: list[SemanticMatch],
    resume_level: SeniorityLevel,
    jd_level: SeniorityLevel,
    config: ScoringConfig | None = None,
) -> ScoreDetails:
    """Compute unscaled and coverage-scaled area scores, overall score, and verdict."""
    cfg = config or load_scoring_config()
    w = cfg.weights
    if abs(w.total - 100.0) > 1e-6:
        raise ValueError(f"Scoring weights must sum to 100.0, got {w.total}")

    must_haves = [j for j in judgments if j.category == "must_have"]
    nice_to_haves = [j for j in judgments if j.category == "nice_to_have"]
    responsibilities = [j for j in judgments if j.category == "responsibility"]

    must_ratio = _weighted_ratio(must_haves)
    nice_ratio = _weighted_ratio(nice_to_haves)

    sem_by_req = {m.requirement: m.similarity for m in semantic_matches}
    if responsibilities:
        resp_support_ratio = _weighted_ratio(responsibilities)
        resp_sims = [sem_by_req.get(j.requirement, 0.0) for j in responsibilities]
        avg_resp_sim = sum(resp_sims) / len(resp_sims)
        proj_ratio = 0.6 * resp_support_ratio + 0.4 * avg_resp_sim
    elif semantic_matches:
        proj_ratio = sum(m.similarity for m in semantic_matches) / len(semantic_matches)
    else:
        proj_ratio = 0.5

    unscaled = AreaScores(
        must_haves=round(must_ratio * w.must_haves, 2),
        nice_to_haves=round(nice_ratio * w.nice_to_haves, 2),
        project_relevance=round(max(0.0, min(1.0, proj_ratio)) * w.project_relevance, 2),
        level_fit=score_level_fit(resume_level, jd_level, max_weight=w.level_fit),
    )

    multiplier = round(
        min(1.0, max(0.0, cfg.scaling.floor + cfg.scaling.slope * must_ratio)),
        4,
    )

    scaled = AreaScores(
        must_haves=unscaled.must_haves,
        nice_to_haves=unscaled.nice_to_haves,
        project_relevance=round(unscaled.project_relevance * multiplier, 2),
        level_fit=round(unscaled.level_fit * multiplier, 2),
    )

    overall = round(
        min(
            100.0,
            max(
                0.0,
                scaled.must_haves
                + scaled.nice_to_haves
                + scaled.project_relevance
                + scaled.level_fit,
            ),
        ),
        2,
    )

    if must_haves and must_ratio < cfg.scaling.hard_skip_must_have_coverage:
        verdict = Verdict.SKIP
    elif overall >= cfg.thresholds.verdict_apply:
        verdict = Verdict.APPLY
    elif overall >= cfg.thresholds.verdict_tailor_first:
        verdict = Verdict.TAILOR_FIRST
    else:
        verdict = Verdict.SKIP

    return ScoreDetails(
        overall_score=overall,
        area_scores=scaled,
        unscaled_area_scores=unscaled,
        coverage_multiplier=multiplier,
        must_have_coverage=round(must_ratio, 4),
        verdict=verdict,
    )


def compute_scores(
    judgments: list[EvidenceJudgment],
    semantic_matches: list[SemanticMatch],
    resume_level: SeniorityLevel,
    jd_level: SeniorityLevel,
    config: ScoringConfig | None = None,
) -> tuple[float, AreaScores, Verdict]:
    """Compute pure-Python area scores, overall score, and verdict."""
    details = compute_detailed_scores(
        judgments=judgments,
        semantic_matches=semantic_matches,
        resume_level=resume_level,
        jd_level=jd_level,
        config=config,
    )
    return details.overall_score, details.area_scores, details.verdict


def check_parse_sanity(
    total_requirements: int,
    must_have_coverage: float,
    keyword_overlap_ratio: float,
) -> str | None:
    """Return a sanity warning if the JD parse looks broken/incomplete, else None."""
    if total_requirements < 5:
        return (
            f"Parse suspect: only {total_requirements} total requirements extracted (< 5)."
        )
    if must_have_coverage == 0.0 and keyword_overlap_ratio >= 0.40:
        return (
            f"Parse suspect: must-have coverage is 0% despite {keyword_overlap_ratio:.0%} "
            f"keyword overlap between JD and resume."
        )
    return None

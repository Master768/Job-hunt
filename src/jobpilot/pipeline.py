"""End-to-end resume-vs-JD evaluation pipeline."""

from pathlib import Path

from jobpilot.config import ScoringConfig, load_scoring_config
from jobpilot.judge import judge_jd_requirements
from jobpilot.llm.client import LiteLLMClient, LLMClient
from jobpilot.loaders import load_jd_text, load_resume
from jobpilot.matchers.keyword import KeywordMatcher
from jobpilot.matchers.semantic import SemanticMatcher
from jobpilot.normalizer import SkillNormalizer
from jobpilot.parser import parse_jd
from jobpilot.report import build_report
from jobpilot.schemas import EvaluationReport
from jobpilot.scorer import compute_detailed_scores


def evaluate_resume_vs_jd(
    resume_source: str | Path,
    jd_source: str,
    llm: LLMClient | None = None,
    semantic_matcher: SemanticMatcher | None = None,
    scoring_config: ScoringConfig | None = None,
    synonyms: dict[str, list[str]] | None = None,
) -> EvaluationReport:
    """Run the full 7-step resume-vs-JD evaluation pipeline."""
    cfg = scoring_config or load_scoring_config()
    llm_client = llm or LiteLLMClient()
    normalizer = SkillNormalizer(synonyms=synonyms)
    kw_matcher = KeywordMatcher(normalizer=normalizer)
    sem_matcher = semantic_matcher or SemanticMatcher()

    resume = load_resume(resume_source)
    jd_text = load_jd_text(jd_source)

    # 1. Parse JD
    parsed_jd = parse_jd(jd_text, llm_client)

    # 2 & 3. Normalize & keyword match
    all_skills = list(dict.fromkeys([*parsed_jd.must_have_skills, *parsed_jd.nice_to_have_skills]))
    keyword_matches = kw_matcher.match_all(all_skills, resume)

    # 4. Semantic match
    all_requirements = list(
        dict.fromkeys([*all_skills, *parsed_jd.responsibilities])
    )
    semantic_matches = sem_matcher.match_requirements(all_requirements, resume)

    # 5. Evidence judge with exact-substring guardrail
    judgments = judge_jd_requirements(parsed_jd, resume, llm_client)

    # 6. Pure-Python scorer
    details = compute_detailed_scores(
        judgments=judgments,
        semantic_matches=semantic_matches,
        resume_level=resume.inferred_seniority,
        jd_level=parsed_jd.seniority,
        config=cfg,
    )

    # 7. Report
    return build_report(
        parsed_jd=parsed_jd,
        keyword_matches=keyword_matches,
        semantic_matches=semantic_matches,
        judgments=judgments,
        overall_score=details.overall_score,
        area_scores=details.area_scores,
        verdict=details.verdict,
        config=cfg,
        unscaled_area_scores=details.unscaled_area_scores,
        coverage_multiplier=details.coverage_multiplier,
    )

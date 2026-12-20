"""End-to-end resume-vs-JD evaluation pipeline."""

from pathlib import Path

from jobpilot.agents.evidence_judge.judge import judge_jd_requirements
from jobpilot.agents.evidence_judge.matchers.keyword import KeywordMatcher
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.evidence_judge.report import build_report
from jobpilot.agents.evidence_judge.scorer import check_parse_sanity, compute_detailed_scores
from jobpilot.agents.jd_analyst.parser import parse_jd
from jobpilot.core.config import ScoringConfig, load_scoring_config
from jobpilot.core.llm.client import LiteLLMClient, LLMClient
from jobpilot.core.loaders import load_jd_text, load_resume
from jobpilot.core.normalizer import SkillNormalizer
from jobpilot.core.schemas import EvaluationReport, ParsedJD


def evaluate_resume_vs_jd(
    resume_source: str | Path,
    jd_source: str,
    llm: LLMClient | None = None,
    semantic_matcher: SemanticMatcher | None = None,
    scoring_config: ScoringConfig | None = None,
    synonyms: dict[str, list[str]] | None = None,
    parsed_jd: ParsedJD | None = None,
) -> EvaluationReport:
    """Run the full 7-step resume-vs-JD evaluation pipeline."""
    cfg = scoring_config or load_scoring_config()
    llm_client = llm or LiteLLMClient()
    normalizer = SkillNormalizer(synonyms=synonyms)
    kw_matcher = KeywordMatcher(normalizer=normalizer)
    sem_matcher = semantic_matcher or SemanticMatcher()

    resume = load_resume(resume_source)
    jd_text = load_jd_text(jd_source)

    # 1. Parse JD (or use pre-parsed ParsedJD from zero-key host chat model)
    master_path = Path(resume_source) if Path(str(resume_source)).suffix in {".yaml", ".yml"} else None
    resolved_jd = parsed_jd if parsed_jd is not None else parse_jd(
        jd_text, llm_client, normalizer=normalizer, master_resume_path=master_path
    )
    parsed_jd = resolved_jd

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

    # 6. Pure-Python scorer + parse sanity check
    details = compute_detailed_scores(
        judgments=judgments,
        semantic_matches=semantic_matches,
        resume_level=resume.inferred_seniority,
        jd_level=parsed_jd.seniority,
        config=cfg,
    )
    total_reqs = (
        len(parsed_jd.must_have_skills)
        + len(parsed_jd.nice_to_have_skills)
        + len(parsed_jd.responsibilities)
    )
    kw_overlap = (
        sum(1 for km in keyword_matches if km.matched) / len(keyword_matches)
        if keyword_matches
        else 0.0
    )
    sanity_warning = check_parse_sanity(
        total_requirements=total_reqs,
        must_have_coverage=details.must_have_coverage,
        keyword_overlap_ratio=kw_overlap,
    )
    model_name = str(
        getattr(llm_client, "last_used_model", None)
        or getattr(llm_client, "model", type(llm_client).__name__)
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
        model_name=model_name,
        sanity_warning=sanity_warning,
    )

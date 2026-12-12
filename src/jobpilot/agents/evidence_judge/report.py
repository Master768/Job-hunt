"""Step 7: Build EvaluationReport (JSON) and concise Markdown summary."""

from typing import Literal

from jobpilot.core.config import ScoringConfig, load_scoring_config
from jobpilot.core.schemas import (
    AreaScores,
    EvaluationReport,
    EvidenceJudgment,
    KeywordMatch,
    MatchedItem,
    MissingItem,
    ParsedJD,
    SemanticMatch,
    Verdict,
)

_CATEGORY_TO_AREA: dict[
    Literal["must_have", "nice_to_have", "responsibility"],
    Literal["must_haves", "nice_to_haves", "project_relevance"],
] = {
    "must_have": "must_haves",
    "nice_to_have": "nice_to_haves",
    "responsibility": "project_relevance",
}


def _generate_top_edits(
    present_not_shown: list[MissingItem],
    real_gaps: list[MissingItem],
    verdict: Verdict,
) -> list[str]:
    edits: list[str] = []

    for item in present_not_shown:
        if len(edits) >= 4:
            break
        if item.closest_resume_text:
            edits.append(
                f"Surface '{item.requirement}' explicitly in your bullet: "
                f"\"{item.closest_resume_text[:90]}...\""
            )
        else:
            edits.append(
                f"Add concrete impact/metrics for '{item.requirement}' in Experience or Projects."
            )

    for item in real_gaps:
        if len(edits) >= 4:
            break
        if item.category == "must_have":
            edits.append(
                f"Address must-have gap '{item.requirement}' with a relevant project or coursework if applicable."
            )
        else:
            edits.append(f"Consider highlighting any transferable experience for '{item.requirement}'.")

    if not edits:
        if verdict == Verdict.APPLY:
            edits.append("Tailor your summary headline to mirror the exact job title and top keywords.")
        else:
            edits.append("Align bullet phrasing more closely with the JD's core responsibilities.")

    return edits[:4]


def _render_markdown(report: EvaluationReport) -> str:
    unscaled = report.unscaled_area_scores or report.area_scores
    mult = report.coverage_multiplier
    lines: list[str] = [
        f"# Evaluation: {report.job_title}" + (f" at {report.company}" if report.company else ""),
        "",
        f"**Overall Score:** {report.overall_score:.1f} / 100.0  ",
        f"**Verdict:** `{report.verdict.value}`  ",
        (
            f"**Model:** `{report.model_name or 'unknown'}` | "
            f"**Weights Sum:** {report.weights_sum:.1f} / 100.0 | "
            f"**Must-Have Coverage:** {report.must_have_coverage:.0%} | "
            f"**Coverage Multiplier:** x{mult:.2f}"
        ),
        "",
        "## Area Scores (Unscaled -> Scaled)",
        (
            f"- **Must-haves** (weight 45, feeds: `must_have` skills): "
            f"unscaled {unscaled.must_haves:.1f} -> scaled {report.area_scores.must_haves:.1f} / 45.0"
        ),
        (
            f"- **Nice-to-haves** (weight 15, feeds: `nice_to_have` skills): "
            f"unscaled {unscaled.nice_to_haves:.1f} -> scaled {report.area_scores.nice_to_haves:.1f} / 15.0"
        ),
        (
            f"- **Project relevance** (weight 25, feeds: `responsibility` items, x{mult:.2f}): "
            f"unscaled {unscaled.project_relevance:.1f} -> scaled {report.area_scores.project_relevance:.1f} / 25.0"
        ),
        (
            f"- **Level fit** (weight 15, feeds: seniority match, x{mult:.2f}): "
            f"unscaled {unscaled.level_fit:.1f} -> scaled {report.area_scores.level_fit:.1f} / 15.0"
        ),
        "",
        "## Matched Items (with Evidence)",
    ]
    if report.matched_items:
        for m in report.matched_items:
            tag = " [PARTIAL - 50%]" if m.status == "partial" else ""
            lines.append(
                f"- **[{m.category} -> {m.feeds_into_area}]{tag} {m.requirement}** — \"{m.evidence_quote}\""
            )
    else:
        lines.append("- None verified.")

    lines.extend(["", "## Missing: Present But Not Shown"])
    if report.missing_present_not_shown:
        for item in report.missing_present_not_shown:
            lines.append(
                f"- **[{item.category} -> {item.feeds_into_area}] {item.requirement}** (sim={item.similarity:.2f})"
            )
    else:
        lines.append("- None.")

    lines.extend(["", "## Missing: Real Gaps (Ask the User)"])
    if report.missing_real_gaps:
        for item in report.missing_real_gaps:
            lines.append(
                f"- **[{item.category} -> {item.feeds_into_area}] {item.requirement}** "
                f"— real gap (ask the user) (sim={item.similarity:.2f})"
            )
    else:
        lines.append("- None.")

    lines.extend(["", "## Top Edits"])
    for idx, edit in enumerate(report.top_edits, start=1):
        lines.append(f"{idx}. {edit}")

    return "\n".join(lines)


def build_report(
    parsed_jd: ParsedJD,
    keyword_matches: list[KeywordMatch],
    semantic_matches: list[SemanticMatch],
    judgments: list[EvidenceJudgment],
    overall_score: float,
    area_scores: AreaScores,
    verdict: Verdict,
    config: ScoringConfig | None = None,
    unscaled_area_scores: AreaScores | None = None,
    coverage_multiplier: float = 1.0,
    model_name: str = "",
    sanity_warning: str | None = None,
) -> EvaluationReport:
    """Assemble the final EvaluationReport JSON model and Markdown summary."""
    cfg = config or load_scoring_config()
    kw_by_skill = {km.jd_skill.lower(): km for km in keyword_matches}
    sem_by_req = {sm.requirement: sm for sm in semantic_matches}

    must_haves = [j for j in judgments if j.category == "must_have"]
    must_coverage = (
        round(sum(j.credit for j in must_haves) / len(must_haves), 4)
        if must_haves
        else 1.0
    )

    matched_items: list[MatchedItem] = []
    present_not_shown: list[MissingItem] = []
    real_gaps: list[MissingItem] = []

    for j in judgments:
        sem = sem_by_req.get(j.requirement)
        sim = sem.similarity if sem else 0.0
        area = _CATEGORY_TO_AREA[j.category]
        if j.status in ("supported", "partial"):
            matched_items.append(
                MatchedItem(
                    requirement=j.requirement,
                    category=j.category,
                    feeds_into_area=area,
                    status=j.status,
                    evidence_quote=j.evidence_quote,
                    reasoning=j.reasoning,
                    similarity=sim,
                )
            )
        else:
            km = kw_by_skill.get(j.requirement.lower())
            is_hidden = (km is not None and km.matched) or (
                sim >= cfg.thresholds.semantic_present_not_shown
            )
            missing = MissingItem(
                requirement=j.requirement,
                category=j.category,
                feeds_into_area=area,
                gap_type="present_but_not_shown" if is_hidden else "real_gap",
                closest_resume_text=sem.best_bullet_text if sem else None,
                similarity=sim,
            )
            if is_hidden:
                present_not_shown.append(missing)
            else:
                real_gaps.append(missing)

    top_edits = _generate_top_edits(present_not_shown, real_gaps, verdict)
    report = EvaluationReport(
        job_title=parsed_jd.title,
        company=parsed_jd.company,
        model_name=model_name,
        config_snapshot=cfg.model_dump(),
        sanity_warning=sanity_warning,
        overall_score=overall_score,
        weights_sum=cfg.weights.total,
        must_have_coverage=must_coverage,
        coverage_multiplier=coverage_multiplier,
        unscaled_area_scores=unscaled_area_scores or area_scores,
        area_scores=area_scores,
        verdict=Verdict.PARSE_SUSPECT if sanity_warning else verdict,
        matched_items=matched_items,
        missing_present_not_shown=present_not_shown,
        missing_real_gaps=real_gaps,
        top_edits=top_edits,
    )
    report.markdown_summary = _render_markdown(report)
    return report

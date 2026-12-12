"""Step 5: Evidence judge with exact-substring verification, partial credit, and keyword-only check."""

from typing import Literal

from jobpilot.core.llm.client import LLMClient
from jobpilot.core.schemas import (
    EvidenceJudgment,
    LLMEvidenceOutput,
    ParsedJD,
    ResumeDocument,
)

EVIDENCE_JUDGE_SYSTEM_PROMPT = """You are a strict technical resume evidence verifier.
Given a job requirement and the full resume text, answer: "Does this bullet/resume show the same activity or skill the requirement describes?"

Rules:
- Set status="supported" (and supported=true) ONLY if a full bullet or clear experience directly shows the same activity/skill.
- Set status="partial" (and supported=false) if the resume only shows adjacent/related work or a bare keyword without demonstrating the full activity (for example: security tests do not fully show regression testing; a report-generation script does not show development automation).
- Set status="unsupported" (and supported=false) if there is no relevant evidence.
- When status is "supported" or "partial", evidence_quote MUST be an EXACT, verbatim substring copied from the resume text (character-for-character). Prefer quoting the full bullet.
- When status="unsupported", set evidence_quote="".
- Keep reasoning concise (1-2 sentences)."""


def verify_evidence_quote(quote: str, resume_text: str) -> bool:
    """Return True iff quote is non-empty and an exact substring of resume_text."""
    if not quote or not quote.strip():
        return False
    return quote in resume_text


def _is_keyword_only_quote(quote: str) -> bool:
    """Return True if quote is a short keyword-only snippet (<= 2 words) rather than a full bullet."""
    return len(quote.strip().split()) <= 2


def apply_evidence_guardrail(
    requirement: str,
    category: Literal["must_have", "nice_to_have", "responsibility"],
    llm_output: LLMEvidenceOutput,
    resume_text: str,
) -> EvidenceJudgment:
    """Verify LLM evidence_quote is an exact substring and enforce keyword-only partial rule."""
    # Normalize status from either status field or legacy supported bool
    status = llm_output.status
    if status == "unsupported" and llm_output.supported:
        status = "supported"

    if status in ("supported", "partial") and not verify_evidence_quote(
        llm_output.evidence_quote, resume_text
    ):
        reason = llm_output.reasoning.strip()
        suffix = "[Rejected: evidence_quote is not an exact substring of the resume]"
        combined_reason = f"{reason} {suffix}".strip() if reason else suffix
        return EvidenceJudgment(
            requirement=requirement,
            category=category,
            status="unsupported",
            supported=False,
            evidence_quote="",
            reasoning=combined_reason,
            rejected_unverified_quote=True,
        )

    keyword_downgrade = False
    reason = llm_output.reasoning.strip()
    if (
        category == "must_have"
        and status == "supported"
        and _is_keyword_only_quote(llm_output.evidence_quote)
    ):
        status = "partial"
        keyword_downgrade = True
        note = "[Downgraded to partial: keyword-only evidence without a supporting bullet]"
        reason = f"{reason} {note}".strip() if reason else note

    return EvidenceJudgment(
        requirement=requirement,
        category=category,
        status=status,
        supported=(status == "supported"),
        evidence_quote=llm_output.evidence_quote if status != "unsupported" else "",
        reasoning=reason,
        rejected_unverified_quote=False,
        keyword_only_downgrade=keyword_downgrade,
    )


def judge_requirement(
    requirement: str,
    category: Literal["must_have", "nice_to_have", "responsibility"],
    resume: ResumeDocument,
    llm: LLMClient,
) -> EvidenceJudgment:
    """Ask the LLM to judge a single requirement and enforce guardrails."""
    user_prompt = (
        f"Requirement ({category}): {requirement}\n\n"
        f"Resume Text:\n{resume.raw_text}"
    )
    raw = llm.complete_structured(
        system_prompt=EVIDENCE_JUDGE_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_model=LLMEvidenceOutput,
    )
    return apply_evidence_guardrail(requirement, category, raw, resume.raw_text)


def judge_jd_requirements(
    parsed_jd: ParsedJD,
    resume: ResumeDocument,
    llm: LLMClient,
) -> list[EvidenceJudgment]:
    """Judge all must-have skills, nice-to-have skills, and responsibilities."""
    items: list[tuple[str, Literal["must_have", "nice_to_have", "responsibility"]]] = []
    items.extend((s, "must_have") for s in parsed_jd.must_have_skills)
    items.extend((s, "nice_to_have") for s in parsed_jd.nice_to_have_skills)
    items.extend((r, "responsibility") for r in parsed_jd.responsibilities)
    return [judge_requirement(req, cat, resume, llm) for req, cat in items]

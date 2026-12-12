"""Step 1: JD parser returning structured ParsedJD with deterministic keyword backstop."""

import hashlib
import logging
import re
from pathlib import Path

from pydantic import ValidationError

from jobpilot.core.llm.client import LLMClient
from jobpilot.core.master_resume import load_master_resume
from jobpilot.core.normalizer import SkillNormalizer
from jobpilot.core.schemas import ParsedJD

logger = logging.getLogger("jobpilot.agents.jd_analyst.parser")

JD_PARSER_SYSTEM_PROMPT = """You are an expert technical recruiter and job description parser.
Extract structured requirements from the provided job description.
Rules:
- Put explicitly required items ("required", "must have", "strong knowledge of") in must_have_skills.
- Put softer or bonus items ("basic understanding", "a plus", "preferred", "nice to have", "familiarity with") in nice_to_have_skills.
- Keep each skill concise (e.g., "Python", "Kubernetes", "RAG", "PostgreSQL").
- Summarize key responsibilities as clear, atomic statements.
- Extract important domain/technical keywords.
- Infer seniority as one of: intern, junior, mid, senior, staff, principal, manager, unknown."""


def jd_text_hash(jd_text: str) -> str:
    """Deterministic SHA-256 hash of normalized JD text for cache keying."""
    return hashlib.sha256(jd_text.strip().encode("utf-8")).hexdigest()


def _contains_skill(text: str, term: str) -> bool:
    escaped = re.escape(term.strip())
    if not escaped:
        return False
    return re.search(rf"(?i)(?<!\w){escaped}(?!\w)", text) is not None


def _is_preferred_context(jd_text: str, term: str) -> bool:
    """Check if the term only appears in a preferred/nice-to-have section."""
    low = jd_text.lower()
    pref_idx = -1
    for marker in ("preferred", "nice to have", "nice-to-have", "bonus", "good to have"):
        idx = low.find(marker)
        if idx != -1:
            pref_idx = idx if pref_idx == -1 else min(pref_idx, idx)
    if pref_idx == -1:
        return False
    match = re.search(rf"(?i)(?<!\w){re.escape(term.strip())}(?!\w)", jd_text)
    if not match:
        return False
    return match.start() >= pref_idx


def backfill_jd_keywords(
    parsed: ParsedJD,
    jd_text: str,
    normalizer: SkillNormalizer | None = None,
    master_resume_path: Path | None = None,
) -> ParsedJD:
    """Ensure every synonym-map or master-resume skill found in jd_text appears in parsed JD."""
    norm = normalizer or SkillNormalizer()
    candidate_skills: dict[str, list[str]] = {}

    for canon in norm._canonical_to_aliases:
        candidate_skills[canon] = sorted(norm.aliases_for(canon))

    default_master = master_resume_path or Path("master_resume.yaml")
    if default_master.exists():
        try:
            master = load_master_resume(default_master)
            for s in master.skills:
                key = norm.normalize(s.name)
                aliases = sorted(norm.aliases_for(s.name) | {s.name.lower()})
                candidate_skills.setdefault(key, aliases)
        except (OSError, ValueError, ValidationError) as exc:
            logger.debug("Skipping master_resume backfill from %s: %s", default_master, exc)

    existing_norms = {
        norm.normalize(s)
        for s in (*parsed.must_have_skills, *parsed.nice_to_have_skills, *parsed.keywords)
    }

    must_have = list(parsed.must_have_skills)
    nice_to_have = list(parsed.nice_to_have_skills)
    keywords = list(parsed.keywords)

    for canon, aliases in candidate_skills.items():
        if canon in existing_norms:
            continue
        matched_term: str | None = None
        for alias in aliases:
            if len(alias) <= 1:
                continue
            if _contains_skill(jd_text, alias):
                matched_term = alias
                break
        if matched_term is None:
            continue

        display = matched_term.upper() if len(matched_term) <= 4 else matched_term.title()
        if _is_preferred_context(jd_text, matched_term):
            nice_to_have.append(display)
        else:
            must_have.append(display)
        keywords.append(display)
        existing_norms.add(canon)

    return parsed.model_copy(
        update={
            "must_have_skills": must_have,
            "nice_to_have_skills": nice_to_have,
            "keywords": keywords,
        }
    )


def parse_jd(
    jd_text: str,
    llm: LLMClient,
    normalizer: SkillNormalizer | None = None,
    master_resume_path: Path | None = None,
) -> ParsedJD:
    """Parse raw job description text into ParsedJD and backfill deterministic keyword matches."""
    parsed = llm.complete_structured(
        system_prompt=JD_PARSER_SYSTEM_PROMPT,
        user_prompt=f"Job Description:\n\n{jd_text}",
        response_model=ParsedJD,
    )
    return backfill_jd_keywords(
        parsed, jd_text=jd_text, normalizer=normalizer, master_resume_path=master_resume_path
    )

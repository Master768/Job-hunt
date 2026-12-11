"""Step 3: Exact and normalized keyword matching of JD skills against a resume."""

import re

from jobpilot.core.normalizer import SkillNormalizer
from jobpilot.core.schemas import KeywordMatch, ResumeDocument


def _contains_term(text: str, term: str) -> bool:
    escaped = re.escape(term.strip())
    if not escaped:
        return False
    pattern = rf"(?i)(?<!\w){escaped}(?!\w)"
    return re.search(pattern, text) is not None


class KeywordMatcher:
    """Matches JD skills against a resume using exact and synonym-normalized forms."""

    def __init__(self, normalizer: SkillNormalizer | None = None) -> None:
        self.normalizer = normalizer or SkillNormalizer()

    def match_skill(self, jd_skill: str, resume: ResumeDocument) -> KeywordMatch:
        canonical = self.normalizer.normalize(jd_skill)
        search_corpus = resume.raw_text
        if resume.skills:
            search_corpus = f"{search_corpus}\n{', '.join(resume.skills)}"

        if _contains_term(search_corpus, jd_skill):
            return KeywordMatch(
                jd_skill=jd_skill,
                canonical_skill=canonical,
                matched=True,
                match_type="exact",
                matched_term=jd_skill.strip(),
            )

        for alias in sorted(self.normalizer.aliases_for(jd_skill)):
            if alias == jd_skill.strip().lower():
                continue
            if _contains_term(search_corpus, alias):
                return KeywordMatch(
                    jd_skill=jd_skill,
                    canonical_skill=canonical,
                    matched=True,
                    match_type="normalized",
                    matched_term=alias,
                )

        return KeywordMatch(
            jd_skill=jd_skill,
            canonical_skill=canonical,
            matched=False,
            match_type="none",
            matched_term=None,
        )

    def match_all(self, skills: list[str], resume: ResumeDocument) -> list[KeywordMatch]:
        return [self.match_skill(skill, resume) for skill in skills]

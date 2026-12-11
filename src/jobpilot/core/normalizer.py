"""Step 2: Skill normalization using a configurable synonym map."""

import re

from jobpilot.core.config import load_synonyms


def _clean_token(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


class SkillNormalizer:
    """Normalizes skill names and aliases to canonical forms."""

    def __init__(self, synonyms: dict[str, list[str]] | None = None) -> None:
        raw = synonyms if synonyms is not None else load_synonyms()
        self._alias_to_canonical: dict[str, str] = {}
        self._canonical_to_aliases: dict[str, set[str]] = {}

        for canonical, aliases in raw.items():
            canon_clean = _clean_token(canonical)
            group = {canon_clean}
            self._alias_to_canonical[canon_clean] = canon_clean
            for alias in aliases:
                alias_clean = _clean_token(alias)
                self._alias_to_canonical[alias_clean] = canon_clean
                group.add(alias_clean)
            self._canonical_to_aliases[canon_clean] = group

    def normalize(self, skill: str) -> str:
        """Return the canonical lowercase form of a skill."""
        cleaned = _clean_token(skill)
        return self._alias_to_canonical.get(cleaned, cleaned)

    def aliases_for(self, skill: str) -> set[str]:
        """Return all known lowercase aliases (including canonical) for a skill."""
        canon = self.normalize(skill)
        return set(self._canonical_to_aliases.get(canon, {canon}))

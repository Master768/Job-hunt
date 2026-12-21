"""Zero-key deterministic LLM & embedding fallbacks for $0 API-key IDE/chat execution."""

import hashlib
import os
import re
from typing import Any, TypeVar

import numpy as np
from pydantic import BaseModel

from jobpilot.core.normalizer import SkillNormalizer
from jobpilot.core.schemas import LLMEvidenceOutput, ParsedJD

T = TypeVar("T", bound=BaseModel)

_API_KEY_ENV_VARS = (
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "AZURE_API_KEY",
)


def has_external_llm_key() -> bool:
    """Return True if any external LLM provider API key is configured in the environment."""
    return any(bool(os.environ.get(var, "").strip()) for var in _API_KEY_ENV_VARS)


def trigram_embed(texts: list[str], dim: int = 256) -> np.ndarray:
    """Deterministic character-trigram embedding fallback (no torch/sentence-transformers required)."""
    vecs = np.zeros((len(texts), dim), dtype=float)
    for row, text in enumerate(texts):
        clean = re.sub(r"\s+", " ", text.lower()).strip()
        padded = f"  {clean}  "
        for i in range(max(0, len(padded) - 2)):
            tri = padded[i : i + 3]
            idx = int(hashlib.md5(tri.encode("utf-8")).hexdigest(), 16) % dim
            vecs[row, idx] += 1.0
    return vecs


class ZeroKeyLLM:
    """Deterministic, zero-cost LLMClient-compatible fallback for $0 API-key runs."""

    def __init__(self, resume_text: str = "") -> None:
        self.resume_text = resume_text
        self.normalizer = SkillNormalizer()

    def complete_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        temperature: float = 0.0,
    ) -> T:
        if response_model is ParsedJD:
            return self._parse_jd(user_prompt)  # type: ignore[return-value]
        if response_model is LLMEvidenceOutput:
            return self._judge_evidence(user_prompt)  # type: ignore[return-value]
        if response_model.__name__ == "_LLMDriftOutput":
            return response_model(has_drift=False, reason="Zero-key: programmatic check passed")
        raise ValueError(f"ZeroKeyLLM does not support response_model={response_model}")

    def _parse_jd(self, jd_text: str) -> ParsedJD:
        title = ""
        company = ""
        seniority = "unknown"
        must_have: list[str] = []
        nice_to_have: list[str] = []
        responsibilities: list[str] = []

        for line in jd_text.splitlines():
            s = line.strip()
            low = s.lower()
            if low.startswith("title:"):
                title = s.split(":", 1)[1].strip()
            elif low.startswith("company:"):
                company = s.split(":", 1)[1].strip()
            elif low.startswith("seniority:"):
                val = s.split(":", 1)[1].strip().lower()
                if val in {"intern", "junior", "mid", "senior", "staff", "principal", "manager"}:
                    seniority = val
            elif low.startswith(("must-have:", "must have:", "required:")):
                must_have.extend(p.strip() for p in s.split(":", 1)[1].split(",") if p.strip())
            elif low.startswith(("nice-to-have:", "nice to have:", "preferred:")):
                nice_to_have.extend(p.strip() for p in s.split(":", 1)[1].split(",") if p.strip())
            elif low.startswith("responsibilities:"):
                responsibilities.extend(p.strip() for p in s.split(":", 1)[1].split(";") if p.strip())

        if not title:
            first = next((ln.strip() for ln in jd_text.splitlines() if ln.strip()), "Role")
            title = first[:80]

        if seniority == "unknown":
            low_all = jd_text.lower()
            for lvl in ("intern", "junior", "senior", "staff", "principal", "manager"):
                if re.search(rf"\b{lvl}\b", low_all):
                    seniority = lvl
                    break

        low_jd = jd_text.lower()
        pref_idx = -1
        for marker in ("nice to have", "nice-to-have", "preferred", "bonus"):
            idx = low_jd.find(marker)
            if idx != -1:
                pref_idx = idx if pref_idx == -1 else min(pref_idx, idx)

        seen_must = {self.normalizer.normalize(x) for x in must_have}
        seen_nice = {self.normalizer.normalize(x) for x in nice_to_have}
        for canon in self.normalizer._canonical_to_aliases:
            for alias in self.normalizer.aliases_for(canon):
                if len(alias) <= 1:
                    continue
                m = re.search(rf"(?i)(?<!\w){re.escape(alias)}(?!\w)", jd_text)
                if m:
                    if pref_idx != -1 and m.start() >= pref_idx:
                        if canon not in seen_must and canon not in seen_nice:
                            nice_to_have.append(canon)
                            seen_nice.add(canon)
                    else:
                        if canon not in seen_must:
                            must_have.append(canon)
                            seen_must.add(canon)
                    break

        return ParsedJD(
            title=title,
            company=company,
            seniority=seniority,  # type: ignore[arg-type]
            must_have_skills=must_have,
            nice_to_have_skills=nice_to_have,
            responsibilities=responsibilities,
            keywords=list(dict.fromkeys([*must_have, *nice_to_have])),
        )

    def _judge_evidence(self, user_prompt: str) -> Any:
        m = re.search(r"Requirement(?:\s*\([^)]+\))?:\s*(.+)", user_prompt)
        req = m.group(1).strip() if m else ""
        if not self.resume_text or not req:
            return LLMEvidenceOutput(
                status="unsupported",
                supported=False,
                evidence_quote="",
                reasoning="Zero-key: no quote match",
            )

        tokens = [t for t in re.split(r"[^a-zA-Z0-9+#.]+", req.lower()) if len(t) > 1]
        req_low = req.lower()
        abbrev_aliases: dict[str, tuple[str, ...]] = {
            "machine learning": ("machine learning", "ml"),
            "ml": ("ml", "machine learning"),
            "llms": ("llms", "llm", "large language model"),
            "llm": ("llm", "llms", "large language model"),
            "nlp": ("nlp", "natural language processing"),
            "natural language processing": ("natural language processing", "nlp"),
            "rag": ("rag", "retrieval-augmented generation"),
            "etl": ("etl", "parquet", "data pipeline"),
            "multi-agent systems": ("multi-agent", "agent personas", "agents"),
        }
        search_terms = abbrev_aliases.get(req_low, (req_low,))

        best_bullet: tuple[int, str] | None = None
        best_other: tuple[int, str] | None = None

        for raw_line in self.resume_text.splitlines():
            clean = raw_line.strip()
            if len(clean) < 12 or clean.startswith("#"):
                continue
            low = clean.lower()
            is_skill_list = low.startswith(("skills:", "- {name:", "\\skillitem"))
            is_bullet = (
                clean.startswith(("- ", "* ", "• ", "\\item ", "text:"))
                and not is_skill_list
            )
            exact = 1 if any(
                re.search(rf"(?<!\w){re.escape(term)}(?!\w)", low) for term in search_terms
            ) else 0
            tok_hits = sum(1 for t in tokens if t in low)
            if not exact and (not tokens or tok_hits < max(1, (len(tokens) + 1) // 2)):
                continue

            score = exact * 100 + tok_hits
            if is_bullet:
                if best_bullet is None or score > best_bullet[0]:
                    best_bullet = (score, clean)
            elif not is_skill_list and (best_other is None or score > best_other[0]):
                best_other = (score, clean)

        chosen = best_bullet or best_other
        if chosen is not None:
            return LLMEvidenceOutput(
                status="supported",
                supported=True,
                evidence_quote=chosen[1][:180],
                reasoning="Zero-key project bullet match",
            )
        return LLMEvidenceOutput(
            status="unsupported",
            supported=False,
            evidence_quote="",
            reasoning="Zero-key: no project bullet match",
        )

"""Milestone 4: Two-layer verifier (programmatic fact checks + LLM meaning-drift guard)."""

import re
from typing import Literal

from pydantic import BaseModel, Field

from jobpilot.agents.strategist.selector import SelectionReport
from jobpilot.core.llm.client import LLMClient
from jobpilot.core.master_resume import MasterResume, ProjectBullet
from jobpilot.core.normalizer import SkillNormalizer

_NUMBER_RE = re.compile(r"\b\d+(?:[.,:/-]\d+)*(?:[KkMmBb%]|\+)?")


class VerificationViolation(BaseModel):
    """A single unsupported claim, fabrication, or meaning drift detected."""

    layer: Literal["programmatic", "llm_drift"]
    location: str
    message: str


class VerificationResult(BaseModel):
    """Verification outcome; passed=False blocks resume export."""

    passed: bool
    export_blocked: bool
    violations: list[VerificationViolation] = Field(default_factory=list)
    checks_run: int = 0


class _LLMDriftOutput(BaseModel):
    has_drift: bool
    reason: str = ""


def _known_tool_vocabulary(master: MasterResume, normalizer: SkillNormalizer) -> set[str]:
    """Collect known technical tool/skill names to detect ungrounded tool injections."""
    vocab: set[str] = set()
    for s in master.skills:
        vocab.add(s.name.lower())
        vocab.update(normalizer.aliases_for(s.name))
    for p in master.projects:
        for t in p.skills_demonstrated:
            vocab.add(t.lower())
        for b in p.bullets:
            for tool in b.tools:
                vocab.add(tool.lower())
    # Add all canonical skills & aliases from synonyms.yaml
    for canon in list(normalizer._canonical_to_aliases.keys()):
        vocab.add(canon)
        vocab.update(normalizer.aliases_for(canon))
    return {v for v in vocab if len(v) >= 2}


def _contains_word(text_lower: str, term: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text_lower) is not None


def _check_bullet_programmatic(
    proj_id: str,
    bullet_id: str,
    candidate_text: str,
    source_bullet: ProjectBullet,
    tool_vocab: set[str],
) -> list[VerificationViolation]:
    violations: list[VerificationViolation] = []
    loc = f"project:{proj_id}/bullet:{bullet_id}"

    # 1. Every number in candidate_text must exist in source_bullet.text
    src_numbers = set(_NUMBER_RE.findall(source_bullet.text))
    for num in _NUMBER_RE.findall(candidate_text):
        if num not in src_numbers:
            violations.append(
                VerificationViolation(
                    layer="programmatic",
                    location=loc,
                    message=f"Number/metric '{num}' not found in source bullet.",
                )
            )

    # 2. Every tool from source_bullet.tools that appeared in source text must remain
    cand_lower = candidate_text.lower()
    src_lower = source_bullet.text.lower()
    for tool in source_bullet.tools:
        if tool.lower() in src_lower and tool.lower() not in cand_lower:
            violations.append(
                VerificationViolation(
                    layer="programmatic",
                    location=loc,
                    message=f"Source tool '{tool}' missing from bullet.",
                )
            )

    # 3. Any known technical tool/skill in candidate_text must also exist in source_bullet.text
    for term in tool_vocab:
        if _contains_word(cand_lower, term) and not _contains_word(src_lower, term):
            violations.append(
                VerificationViolation(
                    layer="programmatic",
                    location=loc,
                    message=f"Injected tool/skill '{term}' not present in source bullet.",
                )
            )

    return violations


def _check_llm_drift(
    location: str,
    source_text: str,
    candidate_text: str,
    llm: LLMClient,
) -> VerificationViolation | None:
    system_prompt = (
        "You are a strict factual resume auditor.\n"
        "Compare the Source Fact(s) against the Candidate Text.\n"
        "Flag has_drift=true if the Candidate Text exaggerates scope, upgrades action verbs "
        "(e.g. 'tested' -> 'deployed', 'assisted' -> 'architected'), or adds any unsupported claim."
    )
    user_prompt = f"Source:\n{source_text}\n\nCandidate:\n{candidate_text}"
    out = llm.complete_structured(system_prompt, user_prompt, _LLMDriftOutput)
    if out.has_drift:
        return VerificationViolation(
            layer="llm_drift",
            location=location,
            message=out.reason.strip() or "Meaning drift detected by LLM auditor.",
        )
    return None


def verify_selection(
    report: SelectionReport,
    master: MasterResume,
    llm: LLMClient | None = None,
    normalizer: SkillNormalizer | None = None,
) -> VerificationResult:
    """Verify a SelectionReport against master_resume.yaml; block export on any violation."""
    norm = normalizer or SkillNormalizer()
    tool_vocab = _known_tool_vocabulary(master, norm)
    violations: list[VerificationViolation] = []
    checks_run = 0

    # 1. Title must be in master.profile.title_options
    checks_run += 1
    if report.chosen_title not in master.profile.title_options:
        violations.append(
            VerificationViolation(
                layer="programmatic",
                location="profile:title",
                message=f"Title '{report.chosen_title}' not in master_resume.profile.title_options.",
            )
        )

    # 2. Projects & bullets must exist in master.projects
    projects_by_id = {p.id: p for p in master.projects}
    for sel_proj in report.projects:
        checks_run += 1
        src_proj = projects_by_id.get(sel_proj.id)
        if src_proj is None or src_proj.name != sel_proj.name:
            violations.append(
                VerificationViolation(
                    layer="programmatic",
                    location=f"project:{sel_proj.id}",
                    message=f"Project '{sel_proj.name}' ({sel_proj.id}) not found in master_resume.yaml.",
                )
            )
            continue

        bullets_by_id = {b.id: b for b in src_proj.bullets}
        for sel_b in sel_proj.bullets:
            checks_run += 1
            src_b = bullets_by_id.get(sel_b.id)
            if src_b is None:
                violations.append(
                    VerificationViolation(
                        layer="programmatic",
                        location=f"project:{sel_proj.id}/bullet:{sel_b.id}",
                        message=f"Bullet '{sel_b.id}' not found in project '{sel_proj.id}'.",
                    )
                )
                continue

            violations.extend(
                _check_bullet_programmatic(
                    sel_proj.id, sel_b.id, sel_b.text, src_b, tool_vocab
                )
            )
            if llm is not None and sel_b.text.strip() != src_b.text.strip():
                checks_run += 1
                if drift := _check_llm_drift(
                    f"project:{sel_proj.id}/bullet:{sel_b.id}",
                    src_b.text,
                    sel_b.text,
                    llm,
                ):
                    violations.append(drift)

    # 3. Skills must exist in master.skills with verified evidence
    verified_skills = {
        s.name for s in master.skills if not s.needs_evidence and bool(s.evidence)
    }
    for grp in report.skill_groups:
        for skill_name in grp.skills:
            checks_run += 1
            if skill_name not in verified_skills:
                violations.append(
                    VerificationViolation(
                        layer="programmatic",
                        location=f"skills:{grp.category}",
                        message=f"Skill '{skill_name}' lacks verified evidence in master_resume.yaml.",
                    )
                )

    # 4. Summary claims & numbers must map to master.summary_facts
    facts_by_id = {f.id: f for f in master.summary_facts}
    checks_run += 1
    if not report.summary_fact_ids:
        violations.append(
            VerificationViolation(
                layer="programmatic",
                location="summary",
                message="Summary has no linked summary_fact_ids.",
            )
        )
    else:
        unknown_fids = [fid for fid in report.summary_fact_ids if fid not in facts_by_id]
        if unknown_fids:
            violations.append(
                VerificationViolation(
                    layer="programmatic",
                    location="summary",
                    message=f"Unknown summary_fact_ids: {', '.join(unknown_fids)}",
                )
            )
        else:
            combined_facts = " ".join(facts_by_id[fid].text for fid in report.summary_fact_ids)
            fact_numbers = set(_NUMBER_RE.findall(combined_facts))
            for num in _NUMBER_RE.findall(report.summary):
                if num not in fact_numbers:
                    violations.append(
                        VerificationViolation(
                            layer="programmatic",
                            location="summary",
                            message=f"Summary number '{num}' not found in linked summary_facts.",
                        )
                    )
            if llm is not None:
                checks_run += 1
                if drift := _check_llm_drift("summary", combined_facts, report.summary, llm):
                    violations.append(drift)

    passed = len(violations) == 0
    return VerificationResult(
        passed=passed,
        export_blocked=not passed,
        violations=violations,
        checks_run=checks_run,
    )

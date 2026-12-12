"""Milestone 6: Draft-only cover note / recruiter email agent using master facts only."""

from typing import Literal

from pydantic import BaseModel, Field

from jobpilot.agents.strategist.selector import SelectionReport
from jobpilot.core.llm.client import LLMClient
from jobpilot.core.master_resume import MasterResume
from jobpilot.core.schemas import ParsedJD


class DraftOutreach(BaseModel):
    """Draft-only cover note or recruiter email (never sent automatically)."""

    kind: Literal["cover_note", "recruiter_email"]
    subject: str
    body: str
    facts_used: list[str] = Field(default_factory=list)
    draft_only: bool = True


class _LLMDraftOutput(BaseModel):
    subject: str
    body: str


def draft_outreach(
    master: MasterResume,
    parsed_jd: ParsedJD,
    selection: SelectionReport,
    kind: Literal["cover_note", "recruiter_email"] = "cover_note",
    llm: LLMClient | None = None,
) -> DraftOutreach:
    """Create a short draft-only outreach note grounded strictly in master_resume.yaml facts."""
    facts_by_id = {f.id: f for f in master.summary_facts}
    used_ids = selection.summary_fact_ids or [f.id for f in master.summary_facts[:2]]
    selected_facts = [facts_by_id[fid].text for fid in used_ids if fid in facts_by_id]
    top_proj_names = [p.name for p in selection.projects[:2]]

    company_label = parsed_jd.company or "your team"
    subject = f"{master.profile.name} — {parsed_jd.title} ({company_label})"

    if llm is not None:
        system_prompt = (
            "Write a concise, grounded 4-5 sentence outreach draft (never sent).\n"
            "Rules:\n"
            "- Use ONLY the provided candidate facts and project names.\n"
            "- Never invent skills, numbers, or experience."
        )
        user_prompt = (
            f"Type: {kind}\n"
            f"Role: {parsed_jd.title} at {company_label}\n"
            f"Candidate: {master.profile.name}\n"
            f"Facts:\n" + "\n".join(f"- {t}" for t in selected_facts)
        )
        out = llm.complete_structured(system_prompt, user_prompt, _LLMDraftOutput)
        if out.body.strip():
            return DraftOutreach(
                kind=kind,
                subject=out.subject.strip() or subject,
                body=out.body.strip(),
                facts_used=used_ids,
                draft_only=True,
            )

    facts_sentence = " ".join(t.strip().rstrip(".") + "." for t in selected_facts[:2])
    proj_sentence = (
        f"Relevant projects include {', '.join(top_proj_names)}."
        if top_proj_names
        else ""
    )
    body = (
        f"Hi {company_label} team,\n\n"
        f"I am applying for the {parsed_jd.title} role. "
        f"{facts_sentence} {proj_sentence}\n\n"
        f"Best regards,\n{master.profile.name}"
    ).strip()

    return DraftOutreach(
        kind=kind,
        subject=subject,
        body=body,
        facts_used=used_ids,
        draft_only=True,
    )

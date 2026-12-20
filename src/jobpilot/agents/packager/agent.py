"""Packager & Outreach Agent: renders 1-page PDF, drafts note, and logs after approval."""

import time
from pathlib import Path
from typing import Any

from jobpilot.agents.base import AgentMessage, MultiAgentState, build_agent_trace
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.packager.drafter import draft_outreach
from jobpilot.agents.packager.renderer import render_and_package
from jobpilot.agents.packager.tracker import (
    ApplicationRecord,
    ApplicationStatus,
    ApplicationTracker,
)
from jobpilot.core.llm.client import LLMClient
from jobpilot.core.master_resume import load_master_resume


class PackagerOutreachAgent:
    """Compiles 1-page LaTeX PDF, creates draft-only outreach, and logs approved applications."""

    name = "PackagerOutreachAgent"

    def __init__(
        self,
        tracker: ApplicationTracker,
        llm: LLMClient | None = None,
        semantic_matcher: SemanticMatcher | None = None,
    ) -> None:
        self.tracker = tracker
        self.llm = llm
        self.semantic_matcher = semantic_matcher

    def render_and_draft(self, state: MultiAgentState) -> dict[str, Any]:
        start = time.perf_counter()
        master = load_master_resume(Path(state["master_resume_path"]))
        company = state.get("company") or state["parsed_jd"].company or "company"
        art = render_and_package(
            master=master,
            master_resume_path=Path(state["master_resume_path"]),
            base_tex_path=Path(state["base_tex_path"]),
            jd_text=state["jd_text"],
            selection=state["selection"],
            company=company,
            outputs_root=Path(state.get("outputs_root", "outputs")),
            llm=self.llm,
            semantic_matcher=self.semantic_matcher,
            verify=False,  # already verified by FactCheckAuditorAgent
        )
        draft = draft_outreach(
            master=master,
            parsed_jd=state["parsed_jd"],
            selection=state["selection"],
            kind="cover_note",
            llm=self.llm,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        trace = build_agent_trace(self.name, elapsed_ms=elapsed_ms, deterministic=True)
        msgs = list(state.get("messages", []))
        msgs.append(
            AgentMessage(
                sender=self.name,
                recipient="HumanReviewer(GateA)",
                summary=(
                    f"Rendered {art.page_count}-page PDF at {art.pdf_path} "
                    f"and prepared draft-only outreach."
                ),
                payload_keys=["artifacts", "draft"],
            )
        )
        return {"artifacts": art, "draft": draft, "messages": msgs, "traces": [trace]}

    def log_application(self, state: MultiAgentState) -> dict[str, Any]:
        ev = state["evaluation"]
        art = state["artifacts"]
        company = state.get("company") or state["parsed_jd"].company or "Unknown"
        status = (
            ApplicationStatus.APPLIED
            if state.get("gate_b_applied")
            else ApplicationStatus.SAVED
        )
        record = ApplicationRecord(
            company=company,
            role=ev.job_title,
            jd_link=state.get("jd_link") or f"local://{company}/{ev.job_title}",
            location=state.get("location", ""),
            match_score=ev.overall_score,
            verdict=ev.verdict.value,
            resume_file=str(art.pdf_path or art.tex_path),
            status=status,
        )
        saved = self.tracker.upsert(record)
        msgs = list(state.get("messages", []))
        msgs.append(
            AgentMessage(
                sender=self.name,
                recipient="Supervisor(END)",
                summary=f"Logged {saved.company} - {saved.role} ({saved.status.value}) to tracker.",
                payload_keys=["tracker_record"],
            )
        )
        return {"tracker_record": saved, "messages": msgs}

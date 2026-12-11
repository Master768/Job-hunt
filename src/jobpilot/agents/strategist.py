"""Resume Strategist Agent: selects top diverse projects, verified skills, and summary."""

from pathlib import Path
from typing import Any

from jobpilot.agents.base import AgentMessage, MultiAgentState
from jobpilot.llm.client import LLMClient
from jobpilot.master_resume import load_master_resume
from jobpilot.matchers.semantic import SemanticMatcher
from jobpilot.selector import select_content


class ResumeStrategistAgent:
    """Selects grounded content from master_resume.yaml; repairs on Auditor feedback."""

    name = "ResumeStrategistAgent"

    def __init__(
        self,
        llm: LLMClient | None = None,
        semantic_matcher: SemanticMatcher | None = None,
    ) -> None:
        self.llm = llm
        self.semantic_matcher = semantic_matcher

    def run(self, state: MultiAgentState) -> dict[str, Any]:
        master = load_master_resume(Path(state["master_resume_path"]))
        feedback = state.get("auditor_feedback")
        # If Auditor flagged drift/fabrication, disable rephrasing to fall back to exact master text
        use_rephrase = bool(state.get("rephrase", False)) and not feedback

        sel = select_content(
            master=master,
            parsed_jd=state["parsed_jd"],
            llm=self.llm,
            semantic_matcher=self.semantic_matcher,
            rephrase=use_rephrase,
            adaptive_fit=True,
        )
        msgs = list(state.get("messages", []))
        msgs.append(
            AgentMessage(
                sender=self.name,
                recipient="FactCheckAuditorAgent",
                summary=(
                    f"Selected {len(sel.projects)} projects, "
                    f"{sum(len(p.bullets) for p in sel.projects)} candidate bullets"
                    + (" (repaired to exact master text)." if feedback else ".")
                ),
                payload_keys=["selection"],
            )
        )
        return {"selection": sel, "auditor_feedback": None, "messages": msgs}

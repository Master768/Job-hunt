"""Resume Strategist Agent: selects top diverse projects, verified skills, and summary."""

import time
from pathlib import Path
from typing import Any

from jobpilot.agents.base import AgentMessage, MultiAgentState, build_agent_trace, llm_call_count
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.strategist.selector import select_content
from jobpilot.core.llm.client import LLMClient
from jobpilot.core.master_resume import load_master_resume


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
        prior_calls = llm_call_count(self.llm)
        start = time.perf_counter()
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
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        trace = build_agent_trace(
            self.name,
            llm=self.llm,
            elapsed_ms=elapsed_ms,
            prior_call_count=prior_calls,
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
        return {"selection": sel, "auditor_feedback": None, "messages": msgs, "traces": [trace]}

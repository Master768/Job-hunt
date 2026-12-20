"""Fact-Check Auditor Agent: enforces zero-fabrication and routes repair feedback."""

import time
from pathlib import Path
from typing import Any

from jobpilot.agents.auditor.verifier import verify_selection
from jobpilot.agents.base import AgentMessage, MultiAgentState, build_agent_trace
from jobpilot.core.llm.client import LLMClient
from jobpilot.core.master_resume import load_master_resume


class FactCheckAuditorAgent:
    """Audits SelectionReport against master_resume.yaml; loops back to Strategist on failure."""

    name = "FactCheckAuditorAgent"

    def __init__(self, llm: LLMClient | None = None) -> None:
        self.llm = llm

    def run(self, state: MultiAgentState) -> dict[str, Any]:
        start = time.perf_counter()
        master = load_master_resume(Path(state["master_resume_path"]))
        v_res = verify_selection(state["selection"], master, llm=self.llm)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        trace = build_agent_trace(self.name, elapsed_ms=elapsed_ms, deterministic=True)
        attempts = int(state.get("repair_attempts", 0))
        max_attempts = int(state.get("max_repair_attempts", 1))
        msgs = list(state.get("messages", []))

        if v_res.export_blocked:
            err_summary = "; ".join(v.message for v in v_res.violations) or "Verification blocked export."
            if attempts < max_attempts:
                msgs.append(
                    AgentMessage(
                        sender=self.name,
                        recipient="ResumeStrategistAgent",
                        summary=f"Blocked export (attempt {attempts + 1}); requesting repair: {err_summary}",
                        payload_keys=["verification", "auditor_feedback"],
                    )
                )
                return {
                    "verification": v_res,
                    "repair_attempts": attempts + 1,
                    "auditor_feedback": err_summary,
                    "messages": msgs,
                    "traces": [trace],
                }
            v_res.export_blocked = True
            msgs.append(
                AgentMessage(
                    sender=self.name,
                    recipient="Supervisor(BLOCKED)",
                    summary=f"Blocked export after {attempts} repair(s): {err_summary}",
                    payload_keys=["verification"],
                )
            )
            return {
                "verification": v_res,
                "auditor_feedback": None,
                "messages": msgs,
                "traces": [trace],
            }

        msgs.append(
            AgentMessage(
                sender=self.name,
                recipient="PackagerOutreachAgent",
                summary=f"Passed {v_res.checks_run} factual & drift checks.",
                payload_keys=["verification"],
            )
        )
        return {"verification": v_res, "auditor_feedback": None, "messages": msgs, "traces": [trace]}

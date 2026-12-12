"""Evidence Judge Agent: verifies resume evidence and runs pure-Python scorer."""

import time
from pathlib import Path
from typing import Any

from jobpilot.agents.base import AgentMessage, MultiAgentState, build_agent_trace, llm_call_count
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.evidence_judge.pipeline import evaluate_resume_vs_jd
from jobpilot.core.llm.client import LLMClient
from jobpilot.core.schemas import Verdict


class EvidenceJudgeAgent:
    """Evaluates resume vs JD using exact-substring guardrails and deterministic scoring."""

    name = "EvidenceJudgeAgent"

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
        report = evaluate_resume_vs_jd(
            resume_source=Path(state["master_resume_path"]),
            jd_source=state["jd_text"],
            llm=self.llm,
            semantic_matcher=self.semantic_matcher,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        trace = build_agent_trace(
            self.name,
            llm=self.llm,
            elapsed_ms=elapsed_ms,
            prior_call_count=prior_calls,
        )
        next_agent = (
            "Supervisor(STOP)"
            if report.verdict in {Verdict.SKIP, Verdict.PARSE_SUSPECT}
            else "ResumeStrategistAgent"
        )
        msgs = list(state.get("messages", []))
        msgs.append(
            AgentMessage(
                sender=self.name,
                recipient=next_agent,
                summary=(
                    f"Evaluated score={report.overall_score:.1f}/100, "
                    f"verdict='{report.verdict.value}', "
                    f"must_have_coverage={report.must_have_coverage:.0%}."
                ),
                payload_keys=["evaluation"],
            )
        )
        return {"evaluation": report, "messages": msgs, "traces": [trace]}

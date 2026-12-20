"""LangGraph Supervisor orchestrating JobPilot's 5 specialized agents + Human Gates A & B."""

from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from langgraph.types import interrupt

from jobpilot.agents.auditor.agent import FactCheckAuditorAgent
from jobpilot.agents.base import MultiAgentState
from jobpilot.agents.evidence_judge.agent import EvidenceJudgeAgent
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.jd_analyst.agent import JDAnalystAgent
from jobpilot.agents.packager.agent import PackagerOutreachAgent
from jobpilot.agents.packager.tracker import ApplicationTracker
from jobpilot.agents.strategist.agent import ResumeStrategistAgent
from jobpilot.core.llm.client import LLMClient
from jobpilot.core.schemas import Verdict


def build_multi_agent_graph(
    tracker: ApplicationTracker,
    llm: LLMClient | None = None,
    semantic_matcher: SemanticMatcher | None = None,
) -> Any:
    """Assemble the 5-agent LangGraph supervisor with Auditor->Strategist repair & Gates A/B."""
    jd_analyst = JDAnalystAgent(llm=llm)
    evidence_judge = EvidenceJudgeAgent(llm=llm, semantic_matcher=semantic_matcher)
    strategist = ResumeStrategistAgent(llm=llm, semantic_matcher=semantic_matcher)
    auditor = FactCheckAuditorAgent(llm=llm)
    packager = PackagerOutreachAgent(tracker=tracker, llm=llm, semantic_matcher=semantic_matcher)

    def route_after_evaluate(state: MultiAgentState) -> str:
        ev = state["evaluation"]
        if ev.verdict in {Verdict.SKIP, Verdict.PARSE_SUSPECT}:
            return "stop"
        return "strategist"

    def route_after_auditor(state: MultiAgentState) -> str:
        if state.get("auditor_feedback"):
            return "repair"
        verification = state.get("verification")
        if verification is not None and getattr(verification, "export_blocked", False):
            return "blocked"
        return "packager"

    def node_gate_a(state: MultiAgentState) -> dict[str, Any]:
        art = state["artifacts"]
        decision = interrupt(
            {
                "gate": "approval_gate_a",
                "message": "Review PDF, selection_report.md, and diff.txt before proceeding.",
                "pdf_path": str(art.pdf_path) if art.pdf_path else "",
                "selection_report_path": str(art.selection_report_path),
                "diff_path": str(art.diff_path),
                "before_after_path": str(art.before_after_path),
            }
        )
        approved = bool(decision.get("approved", False)) if isinstance(decision, dict) else bool(decision)
        return {"gate_a_approved": approved}

    def route_after_gate_a(state: MultiAgentState) -> str:
        return "gate_b" if state.get("gate_a_approved") else "stop"

    def node_gate_b(state: MultiAgentState) -> dict[str, Any]:
        decision = interrupt(
            {
                "gate": "approval_gate_b",
                "message": "Submit application yourself, then confirm whether you marked it Applied.",
            }
        )
        applied = bool(decision.get("applied", False)) if isinstance(decision, dict) else bool(decision)
        return {"gate_b_applied": applied}

    graph = StateGraph(MultiAgentState)
    graph.add_node("jd_analyst", jd_analyst.run)
    graph.add_node("evidence_judge", evidence_judge.run)
    graph.add_node("strategist", strategist.run)
    graph.add_node("auditor", auditor.run)
    graph.add_node("packager", packager.render_and_draft)
    graph.add_node("gate_a", node_gate_a)
    graph.add_node("gate_b", node_gate_b)
    graph.add_node("log_application", packager.log_application)

    graph.set_entry_point("jd_analyst")
    graph.add_edge("jd_analyst", "evidence_judge")
    graph.add_conditional_edges(
        "evidence_judge",
        route_after_evaluate,
        {"stop": END, "strategist": "strategist"},
    )
    graph.add_edge("strategist", "auditor")
    graph.add_conditional_edges(
        "auditor",
        route_after_auditor,
        {"repair": "strategist", "blocked": END, "packager": "packager"},
    )
    graph.add_edge("packager", "gate_a")
    graph.add_conditional_edges(
        "gate_a",
        route_after_gate_a,
        {"stop": END, "gate_b": "gate_b"},
    )
    graph.add_edge("gate_b", "log_application")
    graph.add_edge("log_application", END)

    return graph.compile(checkpointer=MemorySaver())

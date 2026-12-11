"""Milestone 6: LangGraph human-in-the-loop application workflow."""

from pathlib import Path
from typing import Any, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from langgraph.types import interrupt

from jobpilot.llm.client import LLMClient
from jobpilot.master_resume import load_master_resume
from jobpilot.matchers.semantic import SemanticMatcher
from jobpilot.parser import parse_jd
from jobpilot.pipeline import evaluate_resume_vs_jd
from jobpilot.renderer import render_and_package
from jobpilot.schemas import Verdict
from jobpilot.selector import select_content
from jobpilot.tracker import ApplicationRecord, ApplicationStatus, ApplicationTracker
from jobpilot.verifier import verify_selection


class JobPilotState(TypedDict, total=False):
    master_resume_path: str
    base_tex_path: str
    jd_text: str
    jd_link: str
    company: str
    location: str
    outputs_root: str
    parsed_jd: Any
    evaluation: Any
    selection: Any
    verification: Any
    artifacts: Any
    gate_a_approved: bool
    gate_b_applied: bool
    tracker_record: Any


def build_jobpilot_graph(
    tracker: ApplicationTracker,
    llm: LLMClient | None = None,
    semantic_matcher: SemanticMatcher | None = None,
) -> Any:
    """Build the LangGraph state machine with Approval Gate A and Approval Gate B."""

    def node_parse_jd(state: JobPilotState) -> dict[str, Any]:
        parsed = parse_jd(state["jd_text"], llm)  # type: ignore[arg-type]
        return {"parsed_jd": parsed}

    def node_evaluate(state: JobPilotState) -> dict[str, Any]:
        report = evaluate_resume_vs_jd(
            resume_source=Path(state["master_resume_path"]),
            jd_source=state["jd_text"],
            llm=llm,
            semantic_matcher=semantic_matcher,
        )
        return {"evaluation": report}

    def route_after_evaluate(state: JobPilotState) -> str:
        ev = state["evaluation"]
        if ev.verdict == Verdict.SKIP:
            return "stop"
        return "select"

    def node_select(state: JobPilotState) -> dict[str, Any]:
        master = load_master_resume(Path(state["master_resume_path"]))
        sel = select_content(
            master=master,
            parsed_jd=state["parsed_jd"],
            llm=llm,
            semantic_matcher=semantic_matcher,
        )
        return {"selection": sel}

    def node_verify(state: JobPilotState) -> dict[str, Any]:
        master = load_master_resume(Path(state["master_resume_path"]))
        v_res = verify_selection(state["selection"], master, llm=llm)
        if v_res.export_blocked:
            msgs = "; ".join(v.message for v in v_res.violations)
            raise ValueError(f"Verifier blocked export: {msgs}")
        return {"verification": v_res}

    def node_render(state: JobPilotState) -> dict[str, Any]:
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
            llm=llm,
            semantic_matcher=semantic_matcher,
            verify=False,  # already verified in node_verify
        )
        return {"artifacts": art}

    def node_gate_a(state: JobPilotState) -> dict[str, Any]:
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

    def route_after_gate_a(state: JobPilotState) -> str:
        return "gate_b" if state.get("gate_a_approved") else "stop"

    def node_gate_b(state: JobPilotState) -> dict[str, Any]:
        decision = interrupt(
            {
                "gate": "approval_gate_b",
                "message": "Submit application yourself, then confirm whether you marked it Applied.",
            }
        )
        applied = bool(decision.get("applied", False)) if isinstance(decision, dict) else bool(decision)
        return {"gate_b_applied": applied}

    def node_log_application(state: JobPilotState) -> dict[str, Any]:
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
        saved = tracker.upsert(record)
        return {"tracker_record": saved}

    graph = StateGraph(JobPilotState)
    graph.add_node("parse_jd", node_parse_jd)
    graph.add_node("evaluate", node_evaluate)
    graph.add_node("select", node_select)
    graph.add_node("verify", node_verify)
    graph.add_node("render", node_render)
    graph.add_node("gate_a", node_gate_a)
    graph.add_node("gate_b", node_gate_b)
    graph.add_node("log_application", node_log_application)

    graph.set_entry_point("parse_jd")
    graph.add_edge("parse_jd", "evaluate")
    graph.add_conditional_edges(
        "evaluate",
        route_after_evaluate,
        {"stop": END, "select": "select"},
    )
    graph.add_edge("select", "verify")
    graph.add_edge("verify", "render")
    graph.add_edge("render", "gate_a")
    graph.add_conditional_edges(
        "gate_a",
        route_after_gate_a,
        {"stop": END, "gate_b": "gate_b"},
    )
    graph.add_edge("gate_b", "log_application")
    graph.add_edge("log_application", END)

    return graph.compile(checkpointer=MemorySaver())

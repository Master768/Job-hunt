"""Tests for Milestone 6: Excel tracker, draft agent, and LangGraph approval gates."""

from pathlib import Path

from langgraph.types import Command

from eval_harness.run_eval import OfflineHeuristicLLM, _offline_embed
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.jd_analyst.parser import parse_jd
from jobpilot.agents.packager.drafter import draft_outreach
from jobpilot.agents.packager.tracker import (
    ApplicationRecord,
    ApplicationStatus,
    ExcelApplicationTracker,
)
from jobpilot.agents.strategist.selector import select_content
from jobpilot.agents.supervisor import build_multi_agent_graph
from jobpilot.core.loaders import load_resume
from jobpilot.core.master_resume import load_master_resume

ROOT = Path(__file__).resolve().parents[1]
MASTER_PATH = ROOT / "master_resume.yaml"
BASE_TEX_PATH = ROOT / "Ravindran_resume.tex"


def test_excel_tracker_idempotent_upsert_and_status_update(tmp_path: Path) -> None:
    xlsx = tmp_path / "apps.xlsx"
    tracker = ExcelApplicationTracker(xlsx)

    rec1 = ApplicationRecord(
        company="TensorOps",
        role="Junior Data Scientist",
        jd_link="https://boards.greenhouse.io/tensorops/jobs/5053913101",
        location="Remote",
        match_score=78.5,
        verdict="apply",
        resume_file="outputs/tensorops/resume.pdf",
        status=ApplicationStatus.SAVED,
    )
    tracker.upsert(rec1)
    assert len(tracker.list_records()) == 1

    # Re-upsert same jd_link -> updates in place, no duplicate row
    rec1_updated = rec1.model_copy(update={"match_score": 82.0})
    tracker.upsert(rec1_updated)
    records = tracker.list_records()
    assert len(records) == 1
    assert records[0].match_score == 82.0

    # Status update
    updated = tracker.update_status(
        rec1.jd_link, ApplicationStatus.APPLIED, notes="Submitted via Greenhouse"
    )
    assert updated.status == ApplicationStatus.APPLIED
    assert updated.notes == "Submitted via Greenhouse"


def test_draft_outreach_uses_master_facts_and_never_sends() -> None:
    master = load_master_resume(MASTER_PATH)
    r_doc = load_resume(MASTER_PATH)
    llm = OfflineHeuristicLLM(r_doc.raw_text)
    sem = SemanticMatcher(embed_fn=_offline_embed)
    jd = parse_jd((ROOT / "data" / "jds" / "jd_01.txt").read_text(encoding="utf-8"), llm)
    sel = select_content(master, jd, semantic_matcher=sem)

    draft = draft_outreach(master, jd, sel, kind="cover_note")
    assert draft.draft_only is True
    assert "Ravindran A" in draft.body
    assert len(draft.facts_used) >= 1


def test_langgraph_workflow_stops_on_skip_verdict(tmp_path: Path) -> None:
    tracker = ExcelApplicationTracker(tmp_path / "apps.xlsx")
    r_doc = load_resume(MASTER_PATH)
    llm = OfflineHeuristicLLM(r_doc.raw_text)
    sem = SemanticMatcher(embed_fn=_offline_embed)
    graph = build_multi_agent_graph(tracker=tracker, llm=llm, semantic_matcher=sem)

    unrelated_jd = (
        "Title: Principal iOS Firmware Architect\n"
        "Seniority: principal\n"
        "Must-have: Swift, Objective-C, Xcode, Metal, CoreData\n"
        "Responsibilities: Architect iOS mobile apps\n"
    )
    cfg = {"configurable": {"thread_id": "skip-thread"}}
    result = graph.invoke(
        {
            "master_resume_path": str(MASTER_PATH),
            "base_tex_path": str(BASE_TEX_PATH),
            "jd_text": unrelated_jd,
            "jd_link": "https://example.com/ios",
            "company": "Apple",
            "outputs_root": str(tmp_path / "outputs"),
        },
        config=cfg,
    )
    assert "evaluation" in result
    assert "selection" not in result
    assert tracker.list_records() == []


def test_langgraph_workflow_approval_gates_and_logging(tmp_path: Path) -> None:
    tracker = ExcelApplicationTracker(tmp_path / "apps.xlsx")
    r_doc = load_resume(MASTER_PATH)
    llm = OfflineHeuristicLLM(r_doc.raw_text)
    sem = SemanticMatcher(embed_fn=_offline_embed)
    graph = build_multi_agent_graph(tracker=tracker, llm=llm, semantic_matcher=sem)

    strong_jd = (
        "Title: Junior AI & RAG Engineer\n"
        "Company: TensorOps\n"
        "Seniority: intern\n"
        "Must-have: Python, Qdrant, FastAPI\n"
        "Nice-to-have: SQL, DuckDB\n"
        "Responsibilities: Build hybrid RAG systems; Evaluate retrieval benchmarks\n"
    )
    cfg = {"configurable": {"thread_id": "approve-thread"}}
    state1 = graph.invoke(
        {
            "master_resume_path": str(MASTER_PATH),
            "base_tex_path": str(BASE_TEX_PATH),
            "jd_text": strong_jd,
            "jd_link": "https://boards.greenhouse.io/tensorops/jobs/1",
            "company": "TensorOps",
            "location": "Remote",
            "outputs_root": str(tmp_path / "outputs"),
        },
        config=cfg,
    )
    # Paused at Approval Gate A
    assert "__interrupt__" in state1
    assert state1["__interrupt__"][0].value["gate"] == "approval_gate_a"

    # Human approves Gate A -> pauses at Approval Gate B
    state2 = graph.invoke(Command(resume={"approved": True}), config=cfg)
    assert "__interrupt__" in state2
    assert state2["__interrupt__"][0].value["gate"] == "approval_gate_b"

    # Human confirms Applied at Gate B -> logs to Excel tracker
    state3 = graph.invoke(Command(resume={"applied": True}), config=cfg)
    assert state3["tracker_record"].status == ApplicationStatus.APPLIED
    rows = tracker.list_records()
    assert len(rows) == 1
    assert rows[0].company == "TensorOps"
    assert rows[0].status == ApplicationStatus.APPLIED

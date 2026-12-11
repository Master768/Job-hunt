"""Tests for multi-agent LangGraph orchestration and Auditor->Strategist repair loop."""

from pathlib import Path

from langgraph.types import Command

from eval_harness.run_eval import OfflineHeuristicLLM, _offline_embed
from jobpilot.agents import build_multi_agent_graph
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.packager.tracker import ApplicationStatus, ExcelApplicationTracker
from jobpilot.core.loaders import load_resume

ROOT = Path(__file__).resolve().parents[1]
MASTER_PATH = ROOT / "master_resume.yaml"
BASE_TEX_PATH = ROOT / "Ravindran_resume.tex"


def test_multi_agent_handoff_sequence_and_draft(tmp_path: Path) -> None:
    tracker = ExcelApplicationTracker(tmp_path / "apps.xlsx")
    r_doc = load_resume(MASTER_PATH)
    llm = OfflineHeuristicLLM(r_doc.raw_text)
    sem = SemanticMatcher(embed_fn=_offline_embed)
    graph = build_multi_agent_graph(tracker=tracker, llm=llm, semantic_matcher=sem)

    jd_text = (
        "Title: Junior AI & RAG Engineer\n"
        "Company: TensorOps\n"
        "Seniority: intern\n"
        "Must-have: Python, Qdrant, FastAPI\n"
        "Nice-to-have: SQL, DuckDB\n"
        "Responsibilities: Build hybrid RAG systems; Evaluate retrieval benchmarks\n"
    )
    cfg = {"configurable": {"thread_id": "ma-1"}}
    s1 = graph.invoke(
        {
            "master_resume_path": str(MASTER_PATH),
            "base_tex_path": str(BASE_TEX_PATH),
            "jd_text": jd_text,
            "jd_link": "https://example.com/ma1",
            "company": "TensorOps",
            "outputs_root": str(tmp_path / "outputs"),
        },
        config=cfg,
    )
    assert s1["__interrupt__"][0].value["gate"] == "approval_gate_a"
    senders = [m.sender for m in s1["messages"]]
    assert senders == [
        "JDAnalystAgent",
        "EvidenceJudgeAgent",
        "ResumeStrategistAgent",
        "FactCheckAuditorAgent",
        "PackagerOutreachAgent",
    ]
    assert s1["draft"].draft_only is True

    graph.invoke(Command(resume={"approved": True}), config=cfg)
    s3 = graph.invoke(Command(resume={"applied": True}), config=cfg)
    assert s3["tracker_record"].status == ApplicationStatus.APPLIED
    assert s3["messages"][-1].sender == "PackagerOutreachAgent"


def test_auditor_routes_repair_back_to_strategist_on_drift(tmp_path: Path, monkeypatch) -> None:
    tracker = ExcelApplicationTracker(tmp_path / "apps.xlsx")
    r_doc = load_resume(MASTER_PATH)
    llm = OfflineHeuristicLLM(r_doc.raw_text)
    sem = SemanticMatcher(embed_fn=_offline_embed)

    calls = {"n": 0}
    from jobpilot.agents.strategist import agent as strat_mod

    orig_select = strat_mod.select_content

    def flaky_select(*args, **kwargs):
        calls["n"] += 1
        sel = orig_select(*args, **kwargs)
        if calls["n"] == 1:
            # Inject a fabricated tool on first attempt so Auditor catches it and requests repair
            sel.projects[0].bullets[0].text += " Deployed on Kubernetes."
        return sel

    monkeypatch.setattr(strat_mod, "select_content", flaky_select)
    graph = build_multi_agent_graph(tracker=tracker, llm=llm, semantic_matcher=sem)

    jd_text = (
        "Title: Junior AI & RAG Engineer\n"
        "Company: TensorOps\n"
        "Seniority: intern\n"
        "Must-have: Python, Qdrant, FastAPI\n"
        "Nice-to-have: SQL, DuckDB\n"
        "Responsibilities: Build hybrid RAG systems; Evaluate retrieval benchmarks\n"
    )
    cfg = {"configurable": {"thread_id": "ma-repair"}}
    s1 = graph.invoke(
        {
            "master_resume_path": str(MASTER_PATH),
            "base_tex_path": str(BASE_TEX_PATH),
            "jd_text": jd_text,
            "company": "TensorOps",
            "outputs_root": str(tmp_path / "outputs"),
            "max_repair_attempts": 1,
        },
        config=cfg,
    )
    assert calls["n"] == 2
    assert s1["repair_attempts"] == 1
    assert s1["verification"].passed is True
    assert s1["__interrupt__"][0].value["gate"] == "approval_gate_a"

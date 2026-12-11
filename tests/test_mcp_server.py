"""Tests for Milestone 7: FastMCP server tool registration and execution."""

from pathlib import Path

from eval_harness.run_eval import OfflineHeuristicLLM, _offline_embed
from jobpilot import mcp_server
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.core.loaders import load_resume

ROOT = Path(__file__).resolve().parents[1]
MASTER_PATH = ROOT / "master_resume.yaml"
BASE_TEX_PATH = ROOT / "Ravindran_resume.tex"


def test_mcp_server_registers_all_7_tools() -> None:
    tools = {t.name for t in mcp_server.mcp._tool_manager.list_tools()}
    expected = {
        "evaluate_resume",
        "parse_jd",
        "select_content",
        "verify_resume",
        "render_resume",
        "log_application",
        "update_status",
    }
    assert expected.issubset(tools)


def test_mcp_tools_end_to_end_offline(tmp_path: Path) -> None:
    r_doc = load_resume(MASTER_PATH)
    mcp_server._LLM_OVERRIDE = OfflineHeuristicLLM(r_doc.raw_text)
    mcp_server._SEM_OVERRIDE = SemanticMatcher(embed_fn=_offline_embed)
    try:
        jd_text = (
            "Title: Junior AI & RAG Engineer\n"
            "Company: TensorOps\n"
            "Seniority: intern\n"
            "Must-have: Python, Qdrant, FastAPI\n"
            "Nice-to-have: SQL\n"
            "Responsibilities: Build hybrid RAG systems; Evaluate retrieval benchmarks\n"
        )
        parsed = mcp_server.parse_jd(jd_text)
        assert parsed["title"] == "Junior AI & RAG Engineer"

        eval_res = mcp_server.evaluate_resume(str(MASTER_PATH), jd_text)
        assert eval_res["overall_score"] > 50.0

        sel_res = mcp_server.select_content(str(MASTER_PATH), jd_text)
        ver_res = mcp_server.verify_resume(str(MASTER_PATH), sel_res)
        assert ver_res["passed"] is True

        art_res = mcp_server.render_resume(
            master_resume_path=str(MASTER_PATH),
            jd_text_or_url=jd_text,
            company="TensorOps",
            base_tex_path=str(BASE_TEX_PATH),
            outputs_root=str(tmp_path / "outputs"),
        )
        assert art_res["compile_success"] is True
        assert art_res["page_count"] == 1

        xlsx = tmp_path / "apps.xlsx"
        logged = mcp_server.log_application(
            company="TensorOps",
            role=parsed["title"],
            jd_link="https://example.com/jd1",
            match_score=eval_res["overall_score"],
            verdict=eval_res["verdict"],
            resume_file=art_res["pdf_path"],
            tracker_path=str(xlsx),
        )
        assert logged["status"] == "Saved"

        updated = mcp_server.update_status(
            jd_link="https://example.com/jd1",
            status="Applied",
            notes="Submitted manually",
            tracker_path=str(xlsx),
        )
        assert updated["status"] == "Applied"
    finally:
        mcp_server._LLM_OVERRIDE = None
        mcp_server._SEM_OVERRIDE = None

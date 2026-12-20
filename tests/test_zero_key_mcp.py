"""Tests for Zero-Key ($0 API key) MCP mode, parsed_jd_json passthrough, and ingest_resume."""

from pathlib import Path

from jobpilot import mcp_server
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.core.ingest import ingest_resumes
from jobpilot.core.llm.zero_key import ZeroKeyLLM, trigram_embed

ROOT = Path(__file__).resolve().parents[1]
MASTER_PATH = ROOT / "master_resume.yaml"


def test_mcp_server_registers_ingest_resume() -> None:
    tools = {t.name for t in mcp_server.mcp._tool_manager.list_tools()}
    assert "ingest_resume" in tools
    assert {
        "evaluate_resume",
        "parse_jd",
        "select_content",
        "verify_resume",
        "render_resume",
        "log_application",
        "update_status",
        "ingest_resume",
    }.issubset(tools)


def test_zero_key_llm_and_parsed_jd_passthrough(monkeypatch) -> None:
    for var in (
        "OPENAI_API_KEY",
        "OPENROUTER_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "AZURE_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    mcp_server._LLM_OVERRIDE = None
    mcp_server._SEM_OVERRIDE = SemanticMatcher(embed_fn=trigram_embed)
    try:
        assert isinstance(mcp_server._get_llm("Python Qdrant"), ZeroKeyLLM)

        jd_text = (
            "Title: Data Scientist\n"
            "Company: Acme\n"
            "Must-have: Python, SQL, Scikit-learn\n"
            "Nice-to-have: DuckDB\n"
        )
        parsed_jd_json = {
            "title": "Data Scientist",
            "company": "Acme",
            "seniority": "junior",
            "must_have_skills": ["Python", "SQL", "Scikit-learn"],
            "nice_to_have_skills": ["DuckDB"],
            "responsibilities": ["Build predictive ML models"],
            "keywords": ["Python", "SQL", "Scikit-learn", "DuckDB"],
        }
        eval_res = mcp_server.evaluate_resume(
            str(MASTER_PATH), jd_text, parsed_jd_json=parsed_jd_json
        )
        assert eval_res["overall_score"] > 50.0

        sel_res = mcp_server.select_content(
            str(MASTER_PATH), jd_text, parsed_jd_json=parsed_jd_json
        )
        ver_res = mcp_server.verify_resume(str(MASTER_PATH), sel_res)
        assert ver_res["passed"] is True
    finally:
        mcp_server._SEM_OVERRIDE = None


def test_ingest_resumes_deduplicates_and_flags_needs_evidence(tmp_path: Path) -> None:
    r1 = (
        "Built a hybrid RAG system using Python and Qdrant with 96.7% retrieval accuracy.\n"
        "Processed 100,000 lifestyle logs using Pandas and Scikit-learn.\n"
        "Skills: Python, Qdrant, Kubernetes\n"
    )
    r2 = (
        "Built a hybrid RAG system using Python and Qdrant with 96.7% retrieval accuracy.\n"
        "Automated SQL reporting pipelines with DuckDB.\n"
        "Skills: Python, DuckDB, Kubernetes\n"
    )
    f1 = tmp_path / "resume_a.txt"
    f2 = tmp_path / "resume_b.txt"
    f1.write_text(r1, encoding="utf-8")
    f2.write_text(r2, encoding="utf-8")

    out_yaml = tmp_path / "master_resume.yaml"
    res = ingest_resumes([str(f1), str(f2)], output_path=str(out_yaml), confirm_write=False)
    assert res["requires_confirmation"] is True
    assert not out_yaml.exists()
    assert res["bullets_deduplicated"] >= 1
    assert "Kubernetes" in res["needs_evidence_skills"]

    res_written = ingest_resumes([str(f1), str(f2)], output_path=str(out_yaml), confirm_write=True)
    assert res_written["written_path"] == str(out_yaml)
    assert out_yaml.exists()

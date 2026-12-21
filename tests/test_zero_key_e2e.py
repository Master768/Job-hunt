"""End-to-end offline pytest covering $0 Zero-Key ingest -> evaluate -> render & doctor."""

from pathlib import Path

from jobpilot import mcp_server
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.core.ingest import ingest_resumes
from jobpilot.core.llm.zero_key import ZeroKeyLLM, trigram_embed
from jobpilot.core.schemas import LLMEvidenceOutput
from jobpilot.doctor import run_doctor

ROOT = Path(__file__).resolve().parents[1]
BASE_TEX_PATH = ROOT / "sample_resume.tex"


def test_zero_key_judge_prefers_project_bullets_over_skill_list() -> None:
    resume_text = (
        "Skills: Python, Qdrant, SHAP\n"
        "- Built a hybrid RAG pipeline using Qdrant and Python with 96.7% accuracy.\n"
    )
    llm = ZeroKeyLLM(resume_text=resume_text)
    out = llm.complete_structured(
        "",
        "Requirement (must_have): Qdrant",
        LLMEvidenceOutput,
    )
    assert out.supported is True
    assert "hybrid RAG pipeline" in out.evidence_quote
    assert not out.evidence_quote.startswith("Skills:")


def test_zero_key_ingest_evaluate_render_e2e(tmp_path: Path, monkeypatch) -> None:
    for var in (
        "OPENAI_API_KEY",
        "OPENROUTER_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "AZURE_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    master_out = tmp_path / "master_resume.yaml"
    ing = ingest_resumes(
        output_path=str(master_out),
        confirm_write=True,
        user_profile={
            "name": "Jordan Lee",
            "email": "jordan@example.com",
            "phone": "+1 555-0100",
            "title_options": ["Data Scientist"],
            "education": [
                {
                    "id": "state_u",
                    "institution": "State University",
                    "degree": "M.Sc. Data Science",
                    "cgpa": "3.9",
                    "dates": "2024 - 2026",
                    "location": "Remote",
                }
            ],
            "skills": {
                "Programming": ["Python", "SQL"],
                "Machine Learning": ["Scikit-learn", "SHAP", "Explainable AI"],
            },
        },
        extra_projects=[
            {
                "id": "analytics_engine",
                "name": "Analytics Engine",
                "dates": "2026",
                "skills_demonstrated": ["Python", "SQL", "TreeSHAP", "XAI"],
                "bullets": [
                    "Achieved 0.25 RMSE on 10K records using Python, SQL, TreeSHAP, and XAI.",
                    "Trained Scikit-learn ensemble models with 95% accuracy on 20K test logs.",
                ],
            }
        ],
    )
    assert ing["written_path"] == str(master_out)
    assert ing["skills_verified"] >= 5
    assert "SHAP" not in ing["needs_evidence_skills"]
    assert "Explainable AI" not in ing["needs_evidence_skills"]

    jd_text = (
        "Title: Data Scientist\n"
        "Company: Acme\n"
        "Must-have: Python, SQL, Scikit-learn\n"
        "Nice-to-have: SHAP\n"
        "Responsibilities: Build predictive ML models\n"
    )
    parsed_jd_json = {
        "title": "Data Scientist",
        "company": "Acme",
        "seniority": "junior",
        "must_have_skills": ["Python", "SQL", "Scikit-learn"],
        "nice_to_have_skills": ["SHAP"],
        "responsibilities": ["Build predictive ML models"],
        "keywords": ["Python", "SQL", "Scikit-learn", "SHAP"],
    }

    mcp_server._LLM_OVERRIDE = None
    mcp_server._SEM_OVERRIDE = SemanticMatcher(embed_fn=trigram_embed)
    try:
        ev = mcp_server.evaluate_resume(
            str(master_out), jd_text, parsed_jd_json=parsed_jd_json
        )
        assert ev["overall_score"] > 50.0

        art = mcp_server.render_resume(
            master_resume_path=str(master_out),
            jd_text_or_url=jd_text,
            company="Acme",
            base_tex_path=str(BASE_TEX_PATH),
            outputs_root=str(tmp_path / "outputs"),
            parsed_jd_json=parsed_jd_json,
        )
        assert art["tex_path"]
        ba_text = Path(art["before_after_path"]).read_text(encoding="utf-8")
        assert "parse_suspect" not in ba_text
    finally:
        mcp_server._SEM_OVERRIDE = None


def test_doctor_reports_checks() -> None:
    res = run_doctor(ROOT)
    names = {c["name"] for c in res["checks"]}
    assert {"pdflatex", "pypdf", ".mcp.json", "master_resume.yaml"}.issubset(names)

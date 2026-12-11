"""Tests for Milestone 8: FastAPI /evaluate, /tailor, and /applications endpoints."""

from pathlib import Path

from fastapi.testclient import TestClient

from eval_harness.run_eval import OfflineHeuristicLLM, _offline_embed
from jobpilot import api
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.core.loaders import load_resume

ROOT = Path(__file__).resolve().parents[1]
MASTER_PATH = ROOT / "master_resume.yaml"
BASE_TEX_PATH = ROOT / "Ravindran_resume.tex"


def test_api_endpoints_end_to_end(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("JOBPILOT_TRACKER_PATH", str(tmp_path / "apps.xlsx"))
    r_doc = load_resume(MASTER_PATH)
    api._LLM_OVERRIDE = OfflineHeuristicLLM(r_doc.raw_text)
    api._SEM_OVERRIDE = SemanticMatcher(embed_fn=_offline_embed)

    client = TestClient(api.app)
    try:
        # 1. Health
        assert client.get("/health").status_code == 200

        jd_text = (
            "Title: Junior AI & RAG Engineer\n"
            "Company: TensorOps\n"
            "Seniority: intern\n"
            "Must-have: Python, Qdrant, FastAPI\n"
            "Nice-to-have: SQL\n"
            "Responsibilities: Build hybrid RAG systems; Evaluate retrieval benchmarks\n"
        )

        # 2. POST /evaluate
        ev_resp = client.post(
            "/evaluate",
            json={"resume_path": str(MASTER_PATH), "jd_text": jd_text},
        )
        assert ev_resp.status_code == 200
        ev_data = ev_resp.json()
        assert ev_data["overall_score"] > 50.0

        # 3. POST /tailor
        tailor_resp = client.post(
            "/tailor",
            json={
                "master_resume_path": str(MASTER_PATH),
                "base_tex_path": str(BASE_TEX_PATH),
                "jd_text": jd_text,
                "company": "TensorOps",
                "outputs_root": str(tmp_path / "outputs"),
            },
        )
        assert tailor_resp.status_code == 200
        t_data = tailor_resp.json()
        assert t_data["artifacts"]["compile_success"] is True
        assert t_data["artifacts"]["page_count"] == 1

        # 4. POST /applications, GET /applications, PATCH /applications/status
        post_app = client.post(
            "/applications",
            json={
                "company": "TensorOps",
                "role": ev_data["job_title"],
                "jd_link": "https://example.com/jd1",
                "match_score": ev_data["overall_score"],
                "verdict": ev_data["verdict"],
                "resume_file": t_data["artifacts"]["pdf_path"],
                "status": "Saved",
            },
        )
        assert post_app.status_code == 200

        list_apps = client.get("/applications")
        assert list_apps.status_code == 200
        assert len(list_apps.json()) == 1

        patch_resp = client.patch(
            "/applications/status",
            json={
                "jd_link": "https://example.com/jd1",
                "status": "Applied",
                "notes": "Submitted manually",
            },
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["status"] == "Applied"
    finally:
        api._LLM_OVERRIDE = None
        api._SEM_OVERRIDE = None

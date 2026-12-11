"""FastAPI service exposing /evaluate, /tailor, and /applications endpoints."""

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.evidence_judge.pipeline import evaluate_resume_vs_jd
from jobpilot.agents.jd_analyst.parser import parse_jd
from jobpilot.agents.packager.renderer import render_and_package
from jobpilot.agents.packager.tracker import (
    ApplicationRecord,
    ApplicationStatus,
    ExcelApplicationTracker,
)
from jobpilot.agents.strategist.selector import select_content
from jobpilot.core.llm.client import LiteLLMClient, LLMClient
from jobpilot.core.loaders import load_jd_text
from jobpilot.core.master_resume import load_master_resume
from jobpilot.core.schemas import EvaluateRequest, EvaluationReport

app = FastAPI(title="JobPilot API", version="0.2.0")

# Optional runtime overrides for testing
_LLM_OVERRIDE: LLMClient | None = None
_SEM_OVERRIDE: SemanticMatcher | None = None


def _get_llm() -> LLMClient:
    return _LLM_OVERRIDE if _LLM_OVERRIDE is not None else LiteLLMClient()


def _get_sem() -> SemanticMatcher:
    return _SEM_OVERRIDE if _SEM_OVERRIDE is not None else SemanticMatcher()


def _get_tracker() -> ExcelApplicationTracker:
    path = Path(os.getenv("JOBPILOT_TRACKER_PATH", "outputs/applications.xlsx"))
    return ExcelApplicationTracker(path)


class TailorRequest(BaseModel):
    master_resume_path: str = "master_resume.yaml"
    base_tex_path: str = "Ravindran_resume.tex"
    jd_text: str | None = None
    jd_url: str | None = None
    company: str = "company"
    rephrase: bool = False
    outputs_root: str = "outputs"


class StatusUpdateRequest(BaseModel):
    jd_link: str
    status: ApplicationStatus
    notes: str | None = None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/evaluate", response_model=EvaluationReport)
def evaluate(req: EvaluateRequest) -> EvaluationReport:
    resume_source = req.resume_path or req.resume_text
    if not resume_source:
        raise HTTPException(status_code=400, detail="Provide either resume_text or resume_path.")

    jd_source = req.jd_url or req.jd_text
    if not jd_source:
        raise HTTPException(status_code=400, detail="Provide either jd_text or jd_url.")

    try:
        return evaluate_resume_vs_jd(
            resume_source=resume_source,
            jd_source=jd_source,
            llm=_get_llm(),
            semantic_matcher=_get_sem(),
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/tailor")
def tailor(req: TailorRequest) -> dict[str, Any]:
    jd_source = req.jd_url or req.jd_text
    if not jd_source:
        raise HTTPException(status_code=400, detail="Provide either jd_text or jd_url.")

    try:
        master = load_master_resume(Path(req.master_resume_path))
        jd_text = load_jd_text(jd_source)
        llm = _get_llm()
        sem = _get_sem()
        parsed_jd = parse_jd(jd_text, llm)
        selection = select_content(
            master=master,
            parsed_jd=parsed_jd,
            llm=_LLM_OVERRIDE,
            semantic_matcher=sem,
            rephrase=req.rephrase,
        )
        artifacts = render_and_package(
            master=master,
            master_resume_path=Path(req.master_resume_path),
            base_tex_path=Path(req.base_tex_path),
            jd_text=jd_text,
            selection=selection,
            company=req.company or parsed_jd.company or "company",
            outputs_root=Path(req.outputs_root),
            llm=llm,
            semantic_matcher=sem,
        )
        return {
            "artifacts": artifacts.model_dump(mode="json"),
            "selection": selection.model_dump(mode="json"),
        }
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/applications", response_model=ApplicationRecord)
def create_or_update_application(record: ApplicationRecord) -> ApplicationRecord:
    try:
        return _get_tracker().upsert(record)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/applications", response_model=list[ApplicationRecord])
def list_applications() -> list[ApplicationRecord]:
    return _get_tracker().list_records()


@app.patch("/applications/status", response_model=ApplicationRecord)
def patch_application_status(req: StatusUpdateRequest) -> ApplicationRecord:
    try:
        return _get_tracker().update_status(
            jd_link=req.jd_link, status=req.status, notes=req.notes
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

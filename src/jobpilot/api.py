"""FastAPI service exposing POST /evaluate."""

from fastapi import FastAPI, HTTPException

from jobpilot.pipeline import evaluate_resume_vs_jd
from jobpilot.schemas import EvaluateRequest, EvaluationReport

app = FastAPI(title="JobPilot Evaluator API", version="0.1.0")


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
        return evaluate_resume_vs_jd(resume_source=resume_source, jd_source=jd_source)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

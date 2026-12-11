"""Milestone 7: Custom FastMCP server exposing JobPilot tools."""

from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from jobpilot.agents.auditor.verifier import verify_selection
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.evidence_judge.pipeline import evaluate_resume_vs_jd
from jobpilot.agents.jd_analyst.parser import parse_jd as _parse_jd
from jobpilot.agents.packager.renderer import render_and_package
from jobpilot.agents.packager.tracker import (
    ApplicationRecord,
    ApplicationStatus,
    ExcelApplicationTracker,
)
from jobpilot.agents.strategist.selector import SelectionReport
from jobpilot.agents.strategist.selector import select_content as _select_content
from jobpilot.core.llm.client import LiteLLMClient, LLMClient
from jobpilot.core.loaders import load_jd_text
from jobpilot.core.master_resume import load_master_resume
from jobpilot.core.schemas import ParsedJD

mcp = MCPServer("jobpilot")

# Optional runtime overrides for offline/testing injection
_LLM_OVERRIDE: LLMClient | None = None
_SEM_OVERRIDE: SemanticMatcher | None = None


def _get_llm() -> LLMClient:
    return _LLM_OVERRIDE if _LLM_OVERRIDE is not None else LiteLLMClient()


def _get_sem() -> SemanticMatcher:
    return _SEM_OVERRIDE if _SEM_OVERRIDE is not None else SemanticMatcher()


@mcp.tool()
def evaluate_resume(resume_path: str, jd_text_or_url: str) -> dict[str, Any]:
    """Evaluate a resume (master_resume.yaml or .tex) against a JD (text or URL)."""
    report = evaluate_resume_vs_jd(
        resume_source=Path(resume_path),
        jd_source=jd_text_or_url,
        llm=_get_llm(),
        semantic_matcher=_get_sem(),
    )
    return report.model_dump()


@mcp.tool()
def parse_jd(jd_text_or_url: str) -> dict[str, Any]:
    """Parse a job description into structured must-haves, nice-to-haves, responsibilities, and seniority."""
    text = load_jd_text(jd_text_or_url)
    parsed = _parse_jd(text, _get_llm())
    return parsed.model_dump()


@mcp.tool()
def select_content(
    master_resume_path: str,
    jd_text_or_url: str,
    rephrase: bool = False,
) -> dict[str, Any]:
    """Select top 3 diverse projects, 4/3/3 bullets, verified skills, and summary_facts summary."""
    master = load_master_resume(Path(master_resume_path))
    parsed_jd: ParsedJD = _parse_jd(load_jd_text(jd_text_or_url), _get_llm())
    sel = _select_content(
        master=master,
        parsed_jd=parsed_jd,
        llm=_LLM_OVERRIDE,
        semantic_matcher=_get_sem(),
        rephrase=rephrase,
    )
    return sel.model_dump()


@mcp.tool()
def verify_resume(master_resume_path: str, selection_json: dict[str, Any]) -> dict[str, Any]:
    """Verify a SelectionReport against master_resume.yaml; blocks export on any fabrication."""
    master = load_master_resume(Path(master_resume_path))
    sel = SelectionReport.model_validate(selection_json)
    res = verify_selection(sel, master, llm=_LLM_OVERRIDE)
    return res.model_dump()


@mcp.tool()
def render_resume(
    master_resume_path: str,
    jd_text_or_url: str,
    company: str = "company",
    base_tex_path: str = "Ravindran_resume.tex",
    outputs_root: str = "outputs",
    rephrase: bool = False,
) -> dict[str, Any]:
    """Select, verify, render 1-page LaTeX/PDF, and save all output artifacts."""
    master = load_master_resume(Path(master_resume_path))
    jd_text = load_jd_text(jd_text_or_url)
    parsed_jd = _parse_jd(jd_text, _get_llm())
    sel = _select_content(
        master=master,
        parsed_jd=parsed_jd,
        llm=_LLM_OVERRIDE,
        semantic_matcher=_get_sem(),
        rephrase=rephrase,
    )
    artifacts = render_and_package(
        master=master,
        master_resume_path=Path(master_resume_path),
        base_tex_path=Path(base_tex_path),
        jd_text=jd_text,
        selection=sel,
        company=company,
        outputs_root=Path(outputs_root),
        llm=_get_llm(),
        semantic_matcher=_get_sem(),
    )
    return artifacts.model_dump(mode="json")


@mcp.tool()
def log_application(
    company: str,
    role: str,
    jd_link: str,
    match_score: float,
    verdict: str,
    resume_file: str = "",
    location: str = "",
    status: str = "Saved",
    notes: str = "",
    tracker_path: str = "outputs/applications.xlsx",
) -> dict[str, Any]:
    """Idempotently log or update an application row in the Excel tracker."""
    tracker = ExcelApplicationTracker(Path(tracker_path))
    rec = ApplicationRecord(
        company=company,
        role=role,
        jd_link=jd_link,
        location=location,
        match_score=match_score,
        verdict=verdict,
        resume_file=resume_file,
        status=ApplicationStatus(status),
        notes=notes,
    )
    saved = tracker.upsert(rec)
    return saved.model_dump(mode="json")


@mcp.tool()
def update_status(
    jd_link: str,
    status: str,
    notes: str | None = None,
    tracker_path: str = "outputs/applications.xlsx",
) -> dict[str, Any]:
    """Update the status (Saved/Applied/Interview/Rejected/Offer) of an existing application."""
    tracker = ExcelApplicationTracker(Path(tracker_path))
    updated = tracker.update_status(jd_link=jd_link, status=ApplicationStatus(status), notes=notes)
    return updated.model_dump(mode="json")


if __name__ == "__main__":
    mcp.run()

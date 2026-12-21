"""Milestone 7: Custom FastMCP server exposing JobPilot tools."""

import os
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
from jobpilot.core.ingest import fetch_github_readmes as _fetch_github_readmes
from jobpilot.core.ingest import ingest_resumes as _ingest_resumes
from jobpilot.core.llm.client import LiteLLMClient, LLMClient
from jobpilot.core.llm.zero_key import ZeroKeyLLM, has_external_llm_key, trigram_embed
from jobpilot.core.loaders import load_jd_text, load_resume
from jobpilot.core.master_resume import load_master_resume
from jobpilot.core.schemas import ParsedJD
from jobpilot.doctor import run_doctor as _run_doctor

mcp = MCPServer("jobpilot")

# Optional runtime overrides for offline/testing injection
_LLM_OVERRIDE: LLMClient | None = None
_SEM_OVERRIDE: SemanticMatcher | None = None


def _get_llm(resume_text: str = "") -> LLMClient:
    if _LLM_OVERRIDE is not None:
        return _LLM_OVERRIDE
    if has_external_llm_key():
        return LiteLLMClient()
    return ZeroKeyLLM(resume_text=resume_text)


def _get_sem() -> SemanticMatcher:
    if _SEM_OVERRIDE is not None:
        return _SEM_OVERRIDE
    # Fast deterministic trigram embeddings by default in zero-key mode (avoids slow PyTorch/HF model load)
    if os.environ.get("JOBPILOT_USE_TRANSFORMER", "").strip() == "1":
        try:
            import sentence_transformers  # noqa: F401

            return SemanticMatcher()
        except ImportError:
            pass
    return SemanticMatcher(embed_fn=trigram_embed)


@mcp.tool()
def evaluate_resume(
    resume_path: str,
    jd_text_or_url: str,
    parsed_jd_json: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate a resume (master_resume.yaml or .tex) against a JD (text or URL)."""
    r_path = Path(resume_path)
    raw_text = load_resume(r_path).raw_text if r_path.exists() else ""
    report = evaluate_resume_vs_jd(
        resume_source=r_path,
        jd_source=jd_text_or_url,
        llm=_get_llm(raw_text),
        semantic_matcher=_get_sem(),
        parsed_jd=ParsedJD.model_validate(parsed_jd_json) if parsed_jd_json else None,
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
    parsed_jd_json: dict[str, Any] | None = None,
    summary_override: str | None = None,
) -> dict[str, Any]:
    """Select top 3 diverse projects, 4/4/4 bullets, verified skills, and summary_facts summary."""
    m_path = Path(master_resume_path)
    master = load_master_resume(m_path)
    raw_text = load_resume(m_path).raw_text
    parsed_jd: ParsedJD = (
        ParsedJD.model_validate(parsed_jd_json)
        if parsed_jd_json
        else _parse_jd(load_jd_text(jd_text_or_url), _get_llm(raw_text))
    )
    sel = _select_content(
        master=master,
        parsed_jd=parsed_jd,
        llm=_LLM_OVERRIDE,
        semantic_matcher=_get_sem(),
        rephrase=rephrase,
        summary_override=summary_override,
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
    base_tex_path: str = "sample_resume.tex",
    outputs_root: str = "outputs",
    rephrase: bool = False,
    parsed_jd_json: dict[str, Any] | None = None,
    summary_override: str | None = None,
) -> dict[str, Any]:
    """Select, verify, render 1-page LaTeX/PDF, and save all output artifacts."""
    m_path = Path(master_resume_path)
    master = load_master_resume(m_path)
    raw_text = load_resume(m_path).raw_text
    jd_text = load_jd_text(jd_text_or_url)
    llm = _get_llm(raw_text)
    parsed_jd = (
        ParsedJD.model_validate(parsed_jd_json)
        if parsed_jd_json
        else _parse_jd(jd_text, llm)
    )
    sel = _select_content(
        master=master,
        parsed_jd=parsed_jd,
        llm=_LLM_OVERRIDE,
        semantic_matcher=_get_sem(),
        rephrase=rephrase,
        summary_override=summary_override,
    )
    artifacts = render_and_package(
        master=master,
        master_resume_path=m_path,
        base_tex_path=Path(base_tex_path),
        jd_text=jd_text,
        selection=sel,
        company=company,
        outputs_root=Path(outputs_root),
        llm=llm,
        semantic_matcher=_get_sem(),
        parsed_jd=parsed_jd,
    )
    return artifacts.model_dump(mode="json")


@mcp.tool()
def read_github_projects(
    sources: list[str],
    selected_repos: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Fetch README.md highlights, metrics, and tools from GitHub repo URLs, a profile URL, or local folders."""
    return _fetch_github_readmes(sources=sources, selected_repos=selected_repos)


@mcp.tool()
def ingest_resume(
    sources: list[str] | None = None,
    output_path: str | None = None,
    confirm_write: bool = False,
    github_sources: list[str] | None = None,
    selected_repos: list[str] | None = None,
    user_profile: dict[str, Any] | None = None,
    extra_projects: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Ingest and deduplicate resumes, GitHub READMEs, and XYZ projects into master_resume.yaml."""
    return _ingest_resumes(
        sources=sources,
        output_path=output_path,
        confirm_write=confirm_write,
        github_sources=github_sources,
        selected_repos=selected_repos,
        user_profile=user_profile,
        extra_projects=extra_projects,
    )


@mcp.tool()
def doctor(project_root: str | None = None) -> dict[str, Any]:
    """Preflight check for pdflatex, pypdf, .mcp.json Python env, and master_resume.yaml."""
    return _run_doctor(Path(project_root) if project_root else None)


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

"""Milestone 5: Render tailored resume to LaTeX/PDF, enforce 1 page, and save artifacts."""

import difflib
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from jobpilot.llm.client import LLMClient
from jobpilot.master_resume import MasterResume
from jobpilot.matchers.semantic import SemanticMatcher
from jobpilot.pipeline import evaluate_resume_vs_jd
from jobpilot.selector import SelectionReport
from jobpilot.template_renderer import (
    _short_url_label,
    compile_latex_tex,
    escape_latex,
    render_resume_tex,
)
from jobpilot.verifier import verify_selection


class RenderArtifacts(BaseModel):
    """Paths and metrics produced by Milestone 5 rendering."""

    output_dir: Path
    tex_path: Path
    pdf_path: Path | None = None
    selection_report_path: Path
    before_after_path: Path
    diff_path: Path
    page_count: int | None = None
    dropped_bullets: list[str] = Field(default_factory=list)
    before_score: float = 0.0
    after_score: float = 0.0
    compile_success: bool = False
    compile_log: str = ""


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return cleaned or "unknown"


def selection_to_context(master: MasterResume, selection: SelectionReport) -> dict[str, Any]:
    """Convert a verified SelectionReport + MasterResume into Jinja2 template context."""
    esc = escape_latex
    edu_ctx = [
        {
            "institution": esc(e.institution),
            "dates": esc(e.dates).replace(" - ", r" \textendash{} "),
            "degree": esc(e.degree),
            "cgpa": esc(e.cgpa) if e.cgpa else None,
            "location": esc(e.location),
        }
        for e in master.education
    ]
    proj_ctx = [
        {
            "name": esc(p.name).replace(" -- ", r" \textendash{} "),
            "dates": esc(p.dates).replace(" - ", r" \textendash{} "),
            "github_url": p.links.get("github"),
            "live_demo_url": p.links.get("live_demo"),
            "bullets": [esc(b.text) for b in p.bullets],
        }
        for p in selection.projects
    ]
    skill_groups = [
        {"category": esc(g.category), "items_joined": esc(", ".join(g.skills))}
        for g in selection.skill_groups
        if g.skills
    ]
    links = master.profile.links
    return {
        "name": esc(master.profile.name),
        "title": esc(selection.chosen_title),
        "email": master.profile.email,
        "phone": esc(master.profile.phone),
        "linkedin_url": links.linkedin,
        "linkedin_label": esc(_short_url_label(links.linkedin)) if links.linkedin else None,
        "github_url": links.github,
        "github_label": esc(_short_url_label(links.github)) if links.github else None,
        "portfolio_url": links.portfolio,
        "portfolio_label": esc(_short_url_label(links.portfolio)) if links.portfolio else None,
        "summary": esc(selection.summary),
        "education": edu_ctx,
        "projects": proj_ctx,
        "skill_groups": skill_groups,
    }


def _drop_lowest_scoring_bullet(selection: SelectionReport) -> str | None:
    """Remove the lowest-scoring bullet from a project with >1 bullets; return description."""
    candidates: list[tuple[float, int, int]] = []
    for p_idx, proj in enumerate(selection.projects):
        if len(proj.bullets) <= 1:
            continue
        for b_idx, bullet in enumerate(proj.bullets):
            candidates.append((bullet.score, p_idx, b_idx))

    if not candidates:
        return None
    _, p_idx, b_idx = min(candidates, key=lambda item: item[0])
    removed = selection.projects[p_idx].bullets.pop(b_idx)
    proj_id = selection.projects[p_idx].id
    return f"{proj_id}/{removed.id}: {removed.text}"


def render_and_package(
    master: MasterResume,
    master_resume_path: Path,
    base_tex_path: Path,
    jd_text: str,
    selection: SelectionReport,
    company: str = "company",
    outputs_root: Path = Path("outputs"),
    llm: LLMClient | None = None,
    semantic_matcher: SemanticMatcher | None = None,
    verify: bool = True,
    docker_fallback: bool = False,
) -> RenderArtifacts:
    """Verify, render to LaTeX/PDF, enforce 1-page limit, and write all Milestone 5 artifacts."""
    if verify:
        v_res = verify_selection(selection, master, llm=llm)
        if v_res.export_blocked:
            msgs = "; ".join(f"[{v.location}] {v.message}" for v in v_res.violations)
            raise ValueError(f"Export blocked by verifier: {msgs}")

    folder_name = f"{_slugify(company)}_{_slugify(selection.job_title)}"
    out_dir = outputs_root / folder_name
    out_dir.mkdir(parents=True, exist_ok=True)

    working = selection.model_copy(deep=True)
    dropped_bullets: list[str] = []

    tex_source = render_resume_tex(selection_to_context(master, working))
    compile_res = compile_latex_tex(
        tex_source, out_dir, stem="resume", docker_fallback=docker_fallback
    )

    if master.selection_config.one_page_required and compile_res.success:
        while (compile_res.page_count or 1) > 1:
            dropped = _drop_lowest_scoring_bullet(working)
            if dropped is None:
                break
            dropped_bullets.append(dropped)
            tex_source = render_resume_tex(selection_to_context(master, working))
            compile_res = compile_latex_tex(
                tex_source, out_dir, stem="resume", docker_fallback=docker_fallback
            )
            if not compile_res.success:
                break

    tex_path = out_dir / "resume.tex"
    tex_path.write_text(tex_source, encoding="utf-8")

    # Save selection report
    sel_report_path = out_dir / "selection_report.md"
    sel_md = working.markdown_summary
    if dropped_bullets:
        sel_md += "\n\n## Dropped Bullets (One-Page Enforcement)\n" + "\n".join(
            f"- {d}" for d in dropped_bullets
        )
    sel_report_path.write_text(sel_md, encoding="utf-8")

    # Save unified diff against base Ravindran_resume.tex
    diff_path = out_dir / "diff.txt"
    base_lines = base_tex_path.read_text(encoding="utf-8").splitlines()
    new_lines = tex_source.splitlines()
    diff_text = "\n".join(
        difflib.unified_diff(
            base_lines,
            new_lines,
            fromfile=base_tex_path.name,
            tofile="resume.tex",
            lineterm="",
        )
    )
    diff_path.write_text(diff_text, encoding="utf-8")

    # Re-run evaluator before (master_resume.yaml) vs after (tailored resume.tex)
    before_eval = evaluate_resume_vs_jd(
        resume_source=master_resume_path,
        jd_source=jd_text,
        llm=llm,
        semantic_matcher=semantic_matcher,
    )
    after_eval = evaluate_resume_vs_jd(
        resume_source=tex_path,
        jd_source=jd_text,
        llm=llm,
        semantic_matcher=semantic_matcher,
    )

    ba_lines = [
        f"# Before vs After Evaluation: {selection.job_title} ({company})",
        "",
        "| Metric | Before (Master) | After (Tailored) | Delta |",
        "| --- | ---: | ---: | ---: |",
        (
            f"| **Overall Score** | {before_eval.overall_score:.1f} | "
            f"{after_eval.overall_score:.1f} | "
            f"{after_eval.overall_score - before_eval.overall_score:+.1f} |"
        ),
        f"| **Verdict** | `{before_eval.verdict.value}` | `{after_eval.verdict.value}` | — |",
        (
            f"| **Must-Haves (45)** | {before_eval.area_scores.must_haves:.1f} | "
            f"{after_eval.area_scores.must_haves:.1f} | "
            f"{after_eval.area_scores.must_haves - before_eval.area_scores.must_haves:+.1f} |"
        ),
        (
            f"| **Nice-to-Haves (15)** | {before_eval.area_scores.nice_to_haves:.1f} | "
            f"{after_eval.area_scores.nice_to_haves:.1f} | "
            f"{after_eval.area_scores.nice_to_haves - before_eval.area_scores.nice_to_haves:+.1f} |"
        ),
        (
            f"| **Project Relevance (25)** | {before_eval.area_scores.project_relevance:.1f} | "
            f"{after_eval.area_scores.project_relevance:.1f} | "
            f"{after_eval.area_scores.project_relevance - before_eval.area_scores.project_relevance:+.1f} |"
        ),
        (
            f"| **Level Fit (15)** | {before_eval.area_scores.level_fit:.1f} | "
            f"{after_eval.area_scores.level_fit:.1f} | "
            f"{after_eval.area_scores.level_fit - before_eval.area_scores.level_fit:+.1f} |"
        ),
        "",
        f"**PDF Pages:** {compile_res.page_count} | **Compile Success:** {compile_res.success}",
    ]
    if dropped_bullets:
        ba_lines.extend(["", "**Dropped Bullets for 1-Page Fit:**", *[f"- {d}" for d in dropped_bullets]])

    before_after_path = out_dir / "evaluation_before_after.md"
    before_after_path.write_text("\n".join(ba_lines), encoding="utf-8")

    return RenderArtifacts(
        output_dir=out_dir,
        tex_path=tex_path,
        pdf_path=compile_res.pdf_path,
        selection_report_path=sel_report_path,
        before_after_path=before_after_path,
        diff_path=diff_path,
        page_count=compile_res.page_count,
        dropped_bullets=dropped_bullets,
        before_score=before_eval.overall_score,
        after_score=after_eval.overall_score,
        compile_success=compile_res.success,
        compile_log=compile_res.log,
    )

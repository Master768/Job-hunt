"""Tests for Milestone 2: master_resume.yaml validation and Jinja2 LaTeX template rendering."""

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from jobpilot.agents.packager.template_renderer import (
    compile_latex_tex,
    estimate_page_overflow,
    master_resume_to_context,
    render_resume_tex,
)
from jobpilot.core.master_resume import MasterResume, load_master_resume

ROOT = Path(__file__).resolve().parents[1]
MASTER_PATH = ROOT / "master_resume.yaml"
ORIG_TEX_PATH = ROOT / "Ravindran_resume.tex"


def test_load_master_resume_validates_successfully() -> None:
    master = load_master_resume(MASTER_PATH)
    assert master.profile.name == "Ravindran A"
    assert len(master.projects) == 3
    assert len(master.summary_facts) == 6
    assert master.selection_config.top_projects == 3
    assert master.selection_config.bullets_per_project.first == 4
    assert master.selection_config.bullets_per_project.others == 3


def test_unknown_project_id_in_skill_evidence_fails_loudly() -> None:
    raw = yaml.safe_load(MASTER_PATH.read_text(encoding="utf-8"))
    raw["skills"].append(
        {
            "name": "FakeSkill",
            "category": "Programming",
            "tags": [],
            "evidence": ["nonexistent_project_id"],
            "needs_evidence": False,
        }
    )
    with pytest.raises(ValidationError, match="Unknown project id"):
        MasterResume.model_validate(raw)


def test_bullet_with_no_text_fails_loudly() -> None:
    raw = yaml.safe_load(MASTER_PATH.read_text(encoding="utf-8"))
    raw["projects"][0]["bullets"][0]["text"] = "   "
    with pytest.raises(ValidationError, match="Bullet text must not be empty"):
        MasterResume.model_validate(raw)


def test_duplicate_project_id_fails_loudly() -> None:
    raw = yaml.safe_load(MASTER_PATH.read_text(encoding="utf-8"))
    dup = dict(raw["projects"][0])
    dup["bullets"] = []
    raw["projects"].append(dup)
    with pytest.raises(ValidationError, match="Duplicate project id"):
        MasterResume.model_validate(raw)


def test_duplicate_bullet_id_fails_loudly() -> None:
    raw = yaml.safe_load(MASTER_PATH.read_text(encoding="utf-8"))
    raw["projects"][1]["bullets"][0]["id"] = raw["projects"][0]["bullets"][0]["id"]
    with pytest.raises(ValidationError, match="Duplicate bullet id"):
        MasterResume.model_validate(raw)


def test_missing_required_section_education_fails_loudly() -> None:
    raw = yaml.safe_load(MASTER_PATH.read_text(encoding="utf-8"))
    del raw["education"]
    with pytest.raises(ValidationError, match="education"):
        MasterResume.model_validate(raw)


def test_render_resume_tex_preserves_layout_and_excludes_unproven_skills() -> None:
    orig_tex_before = ORIG_TEX_PATH.read_text(encoding="utf-8")
    orig_yaml_before = MASTER_PATH.read_text(encoding="utf-8")

    master = load_master_resume(MASTER_PATH)
    ctx = master_resume_to_context(master)
    rendered = render_resume_tex(ctx)

    assert r"\documentclass[10pt]{article}" in rendered
    assert r"\VAR{" not in rendered
    assert r"\BLOCK{" not in rendered
    assert "Ravindran A" in rendered
    assert "Personal Memory Hybrid RAG System" in rendered
    assert "Retrieval-Augmented Generation (RAG)" in rendered
    # Skills with needs_evidence: true must NOT appear in rendered skills
    assert "LangChain" not in rendered
    assert "Prompt Engineering" not in rendered

    # Originals are never modified
    assert ORIG_TEX_PATH.read_text(encoding="utf-8") == orig_tex_before
    assert MASTER_PATH.read_text(encoding="utf-8") == orig_yaml_before


def test_special_characters_and_intentional_math_escaping(tmp_path: Path) -> None:
    raw = yaml.safe_load(MASTER_PATH.read_text(encoding="utf-8"))
    raw["projects"][0]["bullets"][0]["text"] = (
        r"R&D saved 95% and $5+$10 on data_pipeline in C# with {curly}, ~, ^, and \ backslash; "
        r"kept $R^2$ and $\pm$0.25."
    )
    copy_yaml = tmp_path / "master_copy.yaml"
    copy_yaml.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")

    master = load_master_resume(copy_yaml)
    rendered = render_resume_tex(master_resume_to_context(master))

    assert r"R\&D" in rendered
    assert r"95\%" in rendered
    assert r"\$5+\$10" in rendered
    assert r"data\_pipeline" in rendered
    assert r"C\#" in rendered
    assert r"\{curly\}" in rendered
    assert r"\textasciitilde{}" in rendered
    assert r"\textasciicircum{}" in rendered
    assert r"\textbackslash{}" in rendered
    assert "$R^2$" in rendered
    assert r"$\pm$" in rendered


def test_missing_project_links_renders_clean_heading(tmp_path: Path) -> None:
    raw = yaml.safe_load(MASTER_PATH.read_text(encoding="utf-8"))
    raw["projects"][0]["links"] = {}
    copy_yaml = tmp_path / "no_links.yaml"
    copy_yaml.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")

    master = load_master_resume(copy_yaml)
    rendered = render_resume_tex(master_resume_to_context(master))

    assert r"\projectheading{Personal Memory Hybrid RAG System}{Jun 2026 \textendash{} Present}" in rendered
    assert r"\href{None}" not in rendered


def test_long_400_char_bullet_reports_overflow_or_wraps(tmp_path: Path) -> None:
    raw = yaml.safe_load(MASTER_PATH.read_text(encoding="utf-8"))
    raw["projects"][0]["bullets"][0]["text"] = "Designed and benchmarked " + ("scalable retrieval pipelines " * 14)
    assert len(raw["projects"][0]["bullets"][0]["text"]) >= 400
    copy_yaml = tmp_path / "long_bullet.yaml"
    copy_yaml.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")

    master = load_master_resume(copy_yaml)
    rendered = render_resume_tex(master_resume_to_context(master))
    overflow, est_lines = estimate_page_overflow(rendered)
    assert est_lines > 0
    assert isinstance(overflow, bool)


def test_broken_template_missing_brace_returns_log(tmp_path: Path) -> None:
    master = load_master_resume(MASTER_PATH)
    rendered = render_resume_tex(master_resume_to_context(master))
    broken_tex = rendered.replace(r"\sectionheading{Skills}", r"\sectionheading{Skills", 1)

    res = compile_latex_tex(broken_tex, output_dir=tmp_path)
    assert res.success is False
    assert "brace" in res.log.lower() or "!" in res.log


def test_subset_render_two_projects_three_bullets() -> None:
    master = load_master_resume(MASTER_PATH)
    kept_ids = {p.id for p in master.projects[:2]}
    subset = master.model_copy(
        update={
            "projects": [
                p.model_copy(update={"bullets": p.bullets[:3]})
                for p in master.projects[:2]
            ],
            "skills": [
                s.model_copy(update={"evidence": [e for e in s.evidence if e in kept_ids]})
                for s in master.skills
                if s.category in {"Programming", "LLM & RAG"}
            ],
        }
    )
    rendered = render_resume_tex(master_resume_to_context(subset))
    overflow, est_lines = estimate_page_overflow(rendered)

    assert "Personal Memory Hybrid RAG System" in rendered
    assert "ARIA: Autonomous Research Intelligence for Analytics" in rendered
    assert "Pulse.ai" not in rendered
    assert "Machine Learning" not in rendered
    assert r"\VAR{" not in rendered
    assert r"\BLOCK{" not in rendered
    assert "\n\n\n" not in rendered
    assert overflow is False
    assert est_lines > 0


def test_inconsistent_skill_flags_fail_loudly() -> None:
    raw = yaml.safe_load(MASTER_PATH.read_text(encoding="utf-8"))
    raw["skills"][0]["needs_evidence"] = True  # has evidence AND needs_evidence=True
    with pytest.raises(ValidationError, match="Inconsistent skill evidence flags"):
        MasterResume.model_validate(raw)

    raw2 = yaml.safe_load(MASTER_PATH.read_text(encoding="utf-8"))
    raw2["skills"].append(
        {"name": "GhostSkill", "category": "Programming", "evidence": [], "needs_evidence": False}
    )
    with pytest.raises(ValidationError, match="Inconsistent skill evidence flags"):
        MasterResume.model_validate(raw2)


def test_plain_unicode_math_and_currency_escaping(tmp_path: Path) -> None:
    raw = yaml.safe_load(MASTER_PATH.read_text(encoding="utf-8"))
    raw["projects"][0]["bullets"][0]["text"] = "Saved $5+$10; achieved 0.97 R² and ±0.25 error."
    p = tmp_path / "unicode_math.yaml"
    p.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")

    master = load_master_resume(p)
    rendered = render_resume_tex(master_resume_to_context(master))
    assert r"\$5+\$10" in rendered
    assert "$R^2$" in rendered
    assert r"$\pm$" in rendered

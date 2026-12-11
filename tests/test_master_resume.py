"""Tests for Milestone 2: master_resume.yaml validation and Jinja2 LaTeX template rendering."""

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from jobpilot.master_resume import MasterResume, load_master_resume
from jobpilot.template_renderer import master_resume_to_context, render_resume_tex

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

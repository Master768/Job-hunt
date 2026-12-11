"""Tests for Milestone 5: Renderer, 1-page enforcement, and artifact packaging."""

from pathlib import Path

import pytest

from eval_harness.run_eval import OfflineHeuristicLLM, _offline_embed
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.jd_analyst.parser import parse_jd
from jobpilot.agents.packager.renderer import render_and_package
from jobpilot.agents.strategist.selector import select_content
from jobpilot.core.loaders import load_resume
from jobpilot.core.master_resume import load_master_resume

ROOT = Path(__file__).resolve().parents[1]
MASTER_PATH = ROOT / "master_resume.yaml"
BASE_TEX_PATH = ROOT / "Ravindran_resume.tex"
JD_PATH = ROOT / "data" / "jds" / "jd_01.txt"


def test_render_and_package_creates_all_artifacts_on_one_page(tmp_path: Path) -> None:
    master = load_master_resume(MASTER_PATH)
    jd_text = JD_PATH.read_text(encoding="utf-8")
    r_doc = load_resume(MASTER_PATH)
    llm = OfflineHeuristicLLM(r_doc.raw_text)
    sem = SemanticMatcher(embed_fn=_offline_embed)

    parsed_jd = parse_jd(jd_text, llm)
    selection = select_content(master, parsed_jd, semantic_matcher=sem)

    artifacts = render_and_package(
        master=master,
        master_resume_path=MASTER_PATH,
        base_tex_path=BASE_TEX_PATH,
        jd_text=jd_text,
        selection=selection,
        company="TensorOps",
        outputs_root=tmp_path,
        llm=llm,
        semantic_matcher=sem,
    )

    assert artifacts.compile_success is True
    assert artifacts.page_count == 1
    assert artifacts.tex_path.exists()
    assert artifacts.pdf_path is not None and artifacts.pdf_path.exists()
    assert artifacts.selection_report_path.exists()
    assert artifacts.before_after_path.exists()
    assert artifacts.diff_path.exists()
    assert artifacts.before_score > 0
    assert artifacts.after_score > 0


def test_one_page_enforcement_drops_lowest_bullet_on_overflow(tmp_path: Path) -> None:
    master = load_master_resume(MASTER_PATH)
    jd_text = JD_PATH.read_text(encoding="utf-8")
    r_doc = load_resume(MASTER_PATH)
    llm = OfflineHeuristicLLM(r_doc.raw_text)
    sem = SemanticMatcher(embed_fn=_offline_embed)

    parsed_jd = parse_jd(jd_text, llm)
    selection = select_content(master, parsed_jd, semantic_matcher=sem)
    # Pad bullets so compiled PDF exceeds 1 page
    for p in selection.projects:
        for b in p.bullets:
            b.text = b.text + (
                " Additional benchmarked engineering details across distributed workloads and pipelines."
                * 3
            )

    artifacts = render_and_package(
        master=master,
        master_resume_path=MASTER_PATH,
        base_tex_path=BASE_TEX_PATH,
        jd_text=jd_text,
        selection=selection,
        company="TensorOps",
        outputs_root=tmp_path,
        llm=llm,
        semantic_matcher=sem,
        verify=False,  # testing layout overflow drop directly
    )

    assert artifacts.compile_success is True
    assert artifacts.page_count == 1
    assert len(artifacts.dropped_bullets) >= 1


def test_adaptive_fit_accounts_for_all_bullets_and_skills_dropped_section(tmp_path: Path) -> None:
    master = load_master_resume(MASTER_PATH)
    jd_text = JD_PATH.read_text(encoding="utf-8")
    r_doc = load_resume(MASTER_PATH)
    llm = OfflineHeuristicLLM(r_doc.raw_text)
    sem = SemanticMatcher(embed_fn=_offline_embed)

    parsed_jd = parse_jd(jd_text, llm)
    unfitted = select_content(master, parsed_jd, semantic_matcher=sem, adaptive_fit=True)
    unfitted_bullet_count = sum(len(p.bullets) for p in unfitted.projects)

    artifacts = render_and_package(
        master=master,
        master_resume_path=MASTER_PATH,
        base_tex_path=BASE_TEX_PATH,
        jd_text=jd_text,
        selection=unfitted,
        company="TensorOps",
        outputs_root=tmp_path,
        llm=llm,
        semantic_matcher=sem,
    )

    assert artifacts.compile_success is True
    assert artifacts.page_count == 1
    assert artifacts.final_bullet_count >= unfitted_bullet_count - len(artifacts.dropped_bullets)
    sel_md = artifacts.selection_report_path.read_text(encoding="utf-8")
    assert "## Skills Dropped" in sel_md
    assert "needs_evidence" in sel_md


def test_unverified_selection_blocks_render_and_export(tmp_path: Path) -> None:
    master = load_master_resume(MASTER_PATH)
    jd_text = JD_PATH.read_text(encoding="utf-8")
    r_doc = load_resume(MASTER_PATH)
    llm = OfflineHeuristicLLM(r_doc.raw_text)
    sem = SemanticMatcher(embed_fn=_offline_embed)

    parsed_jd = parse_jd(jd_text, llm)
    selection = select_content(master, parsed_jd, semantic_matcher=sem)
    selection.projects[0].bullets[0].text += " Deployed on Kubernetes."

    with pytest.raises(ValueError, match="Export blocked by verifier"):
        render_and_package(
            master=master,
            master_resume_path=MASTER_PATH,
            base_tex_path=BASE_TEX_PATH,
            jd_text=jd_text,
            selection=selection,
            company="TensorOps",
            outputs_root=tmp_path,
            llm=llm,
            semantic_matcher=sem,
            verify=True,
        )

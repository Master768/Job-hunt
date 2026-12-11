"""Milestone 8: Streamlit UI for JobPilot evaluation, tailoring, PDF download, and tracker."""

from pathlib import Path

import streamlit as st

from jobpilot.agents.evidence_judge.pipeline import evaluate_resume_vs_jd
from jobpilot.agents.jd_analyst.parser import parse_jd
from jobpilot.agents.packager.renderer import render_and_package
from jobpilot.agents.packager.tracker import (
    ApplicationRecord,
    ApplicationStatus,
    ExcelApplicationTracker,
)
from jobpilot.agents.strategist.selector import select_content
from jobpilot.core.loaders import load_jd_text
from jobpilot.core.master_resume import load_master_resume

st.set_page_config(page_title="JobPilot", layout="wide")
st.title("JobPilot — Resume Evaluator, Tailor & Tracker")

master_path = Path(st.sidebar.text_input("Master Resume YAML", value="master_resume.yaml"))
base_tex_path = Path(st.sidebar.text_input("Base LaTeX Resume", value="Ravindran_resume.tex"))
tracker_path = Path(st.sidebar.text_input("Tracker Excel", value="outputs/applications.xlsx"))

tab_eval, tab_tracker = st.tabs(["Evaluate & Tailor", "Application Tracker"])

with tab_eval:
    col1, col2 = st.columns(2)
    with col1:
        company = st.text_input("Company", value="Company")
        jd_link = st.text_input("JD Link (for tracker)", value="")
    with col2:
        rephrase = st.checkbox("Enable optional bullet rephrasing (fact-checked)", value=False)

    jd_input = st.text_area("Paste Job Description or URL", height=220)

    if st.button("1. Evaluate Resume vs JD", type="primary") and jd_input.strip():
        report = evaluate_resume_vs_jd(resume_source=master_path, jd_source=jd_input)
        st.session_state["eval_report"] = report
        st.session_state["jd_text"] = load_jd_text(jd_input)

    if "eval_report" in st.session_state:
        rep = st.session_state["eval_report"]
        st.metric("Overall Score", f"{rep.overall_score:.1f} / 100.0", delta=rep.verdict.value)
        st.markdown(rep.markdown_summary)

        if st.button("2. Select & Tailor Content"):
            master = load_master_resume(master_path)
            from jobpilot.core.llm.client import LiteLLMClient

            llm = LiteLLMClient()
            parsed = parse_jd(st.session_state["jd_text"], llm)
            sel = select_content(master=master, parsed_jd=parsed, llm=llm, rephrase=rephrase)
            st.session_state["selection"] = sel

    if "selection" in st.session_state:
        sel = st.session_state["selection"]
        st.subheader("Approve or Edit Tailored Summary")
        sel.summary = st.text_area("Summary", value=sel.summary, height=110)

        for p_idx, proj in enumerate(sel.projects):
            with st.expander(f"{proj.name} ({proj.dates}) — score {proj.score:.3f}", expanded=(p_idx == 0)):
                for b_idx, b in enumerate(proj.bullets):
                    proj.bullets[b_idx].text = st.text_input(
                        f"Bullet {b.id}", value=b.text, key=f"{proj.id}_{b.id}"
                    )

        if st.button("3. Verify & Render 1-Page PDF"):
            master = load_master_resume(master_path)
            artifacts = render_and_package(
                master=master,
                master_resume_path=master_path,
                base_tex_path=base_tex_path,
                jd_text=st.session_state["jd_text"],
                selection=sel,
                company=company,
            )
            st.session_state["artifacts"] = artifacts

    if "artifacts" in st.session_state:
        art = st.session_state["artifacts"]
        st.success(f"Rendered PDF ({art.page_count} page(s)) | Before: {art.before_score:.1f} -> After: {art.after_score:.1f}")
        if art.pdf_path and art.pdf_path.exists():
            st.download_button(
                "Download Tailored PDF",
                data=art.pdf_path.read_bytes(),
                file_name=art.pdf_path.name,
                mime="application/pdf",
            )
        st.text_area("Unified Diff vs Base Resume", value=art.diff_path.read_text(encoding="utf-8"), height=180)

        if st.button("Log as Applied (Manual Submission Confirmed)"):
            rep = st.session_state["eval_report"]
            tracker = ExcelApplicationTracker(tracker_path)
            tracker.upsert(
                ApplicationRecord(
                    company=company,
                    role=rep.job_title,
                    jd_link=jd_link or f"local://{company}/{rep.job_title}",
                    match_score=rep.overall_score,
                    verdict=rep.verdict.value,
                    resume_file=str(art.pdf_path or art.tex_path),
                    status=ApplicationStatus.APPLIED,
                )
            )
            st.success("Logged to tracker!")

with tab_tracker:
    tracker = ExcelApplicationTracker(tracker_path)
    records = tracker.list_records()
    if records:
        st.dataframe([r.model_dump() for r in records], use_container_width=True)
    else:
        st.info("No applications logged yet.")

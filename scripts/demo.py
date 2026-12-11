"""End-to-end JobPilot demo script (offline stub or --live LLM)."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval_harness.run_eval import OfflineHeuristicLLM, _offline_embed
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.evidence_judge.pipeline import evaluate_resume_vs_jd
from jobpilot.agents.jd_analyst.parser import parse_jd
from jobpilot.agents.packager.renderer import render_and_package
from jobpilot.agents.strategist.selector import select_content
from jobpilot.core.loaders import load_resume
from jobpilot.core.master_resume import load_master_resume


def main() -> int:
    parser = argparse.ArgumentParser(description="Run JobPilot end-to-end demo.")
    parser.add_argument("--resume", type=Path, default=Path("master_resume.yaml"))
    parser.add_argument("--jd", type=Path, default=Path("data/jds/jd_01.txt"))
    parser.add_argument("--company", default="TensorOps")
    parser.add_argument("--live", action="store_true", help="Use configured LiteLLM model instead of offline stub.")
    args = parser.parse_args()

    jd_text = args.jd.read_text(encoding="utf-8")
    master = load_master_resume(args.resume)

    llm = None
    sem = None
    if not args.live:
        r_doc = load_resume(args.resume)
        llm = OfflineHeuristicLLM(r_doc.raw_text)
        sem = SemanticMatcher(embed_fn=_offline_embed)

    print("1. Evaluating resume vs JD...")
    eval_report = evaluate_resume_vs_jd(args.resume, jd_text, llm=llm, semantic_matcher=sem)
    print(f"   Score: {eval_report.overall_score:.1f}/100 | Verdict: {eval_report.verdict.value}")

    print("2. Selecting & verifying grounded content (adaptive fit-to-page)...")
    parsed_jd = parse_jd(jd_text, llm)  # type: ignore[arg-type]
    selection = select_content(master, parsed_jd, semantic_matcher=sem, adaptive_fit=True)

    print("3. Rendering 1-page LaTeX/PDF & packaging artifacts...")
    artifacts = render_and_package(
        master=master,
        master_resume_path=args.resume,
        base_tex_path=Path("Ravindran_resume.tex"),
        jd_text=jd_text,
        selection=selection,
        company=args.company,
        llm=llm,
        semantic_matcher=sem,
    )
    print(f"   Output dir: {artifacts.output_dir}")
    print(f"   PDF:        {artifacts.pdf_path} ({artifacts.page_count} page, success={artifacts.compile_success})")
    print(f"   Bullets:    {artifacts.final_bullet_count} kept | Dropped bullets: {len(artifacts.dropped_bullets)} | Dropped skills (page fit): {len(artifacts.dropped_skills)}")
    print(f"   Summary:    {selection.summary}")
    print("\n" + artifacts.before_after_path.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

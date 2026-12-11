"""CLI entrypoint: python -m jobpilot.evaluate --resume ... --jd ... [--models m1 m2 ...]"""

import argparse
from pathlib import Path

from jobpilot.agents.evidence_judge.pipeline import evaluate_resume_vs_jd
from jobpilot.agents.jd_analyst.parser import parse_jd
from jobpilot.core.llm.client import LiteLLMClient
from jobpilot.core.loaders import load_jd_text


def run_model_comparison(resume: str, jd: str, models: list[str]) -> int:
    """Run the same JD through multiple models and print must-have counts, scores, verdicts, and spread."""
    jd_text = load_jd_text(jd)
    rows: list[tuple[str, int, float, str]] = []

    print(f"{'Model':<42} | {'Must-Haves':>10} | {'Score':>7} | {'Verdict'}")
    print("-" * 82)
    for model_name in models:
        llm = LiteLLMClient(model=model_name)
        parsed = parse_jd(jd_text, llm)
        report = evaluate_resume_vs_jd(resume_source=resume, jd_source=jd_text, llm=llm)
        rows.append((model_name, len(parsed.must_have_skills), report.overall_score, report.verdict.value))
        print(
            f"{model_name:<42} | {len(parsed.must_have_skills):>10} | "
            f"{report.overall_score:>7.1f} | {report.verdict.value}"
        )

    if rows:
        scores = [r[2] for r in rows]
        spread = round(max(scores) - min(scores), 2)
        print(f"\nScore spread across {len(rows)} models: {spread:.1f} (min={min(scores):.1f}, max={max(scores):.1f})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m jobpilot.evaluate",
        description="Evaluate a resume against a job description.",
    )
    parser.add_argument(
        "--resume",
        required=True,
        help="Path to master_resume.yaml, a .tex resume, or a text file.",
    )
    parser.add_argument(
        "--jd",
        required=True,
        help="Job description text, file path, or URL.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Optional LiteLLM model identifier (overrides JOBPILOT_LLM_MODEL).",
    )
    parser.add_argument(
        "--models",
        nargs="+",
        default=None,
        help="Optional list of models to compare on the same JD.",
    )
    parser.add_argument(
        "--format",
        choices=["markdown", "json"],
        default="markdown",
        help="Output format printed to stdout.",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Optional path to save JSON report.")
    parser.add_argument("--md-out", type=Path, default=None, help="Optional path to save Markdown report.")

    args = parser.parse_args(argv)
    if args.models:
        return run_model_comparison(args.resume, args.jd, args.models)

    llm = LiteLLMClient(model=args.model) if args.model else LiteLLMClient()
    report = evaluate_resume_vs_jd(resume_source=args.resume, jd_source=args.jd, llm=llm)

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(report.markdown_summary, encoding="utf-8")

    if args.format == "json":
        print(report.model_dump_json(indent=2))
    else:
        print(report.markdown_summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

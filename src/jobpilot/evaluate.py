"""CLI entrypoint: python -m jobpilot.evaluate --resume ... --jd ..."""

import argparse
from pathlib import Path

from jobpilot.llm.client import LiteLLMClient
from jobpilot.pipeline import evaluate_resume_vs_jd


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
        "--format",
        choices=["markdown", "json"],
        default="markdown",
        help="Output format printed to stdout.",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Optional path to save JSON report.")
    parser.add_argument("--md-out", type=Path, default=None, help="Optional path to save Markdown report.")

    args = parser.parse_args(argv)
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

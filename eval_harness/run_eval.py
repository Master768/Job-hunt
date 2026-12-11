"""Evaluation harness: runs evaluator on 20 hand-labeled JDs and reports correlation + confusion table."""

import argparse
import csv
import re
from pathlib import Path
from typing import TypeVar

import numpy as np
from pydantic import BaseModel
from scipy.stats import pearsonr, spearmanr

from jobpilot.agents.evidence_judge.matchers.keyword import KeywordMatcher
from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.agents.evidence_judge.pipeline import evaluate_resume_vs_jd
from jobpilot.core.loaders import load_resume
from jobpilot.core.schemas import (
    LLMEvidenceOutput,
    ParsedJD,
    SeniorityLevel,
    Verdict,
)

T = TypeVar("T", bound=BaseModel)

LABEL_TO_NUM = {"weak": 1, "medium": 2, "strong": 3}
VERDICT_TO_LABEL = {
    Verdict.APPLY: "strong",
    Verdict.TAILOR_FIRST: "medium",
    Verdict.SKIP: "weak",
}


class OfflineHeuristicLLM:
    """Deterministic offline LLM stub for running the eval harness without API keys."""

    def __init__(self, resume_text: str) -> None:
        self.resume_text = resume_text
        self.kw = KeywordMatcher()

    def complete_structured(
        self, system_prompt: str, user_prompt: str, response_model: type[T]
    ) -> T:
        if response_model is ParsedJD:
            return self._parse_jd(user_prompt)  # type: ignore[return-value]
        if response_model is LLMEvidenceOutput:
            return self._judge(user_prompt)  # type: ignore[return-value]
        if response_model.__name__ == "_LLMDriftOutput":
            return response_model.model_validate({"has_drift": False, "reason": ""})
        if response_model.__name__ == "_LLMSummaryOutput":
            return response_model.model_validate({"summary": ""})
        if response_model.__name__ == "_LLMDraftOutput":
            return response_model.model_validate({"subject": "", "body": ""})
        raise ValueError(f"Unsupported schema: {response_model}")

    def _parse_jd(self, prompt: str) -> ParsedJD:
        text = prompt.split("Job Description:\n\n", 1)[-1]
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        title = lines[0].replace("Title:", "").strip() if lines else "Unknown Role"
        must, nice, resp = [], [], []
        seniority = SeniorityLevel.UNKNOWN
        for ln in lines:
            low = ln.lower()
            if low.startswith("must-have:"):
                must = [s.strip() for s in ln.split(":", 1)[1].split(",") if s.strip()]
            elif low.startswith("nice-to-have:"):
                nice = [s.strip() for s in ln.split(":", 1)[1].split(",") if s.strip()]
            elif low.startswith("responsibilities:"):
                resp = [s.strip() for s in ln.split(":", 1)[1].split(";") if s.strip()]
            elif low.startswith("seniority:"):
                val = ln.split(":", 1)[1].strip().lower()
                seniority = SeniorityLevel(val) if val in SeniorityLevel._value2member_map_ else SeniorityLevel.UNKNOWN
        return ParsedJD(
            title=title,
            must_have_skills=must,
            nice_to_have_skills=nice,
            responsibilities=resp,
            seniority=seniority,
        )

    def _judge(self, prompt: str) -> LLMEvidenceOutput:
        m = re.search(r"Requirement \([^)]+\): (.+)", prompt)
        req = m.group(1).strip() if m else ""
        # Prefer quoting a full bullet line containing the matched term
        lines = [ln.lstrip("- ").strip() for ln in self.resume_text.splitlines() if ln.strip()]
        for term in [req, *self.kw.normalizer.aliases_for(req)]:
            if not term.strip():
                continue
            for line in lines:
                if term.lower() in line.lower() and len(line.split()) >= 4:
                    return LLMEvidenceOutput(
                        status="supported",
                        supported=True,
                        evidence_quote=line,
                        reasoning="Matched full bullet in resume.",
                    )
            idx = self.resume_text.lower().find(term.lower())
            if idx != -1:
                exact = self.resume_text[idx : idx + len(term)]
                return LLMEvidenceOutput(
                    status="supported",
                    supported=True,
                    evidence_quote=exact,
                    reasoning="Matched term in resume.",
                )
        return LLMEvidenceOutput(
            status="unsupported",
            supported=False,
            evidence_quote="",
            reasoning="Not found.",
        )


def _offline_embed(texts: list[str]) -> np.ndarray:
    """Deterministic character-trigram hash embedding for offline harness runs."""
    dim = 128
    vecs = np.zeros((len(texts), dim), dtype=float)
    for i, text in enumerate(texts):
        clean = re.sub(r"\s+", " ", text.lower()).strip()
        for j in range(max(1, len(clean) - 2)):
            gram = clean[j : j + 3]
            vecs[i, hash(gram) % dim] += 1.0
    return vecs


def run_eval(
    resume_path: Path,
    labels_csv: Path,
    jds_dir: Path,
    offline: bool = False,
) -> int:
    resume_doc = load_resume(resume_path)
    llm = OfflineHeuristicLLM(resume_doc.raw_text) if offline else None
    sem_matcher = SemanticMatcher(embed_fn=_offline_embed) if offline else SemanticMatcher()

    rows: list[tuple[str, str, float, str]] = []
    with labels_csv.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            jd_id = row["jd_id"].strip()
            hand_label = row["label"].strip().lower()
            jd_file = jds_dir / f"{jd_id}.txt"
            report = evaluate_resume_vs_jd(
                resume_source=resume_path,
                jd_source=str(jd_file),
                llm=llm,
                semantic_matcher=sem_matcher,
            )
            pred_label = VERDICT_TO_LABEL[report.verdict]
            rows.append((jd_id, hand_label, report.overall_score, pred_label))

    scores = [r[2] for r in rows]
    nums = [LABEL_TO_NUM[r[1]] for r in rows]
    sp_corr, _ = spearmanr(scores, nums)
    pe_corr, _ = pearsonr(scores, nums)

    print(f"Evaluated {len(rows)} JDs ({'offline' if offline else 'live'} mode)")
    print(f"Spearman correlation (score vs label): {sp_corr:.4f}")
    print(f"Pearson correlation  (score vs label): {pe_corr:.4f}\n")

    labels = ["strong", "medium", "weak"]
    matrix: dict[str, dict[str, int]] = {a: {p: 0 for p in labels} for a in labels}
    for _, actual, _, pred in rows:
        matrix[actual][pred] += 1

    print("Confusion Table (rows = hand label, cols = predicted verdict):")
    print(f"{'':>10} | {'apply':>10} | {'tailor 1st':>10} | {'skip':>10}")
    print("-" * 49)
    for actual in labels:
        print(
            f"{actual:>10} | {matrix[actual]['strong']:>10} | "
            f"{matrix[actual]['medium']:>10} | {matrix[actual]['weak']:>10}"
        )

    by_label: dict[str, list[float]] = {lbl: [] for lbl in labels}
    for _, actual, score, _ in rows:
        by_label[actual].append(score)
    if all(by_label[lbl] for lbl in labels):
        weak_max = max(by_label["weak"])
        med_min, med_max = min(by_label["medium"]), max(by_label["medium"])
        strong_min = min(by_label["strong"])
        sug_tailor = round((weak_max + med_min) / 2.0, 1)
        sug_apply = round((med_max + strong_min) / 2.0, 1)
        print("\nSuggested thresholds (data-driven midpoints, not auto-applied):")
        print(f"  verdict_tailor_first: {sug_tailor} (weak max={weak_max:.1f}, medium min={med_min:.1f})")
        print(f"  verdict_apply:        {sug_apply} (medium max={med_max:.1f}, strong min={strong_min:.1f})")
    return 0


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    base = Path(__file__).resolve().parent
    default_labels = root / "data" / "labels.csv"
    default_jds = root / "data" / "jds"
    parser = argparse.ArgumentParser(description="Run JobPilot JD evaluation harness.")
    parser.add_argument("--resume", type=Path, default=base / "sample_resume.yaml")
    parser.add_argument(
        "--labels",
        type=Path,
        default=default_labels if default_labels.exists() else base / "labels.csv",
    )
    parser.add_argument(
        "--jds-dir",
        type=Path,
        default=default_jds if default_jds.exists() else base / "jds",
    )
    parser.add_argument("--offline", action="store_true", help="Use deterministic offline stubs.")
    args = parser.parse_args()
    return run_eval(args.resume, args.labels, args.jds_dir, offline=args.offline)


if __name__ == "__main__":
    raise SystemExit(main())

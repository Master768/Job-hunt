---
tracker_id: ""
type: initiative
title: "JobPilot — Honest ATS-Safe Resume Tailoring & Multi-Agent Evaluation"
okrs: ["OKR-1", "OKR-2", "OKR-3", "OKR-4", "OKR-5"]
sources: ["_bmad-output/initiative-jobpilot/prd-jobpilot.md"]
companions: ["_bmad-output/initiative-jobpilot/prd-jobpilot.md"]
risk: medium
---

# JobPilot — Honest ATS-Safe Resume Tailoring & Multi-Agent Evaluation

## Description

JobPilot evaluates a candidate's `master_resume.yaml` against a user-supplied job link and JD using a 5-agent LangGraph pipeline, enforces zero fabrication with programmatic and drift verification, renders an ATS-safe 1-page LaTeX PDF, hands off to the job's apply page with an Excel tracker, and proves orchestration and evaluation quality with live 25-JD benchmarks. Reconciled from [prd-jobpilot.md](_bmad-output/initiative-jobpilot/prd-jobpilot.md).

## Outcome

Job seekers targeting AI Engineer, Data Science, and AI Agent Evaluation roles produce honest, ATS-verified 1-page resumes with >= 0.80 live JD agreement (`OKR-2`), 100% red-team catch rate (`OKR-1`), and 100% schema-validated 5-agent handoffs (`OKR-5`).

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Children |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | Red-team catch rate: Verifier blocks fabricated tools, metrics, unproven skills, and drift | 100% (6/6 offline) | 100% on programmatic + drift suite | 100% across expanded 15-attack suite | 100% + zero false blocks on clean runs | `pytest` red-team suite on every PR | E01 |
| OKR-2 | Live JD agreement: Spearman correlation of score vs. 25 hand-labeled JDs | 0.5647 (offline stub) | >= 0.70 | >= 0.80 | >= 0.88 | `eval_harness/run_eval.py` live LLM run | E03 |
| OKR-3 | ATS PDF extractability: Keyword retention & link integrity in compiled 1-page PDF | Verified on fixture (8/8 links) | >= 95% verified keywords extracted | 100% keywords + 1-page enforced | 100% keywords + reading-order & visual parity | Automated `pypdf`/`pymupdf` round-trip check | E01, E03 |
| OKR-4 | End-to-end tailoring speed: Time from JD paste to approved PDF + apply handoff + Excel log | ~20s offline | <= 60s | <= 30s | <= 15s (cached) | Timed CLI/UI run per application | E01, E02 |
| OKR-5 | Multi-agent orchestration reliability: Typed Pydantic handoff pass rate & conditional routing with zero silent failures | 63/63 unit tests passing | 100% schema-validated handoffs + explicit fallback logging | 100% orchestration & failure-injection tests passing | Full per-agent latency, token, and fallback telemetry in every run | `pytest` orchestration suite + multi-model CLI spread check | E01, E03 |

## Capabilities

| ID | Capability / Workstream | Owning Children | OKRs Moved |
| --- | --- | --- | --- |
| E01 | Multi-Agent Orchestration, Tailoring & Verification: Harden 5-agent LangGraph state machine, typed handoffs, `AgentTrace` telemetry, 15-attack red-team suite, and 1-page ATS PDF check | epic-multi-agent-orchestration-and-verification | OKR-1, OKR-3, OKR-4, OKR-5 |
| E02 | Apply-Page Handoff & Excel Tracker: 1-click Gate A approval -> browser apply-page handoff -> idempotent Excel `Saved` log -> manual Gate B `Applied` update | epic-apply-handoff-and-tracker | OKR-4 |
| E03 | Multi-Agent Evaluation & Portfolio Proof: `master_resume.yaml` evidence pass, live 25-JD OpenRouter benchmark (`run_eval.py`) with confusion matrix & multi-model spread, ATS `pypdf` round-trip check, and `README.md` UI/PDF walkthrough | epic-multi-agent-evaluation-and-proof | OKR-2, OKR-3, OKR-5 |

## Invariants

- **INV-01 — Grounded export only (Ubiquitous):** The system shall export only claims, numbers, tools, employers, and skills that match verified entries in `master_resume.yaml`.
- **INV-02 — Unproven skills excluded (Ubiquitous):** The system shall exclude `needs_evidence: true` skills from resume output and report them as gaps.
- **INV-03 — Human in the loop (Ubiquitous):** The system shall never auto-submit applications or bypass login, CAPTCHA, or site terms; Gate A and Gate B require human confirmation.
- **INV-04 — Deterministic scoring (Ubiquitous):** The system shall compute match scores in pure Python from configured weights and cached LLM outputs.
- **INV-05 — Immutable source artifacts (Ubiquitous):** The system shall never modify `master_resume.yaml` or base `resume.tex` / `resume_template.tex.j2` during execution.
- **INV-06 — Single-page ATS-safe output (IF ... THEN):** IF a compiled PDF exceeds one page, THEN the system shall drop the lowest-scoring eligible bullet or skill and recompile.

## Done when

- `pytest` passes 100% on orchestration, failure-injection, and the 15-attack red-team suite (`OKR-1`, `OKR-5`, `INV-01`, `INV-02`, `INV-04`, `INV-05`).
- Automated `pypdf` round-trip check confirms 100% verified keywords extracted and `<= 1` page output on tailored PDFs (`OKR-3`, `INV-06`).
- Streamlit Gate A approval saves the PDF, opens `job_link` in the browser, and upserts `data/applications.xlsx` as `Saved` within `<= 30s` (`OKR-4`, `INV-03`).
- Live 25-JD OpenRouter evaluation (`eval_harness/run_eval.py`) achieves Spearman `>= 0.70` (floor) / `>= 0.80` (target), with confusion matrix and multi-model spread documented in `README.md` (`OKR-2`, `OKR-5`).

## Boundaries

- Non-goal: Past-5-day public job-board discovery (`E04`) is deferred to Phase 2.
- Non-goal: Auto-submitting applications, bypassing login/CAPTCHA/ToS gates, or fabricating unverified skills/metrics (`INV-01`, `INV-02`, `INV-03`).
- Non-goal: New features in `api.py` (`FastAPI`) or `mcp_server.py` (`MCP`) — existing tests remain green without new `E01–E03` scope.
- Touch point: `master_resume.yaml` and `resume_template.tex.j2` — read-only inputs (`INV-05`); evidence pass owned by `E03`.
- Touch point: `ExcelApplicationTracker` (`data/applications.xlsx`) — idempotent `job_link` upsert owned by `E02`.

## References

- [prd — _bmad-output/initiative-jobpilot/prd-jobpilot.md, section Epic map](_bmad-output/initiative-jobpilot/prd-jobpilot.md#epic-map)
- [prd — _bmad-output/initiative-jobpilot/prd-jobpilot.md, section Capabilities Matrix](_bmad-output/initiative-jobpilot/prd-jobpilot.md#capabilities-matrix)

## Notes

- Decision (2026-12-11): Adopted E01–E03 verbatim from `prd-jobpilot.md` Epic Map; E04 deferred to Phase 2.
- Decision (2026-12-11): Leave `api.py` and `mcp_server.py` untouched in `E01–E03`; keep `E03` after `E01–E02` and re-run `E01` red-team + PDF checks after `master_resume.yaml` is updated.

---
tracker_id: ""
type: epic
title: "Multi-Agent Evaluation & Portfolio Proof"
parent: "initiative-jobpilot"
covers: ["E03"]
okrs: ["OKR-2", "OKR-3", "OKR-5"]
invariants: ["INV-01", "INV-02", "INV-04", "INV-05", "INV-06"]
sources: ["_bmad-output/initiative-jobpilot/initiative-jobpilot.md", "_bmad-output/initiative-jobpilot/prd-jobpilot.md"]
companions: []
after: ["epic-multi-agent-orchestration-and-verification", "epic-apply-handoff-and-tracker"]
refined: false
risk: medium
---

# Multi-Agent Evaluation & Portfolio Proof

## Description

Consumes Epic 1's hardened 5-agent pipeline and `AgentTrace` telemetry plus Epic 2's end-to-end Gate A/B walkthrough to execute the `master_resume.yaml` evidence pass, run the live 25-JD OpenRouter benchmark (`eval_harness/run_eval.py`) with confusion matrix and multi-model spread CLI, re-run `E01` red-team and `OKR-3` ATS round-trip checks, and publish recruiter-ready benchmark tables and architecture proof in `README.md`.

## Outcome

Recruiters and hiring managers reviewing JobPilot see verified live 25-JD agreement (`OKR-2 >= 0.80`), 100% ATS keyword extractability (`OKR-3`), multi-model orchestration reliability (`OKR-5`), and a reproducible walkthrough in `README.md`.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-2 | Live JD agreement: Spearman correlation of score vs. 25 hand-labeled JDs | 0.5647 (offline stub) | >= 0.70 | >= 0.80 | >= 0.88 | `eval_harness/run_eval.py` live LLM run | [TBD] |
| OKR-3 | ATS PDF extractability: Keyword retention & link integrity in compiled 1-page PDF | Verified on fixture (8/8 links) | >= 95% verified keywords extracted | 100% keywords + 1-page enforced | 100% keywords + reading-order & visual parity | Automated `pypdf`/`pymupdf` round-trip check | [TBD] |
| OKR-5 | Multi-agent orchestration reliability: Typed Pydantic handoff pass rate & conditional routing with zero silent failures | 63/63 unit tests passing | 100% schema-validated handoffs + explicit fallback logging | 100% orchestration & failure-injection tests passing | Full per-agent latency, token, and fallback telemetry in every run | `pytest` orchestration suite + multi-model CLI spread check | [TBD] |

## Invariants

- **INV-01 — Grounded export only (Ubiquitous):** The system shall export only claims, numbers, tools, employers, and skills that match verified entries in `master_resume.yaml`.
- **INV-02 — Unproven skills excluded (Ubiquitous):** The system shall exclude `needs_evidence: true` skills from resume output and report them as gaps.
- **INV-04 — Deterministic scoring (Ubiquitous):** The system shall compute match scores in pure Python from configured weights and cached LLM outputs.
- **INV-05 — Immutable source artifacts (Ubiquitous):** The system shall never modify `master_resume.yaml` or base `resume.tex` / `resume_template.tex.j2` during execution.
- **INV-06 — Single-page ATS-safe output (IF ... THEN):** IF a compiled PDF exceeds one page, THEN the system shall drop the lowest-scoring eligible bullet or skill and recompile.

## Done when

- `master_resume.yaml` evidence pass resolves or prunes the 16 `needs_evidence: true` skills, and `E01` red-team + `OKR-3` ATS PDF checks pass against the updated file (`INV-01`, `INV-02`, `OKR-3`).
- Live 25-JD OpenRouter benchmark (`eval_harness/run_eval.py`) achieves Spearman `>= 0.70` (floor) / `>= 0.80` (target) with confusion matrix and multi-model spread recorded (`OKR-2`, `OKR-5`).
- `README.md` includes the 5-agent LangGraph architecture diagram, benchmark tables, and UI/PDF walkthrough.

## Boundaries

- Non-goal: Modifying scoring weights to game the 25-JD benchmark without documenting threshold rationale.
- Touch point: `master_resume.yaml` — manual/user-confirmed evidence linking or pruning only (`INV-01`).

## References

- [parent — _bmad-output/initiative-jobpilot/initiative-jobpilot.md, section Capabilities](../../initiative-jobpilot.md#capabilities)
- [prd — _bmad-output/initiative-jobpilot/prd-jobpilot.md, section Epic map](../../prd-jobpilot.md#epic-map)

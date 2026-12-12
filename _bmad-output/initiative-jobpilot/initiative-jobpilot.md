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

JobPilot evaluates a candidate's `master_resume.yaml` against a user-supplied JD using a 5-agent LangGraph pipeline (or zero-key IDE Skill + MCP workflow), auto-generates and deduplicates `master_resume.yaml` from multiple user resumes, enforces zero fabrication, renders an ATS-safe 1-page LaTeX PDF, and proves orchestration and evaluation quality with live 25-JD benchmarks. Reconciled from [prd-jobpilot.md](_bmad-output/initiative-jobpilot/prd-jobpilot.md).

## Outcome

Job seekers targeting AI Engineer, Data Science, and AI Agent Evaluation roles produce honest, ATS-verified 1-page resumes with >= 0.80 live JD agreement (`OKR-2`), 100% red-team catch rate (`OKR-1`), and 100% schema-validated 5-agent handoffs (`OKR-5`).

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Children |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | Red-team catch rate: Verifier blocks fabricated tools, metrics, unproven skills, and drift | 100% (6/6 offline) | 100% on programmatic + drift suite | 100% across expanded 15-attack suite | 100% + zero false blocks on clean runs | `pytest` red-team suite on every PR | E01 |
| OKR-2 | Live JD agreement: Spearman correlation of score vs. 25 hand-labeled JDs | 0.5647 (offline stub) | >= 0.70 | >= 0.80 | >= 0.88 | `eval_harness/run_eval.py` live LLM run | E03 |
| OKR-3 | ATS PDF extractability: Keyword retention & link integrity in compiled 1-page PDF | Verified on fixture (8/8 links) | >= 95% verified keywords extracted | 100% keywords + 1-page enforced | 100% keywords + reading-order & visual parity | Automated `pypdf`/`pymupdf` round-trip check | E01, E03 |
| OKR-4 | End-to-end tailoring speed: Time from JD paste to verified 1-page PDF (chat/Skill+MCP or CLI) | ~20s offline | <= 60s | <= 30s | <= 15s (cached) | Timed CLI/MCP run per application | E01, E02 |
| OKR-5 | Multi-agent orchestration reliability: Typed Pydantic handoff pass rate & conditional routing with zero silent failures | 63/63 unit tests passing | 100% schema-validated handoffs + explicit fallback logging | 100% orchestration & failure-injection tests passing | Full per-agent latency, token, and fallback telemetry in every run | `pytest` orchestration suite + multi-model CLI spread check | E01, E03 |

## Capabilities

| ID | Capability / Workstream | Owning Children | OKRs Moved |
| --- | --- | --- | --- |
| E01 | Multi-Agent Orchestration, Tailoring & Verification: Harden 5-agent LangGraph state machine, typed handoffs, `AgentTrace` telemetry, 15-attack red-team suite, and 1-page ATS PDF check | epic-multi-agent-orchestration-and-verification | OKR-1, OKR-3, OKR-4, OKR-5 |
| E02 | Zero-Key Skill, MCP & Multi-Resume Ingestion: Portable `jobpilot` Skill + local MCP tools for Antigravity/Claude Code/Cowork (`$0` API key), multi-resume `master_resume.yaml` generation/dedupe, and chat JD -> verified 1-page PDF | epic-zero-key-skill-and-ingestion | OKR-4 |
| E03 | Multi-Agent Evaluation & Portfolio Proof: `master_resume.yaml` evidence pass, live 25-JD OpenRouter benchmark (`run_eval.py`) with confusion matrix & multi-model spread, ATS `pypdf` round-trip check, and `README.md` proof | epic-multi-agent-evaluation-and-proof | OKR-2, OKR-3, OKR-5 |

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
- IDE Skill + MCP flow completes resume ingestion/merge and JD -> verified 1-page PDF in `<= 30s` with `$0` external API key (`OKR-4`, `INV-01`, `INV-02`, `INV-03`).
- Live 25-JD OpenRouter evaluation (`eval_harness/run_eval.py`) achieves Spearman `>= 0.70` (floor) / `>= 0.80` (target), with confusion matrix and multi-model spread documented in `README.md` (`OKR-2`, `OKR-5`).

## Boundaries

- Non-goal: Past-5-day public job-board discovery (`E04`) and Excel/Google Sheets tracker (`tracker.py`) are paused / deferred to Phase 2.
- Non-goal: Auto-submitting applications, bypassing login/CAPTCHA/ToS gates, or fabricating unverified skills/metrics (`INV-01`, `INV-02`, `INV-03`).
- Non-goal: New features in `api.py` (`FastAPI`) — existing tests remain green without new `E01–E03` scope.
- Touch point: `master_resume.yaml` and `resume_template.tex.j2` — read-only inputs during tailoring (`INV-05`); ingestion writes only to a user-confirmed profile and evidence pass is owned by `E03`.
- Touch point: `mcp_server.py` — primary zero-key surface owned by `E02`.

## References

- [prd — _bmad-output/initiative-jobpilot/prd-jobpilot.md, section Epic map](_bmad-output/initiative-jobpilot/prd-jobpilot.md#epic-map)
- [prd — _bmad-output/initiative-jobpilot/prd-jobpilot.md, section Capabilities Matrix](_bmad-output/initiative-jobpilot/prd-jobpilot.md#capabilities-matrix)

## Notes

- Decision (2026-12-11): Adopted E01–E03 verbatim from `prd-jobpilot.md` Epic Map; E04 deferred to Phase 2.
- Decision (2026-12-12): Pivoted `E02` from Excel/Sheets tracker to Zero-Key Skill + MCP + Multi-Resume Ingestion (`$0` API key in Antigravity/Claude Code/Cowork); paused `tracker.py` work until a free, frictionless sync path is chosen.

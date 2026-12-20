---
tracker_id: ""
type: epic
title: "Multi-Agent Orchestration, Tailoring & Verification"
parent: "initiative-jobpilot"
covers: ["E01"]
okrs: ["OKR-1", "OKR-3", "OKR-4", "OKR-5"]
invariants: ["INV-01", "INV-02", "INV-03", "INV-04", "INV-05", "INV-06"]
sources: ["_bmad-output/initiative-jobpilot/initiative-jobpilot.md", "_bmad-output/initiative-jobpilot/prd-jobpilot.md"]
companions: []
after: []
refined: true
risk: medium
---

# Multi-Agent Orchestration, Tailoring & Verification

## Description

Hardens the 5-agent LangGraph pipeline (`jd_analyst`, `evidence_judge`, `strategist`, `auditor`, `packager`) with typed Pydantic handoffs, `AgentTrace` telemetry, failure-injection orchestration tests, an expanded 15-attack red-team suite, and 1-page ATS-safe PDF enforcement. Hands off shared Pydantic contracts, scorer, verifier, and 1-page PDF renderer to Epic 2 (`epic-zero-key-skill-and-ingestion`) and `AgentTrace` telemetry to Epic 3 (`epic-multi-agent-evaluation-and-proof`).

## Outcome

The 5-agent LangGraph pipeline produces verified 1-page ATS-safe PDFs with 100% red-team catch rate (`OKR-1`), 100% schema-validated handoffs (`OKR-5`), and `<= 30s` tailoring speed (`OKR-4`).

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | Red-team catch rate: Verifier blocks fabricated tools, metrics, unproven skills, and drift | 100% (6/6 offline) | 100% on programmatic + drift suite | 100% across expanded 15-attack suite | 100% + zero false blocks on clean runs | `pytest` red-team suite on every PR | S2 |
| OKR-3 | ATS PDF extractability: Keyword retention & link integrity in compiled 1-page PDF | Verified on fixture (8/8 links) | >= 95% verified keywords extracted | 100% keywords + 1-page enforced | 100% keywords + reading-order & visual parity | Automated `pypdf`/`pymupdf` round-trip check | S2 |
| OKR-4 | End-to-end tailoring speed: Time from JD paste to verified 1-page PDF (chat/Skill+MCP or CLI) | ~20s offline | <= 60s | <= 30s | <= 15s (cached) | Timed CLI/MCP run per application | S2 |
| OKR-5 | Multi-agent orchestration reliability: Typed Pydantic handoff pass rate & conditional routing with zero silent failures | 63/63 unit tests passing | 100% schema-validated handoffs + explicit fallback logging | 100% orchestration & failure-injection tests passing | Full per-agent latency, token, and fallback telemetry in every run | `pytest` orchestration suite + multi-model CLI spread check | S1 |

## Invariants

- **INV-01 — Grounded export only (Ubiquitous):** The system shall export only claims, numbers, tools, employers, and skills that match verified entries in `master_resume.yaml`.
- **INV-02 — Unproven skills excluded (Ubiquitous):** The system shall exclude `needs_evidence: true` skills from resume output and report them as gaps.
- **INV-03 — Human in the loop (Ubiquitous):** The system shall never auto-submit applications or bypass login, CAPTCHA, or site terms; Gate A and Gate B require human confirmation.
- **INV-04 — Deterministic scoring (Ubiquitous):** The system shall compute match scores in pure Python from configured weights and cached LLM outputs.
- **INV-05 — Immutable source artifacts (Ubiquitous):** The system shall never modify `master_resume.yaml` or base `resume.tex` / `resume_template.tex.j2` during execution.
- **INV-06 — Single-page ATS-safe output (IF ... THEN):** IF a compiled PDF exceeds one page, THEN the system shall drop the lowest-scoring eligible bullet or skill and recompile.

## Requirements

- **E01-REQ-01 (OKR-5) — AgentTrace telemetry:** WHEN any agent node finishes, `MultiAgentState` shall append an `AgentTrace` record with `agent_name`, `model_used`, `finish_reason`, `retries`, `cache_hit`, and `latency_ms`.
- **E01-REQ-02 (OKR-5) — Conditional short-circuit:** IF `evidence_judge` returns `skip` or `parse suspect`, THEN `supervisor` shall route to `END` without invoking `strategist`, `auditor`, or `packager`.
- **E01-REQ-03 (OKR-5) — Bounded auditor repair:** IF `auditor` detects ungrounded claims, THEN `supervisor` shall route back to `strategist` up to `max_repair_attempts` and block export if unresolved.
- **E01-REQ-04 (OKR-5) — Failure-injection resilience:** IF a primary LLM call raises a rate limit, timeout, or schema error, THEN `LLMClient` shall log the failure and try the fallback model.
- **E01-REQ-05 (OKR-1) — Red-team drift suite:** `pytest` shall execute a 15-attack red-team suite covering fake tools, inflated metrics, unproven skills, fake employers, and semantic drift with 100% block rate.
- **E01-REQ-06 (OKR-3) — Single-page ATS PDF check:** WHEN `packager` compiles a tailored PDF, `pypdf` shall verify `<= 1` page and 100% keyword extractability against selected skills and metrics.
- **E01-REQ-07 (OKR-4) — End-to-end latency budget:** WHEN running cached evaluation through verified 1-page PDF export, `supervisor` shall complete within 30 seconds.
- **E01-REQ-08 — Shared contract export:** `jobpilot.core` and `jobpilot.agents` shall expose typed Pydantic schemas, scorer, verifier, and PDF renderer for `E02` MCP tools without duplicate logic.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **S1** | Hardened 5-agent orchestration, `AgentTrace` telemetry, failure-injection tests, and shared `E02` contracts | E01-REQ-01, E01-REQ-02, E01-REQ-03, E01-REQ-04, E01-REQ-08 | INV-03, INV-04, INV-05 | OKR-5 |
| **S2** | 15-attack red-team drift suite, automated `pypdf` 1-page ATS round-trip check, and `<= 30s` timing | E01-REQ-05, E01-REQ-06, E01-REQ-07 | INV-01, INV-02, INV-05, INV-06 | OKR-1, OKR-3, OKR-4 |

## Done when

- `pytest` passes 100% on orchestration, failure-injection, and the 15-attack red-team suite (`OKR-1`, `OKR-5`, `INV-01`, `INV-02`, `INV-04`, `INV-05`).
- Automated `pypdf` round-trip check confirms 100% verified keywords extracted and `<= 1` page output (`OKR-3`, `INV-06`).
- Every pipeline run emits `AgentTrace` telemetry per agent (`OKR-5`).

## Boundaries

- Non-goal: Streamlit Gate A/B UI & Excel tracker (`E02`), live 25-JD benchmark (`E03`), or Phase 2 job discovery (`E04`).
- Touch point: `master_resume.yaml` and `resume_template.tex.j2` — read-only inputs (`INV-05`).

## References

- [parent — _bmad-output/initiative-jobpilot/initiative-jobpilot.md, section Capabilities](../../initiative-jobpilot.md#capabilities)
- [prd — _bmad-output/initiative-jobpilot/prd-jobpilot.md, section Epic map](../../prd-jobpilot.md#epic-map)

## Notes

- Decision (2026-12-12): Skip `arch-epic`; shared `AgentTrace` and Pydantic contracts live in `src/jobpilot/agents/base.py` and `src/jobpilot/core/schemas.py`.

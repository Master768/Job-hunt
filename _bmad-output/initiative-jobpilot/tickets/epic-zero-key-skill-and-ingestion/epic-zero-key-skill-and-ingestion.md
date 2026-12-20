---
tracker_id: ""
type: epic
title: "Zero-Key Skill, MCP & Multi-Resume Ingestion"
parent: "initiative-jobpilot"
covers: ["E02"]
okrs: ["OKR-4"]
invariants: ["INV-01", "INV-02", "INV-03", "INV-04", "INV-05", "INV-06"]
sources: ["_bmad-output/initiative-jobpilot/initiative-jobpilot.md", "_bmad-output/initiative-jobpilot/prd-jobpilot.md"]
companions: []
after: ["epic-multi-agent-orchestration-and-verification"]
refined: false
risk: medium
---

# Zero-Key Skill, MCP & Multi-Resume Ingestion

## Description

Delivers a portable `jobpilot` Skill (`SKILL.md`) and local MCP tools (`mcp_server.py`) so users in Antigravity, Claude Code, or Cowork run JobPilot with `$0` API key: share 1+ existing resume files to auto-generate and deduplicate `master_resume.yaml` (flagging unproven skills `needs_evidence: true`), then paste a JD in chat to get an `apply` / `tailor first` / `skip` eligibility verdict and a verified 1-page ATS-safe PDF. Hands off Skill+MCP contract parity to Epic 3.

## Outcome

External users go from raw resume file(s) and a pasted JD in their IDE chat to an honest eligibility verdict and a verified 1-page PDF in `<= 30s` (`OKR-4`) with `$0` API key and zero fabricated skills (`INV-01`, `INV-02`).

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-4 | End-to-end tailoring speed: Time from JD paste to verified 1-page PDF (chat/Skill+MCP or CLI) | ~20s offline | <= 60s | <= 30s | <= 15s (cached) | Timed CLI/MCP run per application | [TBD] |

## Invariants

- **INV-01 — Grounded export only (Ubiquitous):** The system shall export only claims, numbers, tools, employers, and skills that match verified entries in `master_resume.yaml`.
- **INV-02 — Unproven skills excluded (Ubiquitous):** The system shall exclude `needs_evidence: true` skills from resume output and report them as gaps.
- **INV-03 — Human in the loop (Ubiquitous):** The system shall never auto-submit applications or bypass login, CAPTCHA, or site terms; Gate A and Gate B require human confirmation.
- **INV-04 — Deterministic scoring (Ubiquitous):** The system shall compute match scores in pure Python from configured weights and cached LLM outputs.
- **INV-05 — Immutable source artifacts (Ubiquitous):** The system shall never modify `master_resume.yaml` or base `resume.tex` / `resume_template.tex.j2` during execution.
- **INV-06 — Single-page ATS-safe output (IF ... THEN):** IF a compiled PDF exceeds one page, THEN the system shall drop the lowest-scoring eligible bullet or skill and recompile.

## Done when

- `ingest_resume` MCP tool builds and deduplicates `master_resume.yaml` from multiple resumes without duplicating overlapping bullets and marks unbacked skills `needs_evidence: true` (`INV-01`, `INV-02`).
- Portable `jobpilot` Skill + MCP tools produce an eligibility verdict and verified 1-page PDF in `<= 30s` using the host IDE model (`OKR-4`, `INV-06`).
- Contract tests confirm Skill+MCP calls use the exact same Pydantic schemas, scorer, and verifier as Epic 1 (`INV-04`).

## Boundaries

- Non-goal: Excel / Google Sheets tracker sync (`tracker.py` paused).
- Non-goal: Past-5-day public job-board discovery (`E04`).
- Touch point: `mcp_server.py` and `jobpilot` Skill (`SKILL.md`).

## References

- [parent — _bmad-output/initiative-jobpilot/initiative-jobpilot.md, section Capabilities](../../initiative-jobpilot.md#capabilities)
- [prd — _bmad-output/initiative-jobpilot/prd-jobpilot.md, section Journeys](../../prd-jobpilot.md#journeys)

---
tracker_id: ""
type: epic
title: "Apply-Page Handoff & Excel Tracker"
parent: "initiative-jobpilot"
covers: ["E02"]
okrs: ["OKR-4"]
invariants: ["INV-03", "INV-05"]
sources: ["_bmad-output/initiative-jobpilot/initiative-jobpilot.md", "_bmad-output/initiative-jobpilot/prd-jobpilot.md"]
companions: []
after: ["epic-multi-agent-orchestration-and-verification"]
refined: false
risk: low
---

# Apply-Page Handoff & Excel Tracker

## Description

Streamlines the human-in-the-loop Streamlit workflow: after Gate A approval of the 1-page tailored PDF and `EvaluationReport` from Epic 1, JobPilot saves the PDF, opens the saved `job_link` in the browser for manual submission, and idempotently upserts the row as `Saved` in `data/applications.xlsx` so the user can update status to `Applied` at Gate B. Hands off the end-to-end Gate A/B walkthrough to Epic 3.

## Outcome

Users move from Gate A PDF approval to the live job apply page and an idempotent `Saved` Excel row in one click, staying within `<= 30s` end-to-end (`OKR-4`) with zero auto-submissions (`INV-03`).

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-4 | End-to-end tailoring speed: Time from JD paste to approved PDF + apply handoff + Excel log | ~20s offline | <= 60s | <= 30s | <= 15s (cached) | Timed CLI/UI run per application | [TBD] |

## Invariants

- **INV-03 — Human in the loop (Ubiquitous):** The system shall never auto-submit applications or bypass login, CAPTCHA, or site terms; Gate A and Gate B require human confirmation.
- **INV-05 — Immutable source artifacts (Ubiquitous):** The system shall never modify `master_resume.yaml` or base `resume.tex` / `resume_template.tex.j2` during execution.

## Done when

- Streamlit Gate A approval saves `outputs/<company>_<role>/resume.pdf`, opens `job_link` in the browser, and upserts `data/applications.xlsx` with status `Saved` (`OKR-4`, `INV-03`).
- Idempotency test confirms repeated runs for the same `job_link` update the existing Excel row without duplicates.

## Boundaries

- Non-goal: Auto-submitting forms or automating browser clicks on external job portals (`INV-03`).
- Non-goal: New features in `api.py` or `mcp_server.py`.
- Touch point: `ExcelApplicationTracker` (`data/applications.xlsx`) — idempotent `job_link` upsert.

## References

- [parent — _bmad-output/initiative-jobpilot/initiative-jobpilot.md, section Capabilities](../../initiative-jobpilot.md#capabilities)
- [prd — _bmad-output/initiative-jobpilot/prd-jobpilot.md, section Journeys](../../prd-jobpilot.md#journeys)

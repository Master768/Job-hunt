---
id: 2
type: story
title: "15-attack red-team suite and ATS 1-page PDF round-trip"
parent: "epic-multi-agent-orchestration-and-verification"
covers: ["E01-REQ-05", "E01-REQ-06", "E01-REQ-07"]
okrs: ["OKR-1", "OKR-3", "OKR-4"]
invariants: ["INV-01", "INV-02", "INV-05", "INV-06"]
context:
  - "src/jobpilot/agents/auditor/verifier.py"
  - "src/jobpilot/agents/packager/renderer.py"
  - "tests/test_verifier.py"
  - "tests/test_renderer.py"
after: [1]
refined: true
hitl: false
risk: medium
---

# 15-attack red-team suite and ATS 1-page PDF round-trip

## Description

Expands the verifier red-team suite from 6 to 15 adversarial fabrication and semantic-drift attacks, adds automated `pypdf` 1-page and 100% keyword-extractability verification on compiled PDFs, and confirms `<= 30s` cached end-to-end execution.

## Requirements

- **E01-REQ-05 (OKR-1) — Red-team drift suite:** `pytest` shall execute a 15-attack red-team suite covering fake tools, inflated metrics, unproven skills, fake employers, and semantic drift with 100% block rate.
- **E01-REQ-06 (OKR-3) — Single-page ATS PDF check:** WHEN `packager` compiles a tailored PDF, `pypdf` shall verify `<= 1` page and 100% keyword extractability against selected skills and metrics.
- **E01-REQ-07 (OKR-4) — End-to-end latency budget:** WHEN running cached evaluation through verified 1-page PDF export, `supervisor` shall complete within 30 seconds.

## Invariants & Boundaries

- Binding invariants: `INV-01` (Grounded export only), `INV-02` (Unproven skills excluded), `INV-05` (Immutable source artifacts), `INV-06` (Single-page ATS-safe output).
- Must not change: Existing `resume_template.tex.j2` layout and `master_resume.yaml` immutability.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E01-REQ-05 | 15 adversarial payloads (tools, metrics, `needs_evidence`, employers, drift) | 15/15 blocked (`passed == False`) with zero false blocks on clean fixture | `pytest tests/test_verifier.py` |
| E01-REQ-06 | Tailored PDF compiled by `packager` | `len(PdfReader.pages) == 1` and 100% selected skills/metrics extracted | `pytest tests/test_renderer.py` |
| E01-REQ-07 | Cached offline/recorded run through PDF export | Total wall-clock runtime `<= 30.0s` | `pytest tests/test_multi_agent.py` |

Verify: Run `python -m pytest tests/test_verifier.py tests/test_renderer.py tests/test_multi_agent.py -q` and confirm 15/15 red-team blocks, 1-page ATS keyword extractability, and `<= 30s` runtime.

## References

- parent — [_bmad-output/initiative-jobpilot/tickets/epic-multi-agent-orchestration-and-verification/epic-multi-agent-orchestration-and-verification.md, section Requirements](../epic-multi-agent-orchestration-and-verification.md#requirements)
- code — [src/jobpilot/agents/auditor/verifier.py](../../../../src/jobpilot/agents/auditor/verifier.py)
- code — [src/jobpilot/agents/packager/renderer.py](../../../../src/jobpilot/agents/packager/renderer.py)

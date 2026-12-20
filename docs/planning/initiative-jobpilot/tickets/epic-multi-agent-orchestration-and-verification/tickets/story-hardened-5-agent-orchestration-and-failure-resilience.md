---
id: 1
type: story
title: "Hardened 5-agent orchestration and failure resilience"
parent: "epic-multi-agent-orchestration-and-verification"
covers: ["E01-REQ-01", "E01-REQ-02", "E01-REQ-03", "E01-REQ-04", "E01-REQ-08"]
okrs: ["OKR-5"]
invariants: ["INV-03", "INV-04", "INV-05"]
context:
  - "src/jobpilot/agents/base.py"
  - "src/jobpilot/agents/supervisor.py"
  - "src/jobpilot/core/llm/client.py"
  - "src/jobpilot/core/schemas.py"
  - "tests/test_multi_agent.py"
after: []
refined: true
hitl: false
risk: medium
---

# Hardened 5-agent orchestration and failure resilience

## Description

Hardens the 5-agent LangGraph supervisor (`jd_analyst`, `evidence_judge`, `strategist`, `auditor`, `packager`) with per-agent `AgentTrace` telemetry, verified conditional routing, LLM fallback failure-injection tests, and clean shared engine entrypoints for Epic 2 MCP tools.

## Requirements

- **E01-REQ-01 (OKR-5) — AgentTrace telemetry:** WHEN any agent node finishes, `MultiAgentState` shall append an `AgentTrace` record with `agent_name`, `model_used`, `finish_reason`, `retries`, `cache_hit`, and `latency_ms`.
- **E01-REQ-02 (OKR-5) — Conditional short-circuit:** IF `evidence_judge` returns `skip` or `parse suspect`, THEN `supervisor` shall route to `END` without invoking `strategist`, `auditor`, or `packager`.
- **E01-REQ-03 (OKR-5) — Bounded auditor repair:** IF `auditor` detects ungrounded claims, THEN `supervisor` shall route back to `strategist` up to `max_repair_attempts` and block export if unresolved.
- **E01-REQ-04 (OKR-5) — Failure-injection resilience:** IF a primary LLM call raises a rate limit, timeout, or schema error, THEN `LLMClient` shall log the failure and try the fallback model.
- **E01-REQ-08 — Shared contract export:** `jobpilot.core` and `jobpilot.agents` shall expose typed Pydantic schemas, scorer, verifier, and PDF renderer for `E02` MCP tools without duplicate logic.

## Invariants & Boundaries

- Binding invariants: `INV-03` (Human in the loop), `INV-04` (Deterministic scoring), `INV-05` (Immutable source artifacts).
- Must not change: Existing Gate A / Gate B `interrupt(...)` pauses in `supervisor.py` and existing 63 passing unit tests.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E01-REQ-01 | Full 5-agent graph run | `state["traces"]` holds 5 `AgentTrace` entries with non-negative `latency_ms` | `pytest tests/test_multi_agent.py` |
| E01-REQ-02 | `skip` or `parse suspect` verdict | Graph exits at `END`; `strategist`, `auditor`, `packager` have 0 calls | `pytest tests/test_multi_agent.py` |
| E01-REQ-03 | `auditor` flags drift past `max_repair_attempts` | Repair loop stops at bound and blocks `packager` | `pytest tests/test_multi_agent.py` |
| E01-REQ-04 | Mocked 429 / timeout / malformed JSON on model 1 | `LLMClient` logs failure, switches to fallback model, records `retries >= 1` | `pytest tests/test_robustness.py` |
| E01-REQ-08 | Import shared schemas & engines from `jobpilot` | No duplicate scoring/verification logic needed for `mcp_server.py` | `pytest tests/test_mcp_server.py` |

Verify: Run `python -m pytest tests/test_multi_agent.py tests/test_robustness.py tests/test_mcp_server.py -q` and confirm all orchestration and failure-injection cases pass.

## References

- parent — [_bmad-output/initiative-jobpilot/tickets/epic-multi-agent-orchestration-and-verification/epic-multi-agent-orchestration-and-verification.md, section Requirements](../epic-multi-agent-orchestration-and-verification.md#requirements)
- code — [src/jobpilot/agents/supervisor.py](../../../../src/jobpilot/agents/supervisor.py)
- code — [src/jobpilot/agents/base.py](../../../../src/jobpilot/agents/base.py)

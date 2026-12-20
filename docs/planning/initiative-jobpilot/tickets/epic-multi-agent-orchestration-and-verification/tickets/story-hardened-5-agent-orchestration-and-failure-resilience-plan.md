---
title: 'Hardened 5-agent orchestration and failure resilience'
type: feature
ticket: '1'
created: '2026-12-12'
status: built
baseline_revision: 'NO_VCS'
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context:
  - src/jobpilot/agents/base.py
  - src/jobpilot/agents/supervisor.py
  - src/jobpilot/core/llm/client.py
  - src/jobpilot/core/schemas.py
  - tests/test_multi_agent.py
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** E01-REQ-01, E01-REQ-02, E01-REQ-03, E01-REQ-04, E01-REQ-08, INV-03, INV-04, INV-05, OKR-5

**Problem:** The 5-agent LangGraph pipeline lacks per-agent `AgentTrace` telemetry, raises `ValueError` instead of cleanly blocking export when auditor repair attempts are exhausted, misses some fallback/logging metadata on `LLMClient`, leaves `jobpilot.core` and `jobpilot.agents` exports incomplete for E02, and has no orchestration/robustness test files on disk.

**Approach:** Add `AgentTrace` telemetry to `MultiAgentState` and all 5 agent nodes, add a bounded `"blocked"` -> `END` branch in `supervisor.py`, harden `LiteLLMClient` fallback logging and trace metadata, export shared schemas/scorer/verifier/renderer from `jobpilot.core` and `jobpilot.agents`, and add unit tests covering all cases.

## Boundaries & Constraints

**Always:**
- `INV-03` (Human in the loop): Preserve existing Gate A and Gate B `interrupt(...)` pauses in `src/jobpilot/agents/supervisor.py`.
- `INV-04` (Deterministic scoring): Keep match scoring pure Python from configured weights and cached LLM outputs.
- `INV-05` (Immutable source artifacts): Never modify `master_resume.yaml` or base `resume.tex` / `resume_template.tex.j2`.

**Never:**
- Do not implement `mcp_server.py` or E02 MCP tools (covered in Epic 2).
- Do not add the 15-attack red-team suite or `pypdf` 1-page ATS round-trip check (covered in Story 1.2, ref `1.2`).
- Do not change existing Gate A / Gate B `interrupt(...)` pause behavior in `supervisor.py`.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E01-REQ-01 | Full 5-agent graph run | Valid JD + resume + Gate A/B approvals | `state["traces"]` has 5 `AgentTrace` records with `agent_name`, `model_used`, `finish_reason`, `retries`, `cache_hit`, and `latency_ms >= 0` | No error expected |
| E01-REQ-02 | Short-circuit on skip/suspect | `evidence_judge` returns `Verdict.SKIP` or `Verdict.PARSE_SUSPECT` | `supervisor` routes to `END`; `strategist`, `auditor`, `packager` have 0 calls | No error expected |
| E01-REQ-03 | Bounded auditor repair | `auditor` flags ungrounded claims; `repair_attempts < max_repair_attempts` then `>= max_repair_attempts` | Routes back to `strategist` up to `max_repair_attempts`; once exhausted with `export_blocked=True`, routes to `END` and blocks `packager` | No unhandled `ValueError` |
| E01-REQ-04 | LLM failure injection | Primary model raises 429, timeout, `length` finish, or malformed JSON | `LiteLLMClient` logs failure, increments retries, switches to fallback model, and records call log / trace metadata | Raises `AllModelsFailedError` only if all models fail |
| E01-REQ-08 | Shared contract import | `from jobpilot.core import ...` and `from jobpilot.agents import ...` | Exposes typed Pydantic schemas, `LLMClient`/`LiteLLMClient`, scorer, verifier, and PDF renderer without duplicate logic | No `ImportError` |

</frozen-after-approval>

## Code Map

- `src/jobpilot/core/schemas.py` -- Add `AgentTrace` Pydantic model (`agent_name`, `model_used`, `finish_reason`, `retries`, `cache_hit`, `latency_ms`).
- `src/jobpilot/agents/base.py` -- `MultiAgentState` (`lines 17-38`); add `traces: Annotated[list[AgentTrace], operator.add]`.
- `src/jobpilot/agents/jd_analyst/agent.py` -- `JDAnalystAgent.run` (`lines 18-33`); record `AgentTrace`.
- `src/jobpilot/agents/evidence_judge/agent.py` -- `EvidenceJudgeAgent.run` (`lines 26-51`); record `AgentTrace`.
- `src/jobpilot/agents/strategist/agent.py` -- `ResumeStrategistAgent.run` (`lines 26-53`); record `AgentTrace`.
- `src/jobpilot/agents/auditor/agent.py` -- `FactCheckAuditorAgent.run` (`lines 20-54`); record `AgentTrace`, own the `repair_attempts >= max_repair_attempts` check, and set `verification.export_blocked = True` instead of raising `ValueError` at `line 44` when exhausted.
- `src/jobpilot/agents/packager/agent.py` -- `PackagerOutreachAgent.render_and_draft` (`lines 34-68`); record a single `AgentTrace` for the `packager` node (do not emit a duplicate trace in `log_application`, `lines 70-99`) so a full 5-agent run yields 5 traces.
- `src/jobpilot/agents/supervisor.py` -- Reuse `route_after_evaluate` (`lines 33-37`); update `route_after_auditor` (`lines 39-42, 90-94`) to route `"blocked"` -> `END` solely on `verification.export_blocked`. Preserve `node_gate_a` / `node_gate_b` `interrupt(...)` (`lines 44-70`).
- `src/jobpilot/core/llm/client.py` -- `LiteLLMClient.complete_structured` (`lines 145-240`), `_is_retryable_provider_error` (`lines 45-64`); record the 5 LLM trace fields (`model_used`, `finish_reason`, `retries`, `cache_hit`, `latency_ms`) in `call_logs` (including on provider fallback and cache hits), expose `last_call_trace` as a read-only property over `call_logs[-1]`, handle `finish_reason == "length"` and JSON/Pydantic `ValidationError` inside the model-fallback loop, and match `"timeout"` in `str(exc).lower()` in `_is_retryable_provider_error`.
- `src/jobpilot/core/__init__.py`, `src/jobpilot/agents/__init__.py`, `src/jobpilot/agents/{evidence_judge,auditor,packager}/__init__.py` -- Export typed Pydantic schemas, `LLMClient`/`LiteLLMClient`, scorer (`ScoreDetails`, `score_level_fit`), verifier (`VerificationResult`, `VerificationViolation`, `verify_selection`), and PDF renderer (`RenderArtifacts`, `render_and_package`, `selection_to_context`, `render_resume_tex`, `compile_latex_tex`, `escape_latex`).
- `tests/test_multi_agent.py` & `tests/test_robustness.py` -- Currently missing; create `test_multi_agent.py` (`E01-REQ-01..03`, `E01-REQ-08`, `INV-03`) and `test_robustness.py` (`E01-REQ-04`).

## Tasks & Acceptance

**Execution:**
- [x] `src/jobpilot/core/schemas.py` & `src/jobpilot/agents/base.py` -- Add `AgentTrace` model and `traces` field on `MultiAgentState` -- Enables per-agent telemetry accumulation (`E01-REQ-01`).
- [x] `src/jobpilot/core/llm/client.py` -- Record the 5 LLM trace fields in `call_logs` (including provider fallback and cache hits), expose `last_call_trace` as a read-only property over `call_logs[-1]`, handle `finish_reason == "length"` and JSON/Pydantic `ValidationError` in the model-fallback loop, and match `"timeout"` in `_is_retryable_provider_error` -- Satisfies failure-injection logging/fallback and feeds `AgentTrace` (`E01-REQ-04`, `E01-REQ-01`).
- [x] `src/jobpilot/agents/{jd_analyst,evidence_judge,strategist,auditor,packager}/agent.py` -- Emit `AgentTrace` from each of the 5 nodes (`render_and_draft` only for `packager`, with safe defaults when a mock `LLMClient` lacks `last_call_trace`); update `FactCheckAuditorAgent.run` to set `verification.export_blocked = True` instead of raising `ValueError` when `repair_attempts >= max_repair_attempts` -- Captures all 5 agent traces and enables graceful export block (`E01-REQ-01`, `E01-REQ-03`).
- [x] `src/jobpilot/agents/supervisor.py` -- Add `"blocked": END` route in `route_after_auditor` (branching solely on `verification.export_blocked`) and `add_conditional_edges("auditor", ...)` while preserving Gate A/B `interrupt(...)` -- Blocks `packager` when repair budget is exhausted (`E01-REQ-03`, `INV-03`).
- [x] `src/jobpilot/core/__init__.py`, `src/jobpilot/agents/__init__.py`, `src/jobpilot/agents/{evidence_judge,auditor,packager}/__init__.py` -- Export typed Pydantic schemas, `LLMClient`/`LiteLLMClient`, scorer, verifier, and PDF renderer -- Provides clean E02 entrypoints without duplicate logic (`E01-REQ-08`).
- [x] `tests/test_multi_agent.py` & `tests/test_robustness.py` -- Create `test_multi_agent.py` (5-agent `AgentTrace` telemetry, `skip`/`parse suspect` short-circuit, bounded auditor repair + block, Gate A/B `interrupt(...)` pause/resume with `AgentTrace` checkpointer serialization, and shared package exports) and `test_robustness.py` (429/timeout/`length`/malformed JSON fallback) -- Verifies all I/O Matrix cases (`E01-REQ-01..04`, `E01-REQ-08`, `INV-03`, `OKR-5`).

**Acceptance Criteria:**
- E01-REQ-01: WHEN any agent node finishes, `MultiAgentState["traces"]` shall append an `AgentTrace` with `agent_name`, `model_used`, `finish_reason`, `retries`, `cache_hit`, and `latency_ms >= 0`.
- E01-REQ-02: IF `evidence_judge` returns `skip` or `parse suspect`, THEN `supervisor` shall route to `END` with 0 calls to `strategist`, `auditor`, and `packager`.
- E01-REQ-03: IF `auditor` detects ungrounded claims, THEN `supervisor` shall route back to `strategist` up to `max_repair_attempts` and route to `END` blocking `packager` if unresolved.
- E01-REQ-04: IF a primary LLM call raises a rate limit, timeout, `length` truncation, or schema error, THEN `LLMClient` shall log the failure and try the fallback model.
- E01-REQ-08: `jobpilot.core` and `jobpilot.agents` shall export typed Pydantic schemas, scorer, verifier, and PDF renderer cleanly for E02.

## Implementation Notes

## Plan Change Log

## Review Triage Log

### Pass 1 (`quick`) — 0 high, 1 medium, 1 low, 0 false, 0 maybe-false
- **`src/jobpilot/agents/base.py` & `supervisor.py` (`build_agent_trace` stale `last_call_trace`)**: `medium` -> `patch`. Verified at `base.py:63-82`: when a shared `llm` instance is passed to `build_multi_agent_graph`, a node that skips `llm.complete_structured` (e.g., `ResumeStrategistAgent.run` with `rephrase=False`) reads the previous node's `call_logs[-1]` via `last_call_trace`. Fix: pass `prior_log_count` (when `llm.call_logs` exists) to `build_agent_trace` so it falls back to deterministic defaults if no new `call_logs` entry was appended.
- **`src/jobpilot/agents/auditor/agent.py:32` (`err_summary` empty string)**: `low` -> `patch`. Verified at `auditor/agent.py:32,45` and `supervisor.py:40`: if `v_res.export_blocked=True` with `violations=[]`, `err_summary=""` is falsy and `route_after_auditor` routes to `"blocked"` instead of `"repair"`. Fix: `err_summary = "; ".join(v.message for v in v_res.violations) or "Verification blocked export."`.

## Design Notes

- **Trace accumulation:** Use `traces: Annotated[list[AgentTrace], operator.add]` in `MultiAgentState` (matching LangGraph reducer conventions) so each node returns `{"traces": [trace]}` without manually copying prior traces.
- **LLM trace metadata:** Record the 5 LLM trace fields (`model_used`, `finish_reason`, `retries`, `cache_hit`, `latency_ms`) in `LiteLLMClient.call_logs` and expose `last_call_trace` as a read-only property over `call_logs[-1]`. LLM-backed agents (`jd_analyst`, `evidence_judge`, `strategist`) read it with safe fallback defaults for mocked clients and supply their own `agent_name`, while deterministic agents (`auditor`, `packager`) emit `model_used="deterministic"`, `finish_reason="stop"`, `retries=0`, `cache_hit=False`, and measured `latency_ms`.

## Verification

**Commands:**
- `python -m pytest tests/test_multi_agent.py tests/test_robustness.py -q` -- expected: all tests pass with 0 failures and 0 skipped assertions.

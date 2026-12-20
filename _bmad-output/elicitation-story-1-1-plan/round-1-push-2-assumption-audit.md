# Round 1 — Push 2: Assumption Audit

## Assumption Audit

| # | Assumption | Location | Confidence | Impact |
|---|------------|----------|------------|--------|
| 1 | `PackagerOutreachAgent` recording `AgentTrace` in both `render_and_draft` and `log_application` still yields 5 `AgentTrace` records in a full 5-agent run | `Code Map` (`packager/agent.py`), `I/O & Edge-Case Matrix` (`E01-REQ-01`) | Low | High |
| 2 | Mutable `last_call_trace` on `LiteLLMClient` is safe across nodes/calls (single call per node, no concurrent access, reset on skip/error) | `Design Notes` #2, `Code Map` (`client.py`), Task 2 | Low | High |
| 3 | `finish_reason == "length"` and malformed JSON / schema errors can be handled as retryable/fallback-eligible via `_is_retryable_provider_error` / `complete_structured` | `Code Map` (`client.py`), `I/O & Edge-Case Matrix` (`E01-REQ-04`), Task 2 | Low | High |
| 4 | `FactCheckAuditorAgent.run` and `supervisor.route_after_auditor` share exact `repair_attempts` increment/boundary semantics and only block when claims remain ungrounded | `Code Map` (`auditor/agent.py`, `supervisor.py`), `I/O & Edge-Case Matrix` (`E01-REQ-03`), Tasks 3–4 | Medium | High |
| 5 | `supervisor.route_after_evaluate` already routes both `Verdict.SKIP` and `Verdict.PARSE_SUSPECT` to `END` without modification | `Code Map` (`supervisor.py`), Task 4, `I/O & Edge-Case Matrix` (`E01-REQ-02`) | Medium | High |
| 6 | `MultiAgentState["traces"]` with `Annotated[list[AgentTrace], operator.add]` serializes `AgentTrace` models cleanly across Gate A/B `interrupt(...)` checkpoints | `Design Notes` #1, `Code Map` (`base.py`), Task 1 | Medium | High |
| 7 | `PackagerOutreachAgent` (`render_and_draft`) is purely deterministic (`model_used="deterministic"`) and never calls `LLMClient` | `Design Notes` #2, `Code Map` (`packager/agent.py`) | Medium | Medium |
| 8 | Cache hits in `LiteLLMClient.complete_structured` can record `call_logs` and `last_call_trace` without breaking existing callers expecting only live API calls in `call_logs` | `Code Map` (`client.py`), Task 2 | Medium | Medium |
| 9 | Re-exporting schemas, `LLMClient`/`LiteLLMClient`, scorer, verifier, and PDF renderer from `jobpilot.core` and `jobpilot.agents` introduces no circular imports | `Code Map` (`__init__.py`), Task 5, `I/O & Edge-Case Matrix` (`E01-REQ-08`) | Medium | Medium |
| 10 | Replacing `ValueError` with a blocked state in `FactCheckAuditorAgent.run` breaks no existing callers or existing tests outside the two new test files | `Code Map` (`auditor/agent.py`), `Verification` | Medium | Medium |
| 11 | `tests/test_multi_agent.py` is usable as a pre-existing `context` entry despite being listed as missing in `Code Map` | Frontmatter `context`, `Code Map` (line 69) | Low | Low |

### Three Weakest Assumptions Stress-Tested

1. **Assumption #1 — `PackagerOutreachAgent` trace count (`render_and_draft` + `log_application` vs. 5 traces in `E01-REQ-01`):**
   `E01-REQ-01` requires `state["traces"]` to contain 5 `AgentTrace` records after a full 5-agent run, and its Acceptance Criterion requires an `AgentTrace` whenever any agent node finishes. Yet `Code Map` instructs recording `AgentTrace` in both `render_and_draft` and `log_application`. If both methods execute during a full run, `traces` will contain 6 records (failing `E01-REQ-01`); if `log_application` is a separate post-Gate-B node and omits a trace, it violates the "any agent node finishes" criterion.

2. **Assumption #2 — Mutable `last_call_trace` on `LiteLLMClient`:**
   Storing `last_call_trace` as an instance attribute on `LiteLLMClient` breaks under three realistic conditions: (a) an agent makes more than one `complete_structured` call in a single `run()`, silently overwriting earlier retries/latency; (b) LangGraph runs nodes concurrently sharing one `LiteLLMClient` instance, causing a race condition; or (c) an agent takes a cached/early-exit path without calling `complete_structured` and reads stale `last_call_trace` from a prior node.

3. **Assumption #3 — `finish_reason == "length"` and malformed JSON handled in retry/fallback path:**
   `finish_reason == "length"` is an attribute on a successful LLM response object, not a raised provider exception, and malformed JSON / Pydantic `ValidationError` happens during post-response parsing. `Code Map` pairs `finish_reason == "length"` with `_is_retryable_provider_error` without specifying how `complete_structured` feeds non-exception response truncation or parse failures back into the retry/fallback loop, risking silent acceptance of truncated outputs or unhandled `ValidationError` instead of fallback.

## Findings

- **Location:** `Code Map` (`src/jobpilot/agents/packager/agent.py`, line 65), `I/O & Edge-Case Matrix` (`E01-REQ-01`, line 49), `Acceptance Criteria` (`E01-REQ-01`, line 82)
  - **What is wrong or missing:** `Code Map` requires recording `AgentTrace` in both `PackagerOutreachAgent.render_and_draft` and `log_application`, which conflicts with `E01-REQ-01` expecting 5 `AgentTrace` records in a full 5-agent run if both methods run as nodes or sequential steps.
  - **Proposed change:** Specify in `Code Map` and `Design Notes` whether `packager` is one graph node or two, and either emit `AgentTrace` once per `packager` node execution or update `E01-REQ-01`'s expected trace count to match the actual node count.

- **Location:** `Design Notes` (bullet 2, line 97), `Code Map` (`src/jobpilot/core/llm/client.py`, line 67), `Tasks & Acceptance` (Task 2, line 75)
  - **What is wrong or missing:** Relying on mutable `last_call_trace` on `LiteLLMClient` is unsafe for multi-call agents, shared client instances, or skipped LLM calls. Additionally, `Design Notes` assumes `packager` (`render_and_draft`) is deterministic without verifying whether outreach drafting calls `LLMClient`.
  - **Proposed change:** Return trace metadata alongside the structured output from `complete_structured` (or use a per-call trace object / `contextvars`) instead of mutable `last_call_trace`, and verify whether `PackagerOutreachAgent.render_and_draft` invokes `LLMClient` so it emits the real LLM trace if applicable.

- **Location:** `Code Map` (`src/jobpilot/core/llm/client.py`, line 67), `Tasks & Acceptance` (Task 2, line 75), `I/O & Edge-Case Matrix` (`E01-REQ-04`, line 52)
  - **What is wrong or missing:** `Code Map` groups `finish_reason == "length"` with `_is_retryable_provider_error`, even though `length` truncation is a response field and malformed JSON / schema errors occur post-response, not as provider exceptions.
  - **Proposed change:** Explicitly specify in `Code Map` and Task 2 that `complete_structured` must treat `finish_reason == "length"` and JSON/Pydantic `ValidationError` inside the model-fallback loop as retryable failures that log to `call_logs`, increment `retries`, and advance to the fallback model.

- **Location:** `Code Map` (`auditor/agent.py`, line 64; `supervisor.py`, line 66), `Tasks & Acceptance` (Tasks 3–4, lines 76–77), `I/O & Edge-Case Matrix` (`E01-REQ-03`, line 51)
  - **What is wrong or missing:** The plan does not state which node increments `repair_attempts` or clarify that `export_blocked=True` / `"blocked"` routing must only trigger when ungrounded claims remain **and** `repair_attempts >= max_repair_attempts` (otherwise a successful final repair would still be blocked).
  - **Proposed change:** Specify the exact node responsible for incrementing `repair_attempts` and state that `"blocked"` routing requires both unresolved verification failure (`export_blocked=True`) and `repair_attempts >= max_repair_attempts`.

- **Location:** `Code Map` (`src/jobpilot/agents/supervisor.py`, line 66), `Tasks & Acceptance` (Task 4, line 77)
  - **What is wrong or missing:** `Code Map` says "Reuse `route_after_evaluate` (`lines 33-37`)" without verifying that it already handles both `Verdict.SKIP` and `Verdict.PARSE_SUSPECT`, and Task 4 omits `route_after_evaluate` entirely.
  - **Proposed change:** Add `route_after_evaluate` verification (and update if `PARSE_SUSPECT` is not yet routed to `END`) to Task 4.

- **Location:** `Design Notes` (bullet 1, line 96), `Code Map` (`src/jobpilot/agents/base.py`, line 60)
  - **What is wrong or missing:** `Code Map` leaves the `traces` field type ambiguous (`Annotated[list[AgentTrace], operator.add]` vs. "or list field appended by nodes"), and does not note checkpointer serialization of `AgentTrace` across Gate A/B `interrupt(...)` pauses.
  - **Proposed change:** Lock `MultiAgentState["traces"]` to `Annotated[list[AgentTrace], operator.add]` in `Code Map` and require `test_multi_agent.py` to exercise Gate A/B `interrupt(...)` resume with `AgentTrace` items in state.

- **Location:** Frontmatter (`context`, line 20), `Verification` (`Commands`, line 102)
  - **What is wrong or missing:** Frontmatter `context` lists `tests/test_multi_agent.py` as an input context file even though `Code Map` (line 69) says it does not exist yet. `Verification` only runs the two new test files and does not verify existing tests against the `ValueError` removal in `FactCheckAuditorAgent.run` or `LiteLLMClient` retry changes.
  - **Proposed change:** Remove `tests/test_multi_agent.py` from `context` (or mark it as to-be-created) and add `python -m pytest -q` to `Verification` to catch regressions in any existing tests.

# Round 1 — Push 3: Occam's Razor

### Competing Versions & Simplest Sufficient Choice

1. **Trace accumulation (`MultiAgentState.traces`)**
   - *Competing versions:* (a) `Annotated[list[AgentTrace], operator.add]` reducer on `MultiAgentState` where each node returns `{"traces": [trace]}` vs (b) a plain `list[AgentTrace]` field where every node manually reads and copies prior traces.
   - *Simplest sufficient:* Version (a). It is a one-line reducer in `base.py` and eliminates manual list-copying boilerplate across all 5 agent nodes.

2. **LLM trace metadata (`LiteLLMClient`)**
   - *Competing versions:* (a) changing `complete_structured()`'s return signature to `(result, trace_meta)` (breaks existing callers) vs (b) maintaining a separate mutable `last_call_trace` dict alongside `call_logs` vs (c) recording the trace fields in `call_logs` and exposing `last_call_trace` as a read-only property over `call_logs[-1]`.
   - *Simplest sufficient:* Version (c). It preserves `complete_structured()`'s signature, avoids duplicate state between `call_logs` and `last_call_trace`, and lets LLM-backed nodes read `client.last_call_trace` directly.

3. **Auditor block routing (`auditor` + `supervisor`)**
   - *Competing versions:* (a) `FactCheckAuditorAgent.run` sets `verification.export_blocked = True` when budget is exhausted AND `supervisor.route_after_auditor` re-checks both `verification.export_blocked` and the repair-attempt counter vs (b) `FactCheckAuditorAgent.run` owns the `repair_attempts >= max_repair_attempts` check and sets `verification.export_blocked = True`, while `route_after_auditor` branches solely on `verification.export_blocked`.
   - *Simplest sufficient:* Version (b). One source of truth for the repair-budget threshold and a single boolean branch in `supervisor.py`.

4. **Test suite layout (`tests/test_multi_agent.py` vs `tests/test_robustness.py`)**
   - *Competing versions:* (a) a single `tests/test_multi_agent.py` covering `E01-REQ-01..04` and `E01-REQ-08` vs (b) two files (`test_multi_agent.py` + `test_robustness.py`) with an explicit requirement split.
   - *Simplest sufficient:* Version (a) if no existing convention requires `test_robustness.py`; otherwise Version (b) with `test_multi_agent.py` covering `E01-REQ-01..03, 08` and `test_robustness.py` covering `E01-REQ-04`.

## Findings

- **Location:** `Code Map` (line 60) vs `Design Notes` (line 96)
  - **Wrong/Missing:** `Code Map` leaves `MultiAgentState.traces` ambiguous (`Annotated[list[AgentTrace], operator.add] (or list field appended by nodes)`), while `Design Notes` commits to the `operator.add` reducer.
  - **Proposed change:** Remove `(or list field appended by nodes)` from `Code Map` line 60 so only `Annotated[list[AgentTrace], operator.add]` is specified.

- **Location:** `Code Map` (line 65) vs `I/O & Edge-Case Matrix` (`E01-REQ-01`, line 49)
  - **Wrong/Missing:** `Code Map` instructs recording `AgentTrace` in both `PackagerOutreachAgent.render_and_draft` and `log_application`, which would produce 6 `AgentTrace` records in a full run and conflict with `E01-REQ-01`'s expectation of `5 AgentTrace records`.
  - **Proposed change:** Clarify in `Code Map` line 65 (and `Tasks & Acceptance` line 76) that `AgentTrace` is emitted only in the primary `packager` graph node (`render_and_draft`), or explicitly state how `log_application` relates to the 5-record count.

- **Location:** `Code Map` (lines 64, 66) vs `Tasks & Acceptance` (line 76)
  - **Wrong/Missing:** `Code Map` line 64 uses `attempts >= max_attempts` while `Tasks & Acceptance` line 76 and `I/O & Edge-Case Matrix` line 51 use `repair_attempts >= max_repair_attempts`; also, `Code Map` line 66 has `route_after_auditor` check both `verification.export_blocked` and `repair budget exhausted`, duplicating the threshold check in `supervisor.py`.
  - **Proposed change:** Standardize on `repair_attempts >= max_repair_attempts` in `Code Map` line 64, and update `Code Map` line 66 so `route_after_auditor` routes `"blocked"` -> `END` solely on `verification.export_blocked`.

- **Location:** `Code Map` (line 67) & `Design Notes` (line 97)
  - **Wrong/Missing:** `Design Notes` describes `last_call_trace` with `e.g., ...` alongside `call_logs` in `Code Map` line 67 without specifying whether `last_call_trace` is a separate mutable dict or derived from `call_logs[-1]`, or that the calling agent supplies `agent_name`.
  - **Proposed change:** Specify that `call_logs` entries record the 5 LLM trace fields (`model_used`, `finish_reason`, `retries`, `cache_hit`, `latency_ms`), `last_call_trace` is a read-only property over `call_logs[-1]`, and each agent node supplies its own `agent_name`.

- **Location:** `Code Map` (line 68) & `Tasks & Acceptance` (line 78)
  - **Wrong/Missing:** `Code Map` says `(+ subpackage __init__.py's)` while `Tasks & Acceptance` names `evidence_judge,auditor,packager` specifically, and neither lists the concrete symbol names to export from `jobpilot.core` vs `jobpilot.agents`.
  - **Proposed change:** Align `Code Map` line 68 with `Tasks & Acceptance` line 78 on the exact `__init__.py` files and name the exact symbols (schemas, `LLMClient`/`LiteLLMClient`, scorer, verifier, PDF renderer) exported from each package.

- **Location:** Frontmatter `context` (line 20), `Code Map` (line 69), `Tasks & Acceptance` (line 79), `Verification` (line 102)
  - **Wrong/Missing:** `context` lists only `tests/test_multi_agent.py`, whereas `Code Map`, `Tasks & Acceptance`, and `Verification` introduce `tests/test_robustness.py` without assigning which requirements are tested in each file.
  - **Proposed change:** Either consolidate all Story 1.1 tests into `tests/test_multi_agent.py`, or add `tests/test_robustness.py` to `context` and state the split explicitly (`test_multi_agent.py` for `E01-REQ-01..03, 08`; `test_robustness.py` for `E01-REQ-04`).

# Advanced Elicitation Report — Story 1.1 Plan

**Target:** `_bmad-output/initiative-jobpilot/tickets/epic-multi-agent-orchestration-and-verification/tickets/story-hardened-5-agent-orchestration-and-failure-resilience-plan.md`

## Round 1

**Push files:**
- `round-1-push-1-failure-mode-analysis.md`
- `round-1-push-2-assumption-audit.md`
- `round-1-push-3-occams-razor.md`

### Proposed Revision

1. **`Code Map` (`base.py`):** Remove `(or list field appended by nodes)` so `traces: Annotated[list[AgentTrace], operator.add]` is the sole, unambiguous specification.
2. **`Code Map` & `Tasks & Acceptance` (`packager/agent.py`):** Clarify that `packager` emits a single `AgentTrace` from `render_and_draft` (not a second trace from `log_application`) so a full 5-agent run deterministically yields 5 `AgentTrace` records (`E01-REQ-01`).
3. **`Code Map`, `Tasks & Acceptance` (`auditor/agent.py` & `supervisor.py`):** Standardize on `repair_attempts >= max_repair_attempts`; specify that `FactCheckAuditorAgent.run` owns the threshold check and sets `verification.export_blocked = True` when ungrounded claims remain after exhaustion (instead of raising `ValueError`), while `route_after_auditor` branches `"blocked"` -> `END` solely on `verification.export_blocked`.
4. **`Code Map`, `Tasks & Acceptance`, `Design Notes` (`core/llm/client.py`):** Record the 5 LLM trace fields (`model_used`, `finish_reason`, `retries`, `cache_hit`, `latency_ms`) in `call_logs` (including on cache hits and provider fallbacks) and expose `last_call_trace` as a read-only property over `call_logs[-1]` (with safe defaults in agent nodes for mocked `LLMClient`s); specify that `complete_structured` handles `finish_reason == "length"` and JSON/Pydantic `ValidationError` inside the model-fallback loop while `_is_retryable_provider_error` also matches `"timeout"` in `str(exc).lower()`.
5. **`Code Map` (`__init__.py` exports):** Align `Code Map` with `Tasks & Acceptance` on the exact `__init__.py` files (`core/__init__.py`, `agents/__init__.py`, `agents/{evidence_judge,auditor,packager}/__init__.py`) and list the concrete symbols (`ScoreDetails`, `score_level_fit`; `VerificationResult`, `VerificationViolation`, `verify_selection`; `RenderArtifacts`, `render_and_package`, `selection_to_context`, `render_resume_tex`, `compile_latex_tex`, `escape_latex`).
6. **`Tasks & Acceptance` (Task 6) & `Verification`:** Explicitly assign test coverage (`tests/test_multi_agent.py` for `E01-REQ-01..03`, `E01-REQ-08`, and `INV-03` Gate A/B `interrupt(...)` pause/resume with `AgentTrace` checkpointer serialization; `tests/test_robustness.py` for `E01-REQ-04`).

### Decisions Recorded

- Change 1 (`base.py` `traces` reducer): **Applied**
- Change 2 (`packager` single `AgentTrace` in `render_and_draft`): **Applied**
- Change 3 (`auditor` owns `repair_attempts >= max_repair_attempts` and `export_blocked = True`; `supervisor` branches on `verification.export_blocked`): **Applied**
- Change 4 (`LiteLLMClient` `call_logs` + read-only `last_call_trace` + `length`/JSON/`timeout` handling): **Applied**
- Change 5 (`Code Map` exact `__init__.py` files and exported symbols): **Applied**
- Change 6 (Task 6 test split + `INV-03` Gate A/B `interrupt(...)` checkpointer test): **Applied**

### Set Aside

- Removing `tests/test_multi_agent.py` from frontmatter `context:` (Assumption Audit #7) — *Ground:* `step-02-plan.md` requires copying the story's `context:` paths verbatim into plan frontmatter.
- Changing `complete_structured()`'s return signature to `(result, trace_meta)` (Assumption Audit #2) — *Ground:* breaks existing callers and the `LLMClient` Protocol; `last_call_trace` as a read-only property over `call_logs[-1]` preserves the signature.
- Adding `python -m pytest -q` across the whole repo (Assumption Audit #7) — *Ground:* `tests/` currently has 0 `.py` files, so `tests/test_multi_agent.py` and `tests/test_robustness.py` are the full test suite.
 
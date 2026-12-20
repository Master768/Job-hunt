"""Shared state and handoff message schema for JobPilot multi-agent orchestration."""

import operator
from typing import Annotated, Any, TypedDict

from pydantic import BaseModel, Field

from jobpilot.core.schemas import AgentTrace


class AgentMessage(BaseModel):
    """Structured agent-to-agent handoff message recorded in graph state."""

    sender: str
    recipient: str
    summary: str
    payload_keys: list[str] = Field(default_factory=list)


class MultiAgentState(TypedDict, total=False):
    master_resume_path: str
    base_tex_path: str
    jd_text: str
    jd_link: str
    company: str
    location: str
    outputs_root: str
    rephrase: bool
    max_repair_attempts: int
    repair_attempts: int
    auditor_feedback: str | None
    parsed_jd: Any
    evaluation: Any
    selection: Any
    verification: Any
    artifacts: Any
    draft: Any
    gate_a_approved: bool
    gate_b_applied: bool
    tracker_record: Any
    messages: list[AgentMessage]
    traces: Annotated[list[AgentTrace], operator.add]


def llm_call_count(llm: Any) -> int | None:
    """Return len(llm.call_logs) when call_logs is a list, else None."""
    logs = getattr(llm, "call_logs", None)
    return len(logs) if isinstance(logs, list) else None


def build_agent_trace(
    agent_name: str,
    llm: Any = None,
    elapsed_ms: float = 0.0,
    deterministic: bool = False,
    prior_call_count: int | None = None,
) -> AgentTrace:
    """Build an AgentTrace from LLMClient.last_call_trace or deterministic defaults."""
    measured_ms = round(max(0.0, elapsed_ms), 2)
    current_calls = llm_call_count(llm)
    no_new_llm_call = (
        prior_call_count is not None
        and current_calls is not None
        and current_calls <= prior_call_count
    )
    if deterministic or llm is None or no_new_llm_call:
        return AgentTrace(
            agent_name=agent_name,
            model_used="deterministic" if (deterministic or no_new_llm_call) else "none",
            finish_reason="stop",
            retries=0,
            cache_hit=False,
            latency_ms=measured_ms,
        )

    trace_meta = getattr(llm, "last_call_trace", None)
    if isinstance(trace_meta, dict):
        raw_latency = trace_meta.get("latency_ms")
        latency = float(raw_latency) if isinstance(raw_latency, (int, float)) else measured_ms
        return AgentTrace(
            agent_name=agent_name,
            model_used=str(
                trace_meta.get("model_used")
                or getattr(llm, "last_used_model", None)
                or type(llm).__name__
            ),
            finish_reason=(
                str(trace_meta["finish_reason"])
                if trace_meta.get("finish_reason") is not None
                else "stop"
            ),
            retries=int(trace_meta.get("retries", 0) or 0),
            cache_hit=bool(trace_meta.get("cache_hit", False)),
            latency_ms=round(max(0.0, latency), 2),
        )

    model_used = (
        getattr(llm, "last_used_model", None)
        or getattr(llm, "model", None)
        or type(llm).__name__
    )
    return AgentTrace(
        agent_name=agent_name,
        model_used=str(model_used),
        finish_reason="stop",
        retries=0,
        cache_hit=False,
        latency_ms=measured_ms,
    )

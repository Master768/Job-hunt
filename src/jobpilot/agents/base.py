"""Shared state and handoff message schema for JobPilot multi-agent orchestration."""

from typing import Any, TypedDict

from pydantic import BaseModel, Field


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

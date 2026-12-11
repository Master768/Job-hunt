"""Milestone 6: LangGraph human-in-the-loop workflow (delegates to multi-agent supervisor)."""

from typing import Any

from jobpilot.agents.base import MultiAgentState
from jobpilot.agents.supervisor import build_multi_agent_graph
from jobpilot.llm.client import LLMClient
from jobpilot.matchers.semantic import SemanticMatcher
from jobpilot.tracker import ApplicationTracker

JobPilotState = MultiAgentState


def build_jobpilot_graph(
    tracker: ApplicationTracker,
    llm: LLMClient | None = None,
    semantic_matcher: SemanticMatcher | None = None,
) -> Any:
    """Build the multi-agent LangGraph state machine with Approval Gate A and Approval Gate B."""
    return build_multi_agent_graph(
        tracker=tracker,
        llm=llm,
        semantic_matcher=semantic_matcher,
    )

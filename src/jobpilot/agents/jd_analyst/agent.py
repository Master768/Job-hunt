"""JD Analyst Agent: extracts structured requirements and runs keyword backstop."""

from typing import Any

from jobpilot.agents.base import AgentMessage, MultiAgentState
from jobpilot.agents.jd_analyst.parser import parse_jd
from jobpilot.core.llm.client import LLMClient


class JDAnalystAgent:
    """Parses raw job descriptions into structured ParsedJD contracts."""

    name = "JDAnalystAgent"

    def __init__(self, llm: LLMClient | None = None) -> None:
        self.llm = llm

    def run(self, state: MultiAgentState) -> dict[str, Any]:
        parsed = parse_jd(state["jd_text"], self.llm)  # type: ignore[arg-type]
        msgs = list(state.get("messages", []))
        msgs.append(
            AgentMessage(
                sender=self.name,
                recipient="EvidenceJudgeAgent",
                summary=(
                    f"Parsed '{parsed.title}' ({len(parsed.must_have_skills)} must-haves, "
                    f"{len(parsed.nice_to_have_skills)} nice-to-haves, "
                    f"{len(parsed.responsibilities)} responsibilities)."
                ),
                payload_keys=["parsed_jd"],
            )
        )
        return {"parsed_jd": parsed, "messages": msgs}

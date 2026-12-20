"""Multi-agent orchestration package for JobPilot."""

from jobpilot.agents.auditor import (
    FactCheckAuditorAgent,
    VerificationResult,
    VerificationViolation,
    verify_selection,
)
from jobpilot.agents.base import AgentMessage, MultiAgentState, build_agent_trace
from jobpilot.agents.evidence_judge import (
    EvidenceJudgeAgent,
    ScoreDetails,
    check_parse_sanity,
    compute_detailed_scores,
    compute_scores,
    score_level_fit,
)
from jobpilot.agents.jd_analyst.agent import JDAnalystAgent
from jobpilot.agents.packager import (
    PackagerOutreachAgent,
    RenderArtifacts,
    compile_latex_tex,
    escape_latex,
    render_and_package,
    render_resume_tex,
    selection_to_context,
)
from jobpilot.agents.strategist.agent import ResumeStrategistAgent
from jobpilot.agents.supervisor import build_multi_agent_graph
from jobpilot.core.schemas import AgentTrace

__all__ = [
    "AgentMessage",
    "AgentTrace",
    "EvidenceJudgeAgent",
    "FactCheckAuditorAgent",
    "JDAnalystAgent",
    "MultiAgentState",
    "PackagerOutreachAgent",
    "RenderArtifacts",
    "ResumeStrategistAgent",
    "ScoreDetails",
    "VerificationResult",
    "VerificationViolation",
    "build_agent_trace",
    "build_multi_agent_graph",
    "check_parse_sanity",
    "compile_latex_tex",
    "compute_detailed_scores",
    "compute_scores",
    "escape_latex",
    "render_and_package",
    "render_resume_tex",
    "score_level_fit",
    "selection_to_context",
    "verify_selection",
]

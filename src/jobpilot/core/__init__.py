"""Core schemas, configuration, and LLM client interfaces for JobPilot."""

from jobpilot.core.llm.client import AllModelsFailedError, LiteLLMClient, LLMClient
from jobpilot.core.schemas import (
    AgentTrace,
    AreaScores,
    EvaluateRequest,
    EvaluationReport,
    EvidenceJudgment,
    KeywordMatch,
    LLMEvidenceOutput,
    MatchedItem,
    MissingItem,
    ParsedJD,
    ResumeBullet,
    ResumeDocument,
    SemanticMatch,
    SeniorityLevel,
    Verdict,
)

__all__ = [
    "AgentTrace",
    "AllModelsFailedError",
    "AreaScores",
    "EvaluateRequest",
    "EvaluationReport",
    "EvidenceJudgment",
    "KeywordMatch",
    "LLMEvidenceOutput",
    "LiteLLMClient",
    "LLMClient",
    "MatchedItem",
    "MissingItem",
    "ParsedJD",
    "ResumeBullet",
    "ResumeDocument",
    "SemanticMatch",
    "SeniorityLevel",
    "Verdict",
]

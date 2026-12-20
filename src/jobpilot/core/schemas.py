"""Pydantic schemas for the JobPilot resume-vs-JD evaluator."""

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class SeniorityLevel(str, Enum):
    INTERN = "intern"
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    STAFF = "staff"
    PRINCIPAL = "principal"
    MANAGER = "manager"
    UNKNOWN = "unknown"


class Verdict(str, Enum):
    APPLY = "apply"
    TAILOR_FIRST = "tailor first"
    SKIP = "skip"
    PARSE_SUSPECT = "parse suspect"


class ResumeBullet(BaseModel):
    """A single bullet or line item extracted from a resume."""

    id: str
    section: str
    text: str


class ResumeDocument(BaseModel):
    """Canonical representation of a parsed resume."""

    raw_text: str
    bullets: list[ResumeBullet] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    inferred_seniority: SeniorityLevel = SeniorityLevel.UNKNOWN


class ParsedJD(BaseModel):
    """Structured job description extracted by the JD parser."""

    title: str
    company: str | None = None
    must_have_skills: list[str] = Field(default_factory=list)
    nice_to_have_skills: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    seniority: SeniorityLevel = SeniorityLevel.UNKNOWN


class KeywordMatch(BaseModel):
    """Result of matching a single JD skill against the resume."""

    jd_skill: str
    canonical_skill: str
    matched: bool
    match_type: Literal["exact", "normalized", "none"] = "none"
    matched_term: str | None = None


class SemanticMatch(BaseModel):
    """Best-matching resume bullet for a JD requirement via embeddings."""

    requirement: str
    best_bullet_id: str | None = None
    best_bullet_text: str | None = None
    similarity: float = Field(ge=0.0, le=1.0)


class LLMEvidenceOutput(BaseModel):
    """Raw structured output expected from the LLM evidence judge."""

    status: Literal["supported", "partial", "unsupported"] = "unsupported"
    supported: bool = False
    evidence_quote: str = ""
    reasoning: str = ""


class EvidenceJudgment(BaseModel):
    """Verified evidence judgment for a single JD requirement."""

    requirement: str
    category: Literal["must_have", "nice_to_have", "responsibility"]
    status: Literal["supported", "partial", "unsupported"] = "unsupported"
    supported: bool = False
    evidence_quote: str = ""
    reasoning: str = ""
    importance_weight: float = 1.0
    rejected_unverified_quote: bool = False
    keyword_only_downgrade: bool = False

    @property
    def credit(self) -> float:
        if self.status == "supported":
            return 1.0
        if self.status == "partial":
            return 0.5
        return 0.0


class AreaScores(BaseModel):
    """Per-area weighted scores summing to overall_score (0-100)."""

    must_haves: float = Field(ge=0.0, le=45.0)
    nice_to_haves: float = Field(ge=0.0, le=15.0)
    project_relevance: float = Field(ge=0.0, le=25.0)
    level_fit: float = Field(ge=0.0, le=15.0)


class MatchedItem(BaseModel):
    """A JD requirement supported (fully or partially) by verified resume evidence."""

    requirement: str
    category: Literal["must_have", "nice_to_have", "responsibility"]
    feeds_into_area: Literal["must_haves", "nice_to_haves", "project_relevance"]
    status: Literal["supported", "partial"] = "supported"
    evidence_quote: str
    reasoning: str
    similarity: float | None = None


class MissingItem(BaseModel):
    """An unsupported JD requirement categorized as hidden vs real gap."""

    requirement: str
    category: Literal["must_have", "nice_to_have", "responsibility"]
    feeds_into_area: Literal["must_haves", "nice_to_haves", "project_relevance"]
    gap_type: Literal["present_but_not_shown", "real_gap"]
    closest_resume_text: str | None = None
    similarity: float = 0.0


class EvaluationReport(BaseModel):
    """Final resume-vs-JD evaluation report."""

    job_title: str
    company: str | None = None
    model_name: str = ""
    config_snapshot: dict[str, Any] = Field(default_factory=dict)
    sanity_warning: str | None = None
    overall_score: float = Field(ge=0.0, le=100.0)
    weights_sum: float = 100.0
    must_have_coverage: float = Field(ge=0.0, le=1.0, default=1.0)
    coverage_multiplier: float = Field(ge=0.0, le=1.0, default=1.0)
    unscaled_area_scores: AreaScores | None = None
    area_scores: AreaScores
    verdict: Verdict
    matched_items: list[MatchedItem] = Field(default_factory=list)
    missing_present_not_shown: list[MissingItem] = Field(default_factory=list)
    missing_real_gaps: list[MissingItem] = Field(default_factory=list)
    top_edits: list[str] = Field(default_factory=list, max_length=4)
    markdown_summary: str = ""


class EvaluateRequest(BaseModel):
    """FastAPI request payload for POST /evaluate."""

    resume_text: str | None = None
    resume_path: str | None = None
    jd_text: str | None = None
    jd_url: str | None = None


class AgentTrace(BaseModel):
    """Per-agent execution telemetry recorded in MultiAgentState."""

    agent_name: str
    model_used: str
    finish_reason: str | None = None
    retries: int = 0
    cache_hit: bool = False
    latency_ms: float = Field(default=0.0, ge=0.0)

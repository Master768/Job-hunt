"""Configuration loaders for scoring weights, thresholds, and skill synonyms."""

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

DEFAULT_CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


class ScoringWeights(BaseModel):
    must_haves: float = 45.0
    nice_to_haves: float = 15.0
    project_relevance: float = 25.0
    level_fit: float = 15.0

    @property
    def total(self) -> float:
        return round(
            self.must_haves + self.nice_to_haves + self.project_relevance + self.level_fit,
            4,
        )


class RequirementWeights(BaseModel):
    must_have: float = 1.0
    preferred_or_basic: float = 0.5


class CoverageScaling(BaseModel):
    floor: float = 0.5
    slope: float = 0.5
    hard_skip_must_have_coverage: float = 0.3333


class ScoringThresholds(BaseModel):
    semantic_present_not_shown: float = 0.45
    verdict_apply: float = 75.0
    verdict_tailor_first: float = 50.0


class SelectionScoringConfig(BaseModel):
    tag_overlap_weight: float = 0.45
    embedding_similarity_weight: float = 0.45
    recency_bonus_weight: float = 0.10
    diversity_similarity_threshold: float = 0.78
    diversity_penalty: float = 0.30
    candidate_bullets_per_project: int = 5
    min_bullets_per_project: int = 2


class ScoringConfig(BaseModel):
    weights: ScoringWeights = Field(default_factory=ScoringWeights)
    requirement_weights: RequirementWeights = Field(default_factory=RequirementWeights)
    scaling: CoverageScaling = Field(default_factory=CoverageScaling)
    thresholds: ScoringThresholds = Field(default_factory=ScoringThresholds)
    selection: SelectionScoringConfig = Field(default_factory=SelectionScoringConfig)


def load_scoring_config(path: Path | None = None) -> ScoringConfig:
    """Load scoring weights and thresholds from YAML."""
    target = path or (DEFAULT_CONFIG_DIR / "scoring.yaml")
    if not target.exists():
        return ScoringConfig()
    data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    return ScoringConfig.model_validate(data)


def load_synonyms(path: Path | None = None) -> dict[str, list[str]]:
    """Load canonical skill -> alias list mapping from YAML."""
    target = path or (DEFAULT_CONFIG_DIR / "synonyms.yaml")
    if not target.exists():
        return {}
    data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    raw = data.get("synonyms", {})
    return {str(k): [str(v) for v in vals] for k, vals in raw.items()}


class LLMConfig(BaseModel):
    default_model: str = "openrouter/google/gemini-2.5-flash"
    fallback_models: list[str] = Field(
        default_factory=lambda: [
            "openrouter/openai/gpt-4o-mini",
            "openrouter/anthropic/claude-3.5-haiku",
        ]
    )
    temperature: float = 0.0
    max_tokens: int = 2048
    max_retries: int = 2
    openrouter_models_url: str = "https://openrouter.ai/api/v1/models"


def load_llm_config(path: Path | None = None) -> LLMConfig:
    """Load LLM model, fallback list, and runtime defaults from config/llm.yaml + env vars."""
    target = path or (DEFAULT_CONFIG_DIR / "llm.yaml")
    data = (
        yaml.safe_load(target.read_text(encoding="utf-8")) or {}
        if target.exists()
        else {}
    )
    cfg = LLMConfig.model_validate(data)
    if env_model := os.getenv("JOBPILOT_LLM_MODEL"):
        cfg.default_model = env_model.strip()
    if env_fallbacks := os.getenv("JOBPILOT_LLM_FALLBACK_MODELS"):
        cfg.fallback_models = [m.strip() for m in env_fallbacks.split(",") if m.strip()]
    return cfg

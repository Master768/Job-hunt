"""Strict Pydantic models and validator for master_resume.yaml."""

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator


class ProfileLinks(BaseModel):
    linkedin: str | None = None
    github: str | None = None
    portfolio: str | None = None


class Profile(BaseModel):
    name: str
    email: str
    phone: str
    links: ProfileLinks = Field(default_factory=ProfileLinks)
    title_options: list[str] = Field(min_length=1)


class SummaryFact(BaseModel):
    id: str
    text: str
    tags: list[str] = Field(default_factory=list)


class EducationEntry(BaseModel):
    id: str
    institution: str
    degree: str
    cgpa: str | None = None
    dates: str
    location: str


class ProjectBullet(BaseModel):
    id: str
    text: str
    tags: list[str] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)


class ProjectEntry(BaseModel):
    id: str
    name: str
    dates: str
    links: dict[str, str] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    skills_demonstrated: list[str] = Field(default_factory=list)
    bullets: list[ProjectBullet] = Field(default_factory=list)


class SkillEntry(BaseModel):
    name: str
    category: str
    tags: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    needs_evidence: bool = False


class BulletsPerProject(BaseModel):
    first: int = Field(default=4, ge=1)
    others: int = Field(default=3, ge=1)


class SelectionConfig(BaseModel):
    top_projects: int = Field(default=3, ge=1)
    bullets_per_project: BulletsPerProject = Field(default_factory=BulletsPerProject)
    max_skills_per_category: int = Field(default=8, ge=1)
    one_page_required: bool = True


class MasterResume(BaseModel):
    """Validated master_resume.yaml schema."""

    profile: Profile
    summary_facts: list[SummaryFact] = Field(default_factory=list)
    education: list[EducationEntry] = Field(default_factory=list)
    projects: list[ProjectEntry] = Field(default_factory=list)
    skills: list[SkillEntry] = Field(default_factory=list)
    selection_config: SelectionConfig = Field(default_factory=SelectionConfig)

    @model_validator(mode="after")
    def _validate_skill_evidence_project_ids(self) -> "MasterResume":
        known_ids = {p.id for p in self.projects}
        unknown: list[str] = []
        for skill in self.skills:
            for proj_id in skill.evidence:
                if proj_id not in known_ids:
                    unknown.append(f"{skill.name} -> {proj_id}")
        if unknown:
            raise ValueError(
                f"Unknown project id(s) in skills[*].evidence: {', '.join(unknown)}"
            )
        return self


def load_master_resume(path: Path) -> MasterResume:
    """Load and strictly validate master_resume.yaml (read-only)."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return MasterResume.model_validate(data)

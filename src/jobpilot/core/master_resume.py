"""Strict Pydantic models and validator for master_resume.yaml."""

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator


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

    @field_validator("text")
    @classmethod
    def _non_empty_text(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Summary fact text must not be empty")
        return v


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

    @field_validator("text")
    @classmethod
    def _non_empty_text(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Bullet text must not be empty")
        return v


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


class CertificationEntry(BaseModel):
    id: str
    name: str
    issuer: str = ""
    dates: str = ""
    url: str | None = None
    tags: list[str] = Field(default_factory=list)


class AchievementEntry(BaseModel):
    id: str
    title: str
    description: str = ""
    dates: str = ""
    tags: list[str] = Field(default_factory=list)


class BulletsPerProject(BaseModel):
    first: int = Field(default=4, ge=1)
    others: int = Field(default=3, ge=1)


class SelectionConfig(BaseModel):
    top_projects: int = Field(default=3, ge=1)
    bullets_per_project: BulletsPerProject = Field(default_factory=BulletsPerProject)
    max_skills_per_category: int = Field(default=8, ge=1)
    max_certifications: int = Field(default=3, ge=0)
    max_achievements: int = Field(default=3, ge=0)
    one_page_required: bool = True


class MasterResume(BaseModel):
    """Validated master_resume.yaml schema."""

    profile: Profile
    summary_facts: list[SummaryFact] = Field(default_factory=list)
    education: list[EducationEntry] = Field(min_length=1)
    projects: list[ProjectEntry] = Field(min_length=1)
    skills: list[SkillEntry] = Field(min_length=1)
    certifications: list[CertificationEntry] = Field(default_factory=list)
    achievements: list[AchievementEntry] = Field(default_factory=list)
    selection_config: SelectionConfig = Field(default_factory=SelectionConfig)

    @model_validator(mode="after")
    def _validate_integrity(self) -> "MasterResume":
        seen_projects: set[str] = set()
        dup_projects: list[str] = []
        seen_bullets: set[str] = set()
        dup_bullets: list[str] = []

        for proj in self.projects:
            if proj.id in seen_projects:
                dup_projects.append(proj.id)
            seen_projects.add(proj.id)
            for bullet in proj.bullets:
                if bullet.id in seen_bullets:
                    dup_bullets.append(bullet.id)
                seen_bullets.add(bullet.id)

        if dup_projects:
            raise ValueError(f"Duplicate project id(s): {', '.join(dup_projects)}")
        if dup_bullets:
            raise ValueError(f"Duplicate bullet id(s): {', '.join(dup_bullets)}")

        unknown: list[str] = []
        inconsistent: list[str] = []
        for skill in self.skills:
            if skill.needs_evidence and skill.evidence:
                inconsistent.append(f"{skill.name} (needs_evidence=true but has evidence)")
            elif not skill.needs_evidence and not skill.evidence:
                inconsistent.append(f"{skill.name} (needs_evidence=false but evidence is empty)")
            for proj_id in skill.evidence:
                if proj_id not in seen_projects:
                    unknown.append(f"{skill.name} -> {proj_id}")
        if inconsistent:
            raise ValueError(
                f"Inconsistent skill evidence flags: {', '.join(inconsistent)}"
            )
        if unknown:
            raise ValueError(
                f"Unknown project id(s) in skills[*].evidence: {', '.join(unknown)}"
            )
        return self


def load_master_resume(path: Path) -> MasterResume:
    """Load and strictly validate master_resume.yaml (read-only)."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return MasterResume.model_validate(data)

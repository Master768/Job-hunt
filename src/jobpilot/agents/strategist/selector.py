"""Milestone 3: Selection engine for projects, bullets, skills, title, and summary."""

import re
from collections import OrderedDict
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from jobpilot.agents.evidence_judge.matchers.semantic import SemanticMatcher
from jobpilot.core.config import ScoringConfig, load_scoring_config
from jobpilot.core.llm.client import LLMClient
from jobpilot.core.master_resume import MasterResume, ProjectBullet, ProjectEntry, SummaryFact
from jobpilot.core.normalizer import SkillNormalizer
from jobpilot.core.schemas import ParsedJD

_NUMBER_RE = re.compile(r"\b\d+(?:[.,:/-]\d+)*(?:[KkMmBb%]|\+)?")


class SelectedBullet(BaseModel):
    id: str
    original_text: str
    text: str
    score: float
    tag_overlap: float
    embedding_similarity: float
    reason: str
    rephrased: bool = False
    rephrase_rejected: bool = False


class SelectedProject(BaseModel):
    id: str
    name: str
    dates: str
    links: dict[str, str] = Field(default_factory=dict)
    score: float
    tag_overlap: float
    embedding_similarity: float
    recency_bonus: float
    diversity_penalty_applied: float = 0.0
    reason: str
    bullets: list[SelectedBullet] = Field(default_factory=list)


class SelectedSkillGroup(BaseModel):
    category: str
    skills: list[str] = Field(default_factory=list)
    jd_matched_skills: list[str] = Field(default_factory=list)


class DroppedSkill(BaseModel):
    name: str
    category: str
    reason: Literal["needs_evidence", "category cap", "page fit"]


class SelectedCredential(BaseModel):
    id: str
    text: str
    score: float
    reason: str


class SelectionReport(BaseModel):
    job_title: str
    chosen_title: str
    summary: str
    summary_fact_ids: list[str] = Field(default_factory=list)
    projects: list[SelectedProject] = Field(default_factory=list)
    skill_groups: list[SelectedSkillGroup] = Field(default_factory=list)
    certifications: list[SelectedCredential] = Field(default_factory=list)
    achievements: list[SelectedCredential] = Field(default_factory=list)
    dropped_skills: list[DroppedSkill] = Field(default_factory=list)
    skill_gaps: list[str] = Field(default_factory=list)
    rephrasing_enabled: bool = False
    markdown_summary: str = ""


class _LLMSummaryOutput(BaseModel):
    summary: str


class _LLMRephraseOutput(BaseModel):
    text: str


def _jd_token_set(parsed_jd: ParsedJD, normalizer: SkillNormalizer) -> set[str]:
    raw_terms = [
        *parsed_jd.must_have_skills,
        *parsed_jd.nice_to_have_skills,
        *parsed_jd.keywords,
    ]
    tokens: set[str] = set()
    for term in raw_terms:
        canon = normalizer.normalize(term)
        tokens.add(canon)
        tokens.update(normalizer.aliases_for(term))
        for word in re.findall(r"[a-z0-9+#.-]+", term.lower()):
            if len(word) > 1:
                tokens.add(normalizer.normalize(word))
    for resp in parsed_jd.responsibilities:
        for word in re.findall(r"[a-z0-9+#.-]+", resp.lower()):
            if len(word) > 2:
                tokens.add(normalizer.normalize(word))
    return tokens


def _tag_overlap_score(tags: list[str], jd_tokens: set[str], normalizer: SkillNormalizer) -> float:
    if not tags or not jd_tokens:
        return 0.0
    hits = 0
    for tag in tags:
        norm_tag = normalizer.normalize(tag)
        aliases = normalizer.aliases_for(tag)
        if norm_tag in jd_tokens or (aliases & jd_tokens):
            hits += 1
    return round(hits / len(tags), 4)


def _recency_score(dates: str) -> float:
    if "present" in dates.lower():
        return 1.0
    years = [int(y) for y in re.findall(r"\b(20\d{2})\b", dates)]
    if not years:
        return 0.5
    latest = max(years)
    # Map 2020..2027 into [0.2, 1.0]
    return round(max(0.2, min(1.0, 0.2 + 0.8 * (latest - 2020) / 7.0)), 4)


def _project_similarity(a: ProjectEntry, b: ProjectEntry, vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    tags_a = {t.lower() for t in (*a.tags, *a.skills_demonstrated)}
    tags_b = {t.lower() for t in (*b.tags, *b.skills_demonstrated)}
    jaccard = len(tags_a & tags_b) / len(tags_a | tags_b) if (tags_a or tags_b) else 0.0
    cos = float(np.clip(vec_a @ vec_b, 0.0, 1.0))
    return 0.5 * jaccard + 0.5 * cos


def verify_rephrase_preserves_facts(
    bullet: ProjectBullet, candidate_text: str
) -> tuple[bool, list[str]]:
    """Programmatically verify every number, metric, and tool in bullet remains in candidate_text."""
    missing: list[str] = []
    cand_lower = candidate_text.lower()

    for num in _NUMBER_RE.findall(bullet.text):
        if num not in candidate_text:
            missing.append(f"number:{num}")

    for metric in bullet.metrics:
        # Check either full metric string or its numeric core
        if metric.lower() not in cand_lower:
            nums = _NUMBER_RE.findall(metric)
            if not nums or any(n not in candidate_text for n in nums):
                missing.append(f"metric:{metric}")

    src_lower = bullet.text.lower()
    for tool in bullet.tools:
        if tool.lower() in src_lower and tool.lower() not in cand_lower:
            missing.append(f"tool:{tool}")

    return (len(missing) == 0), missing


def _rephrase_bullet_if_enabled(
    bullet: ProjectBullet,
    parsed_jd: ParsedJD,
    llm: LLMClient | None,
    rephrase: bool,
) -> tuple[str, bool, bool]:
    """Return (final_text, rephrased, rephrase_rejected)."""
    if not rephrase or llm is None:
        return bullet.text, False, False

    system_prompt = (
        "You lightly tailor a single resume bullet to match a job description's terminology.\n"
        "STRICT RULES:\n"
        "- Keep EVERY number, percentage, metric, and tool name identical.\n"
        "- Do NOT add any new tools, numbers, or claims.\n"
        "- Keep it to one concise sentence."
    )
    user_prompt = (
        f"Target Role: {parsed_jd.title}\n"
        f"JD Keywords: {', '.join(parsed_jd.keywords[:12])}\n"
        f"Original Bullet: {bullet.text}\n"
        f"Required Tools to Preserve: {', '.join(bullet.tools)}\n"
        f"Required Metrics to Preserve: {', '.join(bullet.metrics)}"
    )
    out = llm.complete_structured(system_prompt, user_prompt, _LLMRephraseOutput)
    ok, _ = verify_rephrase_preserves_facts(bullet, out.text)
    if not ok or not out.text.strip():
        return bullet.text, False, True
    return out.text.strip(), (out.text.strip() != bullet.text.strip()), False


def _pick_closest_title(
    title_options: list[str], jd_title: str, sem: SemanticMatcher
) -> str:
    if len(title_options) == 1:
        return title_options[0]
    vecs = sem._encode([jd_title, *title_options])
    jd_vec = vecs[0]
    best_idx = 0
    best_score = -1.0
    for i, _ in enumerate(title_options):
        sim = float(jd_vec @ vecs[i + 1])
        if sim > best_score:
            best_score = sim
            best_idx = i
    return title_options[best_idx]


BANNED_SUMMARY_PHRASES: tuple[str, ...] = (
    "experienced in",
    "extensive experience",
    "production",
)


def contains_banned_phrase(text: str) -> str | None:
    """Return the first banned summary phrase found (case-insensitive), or None."""
    low = text.lower()
    for phrase in BANNED_SUMMARY_PHRASES:
        if re.search(rf"\b{re.escape(phrase)}\b", low):
            return phrase
    return None


def _verify_summary_against_facts(summary: str, facts: list[SummaryFact]) -> bool:
    """Ensure summary has no banned phrases and every number comes from the selected facts."""
    if contains_banned_phrase(summary) is not None:
        return False
    combined = " ".join(f.text for f in facts)
    fact_nums = set(_NUMBER_RE.findall(combined))
    return all(num in fact_nums for num in _NUMBER_RE.findall(summary))


SUMMARY_SYSTEM_PROMPT = """You are an expert technical recruiter and ATS optimization specialist.
Write a tailored Professional Summary for a resume using ONLY the candidate's facts provided, aligned to the target role and JD keywords.

Hard Constraints:
1. Zero Fabrication: Use ONLY skills, tools, degrees, projects, and metrics explicitly present in the candidate facts. Never invent experience, years of work, or missing tools.
2. No Copy-Paste Fragments: Synthesize achievements into clean, natural prose. Never stitch raw bullets together or leave incomplete clauses.
3. JD Alignment & Framing: Prioritize experiences and metrics that directly prove the JD's top 3-4 requirements. Omit or reframe details that contradict the JD.
4. ATS Keyword Integration: Naturally weave in exact high-priority JD keywords ONLY where truthfully supported by the facts.
5. Format & Length:
   - Exactly 3 sentences, 50-65 words total.
   - Single paragraph, plain text only (no bullets, no markdown bolding, no first-person pronouns like "I" or "my").
   - Complete, grammatically polished sentences; avoid buzzwords ("passionate", "hardworking", "results-driven") and banned phrases ("experienced in", "extensive experience").

Required 3-Sentence Structure:
- Sentence 1 (Identity + Core Stack): Target role title + degree/education status + core stack matching the JD.
- Sentence 2 (Strongest Quantified Proof): 1-2 highest-impact, JD-relevant achievements with exact metrics from the facts.
- Sentence 3 (Breadth + Value Prop): Supporting JD-relevant capabilities showing readiness to contribute."""


def _build_summary(
    facts: list[SummaryFact],
    chosen_title: str,
    parsed_jd: ParsedJD,
    jd_query: str,
    jd_tokens: set[str],
    top_project_tags: list[str],
    sem: SemanticMatcher,
    normalizer: SkillNormalizer,
    sel_cfg: object,
    llm: LLMClient | None,
    summary_override: str | None = None,
) -> tuple[str, list[str]]:
    if not facts:
        if summary_override and summary_override.strip():
            return summary_override.strip(), []
        return f"Seeking {parsed_jd.title} roles.", []

    fact_texts = [f.text for f in facts]
    vecs = sem._encode([jd_query, *fact_texts])
    jd_vec = vecs[0]
    top_proj_tokens = {normalizer.normalize(t) for t in top_project_tags}

    scored_facts: list[tuple[float, SummaryFact]] = []
    tag_w = getattr(sel_cfg, "tag_overlap_weight", 0.45)
    emb_w = getattr(sel_cfg, "embedding_similarity_weight", 0.45)
    for i, fact in enumerate(facts):
        tag_ov = _tag_overlap_score(fact.tags, jd_tokens, normalizer)
        cos = float(np.clip(jd_vec @ vecs[i + 1], 0.0, 1.0))
        proj_align = _tag_overlap_score(fact.tags, top_proj_tokens, normalizer)
        scored_facts.append((tag_w * tag_ov + emb_w * cos + 0.15 * proj_align, fact))

    scored_facts.sort(key=lambda x: x[0], reverse=True)
    ordered_facts = [f for _, f in scored_facts[:4]]
    fact_ids = [f.id for f in ordered_facts]

    if summary_override and summary_override.strip():
        override_clean = " ".join(summary_override.strip().split())
        if _verify_summary_against_facts(override_clean, facts):
            return override_clean, fact_ids

    if llm is not None:
        facts_block = "\n".join(f"- [{f.id}] {f.text}" for f in ordered_facts)
        must_haves = ", ".join(parsed_jd.must_have_skills[:8])
        nice_haves = ", ".join(parsed_jd.nice_to_have_skills[:6])
        user_prompt = (
            f"Target Role: {parsed_jd.title}\n"
            f"Candidate Title: {chosen_title}\n"
            f"JD Must-Haves: {must_haves}\n"
            f"JD Nice-to-Haves: {nice_haves}\n"
            f"Candidate Facts:\n{facts_block}"
        )
        res = llm.complete_structured(SUMMARY_SYSTEM_PROMPT, user_prompt, _LLMSummaryOutput)
        candidate = " ".join(res.summary.strip().split())
        if candidate and _verify_summary_against_facts(candidate, ordered_facts):
            return candidate, fact_ids

    # Deterministic 3-sentence fallback (~50-65 words)
    sentences: list[str] = []
    for idx, fact in enumerate(ordered_facts[:3]):
        txt = fact.text.strip().rstrip(".")
        if idx == 0:
            if "student" in txt.lower():
                sentences.append(f"{chosen_title} ({txt}).")
            else:
                sentences.append(f"{chosen_title} who {txt}.")
        else:
            sentences.append((txt[0].upper() + txt[1:] if txt else txt) + ".")
    return " ".join(sentences), fact_ids


def _render_selection_markdown(report: SelectionReport) -> str:
    lines: list[str] = [
        f"# Selection Report: {report.job_title}",
        "",
        f"**Chosen Title:** {report.chosen_title}  ",
        f"**Rephrasing Enabled:** {report.rephrasing_enabled}",
        "",
        "## Tailored Summary",
        report.summary,
        f"*Facts used:* {', '.join(report.summary_fact_ids)}",
        "",
        "## Selected Projects & Bullets",
    ]
    for p in report.projects:
        lines.append(
            f"### {p.name} ({p.dates}) — score={p.score:.3f} "
            f"[tags={p.tag_overlap:.2f}, sim={p.embedding_similarity:.2f}, recency={p.recency_bonus:.2f}]"
        )
        lines.append(f"*Reason:* {p.reason}")
        for b in p.bullets:
            flags = []
            if b.rephrased:
                flags.append("rephrased")
            if b.rephrase_rejected:
                flags.append("rephrase_rejected->original")
            flag_str = f" [{' '.join(flags)}]" if flags else ""
            lines.append(f"- ({b.score:.3f}{flag_str}) {b.text}")
        lines.append("")

    lines.append("## Selected Skills (Verified Evidence Only)")
    for grp in report.skill_groups:
        lines.append(f"- **{grp.category}:** {', '.join(grp.skills)}")

    lines.extend(["", "## Skills Dropped"])
    if report.dropped_skills:
        for ds in report.dropped_skills:
            lines.append(f"- **{ds.name}** ({ds.category}) — `{ds.reason}`")
    else:
        lines.append("- None.")

    lines.extend(["", "## Skill Gaps (Never Added)"])
    if report.skill_gaps:
        for g in report.skill_gaps:
            lines.append(f"- {g}")
    else:
        lines.append("- None.")
    return "\n".join(lines)


def select_content(
    master: MasterResume,
    parsed_jd: ParsedJD,
    llm: LLMClient | None = None,
    semantic_matcher: SemanticMatcher | None = None,
    normalizer: SkillNormalizer | None = None,
    config: ScoringConfig | None = None,
    rephrase: bool = False,
    adaptive_fit: bool = False,
    summary_override: str | None = None,
) -> SelectionReport:
    """Milestone 3: deterministically score & select top projects, bullets, skills, title, and summary."""
    cfg = config or load_scoring_config()
    sel_cfg = cfg.selection
    norm = normalizer or SkillNormalizer()
    sem = semantic_matcher or SemanticMatcher()

    jd_tokens = _jd_token_set(parsed_jd, norm)
    jd_query = (
        f"{parsed_jd.title}. "
        f"Must have: {', '.join(parsed_jd.must_have_skills)}. "
        f"Nice to have: {', '.join(parsed_jd.nice_to_have_skills)}. "
        f"Responsibilities: {'; '.join(parsed_jd.responsibilities)}"
    )

    # Encode JD + projects + all bullets in one batch
    proj_texts = [
        f"{p.name}. Skills: {', '.join(p.skills_demonstrated)}. " + " ".join(b.text for b in p.bullets)
        for p in master.projects
    ]
    all_bullets: list[tuple[str, ProjectBullet]] = [
        (p.id, b) for p in master.projects for b in p.bullets
    ]
    bullet_texts = [b.text for _, b in all_bullets]

    vecs = sem._encode([jd_query, *proj_texts, *bullet_texts])
    jd_vec = vecs[0]
    proj_vecs = vecs[1 : 1 + len(master.projects)]
    bullet_vecs = vecs[1 + len(master.projects) :]

    bullet_vec_by_id = {b.id: bullet_vecs[i] for i, (_, b) in enumerate(all_bullets)}

    # Score every project
    project_candidates: list[tuple[float, float, float, float, int, ProjectEntry]] = []
    for idx, proj in enumerate(master.projects):
        all_tags = list(dict.fromkeys([*proj.tags, *proj.skills_demonstrated]))
        tag_ov = _tag_overlap_score(all_tags, jd_tokens, norm)
        emb_sim = float(np.clip(jd_vec @ proj_vecs[idx], 0.0, 1.0))
        recency = _recency_score(proj.dates)
        base_score = round(
            sel_cfg.tag_overlap_weight * tag_ov
            + sel_cfg.embedding_similarity_weight * emb_sim
            + sel_cfg.recency_bonus_weight * recency,
            4,
        )
        project_candidates.append((base_score, tag_ov, emb_sim, recency, idx, proj))

    # Select top_projects with diversity rule
    remaining = list(project_candidates)
    chosen_raw: list[tuple[float, float, float, float, float, int, ProjectEntry]] = []
    top_k = min(master.selection_config.top_projects, len(remaining))

    while len(chosen_raw) < top_k and remaining:
        diverse_pool: list[tuple[int, float, float]] = []
        similar_pool: list[tuple[int, float, float]] = []

        for pos, (base_s, _, _, _, orig_idx, cand) in enumerate(remaining):
            max_sim = 0.0
            for _, _, _, _, _, sel_idx, sel_proj in chosen_raw:
                sim = _project_similarity(cand, sel_proj, proj_vecs[orig_idx], proj_vecs[sel_idx])
                max_sim = max(max_sim, sim)
            if chosen_raw and max_sim >= sel_cfg.diversity_similarity_threshold:
                eff = round(base_s - sel_cfg.diversity_penalty, 4)
                similar_pool.append((pos, eff, sel_cfg.diversity_penalty))
            else:
                diverse_pool.append((pos, base_s, 0.0))

        pool = diverse_pool if diverse_pool else similar_pool
        best_pos, best_effective, best_penalty = max(pool, key=lambda x: x[1])

        base_s, tag_ov, emb_sim, recency, orig_idx, cand = remaining.pop(best_pos)
        chosen_raw.append((best_effective, tag_ov, emb_sim, recency, best_penalty, orig_idx, cand))

    # Select bullets per chosen project (adaptive_fit uses candidate_bullets_per_project, else 4/3/3)
    selected_projects: list[SelectedProject] = []
    for rank, (eff_score, tag_ov, emb_sim, recency, penalty, _, proj) in enumerate(chosen_raw):
        if adaptive_fit:
            bullet_limit = sel_cfg.candidate_bullets_per_project
        else:
            bullet_limit = (
                master.selection_config.bullets_per_project.first
                if rank == 0
                else master.selection_config.bullets_per_project.others
            )
        scored_bullets: list[tuple[float, float, float, ProjectBullet]] = []
        for b in proj.bullets:
            b_tags = list(dict.fromkeys([*b.tags, *b.tools]))
            b_tag_ov = _tag_overlap_score(b_tags, jd_tokens, norm)
            b_sim = float(np.clip(jd_vec @ bullet_vec_by_id[b.id], 0.0, 1.0))
            b_score = round(
                sel_cfg.tag_overlap_weight * b_tag_ov
                + sel_cfg.embedding_similarity_weight * b_sim
                + sel_cfg.recency_bonus_weight * recency,
                4,
            )
            scored_bullets.append((b_score, b_tag_ov, b_sim, b))

        scored_bullets.sort(key=lambda x: x[0], reverse=True)
        chosen_bullets: list[SelectedBullet] = []
        for b_score, b_tag_ov, b_sim, b in scored_bullets[:bullet_limit]:
            final_text, was_rephrased, was_rejected = _rephrase_bullet_if_enabled(
                b, parsed_jd, llm, rephrase
            )
            chosen_bullets.append(
                SelectedBullet(
                    id=b.id,
                    original_text=b.text,
                    text=final_text,
                    score=b_score,
                    tag_overlap=b_tag_ov,
                    embedding_similarity=round(b_sim, 4),
                    reason=f"tag_overlap={b_tag_ov:.2f}, sim={b_sim:.2f}",
                    rephrased=was_rephrased,
                    rephrase_rejected=was_rejected,
                )
            )

        selected_projects.append(
            SelectedProject(
                id=proj.id,
                name=proj.name,
                dates=proj.dates,
                links=proj.links,
                score=eff_score,
                tag_overlap=tag_ov,
                embedding_similarity=round(emb_sim, 4),
                recency_bonus=recency,
                diversity_penalty_applied=penalty,
                reason=(
                    f"Ranked #{rank + 1}: tag_overlap={tag_ov:.2f}, "
                    f"sim={emb_sim:.2f}, recency={recency:.2f}"
                    + (f", diversity_penalty=-{penalty:.2f}" if penalty else "")
                ),
                bullets=chosen_bullets,
            )
        )

    # Skills: verified only, JD-relevant first within category, capped per category
    jd_skill_norms = {
        norm.normalize(s) for s in (*parsed_jd.must_have_skills, *parsed_jd.nice_to_have_skills, *parsed_jd.keywords)
    }
    verified_norms: set[str] = set()
    grouped: OrderedDict[str, list[tuple[bool, int, str]]] = OrderedDict()
    dropped_skills: list[DroppedSkill] = []

    for order_idx, skill in enumerate(master.skills):
        if skill.needs_evidence or not skill.evidence:
            dropped_skills.append(
                DroppedSkill(name=skill.name, category=skill.category, reason="needs_evidence")
            )
            continue
        s_norm = norm.normalize(skill.name)
        verified_norms.add(s_norm)
        verified_norms.update(norm.aliases_for(skill.name))
        is_jd_match = bool((norm.aliases_for(skill.name) | {s_norm}) & jd_skill_norms)
        grouped.setdefault(skill.category, []).append((is_jd_match, order_idx, skill.name))

    cap = master.selection_config.max_skills_per_category
    skill_groups: list[SelectedSkillGroup] = []
    for cat, items in grouped.items():
        # JD-relevant first, preserving original order within each tier
        items.sort(key=lambda x: (not x[0], x[1]))
        capped = items[:cap]
        for _, _, overflow_name in items[cap:]:
            dropped_skills.append(
                DroppedSkill(name=overflow_name, category=cat, reason="category cap")
            )
        skill_groups.append(
            SelectedSkillGroup(
                category=cat,
                skills=[name for _, _, name in capped],
                jd_matched_skills=[name for matched, _, name in capped if matched],
            )
        )

    skill_gaps: list[str] = []
    for jd_skill in [*parsed_jd.must_have_skills, *parsed_jd.nice_to_have_skills]:
        aliases = norm.aliases_for(jd_skill) | {norm.normalize(jd_skill)}
        if not (aliases & verified_norms) and jd_skill not in skill_gaps:
            skill_gaps.append(jd_skill)

    chosen_title = _pick_closest_title(master.profile.title_options, parsed_jd.title, sem)
    top_proj_tags = (
        [*chosen_raw[0][6].tags, *chosen_raw[0][6].skills_demonstrated]
        if chosen_raw
        else []
    )
    summary_text, fact_ids = _build_summary(
        master.summary_facts,
        chosen_title,
        parsed_jd,
        jd_query,
        jd_tokens,
        top_proj_tags,
        sem,
        norm,
        sel_cfg,
        llm,
        summary_override=summary_override,
    )

    # Rank certifications & achievements by JD relevance (if user has many, keep most relevant)
    def _rank_credentials(items: list[tuple[str, str, list[str]]], cap_n: int) -> list[SelectedCredential]:
        if not items or cap_n <= 0:
            return []
        texts = [t for _, t, _ in items]
        q_vec = sem._encode([jd_query])[0]
        item_vecs = sem._encode(texts)
        sims = item_vecs @ q_vec
        scored: list[SelectedCredential] = []
        for idx, (cid, text, tags) in enumerate(items):
            overlap = _tag_overlap_score([*tags, *re.findall(r"[a-z0-9+#.-]+", text.lower())], jd_tokens, norm)
            sim = float(max(0.0, min(1.0, float(sims[idx])))) if idx < len(sims) else 0.0
            score = round(0.55 * overlap + 0.45 * sim, 4)
            scored.append(
                SelectedCredential(
                    id=cid,
                    text=text,
                    score=score,
                    reason=f"tag_overlap={overlap:.2f}, sim={sim:.2f}",
                )
            )
        scored.sort(key=lambda c: c.score, reverse=True)
        return scored[:cap_n]

    cert_items = [
        (
            c.id,
            f"{c.name}" + (f" — {c.issuer}" if c.issuer else "") + (f" ({c.dates})" if c.dates else ""),
            c.tags,
        )
        for c in master.certifications
    ]
    ach_items = [
        (
            a.id,
            f"{a.title}" + (f": {a.description}" if a.description else "") + (f" ({a.dates})" if a.dates else ""),
            a.tags,
        )
        for a in master.achievements
    ]
    selected_certs = _rank_credentials(cert_items, master.selection_config.max_certifications)
    selected_achs = _rank_credentials(ach_items, master.selection_config.max_achievements)

    report = SelectionReport(
        job_title=parsed_jd.title,
        chosen_title=chosen_title,
        summary=summary_text,
        summary_fact_ids=fact_ids,
        projects=selected_projects,
        skill_groups=skill_groups,
        certifications=selected_certs,
        achievements=selected_achs,
        dropped_skills=dropped_skills,
        skill_gaps=skill_gaps,
        rephrasing_enabled=rephrase,
    )
    report.markdown_summary = _render_selection_markdown(report)
    return report

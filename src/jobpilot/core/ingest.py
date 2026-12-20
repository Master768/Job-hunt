"""Multi-resume ingestion & deduplication into a grounded master_resume.yaml draft."""

import re
from pathlib import Path
from typing import Any

import yaml

from jobpilot.core.loaders import load_resume
from jobpilot.core.master_resume import load_master_resume
from jobpilot.core.normalizer import SkillNormalizer


def _token_set(text: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9+#.]+", text.lower()) if len(t) > 1}


def _is_duplicate_bullet(candidate: str, existing_bullets: list[str], threshold: float = 0.78) -> bool:
    cand_norm = re.sub(r"\s+", " ", candidate.strip().lower())
    cand_toks = _token_set(cand_norm)
    for ex in existing_bullets:
        ex_norm = re.sub(r"\s+", " ", ex.strip().lower())
        if cand_norm == ex_norm:
            return True
        ex_toks = _token_set(ex_norm)
        if cand_toks and ex_toks:
            jaccard = len(cand_toks & ex_toks) / len(cand_toks | ex_toks)
            if jaccard >= threshold:
                return True
    return False


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "item"


def _read_source_text(source: str) -> tuple[str, Path | None]:
    p = Path(source)
    if p.exists() and p.is_file():
        if p.suffix.lower() == ".pdf":
            try:
                from pypdf import PdfReader

                reader = PdfReader(str(p))
                return "\n".join(page.extract_text() or "" for page in reader.pages), p
            except Exception as exc:
                raise ValueError(f"Failed to read PDF {p}: {exc}") from exc
        return p.read_text(encoding="utf-8", errors="replace"), p
    return source, None


def ingest_resumes(
    sources: list[str],
    output_path: str | None = None,
    confirm_write: bool = False,
) -> dict[str, Any]:
    """Ingest and deduplicate 1+ resumes into a master_resume.yaml structure.

    Skills with no backing project bullet evidence are flagged ``needs_evidence: true`` (INV-02).
    Never writes to disk unless ``confirm_write=True`` and ``output_path`` is provided (INV-03, INV-05).
    """
    if not sources:
        raise ValueError("Provide at least one resume file path or raw text.")

    norm = SkillNormalizer()
    profile: dict[str, Any] = {
        "name": "Candidate Name",
        "email": "",
        "phone": "",
        "links": {},
        "title_options": ["Software Engineer"],
    }
    summary_facts: list[dict[str, Any]] = []
    education: list[dict[str, Any]] = []
    projects: list[dict[str, Any]] = []
    proj_by_id: dict[str, dict[str, Any]] = {}
    all_seen_bullets: list[str] = []
    deduped_count = 0
    raw_skills: list[tuple[str, str]] = []

    for idx, src in enumerate(sources):
        raw_text, path = _read_source_text(src)
        if path and path.suffix.lower() in {".yaml", ".yml"}:
            m = load_master_resume(path)
            if profile["name"] == "Candidate Name" and m.profile.name:
                profile = m.profile.model_dump(exclude_none=True)
            for sf in m.summary_facts:
                if not any(x["id"] == sf.id for x in summary_facts):
                    summary_facts.append(sf.model_dump())
            for ed in m.education:
                if not any(x["id"] == ed.id for x in education):
                    education.append(ed.model_dump(exclude_none=True))
            for proj in m.projects:
                target = proj_by_id.get(proj.id)
                if target is None:
                    p_dict = proj.model_dump(exclude_none=True)
                    p_dict["bullets"] = []
                    proj_by_id[proj.id] = p_dict
                    projects.append(p_dict)
                    target = p_dict
                for b in proj.bullets:
                    if _is_duplicate_bullet(b.text, all_seen_bullets):
                        deduped_count += 1
                        continue
                    all_seen_bullets.append(b.text)
                    target["bullets"].append(b.model_dump())
            for sk in m.skills:
                raw_skills.append((sk.name, sk.category))
            continue

        # Parse .tex / .txt / .md / .pdf via existing loader or plain-text line extraction
        if path and path.suffix.lower() in {".tex", ".txt"}:
            rdoc = load_resume(path)
            bullets_text = [b.text for b in rdoc.bullets]
            candidate_skills = rdoc.skills
        else:
            bullets_text = [
                ln.lstrip("-*• ").strip()
                for ln in raw_text.splitlines()
                if len(ln.strip()) >= 20 and not ln.strip().startswith("#")
            ]
            candidate_skills = []

        # Extract basic contact info if still default
        if not profile["email"]:
            em = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", raw_text)
            if em:
                profile["email"] = em.group(0)
        if not profile["phone"]:
            ph = re.search(r"\+?\d[\d\s\-()]{8,16}\d", raw_text)
            if ph:
                profile["phone"] = ph.group(0).strip()

        proj_id = _slug(path.stem if path else f"resume_{idx + 1}")
        if proj_id not in proj_by_id:
            p_dict = {
                "id": proj_id,
                "name": path.stem.replace("_", " ").title() if path else f"Experience & Projects ({idx + 1})",
                "dates": "",
                "links": {},
                "tags": [],
                "skills_demonstrated": [],
                "bullets": [],
            }
            proj_by_id[proj_id] = p_dict
            projects.append(p_dict)
        target = proj_by_id[proj_id]

        for b_idx, b_text in enumerate(bullets_text):
            if _is_duplicate_bullet(b_text, all_seen_bullets):
                deduped_count += 1
                continue
            all_seen_bullets.append(b_text)
            target["bullets"].append(
                {
                    "id": f"{proj_id}_b{b_idx + 1}",
                    "text": b_text,
                    "tags": [],
                    "metrics": re.findall(r"\d+(?:\.\d+)?%?", b_text)[:5],
                    "tools": [],
                }
            )

        for sk_name in candidate_skills:
            raw_skills.append((sk_name, "General"))

        # Also discover canonical skills mentioned in bullets
        for canon in norm._canonical_to_aliases:
            for alias in norm.aliases_for(canon):
                if len(alias) > 1 and re.search(rf"(?i)(?<!\w){re.escape(alias)}(?!\w)", raw_text):
                    raw_skills.append((canon, "Detected"))
                    break

    # Deduplicate skills and bind evidence to projects whose bullets mention them
    skills_out: list[dict[str, Any]] = []
    seen_skill_norms: set[str] = set()
    needs_evidence_skills: list[str] = []

    for sk_name, cat in raw_skills:
        sk_norm = norm.normalize(sk_name)
        if not sk_norm or sk_norm in seen_skill_norms:
            continue
        seen_skill_norms.add(sk_norm)
        aliases = norm.aliases_for(sk_name) | {sk_name.lower()}
        evidence: list[str] = []
        for p in projects:
            p_text = " ".join(b["text"] for b in p["bullets"]).lower()
            if any(re.search(rf"(?i)(?<!\w){re.escape(a)}(?!\w)", p_text) for a in aliases if len(a) > 1):
                evidence.append(p["id"])

        entry: dict[str, Any] = {
            "name": sk_name,
            "category": cat,
            "tags": [sk_norm],
            "evidence": evidence,
        }
        if not evidence:
            entry["needs_evidence"] = True
            needs_evidence_skills.append(sk_name)
        skills_out.append(entry)

    master_dict: dict[str, Any] = {
        "profile": profile,
        "summary_facts": summary_facts,
        "education": education,
        "projects": projects,
        "skills": skills_out,
        "selection_config": {
            "top_projects": 3,
            "bullets_per_project": {"first": 4, "others": 3},
            "max_skills_per_category": 8,
            "one_page_required": True,
        },
    }

    yaml_text = yaml.safe_dump(master_dict, sort_keys=False, allow_unicode=True)
    written_path: str | None = None
    if confirm_write and output_path:
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(yaml_text, encoding="utf-8")
        written_path = str(out_p)

    return {
        "written_path": written_path,
        "requires_confirmation": not (confirm_write and bool(output_path)),
        "projects_count": len(projects),
        "bullets_kept": len(all_seen_bullets),
        "bullets_deduplicated": deduped_count,
        "skills_verified": len(skills_out) - len(needs_evidence_skills),
        "needs_evidence_skills": needs_evidence_skills,
        "master_resume_yaml": yaml_text,
    }

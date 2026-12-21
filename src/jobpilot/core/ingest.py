"""Multi-resume ingestion & deduplication into a grounded master_resume.yaml draft."""

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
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


_SKILL_EVIDENCE_ALIASES: dict[str, set[str]] = {
    "shap": {"treeshap", "shap"},
    "explainable ai": {"xai", "explainability", "treeshap", "shap"},
    "retrieval-augmented generation (rag)": {"rag", "hybrid rag"},
    "hybrid retrieval (dense + bm25)": {"dense+bm25", "bm25", "hybrid retrieval"},
    "rrf fusion": {"rrf", "reciprocal rank fusion"},
    "crossencoder reranking": {"crossencoder", "reranking", "reranked"},
    "retrieval evaluation": {"retrieval/answer accuracy", "temporal benchmarks", "queries"},
    "k-means clustering": {"k-means", "kmeans"},
    "model evaluation": {"rmse", "macro f1", "r²", "r^2", "accuracy", "holdout"},
    "data pipelines": {"pipeline", "pipelines", "etl", "parquet"},
    "prompt engineering": {"prompting", "prompts"},
    "rest apis": {"fastapi", "rest", "api"},
    "machine learning": {"ml", "machine learning"},
    "ml": {"ml", "machine learning"},
    "llms": {"llm", "llms", "large language model", "large language models"},
    "llm": {"llm", "llms", "large language model", "large language models"},
    "nlp": {"nlp", "natural language processing"},
    "natural language processing": {"nlp", "natural language processing"},
    "etl": {"etl", "extract transform load", "parquet", "data pipeline"},
    "multi-agent systems": {"multi-agent", "multi-agent systems", "agent personas", "8 agent personas", "agents"},
}


_DANGLING_WORDS = {"a", "an", "the", "by", "with", "using", "of", "for", "and", "or", "to", "in", "on"}


def _short_clause(text: str, max_len: int = 120) -> str:
    """Shorten a bullet or fact at a clean clause/word boundary without dangling articles."""
    clean = re.sub(r"\s+", " ", text.strip().rstrip("."))
    for sep in (";", " — ", " -- ", ", achieving ", ", surfacing ", " using "):
        if sep in clean and len(clean.split(sep, 1)[0]) >= 25:
            clean = clean.split(sep, 1)[0].strip()
            break
    if len(clean) > max_len:
        clean = clean[:max_len].rsplit(" ", 1)[0].rstrip(",;:")
    words = clean.split()
    while len(words) > 3 and words[-1].lower().rstrip(",;:") in _DANGLING_WORDS:
        words.pop()
    return " ".join(words).rstrip(",;:")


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


def _extract_readme_highlights(readme_text: str, project_name: str) -> dict[str, Any]:
    """Extract clean bullets, metrics, and detected tools from a project README.md."""
    norm = SkillNormalizer()
    lines = [re.sub(r"[`*_>#]+", "", ln).strip() for ln in readme_text.splitlines()]
    bullets: list[str] = []
    for ln in lines:
        if not ln or ln.startswith(("!", "[!", "http", "```", "|")):
            continue
        clean = ln.lstrip("-• ").strip()
        if 25 <= len(clean) <= 260 and any(ch.isalpha() for ch in clean):
            bullets.append(clean)
        if len(bullets) >= 6:
            break

    tools: list[str] = []
    for canon in norm._canonical_to_aliases:
        for alias in norm.aliases_for(canon):
            if len(alias) > 1 and re.search(rf"(?i)(?<!\w){re.escape(alias)}(?!\w)", readme_text):
                tools.append(canon)
                break

    metrics = re.findall(r"\b\d+(?:\.\d+)?%?(?:\s*(?:x|ms|s|MB|GB|K|M|\+))?", readme_text)
    return {
        "name": project_name,
        "bullets": bullets,
        "tools": tools[:12],
        "metrics": list(dict.fromkeys(m.strip() for m in metrics if m.strip()))[:10],
        "readme_excerpt": readme_text[:2500],
    }


def _fetch_raw_github_readme(client: httpx.Client, owner: str, repo: str) -> str | None:
    for branch in ("main", "master"):
        for fname in ("README.md", "readme.md", "Readme.md"):
            url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{fname}"
            resp = client.get(url)
            if resp.status_code == 200 and resp.text.strip():
                return resp.text
    return None


def fetch_github_readmes(
    sources: list[str],
    selected_repos: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Read README.md files from GitHub repo URLs, a GitHub profile URL, or local folders.

    If ``selected_repos`` is provided, only matching repository/folder names are included.
    """
    wanted = {r.strip().lower() for r in (selected_repos or []) if r.strip()}
    results: list[dict[str, Any]] = []

    with httpx.Client(timeout=15.0, follow_redirects=True) as client:
        for src in sources:
            s = src.strip()
            if not s:
                continue
            local_p = Path(s)
            if local_p.exists() and local_p.is_dir():
                candidates: list[Path] = []
                if (local_p / "README.md").exists():
                    candidates.append(local_p)
                for child in sorted(local_p.iterdir()):
                    if child.is_dir() and (child / "README.md").exists():
                        candidates.append(child)
                for proj_dir in candidates:
                    if wanted and proj_dir.name.lower() not in wanted:
                        continue
                    text = (proj_dir / "README.md").read_text(encoding="utf-8", errors="replace")
                    item = _extract_readme_highlights(text, proj_dir.name)
                    item["id"] = _slug(proj_dir.name)
                    item["source"] = str(proj_dir)
                    results.append(item)
                continue

            parsed = urlparse(s)
            if "github.com" in parsed.netloc.lower():
                parts = [p for p in parsed.path.strip("/").split("/") if p]
                if len(parts) >= 2:
                    owner, repo = parts[0], parts[1].removesuffix(".git")
                    if wanted and repo.lower() not in wanted:
                        continue
                    text = _fetch_raw_github_readme(client, owner, repo)
                    if text:
                        item = _extract_readme_highlights(text, repo)
                        item["id"] = _slug(repo)
                        item["source"] = f"https://github.com/{owner}/{repo}"
                        results.append(item)
                elif len(parts) == 1:
                    owner = parts[0]
                    api_url = f"https://api.github.com/users/{owner}/repos?per_page=30&sort=updated"
                    resp = client.get(api_url, headers={"Accept": "application/vnd.github+json"})
                    if resp.status_code == 200:
                        repo_metas = [
                            rm
                            for rm in resp.json()
                            if not rm.get("fork")
                            and rm.get("name")
                            and (not wanted or str(rm["name"]).lower() in wanted)
                        ]

                        def _pull(rm: dict[str, Any], gh_owner: str = owner) -> dict[str, Any] | None:
                            r_name = str(rm["name"])
                            with httpx.Client(timeout=15.0, follow_redirects=True) as c:
                                txt = _fetch_raw_github_readme(c, gh_owner, r_name)
                            if not txt:
                                return None
                            item = _extract_readme_highlights(txt, r_name)
                            item["id"] = _slug(r_name)
                            item["source"] = rm.get("html_url", f"https://github.com/{gh_owner}/{r_name}")
                            return item

                        with ThreadPoolExecutor(max_workers=8) as pool:
                            for item in pool.map(_pull, repo_metas):
                                if item is not None:
                                    results.append(item)
    return results


def ingest_resumes(
    sources: list[str] | None = None,
    output_path: str | None = None,
    confirm_write: bool = False,
    github_sources: list[str] | None = None,
    selected_repos: list[str] | None = None,
    user_profile: dict[str, Any] | None = None,
    extra_projects: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Ingest & deduplicate resumes, GitHub READMEs, and XYZ project details into master_resume.yaml.

    Skills with no backing project bullet evidence are flagged ``needs_evidence: true`` (INV-02).
    Never writes to disk unless ``confirm_write=True`` and ``output_path`` is provided (INV-03, INV-05).
    """
    src_list = list(sources or [])
    gh_list = list(github_sources or [])
    proj_list = list(extra_projects or [])
    if not src_list and not gh_list and not proj_list:
        raise ValueError("Provide at least one resume source, GitHub repo/profile, or project detail.")

    norm = SkillNormalizer()
    profile: dict[str, Any] = {
        "name": "Candidate Name",
        "email": "",
        "phone": "",
        "links": {},
        "title_options": ["Candidate"],
    }
    if user_profile:
        for k in ("name", "email", "phone", "links", "title_options"):
            if user_profile.get(k):
                profile[k] = user_profile[k]

    summary_facts: list[dict[str, Any]] = []
    for sf_idx, sf in enumerate((user_profile or {}).get("summary_facts") or []):
        if isinstance(sf, dict) and sf.get("text"):
            summary_facts.append(
                {
                    "id": str(sf.get("id") or f"f_user_{sf_idx + 1}"),
                    "text": str(sf["text"]).strip(),
                    "tags": list(sf.get("tags") or []),
                }
            )
        elif isinstance(sf, str) and sf.strip():
            summary_facts.append(
                {
                    "id": f"f_user_{sf_idx + 1}",
                    "text": sf.strip(),
                    "tags": [],
                }
            )
    education: list[dict[str, Any]] = list((user_profile or {}).get("education") or [])
    certifications: list[dict[str, Any]] = list((user_profile or {}).get("certifications") or [])
    achievements: list[dict[str, Any]] = list((user_profile or {}).get("achievements") or [])
    projects: list[dict[str, Any]] = []
    proj_by_id: dict[str, dict[str, Any]] = {}
    all_seen_bullets: list[str] = []
    deduped_count = 0
    raw_skills: list[tuple[str, str]] = []

    # Prepend user-supplied categorized skills so their exact category names take precedence
    if user_profile and user_profile.get("skills"):
        u_skills = user_profile["skills"]
        if isinstance(u_skills, dict):
            for cat, names in u_skills.items():
                for nm in names or []:
                    raw_skills.append((str(nm), str(cat)))
        elif isinstance(u_skills, list):
            for item in u_skills:
                if isinstance(item, dict) and item.get("name"):
                    raw_skills.append((str(item["name"]), str(item.get("category") or "General")))
                elif isinstance(item, str):
                    raw_skills.append((item, "General"))

    source_bullet_sets: list[tuple[str, list[str]]] = []

    for idx, src in enumerate(src_list):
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
            for cert in m.certifications:
                if not any(x["id"] == cert.id for x in certifications):
                    certifications.append(cert.model_dump(exclude_none=True))
            for ach in m.achievements:
                if not any(x["id"] == ach.id for x in achievements):
                    achievements.append(ach.model_dump(exclude_none=True))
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

        src_label = path.name if path else f"source_{idx + 1}"
        src_bullets_added: list[str] = []
        for b_idx, b_text in enumerate(bullets_text):
            if _is_duplicate_bullet(b_text, all_seen_bullets):
                deduped_count += 1
                continue
            all_seen_bullets.append(b_text)
            src_bullets_added.append(b_text)
            target["bullets"].append(
                {
                    "id": f"{proj_id}_b{b_idx + 1}",
                    "text": b_text,
                    "tags": [],
                    "metrics": re.findall(r"\d+(?:\.\d+)?%?", b_text)[:5],
                    "tools": [],
                }
            )
        if src_bullets_added:
            source_bullet_sets.append((src_label, src_bullets_added))

        for sk_name in candidate_skills:
            raw_skills.append((sk_name, "General"))

        # Also discover canonical skills mentioned in bullets
        for canon in norm._canonical_to_aliases:
            for alias in norm.aliases_for(canon):
                if len(alias) > 1 and re.search(rf"(?i)(?<!\w){re.escape(alias)}(?!\w)", raw_text):
                    raw_skills.append((canon, "Detected"))
                    break

    # Ingest GitHub / local repository READMEs
    if gh_list:
        for gh_item in fetch_github_readmes(gh_list, selected_repos=selected_repos):
            pid = gh_item["id"]
            if pid not in proj_by_id:
                p_dict = {
                    "id": pid,
                    "name": gh_item["name"],
                    "dates": "",
                    "links": {"github": gh_item["source"]} if str(gh_item["source"]).startswith("http") else {},
                    "tags": [],
                    "skills_demonstrated": gh_item["tools"],
                    "bullets": [],
                }
                proj_by_id[pid] = p_dict
                projects.append(p_dict)
            target = proj_by_id[pid]
            for b_idx, b_text in enumerate(gh_item["bullets"]):
                if _is_duplicate_bullet(b_text, all_seen_bullets):
                    deduped_count += 1
                    continue
                all_seen_bullets.append(b_text)
                target["bullets"].append(
                    {
                        "id": f"{pid}_gh{b_idx + 1}",
                        "text": b_text,
                        "tags": [],
                        "metrics": re.findall(r"\d+(?:\.\d+)?%?", b_text)[:5],
                        "tools": gh_item["tools"][:5],
                    }
                )
            for t in gh_item["tools"]:
                raw_skills.append((t, "Detected"))

    # Ingest structured XYZ projects supplied by the chat model from user Q&A
    for ep_idx, ep in enumerate(proj_list):
        pid = _slug(str(ep.get("id") or ep.get("name") or f"project_{ep_idx + 1}"))
        if pid not in proj_by_id:
            p_dict = {
                "id": pid,
                "name": str(ep.get("name") or pid),
                "dates": str(ep.get("dates") or ""),
                "links": dict(ep.get("links") or {}),
                "tags": list(ep.get("tags") or []),
                "skills_demonstrated": list(ep.get("skills_demonstrated") or []),
                "bullets": [],
            }
            proj_by_id[pid] = p_dict
            projects.append(p_dict)
        target = proj_by_id[pid]
        for b_idx, b_raw in enumerate(ep.get("bullets") or []):
            b_text = str(b_raw.get("text") if isinstance(b_raw, dict) else b_raw).strip()
            if not b_text or _is_duplicate_bullet(b_text, all_seen_bullets):
                if b_text:
                    deduped_count += 1
                continue
            all_seen_bullets.append(b_text)
            target["bullets"].append(
                {
                    "id": str(b_raw.get("id")) if isinstance(b_raw, dict) and b_raw.get("id") else f"{pid}_xyz{b_idx + 1}",
                    "text": b_text,
                    "tags": list(b_raw.get("tags") or []) if isinstance(b_raw, dict) else [],
                    "metrics": re.findall(r"\d+(?:\.\d+)?%?", b_text)[:5],
                    "tools": list(b_raw.get("tools") or []) if isinstance(b_raw, dict) else [],
                }
            )
        for sk in ep.get("skills_demonstrated") or []:
            raw_skills.append((str(sk), "General"))

    # Deduplicate skills and bind evidence to projects whose bullets mention them
    skills_out: list[dict[str, Any]] = []
    seen_skill_norms: set[str] = set()
    needs_evidence_skills: list[str] = []

    for sk_name, cat in raw_skills:
        sk_norm = norm.normalize(sk_name)
        if not sk_norm or sk_norm in seen_skill_norms:
            continue
        seen_skill_norms.add(sk_norm)
        aliases = (
            norm.aliases_for(sk_name)
            | {sk_name.lower(), sk_norm}
            | _SKILL_EVIDENCE_ALIASES.get(sk_name.lower(), set())
            | _SKILL_EVIDENCE_ALIASES.get(sk_norm, set())
        )
        evidence: list[str] = []
        for p in projects:
            p_parts = [
                *(b["text"] for b in p["bullets"]),
                *(p.get("tags") or []),
                *(p.get("skills_demonstrated") or []),
            ]
            for b in p["bullets"]:
                p_parts.extend(b.get("tags") or [])
                p_parts.extend(b.get("tools") or [])
            p_text = " ".join(str(x) for x in p_parts).lower()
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

    # Auto-generate crisp 1-clause summary_facts fallback (~3-line summary) if none exist
    if not summary_facts:
        if education:
            ed0 = education[0]
            summary_facts.append(
                {
                    "id": "f_education",
                    "text": _short_clause(f"{ed0.get('degree', '')} at {ed0.get('institution', '')}"),
                    "tags": ["education"],
                }
            )
        for p in projects[:3]:
            if p.get("bullets"):
                summary_facts.append(
                    {
                        "id": f"f_{p['id']}",
                        "text": _short_clause(p["bullets"][0]["text"]),
                        "tags": list(p.get("tags") or [])[:4],
                    }
                )

    master_dict: dict[str, Any] = {
        "profile": profile,
        "summary_facts": summary_facts,
        "education": education,
        "projects": projects,
        "skills": skills_out,
        "certifications": certifications,
        "achievements": achievements,
        "selection_config": {
            "top_projects": 3,
            "bullets_per_project": {"first": 4, "others": 4},
            "max_skills_per_category": 8,
            "max_certifications": 3,
            "max_achievements": 3,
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

    source_only_bullets = (
        {label: blts for label, blts in source_bullet_sets}
        if len(source_bullet_sets) > 1
        else {}
    )

    return {
        "written_path": written_path,
        "requires_confirmation": not (confirm_write and bool(output_path)),
        "projects_count": len(projects),
        "bullets_kept": len(all_seen_bullets),
        "bullets_deduplicated": deduped_count,
        "skills_verified": len(skills_out) - len(needs_evidence_skills),
        "needs_evidence_skills": needs_evidence_skills,
        "source_only_bullets": source_only_bullets,
        "master_resume_yaml": yaml_text,
    }

"""Loaders for resumes (master_resume.yaml, LaTeX .tex, or plain text) and JDs (text, file, or URL)."""

import re
from pathlib import Path

import httpx
import yaml
from bs4 import BeautifulSoup

from jobpilot.core.schemas import ResumeBullet, ResumeDocument, SeniorityLevel


def _infer_seniority(text: str) -> SeniorityLevel:
    lower = text.lower()
    for level, patterns in [
        (SeniorityLevel.PRINCIPAL, [r"\bprincipal\b", r"\bdistinguished\b"]),
        (SeniorityLevel.STAFF, [r"\bstaff\b"]),
        (SeniorityLevel.MANAGER, [r"\bengineering manager\b", r"\btech lead manager\b", r"\bhead of\b"]),
        (SeniorityLevel.SENIOR, [r"\bsenior\b", r"\bsr\.?\b"]),
        (SeniorityLevel.MID, [r"\bmid[- ]level\b", r"\bsoftware engineer ii\b"]),
        (SeniorityLevel.JUNIOR, [r"\bjunior\b", r"\bjr\.?\b", r"\bentry[- ]level\b"]),
        (SeniorityLevel.INTERN, [r"\bintern\b", r"\binternship\b", r"\bstudent\b", r"\bgraduating\b"]),
    ]:
        if any(re.search(p, lower) for p in patterns):
            return level
    return SeniorityLevel.UNKNOWN


def _extract_bullets_from_text(text: str) -> list[ResumeBullet]:
    bullets: list[ResumeBullet] = []
    current_section = "general"
    idx = 0
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            current_section = line.lstrip("#").strip().lower() or current_section
            continue
        if line.startswith(("-", "*", "•")) or len(line) > 25:
            cleaned = line.lstrip("-*• ").strip()
            if cleaned:
                idx += 1
                bullets.append(
                    ResumeBullet(id=f"b{idx}", section=current_section, text=cleaned)
                )
    return bullets


def _load_yaml_resume(path: Path) -> ResumeDocument:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    lines: list[str] = []
    bullets: list[ResumeBullet] = []
    skills: list[str] = []
    idx = 0

    if summary := data.get("summary"):
        lines.append(f"# Summary\n{summary}")
        idx += 1
        bullets.append(ResumeBullet(id=f"b{idx}", section="summary", text=str(summary).strip()))

    if summary_facts := data.get("summary_facts"):
        lines.append("\n# Summary Facts")
        for fact in summary_facts:
            if isinstance(fact, dict) and fact.get("text"):
                text = str(fact["text"]).strip()
                fid = str(fact.get("id") or f"b{idx + 1}")
                idx += 1
                bullets.append(ResumeBullet(id=fid, section="summary", text=text))
                lines.append(f"- {text}")

    raw_skills = data.get("skills", [])
    if isinstance(raw_skills, dict):
        for group, items in raw_skills.items():
            item_list = [str(x) for x in (items or [])]
            skills.extend(item_list)
            lines.append(f"{group}: {', '.join(item_list)}")
    elif isinstance(raw_skills, list):
        for item in raw_skills:
            if isinstance(item, dict):
                if item.get("needs_evidence"):
                    continue
                if name := item.get("name"):
                    skills.append(str(name))
            else:
                skills.append(str(item))
        if skills:
            lines.append(f"# Skills\n{', '.join(skills)}")

    for section_key in ("experience", "projects", "education"):
        entries = data.get(section_key, []) or []
        if entries:
            lines.append(f"\n# {section_key.title()}")
        for entry in entries:
            if isinstance(entry, str):
                idx += 1
                bullets.append(ResumeBullet(id=f"b{idx}", section=section_key, text=entry.strip()))
                lines.append(f"- {entry.strip()}")
                continue
            if isinstance(entry, dict):
                header_parts = [
                    str(entry[k])
                    for k in (
                        "role",
                        "title",
                        "name",
                        "degree",
                        "company",
                        "institution",
                        "org",
                        "dates",
                        "period",
                    )
                    if entry.get(k)
                ]
                if header_parts:
                    lines.append(" | ".join(header_parts))
                if desc := entry.get("description"):
                    idx += 1
                    text = str(desc).strip()
                    bullets.append(ResumeBullet(id=f"b{idx}", section=section_key, text=text))
                    lines.append(f"- {text}")
                for b in entry.get("bullets", []) or []:
                    idx += 1
                    if isinstance(b, dict):
                        text = str(b.get("text", "")).strip()
                        bid = str(b.get("id") or f"b{idx}")
                    else:
                        text = str(b).strip()
                        bid = f"b{idx}"
                    if text:
                        bullets.append(ResumeBullet(id=bid, section=section_key, text=text))
                        lines.append(f"- {text}")

    raw_text = "\n".join(lines).strip()
    return ResumeDocument(
        raw_text=raw_text,
        bullets=bullets,
        skills=skills,
        inferred_seniority=_infer_seniority(raw_text),
    )


def _strip_latex(tex: str) -> str:
    # Remove LaTeX comments
    text = re.sub(r"(?<!\\)%.*", "", tex)
    # Replace \href{url}{label} -> label
    text = re.sub(r"\\href\{[^}]*\}\{([^}]*)\}", r"\1", text)
    # Replace section headers
    text = re.sub(r"\\(?:sub)*section\*?\{([^}]*)\}", r"\n# \1\n", text)
    # Replace \item with bullet
    text = re.sub(r"\\item\b\s*", "\n- ", text)
    # Unwrap common formatting commands iteratively
    for _ in range(3):
        text = re.sub(r"\\(?:textbf|textit|emph|underline|texttt|small|large)\{([^}]*)\}", r"\1", text)
    # Remove remaining LaTeX commands without arguments or with simple args
    text = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", text)
    text = text.replace("{", " ").replace("}", " ")
    text = text.replace("\\&", "&").replace("\\%", "%").replace("\\_", "_")
    # Normalize whitespace per line
    cleaned_lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in cleaned_lines if line)


def load_resume(source: str | Path) -> ResumeDocument:
    """Load a resume from master_resume.yaml, a .tex file, a .txt/.md file, or raw text."""
    path = Path(source) if not isinstance(source, Path) else source
    if isinstance(source, Path) or (len(str(source)) < 260 and "\n" not in str(source) and path.exists()):
        suffix = path.suffix.lower()
        if suffix in {".yaml", ".yml"}:
            return _load_yaml_resume(path)
        content = path.read_text(encoding="utf-8")
        if suffix == ".tex":
            plain = _strip_latex(content)
            return ResumeDocument(
                raw_text=plain,
                bullets=_extract_bullets_from_text(plain),
                inferred_seniority=_infer_seniority(plain),
            )
        return ResumeDocument(
            raw_text=content.strip(),
            bullets=_extract_bullets_from_text(content),
            inferred_seniority=_infer_seniority(content),
        )

    raw = str(source).strip()
    return ResumeDocument(
        raw_text=raw,
        bullets=_extract_bullets_from_text(raw),
        inferred_seniority=_infer_seniority(raw),
    )


def load_jd_text(text_or_url: str, timeout: float = 15.0) -> str:
    """Load a job description from raw text, a local file path, or an HTTP(S) URL."""
    value = text_or_url.strip()
    if value.startswith(("http://", "https://")):
        response = httpx.get(value, follow_redirects=True, timeout=timeout)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "nav", "footer", "header"]):
            tag.decompose()
        lines = [line.strip() for line in soup.get_text(separator="\n").splitlines()]
        return "\n".join(line for line in lines if line)

    if len(value) < 260 and "\n" not in value:
        path = Path(value)
        if path.exists() and path.is_file():
            return path.read_text(encoding="utf-8").strip()

    return value

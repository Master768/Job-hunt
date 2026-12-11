"""Jinja2 template renderer for resume_template.tex.j2 with LaTeX-safe delimiters."""

import re
from collections import OrderedDict
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from jobpilot.master_resume import MasterResume

DEFAULT_TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates"

_LATEX_SPECIAL_MAP: dict[str, str] = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_LATEX_SPECIAL_RE = re.compile(
    "|".join(re.escape(k) for k in _LATEX_SPECIAL_MAP)
)


_INLINE_MATH_RE = re.compile(
    r"\$(?:\\pm|R\^2|\\[a-zA-Z]+(?:\^\{?[0-9a-zA-Z]+\}?)?|[A-Za-z]\^[0-9a-zA-Z]+)\$"
)


def escape_latex(text: str) -> str:
    """Single-pass escape of LaTeX special characters, preserving inline math like $\\pm$ or $R^2$."""
    parts: list[str] = []
    last = 0
    for match in _INLINE_MATH_RE.finditer(text):
        plain = text[last : match.start()]
        parts.append(_LATEX_SPECIAL_RE.sub(lambda m: _LATEX_SPECIAL_MAP[m.group(0)], plain))
        parts.append(match.group(0))
        last = match.end()
    tail = text[last:]
    parts.append(_LATEX_SPECIAL_RE.sub(lambda m: _LATEX_SPECIAL_MAP[m.group(0)], tail))
    return "".join(parts)


def _short_url_label(url: str) -> str:
    cleaned = url.rstrip("/").removeprefix("https://").removeprefix("http://")
    return cleaned.removeprefix("www.")


def create_jinja_env(templates_dir: Path | None = None) -> Environment:
    """Create a Jinja2 Environment using LaTeX-friendly \\VAR{...} and \\BLOCK{...} delimiters."""
    directory = templates_dir or DEFAULT_TEMPLATES_DIR
    return Environment(
        loader=FileSystemLoader(str(directory)),
        variable_start_string=r"\VAR{",
        variable_end_string="}",
        block_start_string=r"\BLOCK{",
        block_end_string="}",
        comment_start_string=r"\#{/*",
        comment_end_string="*/}",
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,
        undefined=StrictUndefined,
    )


def master_resume_to_context(
    master: MasterResume,
    title: str | None = None,
    summary: str | None = None,
    escape_text: bool = True,
) -> dict[str, Any]:
    """Build a template context dictionary from a validated MasterResume (verified skills only)."""
    esc = escape_latex if escape_text else (lambda s: s)

    chosen_title = title or master.profile.title_options[0]
    if summary is not None:
        summary_text = esc(summary)
    else:
        facts = " ".join(f.text.strip().rstrip(".") + "." for f in master.summary_facts)
        summary_text = esc(facts)

    edu_ctx = [
        {
            "institution": esc(e.institution),
            "dates": esc(e.dates).replace(" - ", r" \textendash{} "),
            "degree": esc(e.degree),
            "cgpa": esc(e.cgpa) if e.cgpa else None,
            "location": esc(e.location),
        }
        for e in master.education
    ]

    proj_ctx = []
    for p in master.projects[: master.selection_config.top_projects]:
        proj_ctx.append(
            {
                "name": esc(p.name).replace(" -- ", r" \textendash{} "),
                "dates": esc(p.dates).replace(" - ", r" \textendash{} "),
                "github_url": p.links.get("github"),
                "live_demo_url": p.links.get("live_demo"),
                "bullets": [esc(b.text) for b in p.bullets],
            }
        )

    grouped: OrderedDict[str, list[str]] = OrderedDict()
    for s in master.skills:
        if s.needs_evidence or not s.evidence:
            continue
        grouped.setdefault(s.category, []).append(s.name)

    skill_groups = [
        {"category": esc(cat), "items_joined": esc(", ".join(items))}
        for cat, items in grouped.items()
    ]

    links = master.profile.links
    return {
        "name": esc(master.profile.name),
        "title": esc(chosen_title),
        "email": master.profile.email,
        "phone": esc(master.profile.phone),
        "linkedin_url": links.linkedin,
        "linkedin_label": esc(_short_url_label(links.linkedin)) if links.linkedin else None,
        "github_url": links.github,
        "github_label": esc(_short_url_label(links.github)) if links.github else None,
        "portfolio_url": links.portfolio,
        "portfolio_label": esc(_short_url_label(links.portfolio)) if links.portfolio else None,
        "summary": summary_text,
        "education": edu_ctx,
        "projects": proj_ctx,
        "skill_groups": skill_groups,
    }


def render_resume_tex(
    context: dict[str, Any],
    template_name: str = "resume_template.tex.j2",
    templates_dir: Path | None = None,
) -> str:
    """Render the LaTeX resume template with the given context."""
    env = create_jinja_env(templates_dir=templates_dir)
    template = env.get_template(template_name)
    return template.render(**context)

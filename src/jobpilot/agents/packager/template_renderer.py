"""Jinja2 template renderer for resume_template.tex.j2 with LaTeX-safe delimiters."""

import re
import shutil
import subprocess
from collections import OrderedDict
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import BaseModel

from jobpilot.core.master_resume import MasterResume

DEFAULT_TEMPLATES_DIR = Path(__file__).resolve().parents[4] / "templates"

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


def escape_latex(text: str) -> str:
    """Escape every LaTeX special character unconditionally, then map plain math symbols (±, R²)."""
    # Normalize any legacy inline math tokens to plain Unicode before escaping every $
    normalized = text.replace(r"$\pm$", "±").replace("$R^2$", "R²")
    escaped = _LATEX_SPECIAL_RE.sub(lambda m: _LATEX_SPECIAL_MAP[m.group(0)], normalized)
    return escaped.replace("±", r"$\pm$").replace("R²", "$R^2$")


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
        "certifications": [
            esc(
                f"{c.name}"
                + (f" — {c.issuer}" if c.issuer else "")
                + (f" ({c.dates})" if c.dates else "")
            )
            for c in master.certifications[: master.selection_config.max_certifications]
        ],
        "achievements": [
            esc(
                f"{a.title}"
                + (f": {a.description}" if a.description else "")
                + (f" ({a.dates})" if a.dates else "")
            )
            for a in master.achievements[: master.selection_config.max_achievements]
        ],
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


class CompileResult(BaseModel):
    """Structured result of compiling or validating rendered LaTeX."""

    success: bool
    pdf_path: Path | None = None
    page_count: int | None = None
    overflow_warning: bool = False
    log: str = ""


def check_brace_balance(tex_source: str) -> str | None:
    """Return an error message if unescaped LaTeX braces are unbalanced, else None."""
    depth = 0
    i = 0
    n = len(tex_source)
    while i < n:
        ch = tex_source[i]
        if ch == "\\":
            i += 2  # skip escaped char (e.g. \{ or \})
            continue
        if ch == "%":
            newline = tex_source.find("\n", i)
            i = n if newline == -1 else newline + 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return "LaTeX syntax error: unexpected closing brace '}'."
        i += 1
    if depth > 0:
        return f"LaTeX syntax error: {depth} unclosed '{{' brace(s) (missing closing '}}')."
    return None


def estimate_page_overflow(tex_source: str, max_estimated_lines: int = 52) -> tuple[bool, int]:
    """Estimate wrapped line count for a 10pt single-page letter resume."""
    body = tex_source.split(r"\begin{document}", 1)[-1]
    est_lines = 0
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("%", r"\begin", r"\end", r"\fontsize")):
            continue
        plain = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?\{?", "", line).replace("}", "")
        est_lines += max(1, (len(plain) + 94) // 95)
    return est_lines > max_estimated_lines, est_lines


def compile_latex_tex(
    tex_source: str,
    output_dir: Path,
    stem: str = "resume",
    compiler: str = "auto",
    docker_fallback: bool = False,
) -> CompileResult:
    """Validate and compile LaTeX to PDF, always returning logs rather than crashing."""
    output_dir.mkdir(parents=True, exist_ok=True)
    tex_path = output_dir / f"{stem}.tex"
    tex_path.write_text(tex_source, encoding="utf-8")

    overflow_est, est_lines = estimate_page_overflow(tex_source)
    brace_err = check_brace_balance(tex_source)

    exe = None
    if compiler == "auto":
        exe = shutil.which("tectonic") or shutil.which("pdflatex")
        if exe is None:
            for candidate in (
                Path.home() / "AppData/Local/Programs/MiKTeX/miktex/bin/x64/pdflatex.exe",
                Path("C:/Program Files/MiKTeX/miktex/bin/x64/pdflatex.exe"),
            ):
                if candidate.exists():
                    exe = str(candidate)
                    break
    else:
        exe = shutil.which(compiler)

    if exe is None and docker_fallback and shutil.which("docker"):
        cmd = [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{output_dir.resolve()}:/work",
            "-w",
            "/work",
            "texlive/texlive:latest",
            "pdflatex",
            "-interaction=nonstopmode",
            f"{stem}.tex",
        ]
    elif exe is None:
        if brace_err:
            return CompileResult(
                success=False,
                overflow_warning=overflow_est,
                log=brace_err,
            )
        return CompileResult(
            success=False,
            overflow_warning=overflow_est,
            log=(
                f"No local LaTeX compiler (tectonic/pdflatex) found on PATH. "
                f"Estimated lines: {est_lines} (overflow_warning={overflow_est})."
            ),
        )
    else:
        cmd = (
            [exe, str(tex_path), "--outdir", str(output_dir)]
            if Path(exe).stem.lower() == "tectonic"
            else [exe, "-interaction=nonstopmode", "-output-directory", str(output_dir), str(tex_path)]
        )
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=60,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or "") + "\n" + (exc.stderr or "")
        return CompileResult(
            success=False,
            overflow_warning=overflow_est,
            log=f"LaTeX compiler timed out after 60s.\n{out}".strip(),
        )
    combined_log = (proc.stdout + "\n" + proc.stderr).strip()
    pdf_path = output_dir / f"{stem}.pdf"

    if proc.returncode != 0 or not pdf_path.exists():
        return CompileResult(
            success=False,
            overflow_warning=overflow_est,
            log=combined_log or brace_err or f"Compiler exited with code {proc.returncode}",
        )

    from pypdf import PdfReader

    page_count = len(PdfReader(str(pdf_path)).pages)
    return CompileResult(
        success=True,
        pdf_path=pdf_path,
        page_count=page_count,
        overflow_warning=(page_count > 1) or overflow_est,
        log=combined_log,
    )

"""Jinja2 template renderer for resume_template.tex.j2 with LaTeX-safe delimiters."""

import re
import shutil
import subprocess
from collections import OrderedDict
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import BaseModel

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

    if exe is None:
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

"""Preflight health check (`python -m jobpilot.doctor`) for JobPilot local setup."""

import json
import shutil
import sys
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from jobpilot.core.master_resume import load_master_resume


def run_doctor(project_root: Path | None = None) -> dict[str, Any]:
    """Verify pdflatex, pypdf, .mcp.json Python env, and master_resume.yaml schema."""
    root = (project_root or Path.cwd()).resolve()
    checks: list[dict[str, Any]] = []

    # 1. pdflatex
    pdflatex_path = shutil.which("pdflatex")
    if not pdflatex_path:
        miktex_candidate = (
            Path.home() / "AppData/Local/Programs/MiKTeX/miktex/bin/x64/pdflatex.exe"
        )
        if miktex_candidate.exists():
            pdflatex_path = str(miktex_candidate)
    checks.append(
        {
            "name": "pdflatex",
            "ok": bool(pdflatex_path),
            "detail": pdflatex_path or "Not found (install MiKTeX or TeX Live)",
        }
    )

    # 2. pypdf
    try:
        import pypdf  # noqa: F401

        checks.append({"name": "pypdf", "ok": True, "detail": "Installed"})
    except ImportError as exc:
        checks.append({"name": "pypdf", "ok": False, "detail": f"Missing ({exc})"})

    # 3. .mcp.json & Python interpreter
    mcp_path = root / ".mcp.json"
    if mcp_path.exists():
        try:
            cfg = json.loads(mcp_path.read_text(encoding="utf-8"))
            srv = cfg.get("mcpServers", {}).get("jobpilot", {})
            cmd = str(srv.get("command", ""))
            cmd_ok = bool(cmd) and (shutil.which(cmd) is not None or (root / cmd).exists())
            checks.append(
                {
                    "name": ".mcp.json",
                    "ok": cmd_ok,
                    "detail": f"command='{cmd}' ({'found' if cmd_ok else 'not found on PATH'})",
                }
            )
        except (OSError, json.JSONDecodeError) as exc:
            checks.append({"name": ".mcp.json", "ok": False, "detail": f"Invalid JSON: {exc}"})
    else:
        checks.append({"name": ".mcp.json", "ok": False, "detail": "Missing .mcp.json"})

    # 4. master_resume.yaml
    mr_path = root / "master_resume.yaml"
    if mr_path.exists():
        try:
            master = load_master_resume(mr_path)
            is_demo = master.profile.name.strip().lower() == "alex rivera"
            detail = (
                f"Valid ({len(master.projects)} projects, {len(master.skills)} skills)"
                + (" [DEMO PROFILE]" if is_demo else "")
            )
            checks.append({"name": "master_resume.yaml", "ok": True, "detail": detail})
        except (OSError, ValueError, ValidationError) as exc:
            checks.append({"name": "master_resume.yaml", "ok": False, "detail": str(exc)})
    else:
        checks.append(
            {
                "name": "master_resume.yaml",
                "ok": False,
                "detail": "Not found (run ingest_resume to create it)",
            }
        )

    all_ok = all(c["ok"] for c in checks)
    return {"ok": all_ok, "project_root": str(root), "checks": checks}


def main() -> int:
    res = run_doctor()
    for c in res["checks"]:
        badge = "OK" if c["ok"] else "FAIL"
        print(f"[{badge}] {c['name']}: {c['detail']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

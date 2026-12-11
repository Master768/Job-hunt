# JobPilot MCP Server Tools (`src/jobpilot/mcp_server.py`)

Run locally via stdio:
```powershell
.venv\Scripts\python.exe -m jobpilot.mcp_server
```

## Tool Schemas

| Tool | Inputs | Output | Safety / Notes |
| --- | --- | --- | --- |
| `evaluate_resume` | `resume_path: str`, `jd_text_or_url: str` | `EvaluationReport` JSON | Pure-Python deterministic scoring; exact-substring evidence check. |
| `parse_jd` | `jd_text_or_url: str` | `ParsedJD` JSON | Cached structured LLM extraction. |
| `select_content` | `master_resume_path: str`, `jd_text_or_url: str`, `rephrase: bool = False` | `SelectionReport` JSON | Verified skills only; programmatic rephrase check if enabled. |
| `verify_resume` | `master_resume_path: str`, `selection_json: dict` | `VerificationResult` JSON | `export_blocked: true` on any unsupported claim or fabrication. |
| `render_resume` | `master_resume_path: str`, `jd_text_or_url: str`, `company: str = "company"`, `base_tex_path: str = "Ravindran_resume.tex"`, `outputs_root: str = "outputs"`, `rephrase: bool = False` | `RenderArtifacts` JSON | Runs verifier first, enforces 1-page PDF, saves `diff.txt` & before/after report. |
| `log_application` | `company`, `role`, `jd_link`, `match_score`, `verdict`, `resume_file`, `location`, `status`, `notes`, `tracker_path` | `ApplicationRecord` JSON | Idempotent upsert keyed on `jd_link`. |
| `update_status` | `jd_link: str`, `status: str`, `notes: str | None`, `tracker_path: str` | `ApplicationRecord` JSON | Allowed statuses: `Saved`, `Applied`, `Interview`, `Rejected`, `Offer`. |

## Connected External MCP Servers (`config/mcp_servers.example.json`)
- **filesystem**: Scoped workspace access for reading JDs and inspecting `outputs/`.
- **google-sheets / gdrive**: Optional cloud tracker replacement behind `ApplicationTracker`.
- **gmail**: Drafts only (`create_draft`); human-in-the-loop rule forbids auto-sending.

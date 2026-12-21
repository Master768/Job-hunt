# JobPilot MCP Server Tools (`src/jobpilot/mcp_server.py`)

Run locally via stdio:
```powershell
.venv\Scripts\python.exe -m jobpilot.mcp_server
```

## Tool Schemas

| Tool | Inputs | Output | Safety / Notes |
| --- | --- | --- | --- |
| `evaluate_resume` | `resume_path: str`, `jd_text_or_url: str`, `parsed_jd_json: dict \| None = None` | `EvaluationReport` JSON | Pure-Python deterministic scoring; \$0 when `parsed_jd_json` or `ZeroKeyLLM` is used. |
| `parse_jd` | `jd_text_or_url: str` | `ParsedJD` JSON | Cached structured LLM extraction (falls back to `ZeroKeyLLM` with no API key). |
| `select_content` | `master_resume_path: str`, `jd_text_or_url: str`, `rephrase: bool = False`, `parsed_jd_json: dict \| None = None`, `summary_override: str \| None = None` | `SelectionReport` JSON | Verified skills only; accepts 3-sentence in-chat `summary_override`. |
| `verify_resume` | `master_resume_path: str`, `selection_json: dict` | `VerificationResult` JSON | `export_blocked: true` on any unsupported claim or fabrication. |
| `render_resume` | `master_resume_path: str`, `jd_text_or_url: str`, `company: str = "company"`, `base_tex_path: str = "sample_resume.tex"`, `outputs_root: str = "outputs"`, `rephrase: bool = False`, `parsed_jd_json: dict \| None = None`, `summary_override: str \| None = None` | `RenderArtifacts` JSON | Runs verifier first, enforces 1-page PDF, saves `diff.txt` & before/after report. |
| `ingest_resume` | `sources`, `output_path`, `confirm_write`, `github_sources`, `selected_repos`, `user_profile`, `extra_projects` | Ingestion summary + `master_resume_yaml` | Deduplicates bullets from resumes, GitHub READMEs, and XYZ projects; flags unbacked skills `needs_evidence: true`. |
| `read_github_projects` | `sources: list[str]`, `selected_repos: list[str] \| None = None` | List of README highlights, tools, and metrics | Reads `README.md` from GitHub repo URLs, a GitHub profile URL, or local folders (all or selected repos). |
| `doctor` | `project_root: str \| None = None` | Preflight check report | Verifies `pdflatex`, `pypdf`, `.mcp.json`, and `master_resume.yaml` schema. |
| `log_application` | `company`, `role`, `jd_link`, `match_score`, `verdict`, `resume_file`, `location`, `status`, `notes`, `tracker_path` | `ApplicationRecord` JSON | Idempotent upsert keyed on `jd_link`. |
| `update_status` | `jd_link: str`, `status: str`, `notes: str | None`, `tracker_path: str` | `ApplicationRecord` JSON | Allowed statuses: `Saved`, `Applied`, `Interview`, `Rejected`, `Offer`. |

## Connected External MCP Servers (`config/mcp_servers.example.json`)
- **filesystem**: Scoped workspace access for reading JDs and inspecting `outputs/`.
- **google-sheets / gdrive**: Optional cloud tracker replacement behind `ApplicationTracker`.
- **gmail**: Drafts only (`create_draft`); human-in-the-loop rule forbids auto-sending.

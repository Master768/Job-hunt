# JobPilot

Honest, deterministic, human-in-the-loop **resume-vs-JD evaluator, tailor, 1-page LaTeX renderer, and application tracker** built in Python 3.11+.

## Core Guarantees
1. **No Fabrication:** Outputs may only use facts in `master_resume.yaml`. Skills marked `needs_evidence: true` are never added to tailored resumes and are reported as gaps.
2. **Human-in-the-Loop:** LangGraph approval gates pause before export (Gate A: review PDF, selection report, and `diff.txt`) and before marking an application `Applied` (Gate B). Nothing is ever auto-submitted or auto-emailed.
3. **Deterministic Scoring:** Scores are computed in pure Python from `config/scoring.yaml` (`45 / 15 / 25 / 15`). LLMs only extract JD structure and verify evidence quotes (rejected if not an exact substring of the resume), with SQLite response caching.

---

## Architecture & 5-Agent Orchestration

JobPilot is orchestrated by a **LangGraph `StateGraph(MultiAgentState)`** supervisor ([supervisor.py](src/jobpilot/agents/supervisor.py)) with `MemorySaver` checkpointing, typed Pydantic handoffs, per-agent `AgentTrace` telemetry, and a **$0 API-key** IDE Chat/MCP entry point:

```mermaid
flowchart TB
    subgraph Entry["Entry Surfaces ($0 Chat/MCP or CLI/API)"]
        Chat["IDE Chat Persona (AGENTS.md / CLAUDE.md / SKILL.md)"] -->|"$0 ParsedJD + MCP"| MCP["FastMCP Server (mcp_server.py)"]
        Raw["JD (Text / URL) + master_resume.yaml"] --> Supervisor
        MCP --> Supervisor
    end

    subgraph Supervisor["5-Agent LangGraph Supervisor (MultiAgentState + AgentTrace)"]
        A1["1. JDAnalystAgent (jd_analyst)\nParsedJD + keyword backfill"] --> A2["2. EvidenceJudgeAgent (evidence_judge)\nMatchers + exact-quote check + 45/15/25/15 scorer"]
        A2 -->|"skip / parse_suspect"| Stop1(["END (Short-Circuit)"])
        A2 -->|"apply / tailor first"| A3["3. ResumeStrategistAgent (strategist)\nTop 3 projects, verified skills, 1-page fit"]
        A3 --> A4["4. FactCheckAuditorAgent (auditor)\nProgrammatic + drift verification"]
        A4 -->|"auditor_feedback (bounded repair)"| A3
        A4 -->|"export_blocked = true"| Stop2(["END (Blocked)"])
        A4 -->|"verified"| A5["5. PackagerOutreachAgent (packager)\n1-page LaTeX/PDF + diff.txt + report"]
    end

    A5 --> GateA["Gate A (interrupt): Human reviews PDF & diff"]
    GateA -->|"rejected"| Stop3(["END"])
    GateA -->|"approved"| GateB["Gate B (interrupt): Manual submit -> log_application"]
```

### The 5 Specialized Agents
1. **`JDAnalystAgent`** ([jd_analyst/agent.py](src/jobpilot/agents/jd_analyst/agent.py)): Extracts structured `ParsedJD` (or accepts `$0` in-chat `parsed_jd_json` / `ZeroKeyLLM`) with deterministic synonym backfill.
2. **`EvidenceJudgeAgent`** ([evidence_judge/agent.py](src/jobpilot/agents/evidence_judge/agent.py)): Evaluates keyword + semantic similarity, enforces exact-substring quote verification, and scores deterministically (`45 / 15 / 25 / 15`). Short-circuits `skip` / `parse_suspect` roles.
3. **`ResumeStrategistAgent`** ([strategist/agent.py](src/jobpilot/agents/strategist/agent.py)): Ranks and selects top 3 diverse projects (`4/3/3` bullets), verified skills (excluding `needs_evidence: true`), JD-relevant **certifications & achievements**, and `summary_facts` summary.
4. **`FactCheckAuditorAgent`** ([auditor/agent.py](src/jobpilot/agents/auditor/agent.py)): Runs two-layer verification (programmatic claim/metric check + meaning-drift check) with a **bounded Auditor → Strategist repair loop** before blocking or approving export.
5. **`PackagerOutreachAgent`** ([packager/agent.py](src/jobpilot/agents/packager/agent.py)): Compiles the strictly 1-page ATS-safe PDF (`templates/resume_template.tex.j2`), automatically trims optional **achievements/certifications** first if space is tight, generates `diff.txt` and before/after reports, and pauses at **Gate A** and **Gate B** before logging.

---

## Setup

### AI Chat Quickstart (No API Keys Needed)
Clone the repo directly into your target folder (note the trailing `.` so all files land in the same folder without a nested subfolder) and open it in **Antigravity, Claude Code, Cowork, Codex, or Cursor**—it runs **100% free right inside your chat**:
```powershell
git clone https://github.com/Master768/Job-hunt.git .
```
1. **Auto-Recognized Persona**: Root [AGENTS.md](AGENTS.md), [CLAUDE.md](CLAUDE.md), and [.agents/skills/jobpilot/SKILL.md](.agents/skills/jobpilot/SKILL.md) automatically configure **JobPilot** on open. It detects the `Alex Rivera` sample `master_resume.yaml` and asks for your real details, projects, and results first.
2. **GitHub & Multi-Resume Onboarding + Google XYZ Bullets**: Share 1+ resumes (`.pdf`, `.tex`, `.md`, `.txt`), describe your projects & results, or paste a GitHub profile/repo URL (`read_github_projects` reads all `README.md` files or only the repos you select). JobPilot drafts **Google XYZ** bullets (*Accomplished X as measured by Y, by doing Z*), deduplicates overlaps, and builds `master_resume.yaml` via `ingest_resume`.
3. **Fast Local MCP Server**: [.mcp.json](.mcp.json) registers `jobpilot.mcp_server` locally using fast deterministic trigram embeddings by default (no slow PyTorch model load) and in-chat `parsed_jd_json` parsing with no external API keys.
4. **Paste JD → Verified 1-Page PDF**: Paste any JD in chat to get an `apply` / `tailor first` / `skip` verdict and a verified 1-page ATS-safe PDF (with human confirmation at Gate A & Gate B).

### Windows (Local Development)
1. **Python 3.11+ & `uv`**:
   ```powershell
   $env:UV_LINK_MODE = "copy"
   uv sync --extra dev
   ```
2. **LaTeX (`pdflatex` or `tectonic`)**:
   - Install **MiKTeX** (`winget install MiKTeX.MiKTeX`) or **Tectonic** (`winget install Tectonic.Tectonic`).
   - Run `pdflatex --enable-installer -interaction=nonstopmode sample_resume.tex` once so MiKTeX installs `cmap`, `mathptmx`, `geometry`, `enumitem`, and `hyperref`.
3. **LLM API Key** (for live LLM mode; optional for offline tests/demo):
   ```powershell
   $env:OPENAI_API_KEY = "sk-..."
   $env:JOBPILOT_LLM_MODEL = "openai/gpt-4o-mini"
   ```

### Docker & Cloud Run
See [docs/deployment.md](docs/deployment.md) and [Dockerfile](Dockerfile) (`python:3.11-slim` + TeX Live, no secrets baked into the image, `--min-instances 0` scale-to-zero).

---

## Usage

### Task Runner (`tasks.ps1`)
```powershell
.\tasks.ps1 lint     # ruff check
.\tasks.ps1 test     # pytest -v (52 tests)
.\tasks.ps1 eval     # 25-JD offline evaluation harness
.\tasks.ps1 demo     # end-to-end demo on data/jds/jd_01.txt
.\tasks.ps1 api      # FastAPI server on :8000
.\tasks.ps1 ui       # Streamlit UI
.\tasks.ps1 mcp      # FastMCP stdio server
```

### CLI & API Examples
```powershell
# Evaluate resume vs JD
.venv\Scripts\python.exe -m jobpilot.evaluate --resume master_resume.yaml --jd data/jds/jd_01.txt

# FastAPI endpoints: POST /evaluate, POST /tailor, POST /applications, GET /applications, PATCH /applications/status
.venv\Scripts\uvicorn.exe jobpilot.api:app --reload
```
MCP tool schemas are documented in [docs/mcp_tools.md](docs/mcp_tools.md) with sample client config in [config/mcp_servers.example.json](config/mcp_servers.example.json).

---

## Measured Results

### 1. 25-JD Evaluation Harness (`data/jds/`, `master_resume.yaml`, offline mode)
- **Spearman correlation** (score vs. hand label): `0.5647`
- **Pearson correlation** (score vs. hand label): `0.7078`

| Actual \ Predicted | `apply` | `tailor first` | `skip` |
| --- | ---: | ---: | ---: |
| **`strong` (4)** | 0 | 2 | 2 |
| **`medium` (6)** | 0 | 0 | 6 |
| **`weak` (15)** | 0 | 0 | 15 |

*(Live LLM + `sentence-transformers` mode captures semantic equivalences beyond the offline exact-keyword stub; data-driven threshold midpoints are reported without auto-tuning `config/scoring.yaml`.)*

### 2. Keyword Coverage Before vs. After Tailoring (25 Real JDs)
- **Before (full `master_resume.yaml`):** `19.4%` average JD skill coverage
- **After (1-page tailored selection):** `19.4%` average JD skill coverage (`0%` verified keyword loss; `0` unproven skills fabricated)

### 3. Verifier Red-Team Catch Rate (`tests/test_verifier.py`)
- **Programmatic fake-claim injections** (made-up tool, inflated metric, unproven skill, fake project/employer, fabricated summary metric): **5 / 5 caught (100%)**
- **LLM meaning-drift check** (`"tested"` → `"deployed"`): **1 / 1 caught (100%)**

### 4. Latency & Cost per Application
- **Offline matching + selection:** `~0.014s` per JD; MiKTeX `pdflatex` render: `~2–4s` per PDF.
- **Live LLM mode:** `1` JD parse call + `N` cached evidence-judge calls (`0` repeat cost on cached inputs via `.jobpilot_cache/llm_cache.sqlite`).

---

## Known Limitations
- Offline harness mode uses exact keyword/alias matching and trigram embeddings, under-scoring semantic equivalents compared to live LLM + `sentence-transformers`.
- `master_resume.yaml` currently has `16` skills marked `needs_evidence: true`; linking real project evidence for those skills will raise recall on matching JDs.
- `ExcelApplicationTracker` stores rows in a local `.xlsx` file; swap behind `ApplicationTracker` for multi-user or cloud-hosted deployments.

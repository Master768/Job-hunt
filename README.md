# JobPilot

> **Honest, ATS-safe resume tailoring & job-match evaluation for *every* job role — running 100% free right inside your AI chat (no extra API keys needed).**

Whether you're applying for **Software Engineering, Data Science, AI/ML, Product Management, DevOps, Business Analytics, Finance, Marketing, or Operations**, JobPilot evaluates any job description against your real experience, writes crisp **Google XYZ** bullets from your actual work, blocks 100% of fabricated claims, and compiles a verified **1-page ATS-safe PDF**.

---

## Quick Start (Clone & Chat in 30 Seconds)

Clone directly into your target folder (note the trailing `.` so all files land in the same directory) and open it in **Antigravity, Claude Code, Cowork, Codex, or Cursor**:

```powershell
git clone https://github.com/Master768/Job-hunt.git .
```

### What Happens Automatically on Open
1. **Auto-Recognized Persona**: [AGENTS.md](AGENTS.md), [CLAUDE.md](CLAUDE.md), and [.agents/skills/jobpilot/SKILL.md](.agents/skills/jobpilot/SKILL.md) automatically launch **JobPilot** in your chat—no API keys or paid subscriptions required.
2. **Guided Onboarding (Any Role)**: JobPilot detects the sample `Alex Rivera` template and asks for *your* details first:
   - Existing resume(s) (`.pdf`, `.tex`, `.md`, `.txt`, `.yaml`)
   - Projects, work history, & measurable results
   - GitHub profile or repo URLs (all repos or only the projects you pick via `read_github_projects`)
   - Certifications & achievements (ranked by JD relevance when 1-page space permits)
3. **Google XYZ Bullet Generation**: Drafts concise (`<= 150` char) bullets in **Google XYZ** format (*"Accomplished **[X]** as measured by **[Y]**, by doing **[Z]**"*) strictly from your real facts, preserving your skill categories and flagging any unbacked skills as `needs_evidence: true`.
4. **Paste Any JD → Verified 1-Page PDF**: Get an honest `apply` / `tailor first` / `skip` verdict, skill gap report, and a compiled 1-page LaTeX PDF—with human approval at **Gate A** (review PDF & diff) and **Gate B** (manual submit only).

---

## Core Guarantees

- **Zero Fabrication (`INV-01`, `INV-02`)**: Outputs may only use facts verified in `master_resume.yaml`. Unproven skills (`needs_evidence: true`) are never exported and are always reported as gaps.
- **Role-Agnostic & Deterministic (`INV-04`)**: Pure-Python scoring (`45 / 15 / 25 / 15` via `config/scoring.yaml`) works for technical and non-technical roles alike.
- **Strictly 1-Page & ATS-Safe (`INV-06`)**: Automatically trims optional achievements/certifications first, then lowest-scoring bullets/skills until the compiled PDF fits on 1 page.
- **Human-in-the-Loop (`INV-03`, `INV-05`)**: Never auto-submits applications, never bypasses login/CAPTCHA gates, and never silently overwrites `master_resume.yaml` or `templates/resume_template.tex.j2`.

---

## Architecture & 5-Agent Orchestration

JobPilot is orchestrated by a **LangGraph `StateGraph(MultiAgentState)`** supervisor ([supervisor.py](src/jobpilot/agents/supervisor.py)) with `MemorySaver` checkpointing, typed Pydantic handoffs, per-agent `AgentTrace` telemetry, and a local **FastMCP** server ([mcp_server.py](src/jobpilot/mcp_server.py)):

```mermaid
flowchart TB
    subgraph Entry["Entry Surfaces (IDE Chat/MCP, CLI, API, UI)"]
        Chat["IDE Chat Persona (AGENTS.md / CLAUDE.md / SKILL.md)"] -->|"In-chat ParsedJD + MCP"| MCP["FastMCP Server (mcp_server.py)"]
        Raw["JD (Text / URL) + master_resume.yaml"] --> Supervisor
        MCP --> Supervisor
    end

    subgraph Supervisor["5-Agent LangGraph Supervisor (MultiAgentState + AgentTrace)"]
        A1["1. JDAnalystAgent (jd_analyst)\nParsedJD + keyword backfill"] --> A2["2. EvidenceJudgeAgent (evidence_judge)\nMatchers + exact-quote check + 45/15/25/15 scorer"]
        A2 -->|"skip / parse_suspect"| Stop1(["END (Short-Circuit)"])
        A2 -->|"apply / tailor first"| A3["3. ResumeStrategistAgent (strategist)\nTop projects, verified skills, certs/achievements, 1-page fit"]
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
1. **`JDAnalystAgent`** ([jd_analyst/agent.py](src/jobpilot/agents/jd_analyst/agent.py)): Extracts structured `ParsedJD` (or accepts in-chat `parsed_jd_json` / `ZeroKeyLLM`) with deterministic synonym backfill.
2. **`EvidenceJudgeAgent`** ([evidence_judge/agent.py](src/jobpilot/agents/evidence_judge/agent.py)): Evaluates keyword + semantic similarity, enforces exact-substring quote verification (preferring project bullets over skill lists), and scores deterministically (`45 / 15 / 25 / 15`).
3. **`ResumeStrategistAgent`** ([strategist/agent.py](src/jobpilot/agents/strategist/agent.py)): Ranks and selects top projects, verified skills, JD-relevant **certifications & achievements**, and a concise `summary_facts` summary.
4. **`FactCheckAuditorAgent`** ([auditor/agent.py](src/jobpilot/agents/auditor/agent.py)): Runs two-layer verification (programmatic claim/metric check + meaning-drift check) with a **bounded Auditor → Strategist repair loop**.
5. **`PackagerOutreachAgent`** ([packager/agent.py](src/jobpilot/agents/packager/agent.py)): Compiles the 1-page ATS-safe PDF ([resume_template.tex.j2](templates/resume_template.tex.j2)), trims optional achievements/certifications first if space is tight, writes `diff.txt` & `evaluation_before_after.md`, and pauses at **Gate A** and **Gate B**.

---

## Local Setup & Preflight Check

1. **Python 3.11+ & `uv`**:
   ```powershell
   $env:UV_LINK_MODE = "copy"
   uv sync
   ```
2. **LaTeX (`pdflatex` or `tectonic`)**:
   - Install **MiKTeX** (`winget install MiKTeX.MiKTeX`) or **Tectonic** (`winget install Tectonic.Tectonic`).
   - Run `pdflatex --enable-installer -interaction=nonstopmode sample_resume.tex` once so MiKTeX installs `cmap`, `mathptmx`, `geometry`, `enumitem`, and `hyperref`.
3. **Run Preflight Check (`jobpilot.doctor`)**:
   ```powershell
   .venv\Scripts\python.exe -m jobpilot.doctor
   ```
   Verifies `pdflatex`, `pypdf`, `.mcp.json`, and `master_resume.yaml` in one command.
4. **Optional External LLM Key** *(only if you want to override the built-in IDE chat / `ZeroKeyLLM` mode)*:
   ```powershell
   $env:OPENAI_API_KEY = "sk-..."
   $env:JOBPILOT_LLM_MODEL = "openai/gpt-4o-mini"
   ```

---

## Usage (Chat, CLI, API, UI, MCP)

```powershell
# Preflight health check
.venv\Scripts\python.exe -m jobpilot.doctor

# Evaluate resume vs JD via CLI
.venv\Scripts\python.exe -m jobpilot.evaluate --resume master_resume.yaml --jd path/to/jd.txt

# FastAPI server: POST /evaluate, POST /tailor, POST /applications, GET /applications, PATCH /applications/status
.venv\Scripts\uvicorn.exe jobpilot.api:app --reload

# Streamlit UI
.venv\Scripts\streamlit.exe run src/jobpilot/ui.py

# FastMCP stdio server (auto-configured in .mcp.json)
.venv\Scripts\python.exe -m jobpilot.mcp_server
```
MCP tool schemas are documented in [docs/mcp_tools.md](docs/mcp_tools.md) with sample client config in [config/mcp_servers.example.json](config/mcp_servers.example.json).

---

## Measured Benchmarks

- **25-JD Evaluation Harness (offline mode)**: Spearman correlation `0.5647`, Pearson correlation `0.7078`, `0%` verified keyword loss after 1-page tailoring, `0` fabricated skills.
- **Verifier Red-Team Catch Rate**: `5/5 (100%)` programmatic fake-claim injections caught + `1/1 (100%)` LLM meaning-drift check caught.
- **Latency**: `~0.014s` offline matching/selection per JD; `~2–4s` MiKTeX `pdflatex` PDF render.

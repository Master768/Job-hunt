---
title: "JobPilot — Initiative PRD"
template: prd
label: "Initiative PRD"
version: 1.5.0
status: final
created: "2026-12-11"
updated: "2026-12-11"
view: offer
mode: freeform
sources:
  - ../brainstorm-jobpilot-product/ideas.md
  - ../../README.md
  - ../../master_resume.yaml
---

# JobPilot — Initiative PRD

## Table of Contents
- [Problem and users](#problem-and-users)
- [OKRs](#okrs)
- [Scope and non-goals](#scope-and-non-goals)
- [Invariants](#invariants)
- [Shared nouns and seams](#shared-nouns-and-seams)
- [Journeys](#journeys)
- [Capabilities Matrix](#capabilities-matrix)
- [Epic map](#epic-map)
- [Deferred decisions and risks](#deferred-decisions-and-risks)

## Problem and users
- **Reader & inputs:** Engineering, product, and portfolio reviewers; builds on [ideas.md](../brainstorm-jobpilot-product/ideas.md), [README.md](../../README.md), and [master_resume.yaml](../../master_resume.yaml).
- **Problem:** Regenerating resumes per JD in DOCX breaks ATS parsing, takes manual effort, and risks LLM-invented claims that HR screens out.
- **Primary user:** Job seeker targeting AI Engineer, Data Science, AI Agent Evaluation, and internship roles.
- **Secondary reader:** HR recruiters and AI/ML hiring managers evaluating JobPilot as a portfolio project.
- **Non-users:** Automated mass-apply bots or users seeking ungrounded resume fabrication.

## OKRs
*Objective 1: Prove honest, ATS-safe resume tailoring with measurable AI evaluation quality.*

| ID | Key Result | Today | Passable (Floor) | Good (Target) | Excellent (Stretch) | Measurement & Timing | Epics |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **OKR-1 — Red-team catch rate** | Verifier blocks fabricated tools, metrics, unproven skills, and drift | 100% (6/6 offline) | 100% on programmatic + drift suite | 100% across expanded 15-attack suite | 100% + zero false blocks on clean runs | `pytest` red-team suite on every PR | E01 |
| **OKR-2 — Live JD agreement** | Spearman correlation of score vs. 25 hand-labeled JDs | 0.5647 (offline stub) | >= 0.70 | >= 0.80 | >= 0.88 | `eval_harness/run_eval.py` live LLM run | E03 |
| **OKR-3 — ATS PDF extractability** | Keyword retention & link integrity in compiled 1-page PDF | Verified on fixture (8/8 links) | >= 95% verified keywords extracted | 100% keywords + 1-page enforced | 100% keywords + reading-order & visual parity | Automated `pypdf`/`pymupdf` round-trip check | E01, E03 |
| **OKR-4 — End-to-end tailoring speed** | Time from JD paste to approved PDF + apply handoff + Excel log | ~20s offline | <= 60s | <= 30s | <= 15s (cached) | Timed CLI/UI run per application | E01, E02 |
| **OKR-5 — Multi-agent orchestration reliability** | Typed Pydantic handoff pass rate & conditional routing (`skip` / `parse suspect` / Gate A) with zero silent failures | 63/63 unit tests passing | 100% schema-validated handoffs + explicit fallback logging | 100% orchestration & failure-injection tests passing | Full per-agent latency, token, and fallback telemetry in every run | `pytest` orchestration suite + multi-model CLI spread check | E01, E03 |

**Counter-metrics:**
- `0` unproven (`needs_evidence: true`) skills or fabricated claims exported (keeps **OKR-3** keyword retention honest).
- `<= 1` page PDF output enforced on every export (keeps **OKR-1** & **OKR-3** honest without shrinking readability).

## Scope and non-goals
- **In now (`E01–E03`):**
  - **E01 — ATS-Safe Tailoring & Verification:** Human brings job link + JD -> evaluate & score -> select & verify -> render 1-page ATS-verified PDF.
  - **E02 — Apply-Page Handoff & Excel Tracker:** After Gate A approval, save PDF, open the job's apply page for manual submission, and log/update status in Excel (Gate B).
  - **E03 — Portfolio Benchmark & Recruiter Proof:** Live 25-JD LLM benchmark, ATS PDF round-trip check, `master_resume.yaml` evidence pass, and UI/PDF walkthrough in `README.md`.
- **Later (`E04`):** Past-5-day public job-board discovery (Greenhouse/Ashby/RSS) + batch scoring when user wants automated sourcing.
- **Never:** Auto-submitting applications, bypassing login/CAPTCHA/ToS gates, or fabricating unverified skills/metrics.

| Area | Stays as it is | Changes | Added | Must not change |
| --- | --- | --- | --- | --- |
| **Core & Agents** | 5-agent LangGraph supervisor, pure-Python scorer, SQLite LLM cache | Harden apply-page handoff & ATS PDF check | Live 25-JD benchmark + ATS round-trip test | Exact-substring evidence guardrail & no-fabrication rule |
| **UI & Tracker** | Streamlit UI & `ExcelApplicationTracker` | Add 1-click "Open Apply Page" after Gate A | UI walkthrough & screenshots in `README.md` | Human-in-the-loop Gate A & Gate B pauses |

## Invariants
- **INV-01 — Grounded export only (Ubiquitous):** The system shall export only claims, numbers, tools, employers, and skills that match verified entries in `master_resume.yaml`.
- **INV-02 — Unproven skills excluded (Ubiquitous):** The system shall exclude `needs_evidence: true` skills from resume output and report them as gaps.
- **INV-03 — Human in the loop (Ubiquitous):** The system shall never auto-submit applications or bypass login, CAPTCHA, or site terms; Gate A and Gate B require human confirmation.
- **INV-04 — Deterministic scoring (Ubiquitous):** The system shall compute match scores in pure Python from configured weights and cached LLM outputs.
- **INV-05 — Immutable source artifacts (Ubiquitous):** The system shall never modify `master_resume.yaml` or base `resume.tex` / `resume_template.tex.j2` during execution.
- **INV-06 — Single-page ATS-safe output (IF ... THEN):** IF a compiled PDF exceeds one page, THEN the system shall drop the lowest-scoring eligible bullet or skill and recompile.

## Shared nouns and seams
- **Core nouns:**
  - `MasterResume`: Validated YAML profile (`projects`, `skills` with `evidence` or `needs_evidence`, `summary_facts`, `title_options`, `education`, `selection_config`).
  - `ParsedJD`: Structured job description (`title`, `company`, `job_link`, `must_have_skills`, `nice_to_have_skills`, `responsibilities`, `keywords`, `seniority`).
  - `EvaluationReport`: Pure-Python weighted score (`must_haves: 45`, `nice_to_haves: 15`, `project_relevance: 25`, `level_fit: 15`), verdict (`apply` / `tailor first` / `skip` / `parse suspect`), evidence quotes, and gap split.
  - `TailoredSelection`: Ranked top-3 projects, adaptive bullet selection, verified skill ordering, and grounded summary facts.
  - `VerificationResult`: Programmatic + LLM drift audit blocking export on any ungrounded claim.
  - `AgentTrace`: Per-agent execution record (`agent_name`, `model_used`, `finish_reason`, `retries`, `cache_hit`, `latency_ms`) for multi-agent observability and evaluation.
  - `ApplicationRecord`: Idempotent tracker row keyed by `job_link` (`date`, `company`, `role`, `job_link`, `location`, `match_score`, `verdict`, `resume_file`, `status`, `follow_up_date`, `notes`).
- **System seams:**
  - **5-Agent LangGraph Orchestrator (`src/jobpilot/agents/` + `pipeline.py`):** Typed Pydantic handoffs across `jd_analyst` -> `evidence_judge` -> `strategist` -> `auditor` -> `packager`, with conditional routing (`skip` / `parse suspect` short-circuit, `auditor` block on drift), OpenRouter model fallback (`core/llm/`), and SQLite LLM caching.
  - **Evaluation Harness Seam (`eval_harness/` + `tests/`):** Independent evaluation layer scoring both **orchestration** (schema validation, fallback recovery, conditional routing, red-team drift catch rate) and **decision quality** (25-JD Spearman correlation, verdict confusion matrix, multi-model spread).
  - **Renderer Seam (`packager`):** Jinja2 LaTeX template (`resume_template.tex.j2`) + LaTeX compiler (`tectonic` / `pdflatex`) + `pypdf` page-count & text-extraction check.
  - **Tracker Seam (`tracker.py`):** Abstract tracker interface backed by `ExcelApplicationTracker` (`openpyxl`, `data/applications.xlsx`) so Google Sheets can swap in without changing callers.
  - **Surface Seams:** CLI (`python -m jobpilot.evaluate`), Streamlit UI (`ui.py`), FastAPI (`api.py`), and MCP server (`mcp_server.py`).

## Journeys
- **JRN-01 — High-Score JD to Approved PDF & Apply Handoff (Primary):**
  1. User pastes a job link and JD into the Streamlit UI (or CLI).
  2. `jd_analyst` + `evidence_judge` parse the JD, check `master_resume.yaml`, and produce an `EvaluationReport` (score + verdict + gaps).
  3. User sees a strong/medium score (`apply` or `tailor first`) and proceeds to tailoring.
  4. `strategist` selects top-3 projects, skills, and summary facts; `auditor` verifies zero fabrication; `packager` compiles a 1-page ATS-safe PDF and before/after diff.
  5. **Gate A (Human Approval):** User inspects the 1-page PDF, selection report, and diff, then clicks **Approve & Open Apply Page**.
  6. JobPilot saves `outputs/<company>_<role>/resume.pdf`, logs/updates the row in `data/applications.xlsx` with status `Saved`, and opens `job_link` in the user's browser.
  7. **Gate B (Human Submission):** User submits the application manually on the company site and updates the Excel status to `Applied` (and later `Interview` / `Rejected` / `Offer`).
- **JRN-02 — Low-Score JD Early Stop:**
  1. User pastes a job link and JD; evaluator finds `< 1/3` must-have coverage and returns `skip`.
  2. Pipeline stops before tailoring (`E01` selection/rendering skipped), saving time and LLM cost while showing the exact missing requirements.

## Capabilities Matrix
| Capability | Today | Target | Epic |
| --- | --- | --- | --- |
| LangGraph 5-agent orchestration + typed Pydantic handoffs | Implemented (`pipeline.py`, `agents/`) | Full per-agent `AgentTrace` logging + failure-injection orchestration tests | E01, E03 |
| JD parsing + OpenRouter model fallback & sanity checks | Implemented (`jd_analyst`) | Hardened live benchmark + multi-model spread evaluation | E01, E03 |
| Exact-substring evidence judge + pure-Python scorer | Implemented (`evidence_judge`) | Live Spearman >= 0.70 (floor) / >= 0.80 (target) across 25 JDs | E01, E03 |
| Adaptive 1-page selection + LaTeX escaping + verifier | Implemented (`strategist`, `auditor`, `packager`) | 100% red-team catch rate (15-attack suite) + ATS `pypdf` round-trip check | E01, E03 |
| Excel tracker + Streamlit Gate A / Gate B workflow | Implemented (`tracker.py`, `ui.py`) | 1-click "Open Apply Page" after Gate A + `Saved` log | E02 |
| `master_resume.yaml` evidence coverage for core skills | 16 skills marked `needs_evidence: true` | Repo/project evidence linked or unbacked skills pruned | E03 |
| Multi-agent evaluation & portfolio proof (`README.md`) | Partial `README.md` | Full benchmark tables, LangGraph architecture diagram, agent eval & UI/PDF walkthrough | E03 |
| Past-5-day public job-board discovery (Greenhouse/Ashby/RSS) | Not started | Deferred to Phase 2 | E04 |

## Epic map
| Epic | Scope & Goal | Key Deliverables | Horizon |
| --- | --- | --- | --- |
| **E01 — Multi-Agent Orchestration, Tailoring & Verification** | Harden the 5-agent LangGraph state machine, typed handoffs, red-team guardrails, and 1-page LaTeX PDF pipeline | Per-agent `AgentTrace` telemetry, failure-injection orchestration tests, expanded 15-attack red-team suite, automated `pypdf` ATS extractability check | Now |
| **E02 — Apply-Page Handoff & Excel Tracker** | Streamline Gate A approval -> apply-page browser launch -> Excel `Saved` logging -> Gate B manual `Applied` update | 1-click "Approve & Open Apply Page" in Streamlit UI, idempotent `job_link` Excel upsert, documented Excel status workflow | Now |
| **E03 — Multi-Agent Evaluation & Portfolio Proof** | Prove JobPilot's multi-agent orchestration and evaluation rigor for AI Engineer / Data Science / AI Eval roles | `master_resume.yaml` evidence pass, live 25-JD OpenRouter benchmark (`run_eval.py`) with confusion matrix & multi-model spread, `README.md` agent-eval tables & walkthrough | Now |
| **E04 — Past-5-Day Public Job Discovery** | Automated sourcing of recent AI/DS/Eval postings from public boards & RSS feeds | Public ATS board fetcher (Greenhouse/Ashby/RSS), 5-day recency filter, batch scoring queue | Later |

## Deferred decisions and risks
- **Deferred decisions:**
  - **E04 sourcing channels & cadence:** Which public job boards/RSS feeds to poll and whether to run on a local schedule.
  - **Tracker backend swap:** Moving from `ExcelApplicationTracker` (`openpyxl`) to Google Sheets via the existing tracker interface.
  - **Cloud deployment:** Containerized Cloud Run deployment vs. local-first Windows execution.
- **Key risks & mitigations:**
  - **LLM provider drift or rate limits:** Mitigated by OpenRouter startup model validation, ordered fallback list (`config/llm.yaml`), and SQLite response caching.
  - **ATS parser variance across employers:** Mitigated by single-column LaTeX (`resume_template.tex.j2`) and automated `pypdf` text/link round-trip verification (`OKR-3`).
  - **Short skills section from `needs_evidence: true`:** Mitigated in `E03` by linking real project/repo evidence in `master_resume.yaml` or pruning unbacked skills.

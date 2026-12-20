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
| **OKR-4 — End-to-end tailoring speed** | Time from JD paste to verified 1-page PDF (chat/Skill+MCP or CLI) | ~20s offline | <= 60s | <= 30s | <= 15s (cached) | Timed CLI/MCP run per application | E01, E02 |
| **OKR-5 — Multi-agent orchestration reliability** | Typed Pydantic handoff pass rate & conditional routing (`skip` / `parse suspect` / Gate A) with zero silent failures | 63/63 unit tests passing | 100% schema-validated handoffs + explicit fallback logging | 100% orchestration & failure-injection tests passing | Full per-agent latency, token, and fallback telemetry in every run | `pytest` orchestration suite + multi-model CLI spread check | E01, E03 |

**Counter-metrics:**
- `0` unproven (`needs_evidence: true`) skills or fabricated claims exported (keeps **OKR-3** keyword retention honest).
- `<= 1` page PDF output enforced on every export (keeps **OKR-1** & **OKR-3** honest without shrinking readability).

## Scope and non-goals
- **In now (`E01–E03`):**
  - **E01 — Multi-Agent Orchestration, Tailoring & Verification:** Harden 5-agent LangGraph pipeline, `AgentTrace` telemetry, failure-injection orchestration tests, 15-attack red-team suite, and 1-page ATS-verified PDF check.
  - **E02 — Zero-Key Skill, MCP & Multi-Resume Ingestion:** Portable Skill + local MCP server for Antigravity, Claude Code, and Cowork (`$0` API key): drop 1+ resumes -> auto-build & deduplicate `master_resume.yaml` -> paste JD in chat -> get eligibility verdict (`apply` / `tailor first` / `skip`) + verified 1-page PDF.
  - **E03 — Multi-Agent Evaluation & Portfolio Proof:** Live 25-JD OpenRouter benchmark, multi-model spread CLI, `master_resume.yaml` evidence pass, and resume-ready metrics/walkthrough in `README.md`.
- **Paused / Later:**
  - **E04 — Past-5-Day Public Job Discovery (Later):** Automated public job-board sourcing & batch scoring.
  - **Excel / Google Sheets Tracker (Paused):** Existing `tracker.py` remains parked in the repo; no active tracker or apply-page handoff work until a free, low-friction sync path is chosen.
- **Never:** Auto-submitting applications, bypassing login/CAPTCHA/ToS gates, or fabricating unverified skills/metrics.

| Area | Stays as it is | Changes | Added | Must not change |
| --- | --- | --- | --- | --- |
| **Core & Agents** | 5-agent LangGraph supervisor, pure-Python scorer, SQLite LLM cache | Expose shared deterministic contracts to MCP tools + add `AgentTrace` | Multi-resume ingestion & deduplication + live 25-JD benchmark | Exact-substring evidence guardrail & no-fabrication rule |
| **User Surface & Tracker** | `tracker.py` parked as-is; Streamlit UI optional | Shift primary user flow to zero-key Skill + MCP in chat | Portable `jobpilot` Skill (`SKILL.md`) for Antigravity / Claude Code / Cowork | Human-in-the-loop Gate A review & `needs_evidence: true` guard |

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
  - **Surface Seams:** Portable `jobpilot` Skill + MCP server (`mcp_server.py`) for zero-key IDE chat usage, CLI (`python -m jobpilot.evaluate`) for benchmarks, plus optional Streamlit UI (`ui.py`) and FastAPI (`api.py`).

## Journeys
- **JRN-01 — Zero-Key Multi-Resume Ingestion & Deduplication:**
  1. New user shares one or more existing resume files (PDF, DOCX, or `.tex`) in Antigravity, Claude Code, or Cowork.
  2. The host LLM extracts structured candidate facts and calls JobPilot's local MCP ingestion tool, which deduplicates overlapping bullets/projects via similarity check and writes `master_resume.yaml`.
  3. Any skill without a supporting project bullet is automatically flagged `needs_evidence: true` and surfaced to the user in chat for confirmation.
- **JRN-02 — High-Score JD to Verified 1-Page PDF (Primary):**
  1. User pastes a JD (and optional job link) in chat (or CLI).
  2. JobPilot evaluates eligibility against `master_resume.yaml` and returns an `EvaluationReport` (`apply` / `tailor first` / `skip` + gaps).
  3. If eligible, `strategist` + `auditor` + `packager` select verified content, block any drift, and compile a 1-page ATS-safe PDF for human Gate A review.
- **JRN-03 — Low-Score JD Early Stop:**
  1. User pastes a JD; evaluator finds `< 1/3` must-have coverage and returns `skip`.
  2. Pipeline stops before tailoring, saving time and tokens while listing the exact missing requirements.

## Capabilities Matrix
| Capability | Today | Target | Epic |
| --- | --- | --- | --- |
| LangGraph 5-agent orchestration + typed Pydantic handoffs | Implemented (`pipeline.py`, `agents/`) | Full per-agent `AgentTrace` logging + failure-injection orchestration tests | E01, E03 |
| JD parsing + OpenRouter model fallback & sanity checks | Implemented (`jd_analyst`) | Hardened live benchmark + multi-model spread evaluation | E01, E03 |
| Exact-substring evidence judge + pure-Python scorer | Implemented (`evidence_judge`) | Live Spearman >= 0.70 (floor) / >= 0.80 (target) across 25 JDs | E01, E03 |
| Adaptive 1-page selection + LaTeX escaping + verifier | Implemented (`strategist`, `auditor`, `packager`) | 100% red-team catch rate (15-attack suite) + ATS `pypdf` round-trip check | E01, E03 |
| Zero-key Skill + MCP workflow & multi-resume ingestion/dedupe | Partial (`mcp_server.py`) | Portable `jobpilot` Skill + `ingest_resume` merge/dedupe + `$0`-key chat flow | E02 |
| `master_resume.yaml` evidence coverage for core skills | 16 skills marked `needs_evidence: true` | Repo/project evidence linked or unbacked skills pruned | E03 |
| Multi-agent evaluation & portfolio proof (`README.md`) | Partial `README.md` | Full benchmark tables, LangGraph architecture diagram, agent eval & walkthrough | E03 |
| Past-5-day public job-board discovery & Excel/Sheets tracker | Tracker built (`tracker.py`); discovery not started | Paused / deferred to Phase 2 | E04 |

## Epic map
| Epic | Scope & Goal | Key Deliverables | Horizon |
| --- | --- | --- | --- |
| **E01 — Multi-Agent Orchestration, Tailoring & Verification** | Harden the 5-agent LangGraph state machine, typed handoffs, red-team guardrails, and 1-page LaTeX PDF pipeline | Per-agent `AgentTrace` telemetry, failure-injection orchestration tests, expanded 15-attack red-team suite, automated `pypdf` ATS extractability check | Now |
| **E02 — Zero-Key Skill, MCP & Multi-Resume Ingestion** | Let external users run JobPilot inside Antigravity, Claude Code, or Cowork for `$0` API cost from resume upload to verified 1-page PDF | Portable `jobpilot` Skill (`SKILL.md`), `ingest_resume` MCP tool with multi-resume deduplication & `needs_evidence: true` guard, `evaluate_fit` + `tailor_and_render` MCP tools | Now |
| **E03 — Multi-Agent Evaluation & Portfolio Proof** | Prove JobPilot's multi-agent orchestration and evaluation rigor for AI Engineer / Data Science / AI Eval roles | `master_resume.yaml` evidence pass, live 25-JD OpenRouter benchmark (`run_eval.py`) with confusion matrix & multi-model spread, `README.md` agent-eval tables & walkthrough | Now |
| **E04 — Past-5-Day Public Job Discovery & Tracker (Later/Paused)** | Automated sourcing of recent postings and Excel/Google Sheets tracking | Public ATS board fetcher (Greenhouse/Ashby/RSS), 5-day recency filter, resumed tracker sync | Later |

## Deferred decisions and risks
- **Deferred decisions:**
  - **Excel / Google Sheets tracker (`tracker.py`):** Paused in `Now` until a free, zero-friction sync workflow is needed; existing code remains parked in the repo.
  - **E04 sourcing channels & cadence:** Which public job boards/RSS feeds to poll in Phase 2.
  - **Cloud deployment:** Containerized Cloud Run deployment vs. local-first IDE/CLI execution.
- **Key risks & mitigations:**
  - **LLM provider drift or rate limits:** Mitigated by OpenRouter startup model validation, ordered fallback list (`config/llm.yaml`), and SQLite response caching.
  - **ATS parser variance across employers:** Mitigated by single-column LaTeX (`resume_template.tex.j2`) and automated `pypdf` text/link round-trip verification (`OKR-3`).
  - **Short skills section from `needs_evidence: true`:** Mitigated in `E03` by linking real project/repo evidence in `master_resume.yaml` or pruning unbacked skills.

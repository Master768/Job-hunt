"""Tests for 5-agent LangGraph orchestration, AgentTrace telemetry, Gates A/B, and exports."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from langgraph.types import Command
from pydantic import BaseModel

from jobpilot.agents.auditor.verifier import VerificationResult, VerificationViolation
from jobpilot.agents.packager.renderer import RenderArtifacts
from jobpilot.agents.packager.tracker import ApplicationRecord, ApplicationStatus
from jobpilot.agents.supervisor import build_multi_agent_graph
from jobpilot.core.schemas import (
    AgentTrace,
    AreaScores,
    EvaluationReport,
    ParsedJD,
    SeniorityLevel,
    Verdict,
)


class _InMemoryTracker:
    def __init__(self) -> None:
        self.records: list[ApplicationRecord] = []

    def upsert(self, record: ApplicationRecord) -> ApplicationRecord:
        self.records.append(record)
        return record

    def update_status(
        self, jd_link: str, status: ApplicationStatus, notes: str | None = None
    ) -> ApplicationRecord:
        raise NotImplementedError

    def list_records(self) -> list[ApplicationRecord]:
        return list(self.records)


class _FakeLLM:
    def __init__(self, with_trace: bool = True) -> None:
        self.last_used_model = "fake-primary-model"
        self._with_trace = with_trace

    @property
    def last_call_trace(self) -> dict[str, object] | None:
        if not self._with_trace:
            return None
        return {
            "model_used": self.last_used_model,
            "finish_reason": "stop",
            "retries": 0,
            "cache_hit": False,
            "latency_ms": 12.5,
        }


def _sample_parsed_jd() -> ParsedJD:
    return ParsedJD(
        title="Backend Engineer",
        company="Acme Corp",
        must_have_skills=["Python", "FastAPI"],
        nice_to_have_skills=["Docker"],
        responsibilities=["Build APIs"],
        keywords=["Python", "FastAPI"],
        seniority=SeniorityLevel.MID,
    )


def _sample_eval(verdict: Verdict = Verdict.APPLY) -> EvaluationReport:
    return EvaluationReport(
        job_title="Backend Engineer",
        company="Acme Corp",
        overall_score=85.0 if verdict == Verdict.APPLY else 35.0,
        area_scores=AreaScores(
            must_haves=40.0 if verdict == Verdict.APPLY else 10.0,
            nice_to_haves=12.0,
            project_relevance=20.0,
            level_fit=13.0,
        ),
        verdict=verdict,
        must_have_coverage=1.0 if verdict == Verdict.APPLY else 0.2,
    )


class _FakeProject(BaseModel):
    bullets: list[str]


class _FakeSelection(BaseModel):
    projects: list[_FakeProject]
    skills: list[str]


class _FakeMaster(BaseModel):
    name: str


class _FakeDraft(BaseModel):
    text: str


def _sample_selection() -> _FakeSelection:
    return _FakeSelection(
        projects=[_FakeProject(bullets=["Built FastAPI service"])],
        skills=["Python", "FastAPI"],
    )


def _sample_artifacts(tmp_path: Path) -> RenderArtifacts:
    return RenderArtifacts(
        output_dir=tmp_path,
        tex_path=tmp_path / "resume.tex",
        pdf_path=tmp_path / "resume.pdf",
        selection_report_path=tmp_path / "selection_report.md",
        before_after_path=tmp_path / "before_after.md",
        diff_path=tmp_path / "diff.txt",
        page_count=1,
    )


def _base_state(tmp_path: Path) -> dict[str, object]:
    master_path = tmp_path / "master_resume.yaml"
    master_path.write_text("name: Test User\n", encoding="utf-8")
    tex_path = tmp_path / "resume.tex"
    tex_path.write_text("\\documentclass{article}\n", encoding="utf-8")
    return {
        "master_resume_path": str(master_path),
        "base_tex_path": str(tex_path),
        "jd_text": "Backend Engineer at Acme Corp requiring Python and FastAPI.",
        "company": "Acme Corp",
        "outputs_root": str(tmp_path / "outputs"),
        "rephrase": True,
        "max_repair_attempts": 1,
        "repair_attempts": 0,
        "messages": [],
    }


def _patch_agent_dependencies(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    verdict: Verdict = Verdict.APPLY,
    verify_results: list[VerificationResult] | None = None,
) -> dict[str, MagicMock]:
    parse_mock = MagicMock(return_value=_sample_parsed_jd())
    eval_mock = MagicMock(return_value=_sample_eval(verdict))
    master_mock = MagicMock(return_value=_FakeMaster(name="Test User"))
    select_mock = MagicMock(return_value=_sample_selection())

    if verify_results is None:
        verify_mock = MagicMock(
            return_value=VerificationResult(passed=True, export_blocked=False, violations=[], checks_run=5)
        )
    else:
        verify_mock = MagicMock(side_effect=verify_results)

    render_mock = MagicMock(return_value=_sample_artifacts(tmp_path))
    draft_mock = MagicMock(return_value=_FakeDraft(text="Dear Hiring Manager..."))

    monkeypatch.setattr("jobpilot.agents.jd_analyst.agent.parse_jd", parse_mock)
    monkeypatch.setattr("jobpilot.agents.evidence_judge.agent.evaluate_resume_vs_jd", eval_mock)
    monkeypatch.setattr("jobpilot.agents.strategist.agent.load_master_resume", master_mock)
    monkeypatch.setattr("jobpilot.agents.strategist.agent.select_content", select_mock)
    monkeypatch.setattr("jobpilot.agents.auditor.agent.load_master_resume", master_mock)
    monkeypatch.setattr("jobpilot.agents.auditor.agent.verify_selection", verify_mock)
    monkeypatch.setattr("jobpilot.agents.packager.agent.load_master_resume", master_mock)
    monkeypatch.setattr("jobpilot.agents.packager.agent.render_and_package", render_mock)
    monkeypatch.setattr("jobpilot.agents.packager.agent.draft_outreach", draft_mock)

    return {
        "parse_jd": parse_mock,
        "evaluate": eval_mock,
        "select": select_mock,
        "verify": verify_mock,
        "render": render_mock,
        "draft": draft_mock,
    }


def test_shared_package_exports() -> None:
    """E01-REQ-08: jobpilot.core and jobpilot.agents expose shared contracts without ImportError."""
    from jobpilot.agents import (
        AgentMessage,
        AgentTrace as AgentsAgentTrace,
        EvidenceJudgeAgent,
        FactCheckAuditorAgent,
        JDAnalystAgent,
        MultiAgentState,
        PackagerOutreachAgent,
        RenderArtifacts,
        ResumeStrategistAgent,
        ScoreDetails,
        VerificationResult,
        VerificationViolation,
        build_multi_agent_graph,
        compile_latex_tex,
        escape_latex,
        render_and_package,
        render_resume_tex,
        score_level_fit,
        selection_to_context,
        verify_selection,
    )
    from jobpilot.core import (
        AgentTrace,
        AllModelsFailedError,
        AreaScores,
        EvaluationReport,
        EvidenceJudgment,
        LiteLLMClient,
        LLMClient,
        ParsedJD,
        ResumeDocument,
        SeniorityLevel,
        Verdict,
    )

    assert AgentTrace is AgentsAgentTrace
    assert all(
        obj is not None
        for obj in [
            AgentMessage,
            AllModelsFailedError,
            AreaScores,
            EvaluationReport,
            EvidenceJudgeAgent,
            EvidenceJudgment,
            FactCheckAuditorAgent,
            JDAnalystAgent,
            LiteLLMClient,
            LLMClient,
            MultiAgentState,
            PackagerOutreachAgent,
            ParsedJD,
            RenderArtifacts,
            ResumeDocument,
            ResumeStrategistAgent,
            ScoreDetails,
            SeniorityLevel,
            Verdict,
            VerificationResult,
            VerificationViolation,
            build_multi_agent_graph,
            compile_latex_tex,
            escape_latex,
            render_and_package,
            render_resume_tex,
            score_level_fit,
            selection_to_context,
            verify_selection,
        ]
    )


def test_full_5_agent_graph_with_gates_and_traces(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """E01-REQ-01 & INV-03: Full 5-agent run preserves Gates A/B and records 5 AgentTrace entries."""
    _patch_agent_dependencies(monkeypatch, tmp_path, verdict=Verdict.APPLY)
    tracker = _InMemoryTracker()
    graph = build_multi_agent_graph(tracker=tracker, llm=_FakeLLM())
    cfg = {"configurable": {"thread_id": "test-full-run"}}

    state_after_gate_a = graph.invoke(_base_state(tmp_path), config=cfg)
    assert "__interrupt__" in state_after_gate_a
    assert state_after_gate_a["__interrupt__"][0].value["gate"] == "approval_gate_a"

    state_after_gate_b = graph.invoke(Command(resume={"approved": True}), config=cfg)
    assert "__interrupt__" in state_after_gate_b
    assert state_after_gate_b["__interrupt__"][0].value["gate"] == "approval_gate_b"

    final_state = graph.invoke(Command(resume={"applied": True}), config=cfg)
    assert "__interrupt__" not in final_state
    assert final_state["tracker_record"].status == ApplicationStatus.APPLIED

    traces = final_state["traces"]
    assert len(traces) == 5
    assert [t.agent_name for t in traces] == [
        "JDAnalystAgent",
        "EvidenceJudgeAgent",
        "ResumeStrategistAgent",
        "FactCheckAuditorAgent",
        "PackagerOutreachAgent",
    ]
    for trace in traces:
        assert isinstance(trace, AgentTrace)
        assert trace.model_used
        assert trace.finish_reason is not None
        assert trace.retries >= 0
        assert isinstance(trace.cache_hit, bool)
        assert trace.latency_ms >= 0.0

    # Deterministic nodes report deterministic model_used; LLM nodes report fake-primary-model
    assert traces[0].model_used == "fake-primary-model"
    assert traces[3].model_used == "deterministic"
    assert traces[4].model_used == "deterministic"


@pytest.mark.parametrize("verdict", [Verdict.SKIP, Verdict.PARSE_SUSPECT])
def test_short_circuit_on_skip_and_parse_suspect(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, verdict: Verdict
) -> None:
    """E01-REQ-02: SKIP or PARSE_SUSPECT routes to END with 0 calls to strategist/auditor/packager."""
    mocks = _patch_agent_dependencies(monkeypatch, tmp_path, verdict=verdict)
    tracker = _InMemoryTracker()
    graph = build_multi_agent_graph(tracker=tracker, llm=_FakeLLM(with_trace=False))
    cfg = {"configurable": {"thread_id": f"test-short-{verdict.value}"}}

    final_state = graph.invoke(_base_state(tmp_path), config=cfg)
    assert "__interrupt__" not in final_state
    assert mocks["select"].call_count == 0
    assert mocks["verify"].call_count == 0
    assert mocks["render"].call_count == 0
    assert [t.agent_name for t in final_state["traces"]] == [
        "JDAnalystAgent",
        "EvidenceJudgeAgent",
    ]


def test_bounded_auditor_repair_then_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """E01-REQ-03: Auditor routes back to Strategist on first failure and passes on repair."""
    verify_results = [
        VerificationResult(
            passed=False,
            export_blocked=True,
            violations=[
                VerificationViolation(
                    layer="programmatic",
                    location="bullet_1",
                    message="Ungrounded metric 99%",
                )
            ],
            checks_run=5,
        ),
        VerificationResult(passed=True, export_blocked=False, violations=[], checks_run=5),
    ]
    mocks = _patch_agent_dependencies(
        monkeypatch, tmp_path, verdict=Verdict.APPLY, verify_results=verify_results
    )
    tracker = _InMemoryTracker()
    graph = build_multi_agent_graph(tracker=tracker, llm=_FakeLLM())
    cfg = {"configurable": {"thread_id": "test-repair-pass"}}

    state = graph.invoke(_base_state(tmp_path), config=cfg)
    assert "__interrupt__" in state
    assert state["__interrupt__"][0].value["gate"] == "approval_gate_a"
    assert mocks["select"].call_count == 2
    assert mocks["verify"].call_count == 2
    assert mocks["render"].call_count == 1
    assert state["repair_attempts"] == 1
    # Second strategist call must disable rephrasing due to auditor_feedback
    assert mocks["select"].call_args_list[0].kwargs["rephrase"] is True
    assert mocks["select"].call_args_list[1].kwargs["rephrase"] is False


def test_bounded_auditor_repair_exhausted_blocks_packager(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """E01-REQ-03: Exhausting max_repair_attempts sets export_blocked=True and routes to END."""
    blocked_result = VerificationResult(
        passed=False,
        export_blocked=True,
        violations=[
            VerificationViolation(
                layer="programmatic",
                location="bullet_1",
                message="Fabricated tool Kubernetes",
            )
        ],
        checks_run=5,
    )
    mocks = _patch_agent_dependencies(
        monkeypatch,
        tmp_path,
        verdict=Verdict.APPLY,
        verify_results=[blocked_result, blocked_result],
    )
    tracker = _InMemoryTracker()
    graph = build_multi_agent_graph(tracker=tracker, llm=_FakeLLM())
    cfg = {"configurable": {"thread_id": "test-repair-blocked"}}

    final_state = graph.invoke(_base_state(tmp_path), config=cfg)
    assert "__interrupt__" not in final_state
    assert final_state["verification"].export_blocked is True
    assert final_state.get("artifacts") is None
    assert mocks["select"].call_count == 2
    assert mocks["verify"].call_count == 2
    assert mocks["render"].call_count == 0
    assert [t.agent_name for t in final_state["traces"]] == [
        "JDAnalystAgent",
        "EvidenceJudgeAgent",
        "ResumeStrategistAgent",
        "FactCheckAuditorAgent",
        "ResumeStrategistAgent",
        "FactCheckAuditorAgent",
    ]


def test_shared_llm_no_new_call_emits_deterministic_trace(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Strategist making no LLM call on a shared llm with call_logs must not inherit prior trace."""
    from jobpilot.agents.strategist.agent import ResumeStrategistAgent

    class _SharedLoggingLLM:
        def __init__(self) -> None:
            self.last_used_model = "prior-model"
            self.call_logs: list[dict[str, object]] = [
                {
                    "model_used": "prior-model",
                    "finish_reason": "length",
                    "retries": 2,
                    "cache_hit": True,
                    "latency_ms": 99.9,
                }
            ]

        @property
        def last_call_trace(self) -> dict[str, object]:
            return dict(self.call_logs[-1])

    _patch_agent_dependencies(monkeypatch, tmp_path)
    shared_llm = _SharedLoggingLLM()
    strategist = ResumeStrategistAgent(llm=shared_llm)  # type: ignore[arg-type]

    state = _base_state(tmp_path)
    state["rephrase"] = False
    state["parsed_jd"] = _sample_parsed_jd()

    out = strategist.run(state)  # type: ignore[arg-type]
    trace = out["traces"][0]
    assert trace.agent_name == "ResumeStrategistAgent"
    assert trace.model_used == "deterministic"
    assert trace.finish_reason == "stop"
    assert trace.retries == 0
    assert trace.cache_hit is False
    assert trace.latency_ms >= 0.0


def test_auditor_empty_violations_still_triggers_repair(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """export_blocked=True with empty violations must still set non-empty auditor_feedback."""
    verify_results = [
        VerificationResult(passed=False, export_blocked=True, violations=[], checks_run=5),
        VerificationResult(passed=True, export_blocked=False, violations=[], checks_run=5),
    ]
    mocks = _patch_agent_dependencies(
        monkeypatch, tmp_path, verdict=Verdict.APPLY, verify_results=verify_results
    )
    tracker = _InMemoryTracker()
    graph = build_multi_agent_graph(tracker=tracker, llm=_FakeLLM())
    cfg = {"configurable": {"thread_id": "test-empty-violations-repair"}}

    state = graph.invoke(_base_state(tmp_path), config=cfg)
    assert "__interrupt__" in state
    assert state["__interrupt__"][0].value["gate"] == "approval_gate_a"
    assert mocks["select"].call_count == 2
    assert mocks["verify"].call_count == 2
    assert state["repair_attempts"] == 1

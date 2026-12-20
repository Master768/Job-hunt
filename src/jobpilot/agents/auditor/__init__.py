"""Fact-Check Auditor agent and two-layer verifier."""

from jobpilot.agents.auditor.agent import FactCheckAuditorAgent
from jobpilot.agents.auditor.verifier import (
    VerificationResult,
    VerificationViolation,
    verify_selection,
)

__all__ = [
    "FactCheckAuditorAgent",
    "VerificationResult",
    "VerificationViolation",
    "verify_selection",
]

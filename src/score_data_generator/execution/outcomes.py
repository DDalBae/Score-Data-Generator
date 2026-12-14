"""Stable candidate dispositions; domain rejection is not infrastructure failure."""
from __future__ import annotations
from xml.etree.ElementTree import ParseError

from score_data_generator.filesystem.safety import IntegrityError


class CandidateRejected(ValueError):
    def __init__(self, reason_code: str, detail: str = ""):
        self.reason_code = reason_code
        self.detail = detail
        super().__init__(reason_code + (": " + detail if detail else ""))


class AttemptBudgetExhausted(RuntimeError):
    """No actual worker attempt was dispatched; retain a finite terminal result."""


def failure(exc: BaseException, *, setup: bool = False) -> dict:
    if setup or isinstance(exc, (IntegrityError, TypeError, AssertionError, AttributeError, NameError, ImportError, ParseError)):
        status = "FATAL"
    elif isinstance(exc, (CandidateRejected, ValueError)):
        status = "REJECTED"
    else:
        status = "RETRYABLE_FAILURE"
    code = exc.reason_code if isinstance(exc, CandidateRejected) else str(exc).split(":", 1)[0]
    if not code or len(code) > 120 or not code.replace("_", "").isalnum():
        code = type(exc).__name__.upper()
    result = {"status": status, "reason_code": code,
        "detail": f"{type(exc).__name__}: {str(exc)[-1500:]}"}
    diagnostic = getattr(exc, "rejection_diagnostic", None)
    if diagnostic is not None and not setup:
        from score_data_generator.execution.rejection_diagnostics import validate_worker_diagnostic
        result["diagnostic"] = validate_worker_diagnostic(diagnostic)
    return result

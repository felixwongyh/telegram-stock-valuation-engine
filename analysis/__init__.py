"""
analysis/__init__.py
"""
from analysis.expectation import ExpectationAnalyzer, ExpectationGap, ImpliedExpectations
from analysis.model_agreement import ModelAgreement, ModelAgreementAnalyzer
from analysis.risk import RiskAnalyzer, RiskFlag, RiskReport
from analysis.scenario import ScenarioAnalyzer, ScenarioValuation
from analysis.sensitivity import SensitivityAnalyzer, SensitivityMatrix

_LAZY_EXPORTS = frozenset({"QualifiedSnapshot", "compose_snapshot", "require_qualified"})


def __getattr__(name: str):
    """Lazily expose the M5 Phase 1A public API (no import side effect)."""
    if name in _LAZY_EXPORTS:
        from analysis.historical_evidence_snapshot import (
            QualifiedSnapshot,
            compose_snapshot,
            require_qualified,
        )

        return {
            "QualifiedSnapshot": QualifiedSnapshot,
            "compose_snapshot": compose_snapshot,
            "require_qualified": require_qualified,
        }[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "ScenarioAnalyzer",
    "ScenarioValuation",
    "SensitivityAnalyzer",
    "SensitivityMatrix",
    "RiskAnalyzer",
    "RiskReport",
    "RiskFlag",
    "ExpectationAnalyzer",
    "ImpliedExpectations",
    "ExpectationGap",
    "ModelAgreementAnalyzer",
    "ModelAgreement",
    "QualifiedSnapshot",
    "compose_snapshot",
    "require_qualified",
]

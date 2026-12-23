"""T269 — opt-in SEC evidence gate over the SEC TTM / Reverse DCF input path.

Explicit opt-in control (never a global default):

* ``SecEvidencePolicy.DISABLED`` (default) — legacy behaviour. The accounting /
  TTM result is returned unchanged and the report states that SEC evidence
  qualification is **not enforced**. Legacy evidence is never labelled
  ``PROCESS_ATTESTED`` and is never silently upgraded.
* ``SecEvidencePolicy.ENABLED`` — every constituent's evidence must be acquired
  through the controlled acquirer, bound (primary + XBRL instance), and reach
  ``PROCESS_ATTESTED`` with fiscal progression holding. Otherwise the input is
  rejected and no numeric qualified output is emitted.

This gate is additive: it does not change accounting selection, TTM composition,
fiscal progression, or existing refusal semantics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Tuple

from analysis import sec_evidence_acquisition as _acq
from analysis.sec_evidence_qualification import (
    EvidenceTrustStatus,
    qualify_sec_evidence,
)


class SecEvidencePolicy(str, Enum):
    DISABLED = "DISABLED"
    ENABLED = "ENABLED"


class OverallSecStatus(str, Enum):
    LEGACY_SEC_NOT_ENFORCED = "LEGACY_SEC_NOT_ENFORCED"
    SEC_EVIDENCE_QUALIFIED = "SEC_EVIDENCE_QUALIFIED"
    SEC_EVIDENCE_REJECTED = "SEC_EVIDENCE_REJECTED"


@dataclass(frozen=True)
class ConstituentSecStatus:
    role: str
    acquisition: str            # AcquisitionStatus value
    submissions_source: str
    qualification: str          # EvidenceTrustStatus value
    refusal: str = ""


@dataclass(frozen=True)
class SecQualificationReport:
    policy: str
    sec_enforced: bool
    overall: OverallSecStatus
    ttm_value: Optional[float]
    constituents: Tuple[ConstituentSecStatus, ...] = field(default_factory=tuple)
    notes: Tuple[str, ...] = field(default_factory=tuple)

    @property
    def qualified(self) -> bool:
        return self.overall is OverallSecStatus.SEC_EVIDENCE_QUALIFIED

    def as_dict(self) -> dict[str, Any]:
        return {
            "policy": self.policy,
            "sec_enforced": self.sec_enforced,
            "overall": self.overall.value,
            "ttm_value": self.ttm_value if self.qualified else None,
            "constituents": [
                {"role": c.role, "acquisition": c.acquisition,
                 "submissions_source": c.submissions_source,
                 "qualification": c.qualification, "refusal": c.refusal}
                for c in self.constituents
            ],
            "notes": list(self.notes),
        }


def evaluate_ttm_sec_evidence(
    composition_with_selection: Any,
    *,
    policy: SecEvidencePolicy = SecEvidencePolicy.DISABLED,
    acquirer: Optional[_acq.SecEvidenceAcquirer] = None,
    fiscal_progression_ok: bool = True,
) -> SecQualificationReport:
    """Evaluate SEC evidence for a composed SEC TTM under an explicit policy."""
    ttm_value = None
    constituents: Tuple[Any, ...] = ()
    if getattr(composition_with_selection, "composition", None) is not None:
        comp = composition_with_selection.composition.composition
        ttm_value = float(comp.value)
        constituents = tuple(comp.constituents)

    if policy is not SecEvidencePolicy.ENABLED:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=False,
            overall=OverallSecStatus.LEGACY_SEC_NOT_ENFORCED,
            ttm_value=ttm_value,
            notes=("SEC evidence qualification NOT enforced (legacy mode); "
                   "legacy evidence is not PROCESS_ATTESTED",),
        )

    if acquirer is None:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            notes=("SEC evidence qualification enabled but no controlled acquirer supplied",),
        )

    statuses: list[ConstituentSecStatus] = []
    all_ok = True
    for c in constituents:
        ev = acquirer.acquire(c.cik, c.accession_number)
        if not ev.ok:
            statuses.append(ConstituentSecStatus(
                role=c.role, acquisition=ev.status.value,
                submissions_source=ev.submissions_source,
                qualification=EvidenceTrustStatus.REJECTED.value,
                refusal=ev.refusal_code.value if ev.refusal_code else "",
            ))
            all_ok = False
            continue
        obs = _obs(c)
        q = qualify_sec_evidence(
            obs, binding=ev.primary_binding, fiscal_progression_ok=fiscal_progression_ok,
            instance_binding=ev.instance_binding, require_instance=True,
        )
        statuses.append(ConstituentSecStatus(
            role=c.role, acquisition=ev.status.value,
            submissions_source=ev.submissions_source,
            qualification=q.status.value,
            refusal=q.refusal_code.value if q.refusal_code else "",
        ))
        if q.status is not EvidenceTrustStatus.PROCESS_ATTESTED:
            all_ok = False

    if not all_ok:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            constituents=tuple(statuses),
            notes=("at least one constituent failed SEC evidence qualification",),
        )
    return SecQualificationReport(
        policy=policy.value, sec_enforced=True,
        overall=OverallSecStatus.SEC_EVIDENCE_QUALIFIED, ttm_value=ttm_value,
        constituents=tuple(statuses),
        notes=("all constituents PROCESS_ATTESTED (process-local; not SEC-origin)",),
    )


def _obs(constituent: Any) -> Any:
    from types import SimpleNamespace
    return SimpleNamespace(provenance=SimpleNamespace(
        cik=str(constituent.cik), accession_number=str(constituent.accession_number),
        form=str(constituent.form)))


__all__ = [
    "ConstituentSecStatus",
    "OverallSecStatus",
    "SecEvidencePolicy",
    "SecQualificationReport",
    "evaluate_ttm_sec_evidence",
]

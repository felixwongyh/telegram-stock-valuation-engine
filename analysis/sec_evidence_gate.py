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
from analysis.ttm_production_identity import _acquirer_state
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
    #: T304 fact-level outcome; empty means not applicable (legacy lower-level
    #: composition with no selection records) or no failure.
    refusal: str = ""
    fact_verification: Any = None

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
            "refusal": self.refusal,
            "fact_verification": (
                self.fact_verification.as_dict()
                if getattr(self.fact_verification, "as_dict", None) is not None
                else self.fact_verification
            ),
        }


def evaluate_ttm_sec_evidence(
    composition_with_selection: Any,
    *,
    policy: SecEvidencePolicy = SecEvidencePolicy.DISABLED,
    acquirer: Optional[_acq.SecEvidenceAcquirer] = None,
    fiscal_progression_ok: bool = True,
    expected_source_sha256: Optional[str] = None,
    capability: Any = None,
    expected_request_identity: Any = None,
    request_context: Any = None,
    require_capability: bool = False,
    allow_test_capability: bool = False,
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

    _context = request_context
    if _context is not None:
        _expected_identity = getattr(_context, "request_identity", None)
        if expected_request_identity is None:
            expected_request_identity = _expected_identity
        _nonce = getattr(_context, "nonce", None)
        _acq_token = getattr(_context, "acquirer_token", None)
        _acq_token_hash = (
            __import__("hashlib").sha256(
                str(_acq_token).encode("utf-8")
            ).hexdigest() if _acq_token else None
        )
        _acq_id = id(acquirer)
    else:
        _nonce, _acq_token_hash, _acq_id = None, None, None

    has_selection_records = bool(getattr(composition_with_selection, "selections", ()) or ())
    if has_selection_records:
        if capability is None and require_capability:
            return SecQualificationReport(
                policy=policy.value, sec_enforced=True,
                overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
                notes=("production TTM capability is missing",),
                refusal="TTM_CAPABILITY_MISSING",
            )
        if capability is not None:
            from analysis.ttm_production_identity import verify_capability
            capability_ok, capability_code, capability_detail = verify_capability(
                capability,
                composition_with_selection,
                expected_request_identity=expected_request_identity,
                expected_source_sha256=expected_source_sha256,
                expected_fiscal_progression_ok=fiscal_progression_ok,
                expected_acquirer_state=_acquirer_state(acquirer),
                expected_context_nonce=_nonce,
                expected_acquirer_token_hash=_acq_token_hash,
                expected_acquirer_id=_acq_id,
                allow_test_capability=allow_test_capability,
            )
            if not capability_ok:
                return SecQualificationReport(
                    policy=policy.value, sec_enforced=True,
                    overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
                    notes=(f"production TTM capability refused: {capability_detail}",),
                    refusal=capability_code,
                )

    statuses: list[ConstituentSecStatus] = []
    evidence_by_role: dict[str, Any] = {}
    all_ok = True
    identity_failure = False
    for c in constituents:
        ev = acquirer.acquire(c.cik, c.accession_number)
        evidence_by_role[str(getattr(c, "role", ""))] = ev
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
            if q.refusal_code is not None and q.refusal_code.value in {
                "CIK_MISMATCH", "ACCESSION_MISMATCH", "OBSERVATION_BINDING_MISMATCH",
            }:
                identity_failure = True

    if not all_ok:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            constituents=tuple(statuses),
            notes=("at least one constituent failed SEC evidence qualification",),
            refusal="TTM_FACT_UNVERIFIED" if identity_failure else "",
        )

    # T304: qualification of the acquired documents is not proof that the TTM
    # numeric values are facts in the acquired instance. Re-derive every
    # constituent against the exact acquired bytes and selected observations.
    from analysis.ttm_fact_verification import verify_ttm_fact_binding
    try:
        fact = verify_ttm_fact_binding(
            composition_with_selection, evidence_by_role,
            expected_source_sha256=expected_source_sha256,
        )
    except Exception as e:  # noqa: BLE001 - unverifiable fact is a refusal
        fact = None
        fact_error = f"TTM fact verification error ({type(e).__name__})"
    else:
        fact_error = ""
    if fact is not None and not fact.ok:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            constituents=tuple(statuses),
            notes=(f"TTM fact verification failed: {fact.refusal}: {fact.detail}",),
            refusal=fact.refusal,
            fact_verification=fact,
        )
    if fact_error:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            constituents=tuple(statuses),
            notes=(fact_error,),
            refusal="TTM_FACT_UNVERIFIED",
            fact_verification=None,
        )
    return SecQualificationReport(
        policy=policy.value, sec_enforced=True,
        overall=OverallSecStatus.SEC_EVIDENCE_QUALIFIED, ttm_value=ttm_value,
        constituents=tuple(statuses),
        notes=(
            "all constituents PROCESS_ATTESTED (process-local; not SEC-origin)"
            + ("; all TTM constituents matched acquired XBRL facts" if fact is not None else ""),
        ),
        fact_verification=fact,
    )


def _obs(constituent: Any) -> Any:
    from types import SimpleNamespace
    return SimpleNamespace(provenance=SimpleNamespace(
        cik=str(constituent.cik), accession_number=str(constituent.accession_number),
        form=str(constituent.form)))


__all__ = [
    "ConstituentSecStatus",
    "ProductionPolicyMissing",
    "ProductionSecDecision",
    "SecEvidenceRequirement",
    "enforce_production_sec_evidence",
    "OverallSecStatus",
    "SecEvidencePolicy",
    "SecQualificationReport",
    "evaluate_ttm_sec_evidence",
]


class ProductionPolicyMissing(RuntimeError):
    """Production SEC-evidence policy was not supplied (fail-closed)."""


@dataclass(frozen=True)
class SecEvidenceRequirement:
    """Explicit production SEC-evidence policy + evidence for one Reverse DCF run.

    ``policy`` is required for enforcement; ``None`` is treated as a missing
    policy at the production boundary. ``qualified``-style fields are deliberately
    absent: the gate recomputes the verdict and never trusts a caller flag.
    """

    policy: Optional[SecEvidencePolicy] = None
    composition_with_selection: Any = None
    acquirer: Any = None
    fiscal_progression_ok: bool = False
    #: Company Facts source digest the production builder used to extract the
    #: selected observations. Optional for lower-level callers; when supplied,
    #: T304 requires every selected observation to carry this exact digest.
    fact_source_sha256: Optional[str] = None
    #: T308 production-issued capability binding the live composition, request
    #: identity and exact Company Facts source bytes.
    capability: Any = None


@dataclass(frozen=True)
class ProductionSecDecision:
    enforced: bool
    status: str
    qualified: bool
    ttm_value: Optional[float] = None
    refusal: str = ""
    report: Any = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "sec_enforced": self.enforced,
            "status": self.status,
            "qualified": self.qualified,
            "refusal": self.refusal,
            "process_local_attestation": True,
            "sec_origin_authenticated": False,
            "companyfacts_authenticated": False,
        }


def enforce_production_sec_evidence(
    requirement: Optional[SecEvidenceRequirement],
    *,
    expected_ttm_value: Optional[float] = None,
    ttm_rel_tol: float = 1e-6,
    expected_request_identity: Any = None,
    request_context: Any = None,
    allow_test_capability: bool = False,
) -> ProductionSecDecision:
    """Recompute the SEC-evidence verdict for a production Reverse DCF run.

    Never trusts a caller-supplied status/qualified flag. Missing policy on an
    explicitly-enforcing request fails closed; an explicit DISABLED policy is
    legacy (labelled non-enforced). ENABLED never falls back to legacy.
    """
    if requirement is None:
        return ProductionSecDecision(
            enforced=False, status="LEGACY_NOT_ENFORCED", qualified=False,
            refusal="NO_SEC_EVIDENCE_REQUIREMENT")
    if requirement.policy is None:
        return ProductionSecDecision(
            enforced=True, status="POLICY_MISSING", qualified=False,
            refusal="MISSING_POLICY")
    if requirement.policy is SecEvidencePolicy.DISABLED:
        return ProductionSecDecision(
            enforced=False, status="LEGACY_NOT_ENFORCED", qualified=False,
            refusal="EXPLICIT_LEGACY")
    if requirement.composition_with_selection is None or requirement.acquirer is None:
        return ProductionSecDecision(
            enforced=True, status="SEC_EVIDENCE_REJECTED", qualified=False,
            refusal="MISSING_EVIDENCE")

    report = evaluate_ttm_sec_evidence(
        requirement.composition_with_selection,
        policy=SecEvidencePolicy.ENABLED,
        acquirer=requirement.acquirer,
        fiscal_progression_ok=requirement.fiscal_progression_ok,
        expected_source_sha256=getattr(requirement, "fact_source_sha256", None),
        capability=getattr(requirement, "capability", None),
        expected_request_identity=expected_request_identity,
        request_context=request_context,
        require_capability=True,
        allow_test_capability=allow_test_capability,
    )
    if not report.qualified:
        return ProductionSecDecision(
            enforced=True, status=report.overall.value, qualified=False,
            refusal=(getattr(report, "refusal", "") or "SEC_EVIDENCE_REJECTED"),
            report=report)

    if (expected_ttm_value is not None and report.ttm_value is not None
            and abs(report.ttm_value - expected_ttm_value)
            > ttm_rel_tol * max(1.0, abs(expected_ttm_value))):
        return ProductionSecDecision(
            enforced=True, status="CONFLICTING_EVIDENCE", qualified=False,
            refusal="TTM_VALUE_MISMATCH", report=report)

    return ProductionSecDecision(
        enforced=True, status=report.overall.value, qualified=True,
        ttm_value=report.ttm_value, report=report)
